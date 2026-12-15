# API service (FastAPI). Routes per PRD section 14.
# Access is checked in 3 layers: route policy here, Postgres RLS, and the Restricted table policy.
import hashlib
import json
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app import auth, config, read_model
from app.db import fetch_all, fetch_one, identity_tx, pool


@asynccontextmanager
async def lifespan(app):
    await pool.open()
    yield
    await pool.close()


app = FastAPI(title="GAS Coaching Pathway API", version="1", lifespan=lifespan)

# Response cache: key -> (etag, body bytes). Keyed by identity and snapshot_version, so a new publish
# makes every old entry unreachable.
# shortcut: in-process dict per worker with no size cap; fine for one tenant, move to an LRU or Redis (R2) before multi-tenant.
RESPONSE_CACHE = {}


def problem(status, title, detail=""):
    """RFC 9457 problem+json error, no stack trace."""
    return JSONResponse(status_code=status, content={"title": title, "status": status, "detail": detail},
                        media_type="application/problem+json")


def identity_from(authorization):
    try:
        return auth.verify_token(authorization), None
    except auth.AuthError as error:
        return None, problem(401, "Unauthorized", str(error))


def json_bytes(payload):
    return json.dumps(payload, default=str, separators=(",", ":")).encode()


async def cached_read(request, identity, builder):
    """Purpose: serve a read with ETag support. builder(conn) returns the payload or None (not visible -> 404).
    Coach responses carry Restricted data, so they are never stored by the browser or a shared cache."""
    async with identity_tx(identity) as conn:
        snap = await read_model.snapshot(conn)
        key = (identity["tenant"], identity["role"], identity["subject"], request.url.path, snap["snapshot_version"])
        cache_control = "private, no-store" if identity["role"] == "coach" else "private, no-cache"
        hit = RESPONSE_CACHE.get(key)
        if hit is None:
            payload = await builder(conn)
            if payload is None:
                return problem(404, "Not found", "not found or not visible to your role")
            body = json_bytes(payload)
            etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
            hit = (etag, body)
            RESPONSE_CACHE[key] = hit
    etag, body = hit
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": cache_control})
    return Response(content=body, media_type="application/json", headers={"ETag": etag, "Cache-Control": cache_control})


def forbidden_unless(condition):
    if condition:
        return None
    return problem(403, "Forbidden", "your role cannot open this view")


# Dev role switcher (R0 only; disabled in prod by removing these routes / ENV check in R1)
class TokenRequest(BaseModel):
    role: str
    subject: str


@app.post("/v1/dev/token")
async def dev_token(body: TokenRequest):
    try:
        return {"token": auth.issue_token(body.role, body.subject)}
    except ValueError as error:
        return problem(422, "Invalid role or subject", str(error))


@app.get("/v1/dev/identities")
async def dev_identities():
    """Subjects for the role switcher, read with a partner identity (no Restricted data)."""
    partner = {"tenant": config.TENANT_ID, "role": "partner", "subject": "P01"}
    async with identity_tx(partner) as conn:
        coaches = await fetch_all(conn, "SELECT coach_id AS id, display_name AS label FROM core.coach ORDER BY coach_id")
        coachees = await fetch_all(conn, "SELECT coachee_id AS id, display_name AS label, sponsor_id, sponsor_role FROM core.coachee ORDER BY coachee_id")
    sponsors = [{"id": c["sponsor_id"], "label": c["sponsor_role"] + " of " + c["label"], "coachee_id": c["id"]} for c in coachees]
    return {"coach": coaches, "coachee": [{"id": c["id"], "label": c["label"]} for c in coachees],
            "sponsor": sponsors, "partner": [{"id": "P01", "label": "White Spaces partner"}]}


@app.get("/v1/me")
async def me(authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    async with identity_tx(identity) as conn:
        tenant = await fetch_one(conn, "SELECT ai_policy, region FROM core.tenant")
    ai_on = config.AI_ENABLED and tenant is not None and tenant["ai_policy"] == "enabled"
    sponsored = None
    if identity["role"] == "sponsor":
        sponsored = identity["subject"].removeprefix("SP-")
    return {**identity, "ai_enabled": ai_on and identity["role"] == "coach", "sponsored_coachee": sponsored}


@app.get("/v1/coachees/{coachee_id}/pathway")
async def get_pathway(coachee_id: str, request: Request, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    # Layer 1: a coachee may only open their own pathway; other roles are scoped by RLS
    denied = forbidden_unless(identity["role"] != "coachee" or identity["subject"] == coachee_id)
    if denied:
        return denied
    return await cached_read(request, identity, lambda conn: read_model.pathway(conn, identity, coachee_id))


@app.get("/v1/coaches/{coach_id}/caseload")
async def get_caseload(coach_id: str, request: Request, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    allowed = identity["role"] == "partner" or (identity["role"] == "coach" and identity["subject"] == coach_id)
    denied = forbidden_unless(allowed)
    if denied:
        return denied
    return await cached_read(request, identity, lambda conn: read_model.caseload(conn, identity, coach_id))


@app.get("/v1/portfolio")
async def get_portfolio(request: Request, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    denied = forbidden_unless(identity["role"] == "partner")
    if denied:
        return denied
    return await cached_read(request, identity, lambda conn: read_model.portfolio(conn, identity))


@app.get("/v1/data-issues")
async def get_data_issues(request: Request, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    denied = forbidden_unless(identity["role"] in ("coach", "partner"))
    if denied:
        return denied
    return await cached_read(request, identity, read_model.data_issues)


# AI drafting: the api never sends Restricted data; the ai-gateway has no database access at all
class Level(BaseModel):
    level: int = Field(ge=-2, le=2)
    description: str = Field(min_length=1, max_length=400)


class ApproveRequest(BaseModel):
    levels: list[Level] | None = None   # coach edits; None = approve the draft as is


async def ai_allowed(conn, identity):
    tenant = await fetch_one(conn, "SELECT ai_policy, region FROM core.tenant")
    return config.AI_ENABLED and identity["role"] == "coach" and tenant is not None and tenant["ai_policy"] == "enabled", tenant


def check_levels(levels):
    """Five levels, one per -2..+2, distinct, non-empty text. Returns an error text or None."""
    seen_levels = set()
    seen_text = set()
    for item in levels:
        seen_levels.add(item["level"])
        text = item["description"].strip().lower()
        if text == "" or text in seen_text:
            return "level texts must be non-empty and distinct"
        seen_text.add(text)
    if seen_levels != {-2, -1, 0, 1, 2}:
        return "need exactly one level for each of -2, -1, 0, +1, +2"
    return None


async def append_audit(conn, identity, action, target):
    """Hash-chained, append-only audit row: row_hash = sha256(prev_hash || row)."""
    await conn.execute("SELECT pg_advisory_xact_lock(4242)")   # one writer at a time keeps the chain linear
    last = await fetch_one(conn, "SELECT row_hash FROM ops.audit_log ORDER BY seq DESC LIMIT 1")
    prev_hash = last["row_hash"] if last else b""
    row_text = "|".join([identity["tenant"], identity["subject"], action, target, str(time.time())])
    row_hash = hashlib.sha256(bytes(prev_hash) + row_text.encode()).digest()
    await conn.execute("INSERT INTO ops.audit_log (tenant_id, actor, action, target, prev_hash, row_hash) VALUES (%s, %s, %s, %s, %s, %s)",
                       (identity["tenant"], identity["subject"], action, target, prev_hash or None, row_hash))


@app.post("/v1/goals/{goal_id}/level-drafts")
async def create_draft(goal_id: str, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    async with identity_tx(identity) as conn:
        allowed, tenant = await ai_allowed(conn, identity)
        if not allowed:
            return problem(404, "Not found")   # AI off: the endpoint does not exist (FR-19)
        # RLS: the coach only sees goals of their own coachees
        goal = await fetch_one(conn, "SELECT g.goal_id, g.statement, g.competency, c.role_type FROM core.goal g"
                                     " JOIN core.coachee c ON c.coachee_id = g.coachee_id WHERE g.goal_id = %s", (goal_id,))
        if goal is None:
            return problem(404, "Not found", "goal not found or not yours")
        snap = await read_model.snapshot(conn)
        blocked = await fetch_one(conn, "SELECT 1 FROM ops.data_issue WHERE batch_id = %s AND rule_id = 'R10' AND row_key = %s",
                                  (snap["batch_id"], goal_id))
        if blocked:
            return problem(409, "Goal excluded from AI drafting", "level text problem logged under R10")

    # The only data that leaves the api: the allow-listed GoalDraftInput fields
    draft_input = {"statement": goal["statement"], "competency": goal["competency"],
                   "role_type": goal["role_type"], "sector": "BFSI", "region": tenant["region"]}
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            reply = await client.post(config.AI_GATEWAY_URL + "/v1/gas-levels", json=draft_input)
        result = reply.json()
    except (httpx.HTTPError, ValueError) as error:
        result = {"outcome": "error", "detail": str(error), "prompt_version": "unknown", "model": "unknown"}

    async with identity_tx(identity) as conn:
        await conn.execute("INSERT INTO ops.ai_invocation (tenant_id, use_case, prompt_version, model, region, input_tokens, output_tokens, latency_ms, outcome)"
                           " VALUES (%s, 'gas_levels', %s, %s, %s, %s, %s, %s, %s)",
                           (identity["tenant"], result.get("prompt_version", "unknown"), result.get("model", "unknown"), tenant["region"],
                            result.get("input_tokens"), result.get("output_tokens"), result.get("latency_ms"), result.get("outcome", "error")))
        if result.get("outcome") != "ok":
            return problem(422 if result.get("outcome") == "blocked" else 502, "AI draft not produced", result.get("detail", ""))
        row = await fetch_one(conn, "INSERT INTO ops.ai_draft (tenant_id, goal_id, levels, prompt_version, model, status, created_by)"
                                    " VALUES (%s, %s, %s, %s, %s, 'draft', %s) RETURNING draft_id",
                              (identity["tenant"], goal_id, json.dumps(result["levels"]), result["prompt_version"], result["model"], identity["subject"]))
        await append_audit(conn, identity, "ai_draft_created", "draft:" + str(row["draft_id"]))
    RESPONSE_CACHE.clear()
    return JSONResponse(status_code=201, content={"draft_id": row["draft_id"], "label": "Draft", "levels": result["levels"],
                                                  "model": result["model"], "prompt_version": result["prompt_version"]})


async def decide(draft_id, identity, decision, levels):
    async with identity_tx(identity) as conn:
        allowed, tenant = await ai_allowed(conn, identity)
        if not allowed:
            return problem(404, "Not found")
        draft = await fetch_one(conn, "SELECT * FROM ops.ai_draft WHERE draft_id = %s FOR UPDATE", (draft_id,))
        if draft is None:
            return problem(404, "Not found")
        goal = await fetch_one(conn, "SELECT goal_id FROM core.goal WHERE goal_id = %s", (draft["goal_id"],))
        if goal is None:
            return problem(404, "Not found", "draft is not for one of your coachees")
        # Idempotent: repeating the same decision returns the stored result
        if draft["status"] != "draft":
            if draft["status"] == decision:
                return {"draft_id": draft_id, "status": draft["status"], "decided_by": draft["decided_by"], "decided_at": draft["decided_at"].isoformat()}
            return problem(409, "Draft already decided", draft["status"])

        if decision == "approved":
            final_levels = draft["levels"] if levels is None else [l.model_dump() for l in levels]
            level_error = check_levels(final_levels)
            if level_error:
                return problem(422, "Invalid levels", level_error)
            # Close the current levels and insert the approved ones (history kept)
            await conn.execute("UPDATE core.goal_level SET valid_to = now() WHERE goal_id = %s AND valid_to IS NULL", (draft["goal_id"],))
            for item in final_levels:
                await conn.execute("INSERT INTO core.goal_level (tenant_id, goal_id, level, description, source) VALUES (%s, %s, %s, %s, 'ai_draft_approved')",
                                   (identity["tenant"], draft["goal_id"], item["level"], item["description"].strip()))
            await conn.execute("UPDATE ops.ai_draft SET levels = %s WHERE draft_id = %s", (json.dumps(final_levels), draft_id))
        row = await fetch_one(conn, "UPDATE ops.ai_draft SET status = %s, decided_by = %s, decided_at = now() WHERE draft_id = %s RETURNING decided_at",
                              (decision, identity["subject"], draft_id))
        await append_audit(conn, identity, "ai_draft_" + decision, "draft:" + str(draft_id) + " goal:" + draft["goal_id"])
    RESPONSE_CACHE.clear()
    return {"draft_id": draft_id, "status": decision, "decided_by": identity["subject"], "decided_at": row["decided_at"].isoformat()}


@app.post("/v1/level-drafts/{draft_id}/approve")
async def approve_draft(draft_id: int, body: ApproveRequest, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    return await decide(draft_id, identity, "approved", body.levels)


@app.post("/v1/level-drafts/{draft_id}/reject")
async def reject_draft(draft_id: int, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    return await decide(draft_id, identity, "rejected", None)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
