# API service (FastAPI). Routes per PRD section 14.
# Access is checked in 3 layers: route policy here, Postgres RLS, and the Restricted table policy.
import collections
import hashlib
import json
import logging
import time
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import FastAPI, Header, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import auth, config, read_model
from app.db import fetch_all, fetch_one, identity_tx, pool


# Structured logs: one JSON object per line (NFR-13)
logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("api")

ID = Annotated[str, Path(pattern=r"^[A-Za-z0-9-]{1,40}$")]   # path ids: anything else is a 400
MAX_BODY_BYTES = 8 * 1024
AI_DRAFTS_PER_MINUTE = 5   # per coach

# shortcut: counters and the AI rate limit are per worker process (2 workers); move to Redis or Prometheus in R1.
METRICS = {"requests": 0, "by_status": collections.Counter(), "ai_calls": collections.Counter()}
LATENCIES_MS = collections.deque(maxlen=10000)
AI_CALL_TIMES = collections.defaultdict(collections.deque)   # coach subject -> times of recent draft requests


def log_event(event, **fields):
    log.info(json.dumps({"ts": round(time.time(), 3), "event": event, **fields}, default=str))


@asynccontextmanager
async def lifespan(app):
    # Fail fast on missing secrets: an empty TOKEN_SECRET would let anyone sign a token
    missing = [name for name in ("DATABASE_URL", "TOKEN_SECRET", "PRIVATE_NOTE_KEY") if not getattr(config, name)]
    if missing:
        raise RuntimeError("missing required settings: " + ", ".join(missing))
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


@app.exception_handler(RequestValidationError)
async def invalid_request(request, error):
    return problem(400, "Invalid request", "; ".join(str(e["loc"][-1]) + ": " + e["msg"] for e in error.errors()))


@app.exception_handler(StarletteHTTPException)
async def http_error(request, error):
    """Unknown route (404), wrong method (405) and the like, as problem+json like every other error."""
    return problem(error.status_code, error.detail if isinstance(error.detail, str) else "Error")


@app.middleware("http")
async def observe(request, call_next):
    """Body size cap, request metrics and one JSON access log line per request."""
    size = request.headers.get("content-length")
    if size is not None and size.isdigit() and int(size) > MAX_BODY_BYTES:
        response = problem(413, "Request body too large", "limit is " + str(MAX_BODY_BYTES) + " bytes")
        took_ms = 0.0
    else:
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as error:   # last line of defence: log it, answer 500 without a stack trace
            log_event("error", method=request.method, path=request.url.path, error=type(error).__name__)
            response = problem(500, "Internal error")
        took_ms = (time.perf_counter() - start) * 1000
    METRICS["requests"] = METRICS["requests"] + 1
    METRICS["by_status"][response.status_code] += 1
    LATENCIES_MS.append(took_ms)
    log_event("request", method=request.method, path=request.url.path, status=response.status_code, ms=round(took_ms, 2))
    return response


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
        snap = await read_model.cache_stamp(conn)
        if snap is None:
            return problem(503, "Not ready", "no published snapshot")
        key = (identity["tenant"], identity["role"], identity["subject"], request.url.path, snap["snapshot_version"], snap["stamp"])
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
    if etag_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": cache_control})
    return Response(content=body, media_type="application/json", headers={"ETag": etag, "Cache-Control": cache_control})


def etag_matches(if_none_match, etag):
    """If-None-Match uses weak comparison and may list several tags or '*' (RFC 9110 13.1.2)."""
    if not if_none_match:
        return False
    for tag in if_none_match.split(","):
        tag = tag.strip().removeprefix("W/")
        if tag == "*" or tag == etag:
            return True
    return False


def forbidden_unless(condition, identity, request):
    """Out-of-scope requests get a 403 and a log line with who asked for what (FR-16)."""
    if condition:
        return None
    log_event("access_denied", role=identity["role"], subject=identity["subject"], path=request.url.path)
    return problem(403, "Forbidden", "your role cannot open this view")


def ai_rate_ok(subject):
    """Token window: at most AI_DRAFTS_PER_MINUTE draft requests per coach in the last 60 s."""
    now = time.time()
    times = AI_CALL_TIMES[subject]
    while times and times[0] <= now - 60:
        times.popleft()
    if len(times) >= AI_DRAFTS_PER_MINUTE:
        return False
    times.append(now)
    return True


# Dev role switcher (R0 only; disabled in prod by removing these routes / ENV check in R1)
class TokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(max_length=20)
    subject: str = Field(max_length=40)


@app.post("/v1/dev/token")
async def dev_token(body: TokenRequest):
    if not config.DEV_LOGIN:
        return problem(404, "Not found")
    if body.role not in config.ROLES:
        return problem(422, "Invalid role or subject", "unknown role")
    # Only subjects that exist in the data get a token
    known = await known_identities()
    if body.subject not in {item["id"] for item in known[body.role]}:
        return problem(422, "Invalid role or subject", "unknown " + body.role + " " + body.subject)
    return {"token": auth.issue_token(body.role, body.subject)}


@app.get("/v1/dev/identities")
async def dev_identities():
    if not config.DEV_LOGIN:
        return problem(404, "Not found")
    return await known_identities()


async def known_identities():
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
async def get_pathway(coachee_id: ID, request: Request, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    # Layer 1: a coachee may only open their own pathway; other roles are scoped by RLS
    denied = forbidden_unless(identity["role"] != "coachee" or identity["subject"] == coachee_id, identity, request)
    if denied:
        return denied
    return await cached_read(request, identity, lambda conn: read_model.pathway(conn, identity, coachee_id))


@app.get("/v1/coaches/{coach_id}/caseload")
async def get_caseload(coach_id: ID, request: Request, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    allowed = identity["role"] == "partner" or (identity["role"] == "coach" and identity["subject"] == coach_id)
    denied = forbidden_unless(allowed, identity, request)
    if denied:
        return denied
    return await cached_read(request, identity, lambda conn: read_model.caseload(conn, identity, coach_id))


@app.get("/v1/portfolio")
async def get_portfolio(request: Request, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    denied = forbidden_unless(identity["role"] == "partner", identity, request)
    if denied:
        return denied
    return await cached_read(request, identity, lambda conn: read_model.portfolio(conn, identity))


@app.get("/v1/data-issues")
async def get_data_issues(request: Request, authorization: str | None = Header(default=None)):
    identity, error = identity_from(authorization)
    if error:
        return error
    denied = forbidden_unless(identity["role"] in ("coach", "partner"), identity, request)
    if denied:
        return denied
    return await cached_read(request, identity, read_model.data_issues)


# AI drafting: the api never sends Restricted data; the ai-gateway has no database access at all
class Level(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: int = Field(ge=-2, le=2)
    description: str = Field(min_length=1, max_length=400)


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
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
async def create_draft(goal_id: ID, authorization: str | None = Header(default=None)):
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
        # Counted only for requests that would reach the model
        if not ai_rate_ok(identity["subject"]):
            return problem(429, "Too many AI drafts", "limit is " + str(AI_DRAFTS_PER_MINUTE) + " per minute")

    # The only data that leaves the api: the allow-listed GoalDraftInput fields
    draft_input = {"statement": goal["statement"], "competency": goal["competency"],
                   "role_type": goal["role_type"], "sector": "BFSI", "region": tenant["region"]}
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            reply = await client.post(config.AI_GATEWAY_URL + "/v1/gas-levels", json=draft_input)
        result = reply.json()
        gateway_status = reply.status_code
    except (httpx.HTTPError, ValueError) as error:
        result = {"outcome": "error", "detail": type(error).__name__, "prompt_version": "unknown", "model": "unknown"}
        gateway_status = 502
    outcome = result.get("outcome", "error")
    if outcome not in ("ok", "schema_fail", "timeout", "error", "blocked", "unavailable"):
        outcome = "error"
    detail = result.get("detail", "")
    if not isinstance(detail, str):
        detail = json.dumps(detail)
    METRICS["ai_calls"][outcome] += 1

    async with identity_tx(identity) as conn:
        await conn.execute("INSERT INTO ops.ai_invocation (tenant_id, use_case, prompt_version, model, region, input_tokens, output_tokens, latency_ms, outcome)"
                           " VALUES (%s, 'gas_levels', %s, %s, %s, %s, %s, %s, %s)",
                           (identity["tenant"], result.get("prompt_version", "unknown"), result.get("model", "unknown"), tenant["region"],
                            result.get("input_tokens"), result.get("output_tokens"), result.get("latency_ms"), outcome))
        if outcome != "ok":
            if gateway_status == 404 and "outcome" not in result:
                return problem(404, "Not found")
            status = {"blocked": 422, "unavailable": 503}.get(outcome, 502)
            return problem(status, "AI draft not produced", detail)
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


# Ops endpoints. Caddy only proxies /v1/*, so these are reachable inside the compose network only.
@app.get("/healthz")
async def healthz():
    """Liveness: the process answers."""
    return {"status": "ok"}


@app.get("/health")
async def health():
    """Readiness: the database answers and a published snapshot exists."""
    partner = {"tenant": config.TENANT_ID, "role": "partner", "subject": "P01"}
    try:
        async with identity_tx(partner) as conn:
            snap = await read_model.snapshot(conn)
    except Exception as error:   # any database failure means not ready
        return problem(503, "Not ready", type(error).__name__)
    if snap is None:
        return problem(503, "Not ready", "no published snapshot")
    return {"status": "ok", "snapshot_version": snap["snapshot_version"], "as_of": snap["as_of"].isoformat()}


@app.get("/metrics")
async def metrics():
    """Request count, latency p50/p95/p99 (last 10,000 requests), AI calls by outcome, data issues by action."""
    ordered = sorted(LATENCIES_MS)

    def percentile(p):
        return round(ordered[min(len(ordered) - 1, int(p * len(ordered)))], 2) if ordered else None

    partner = {"tenant": config.TENANT_ID, "role": "partner", "subject": "P01"}
    async with identity_tx(partner) as conn:
        snap = await read_model.snapshot(conn)
        issues = await fetch_all(conn, "SELECT action, count(*)::int AS n FROM ops.data_issue WHERE batch_id = %s GROUP BY action",
                                 (snap["batch_id"],)) if snap else []
    return {"scope": "this worker process", "requests": METRICS["requests"],
            "by_status": {str(k): v for k, v in METRICS["by_status"].items()},
            "latency_ms": {"p50": percentile(0.50), "p95": percentile(0.95), "p99": percentile(0.99)},
            "ai_calls": dict(METRICS["ai_calls"]), "issues_by_action": {r["action"]: r["n"] for r in issues}}
