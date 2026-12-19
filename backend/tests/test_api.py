# API, RLS and leak tests against the real Postgres (run: docker compose run --rm api pytest)
import hashlib
import json
import os

import psycopg
import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the compose database")

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, config, main  # noqa: E402

# Keys and values that only Restricted data carries. "escalation" alone is not used: goal texts say
# "without escalation", so the scan looks for the JSON key instead.
RESTRICTED_MARKERS = ['"private_note"', "Private coach note", '"escalation"', '"escalation_banner"', "wellbeing", "Refer under"]
AI_TEST_GOAL = "G046"   # a CE20 (coach C04) goal used only by the AI flow test


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as test_client:
        yield test_client


def headers(role, subject):
    return {"Authorization": "Bearer " + auth.issue_token(role, subject)}


def get(client, path, role, subject):
    return client.get(path, headers=headers(role, subject))


def assert_no_restricted(payload):
    text = json.dumps(payload)
    for marker in RESTRICTED_MARKERS:
        assert marker not in text, marker


# Layer 1: API policy
def test_no_token_is_401(client):
    assert client.get("/v1/portfolio").status_code == 401


def test_forged_token_is_401(client):
    assert client.get("/v1/portfolio", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401


def test_wrong_tenant_token_is_401(client):
    import jwt
    bad = jwt.encode({"tenant": "00000000-0000-0000-0000-000000000099", "role": "partner", "sub": "P01"}, config.TOKEN_SECRET, algorithm="HS256")
    assert client.get("/v1/portfolio", headers={"Authorization": "Bearer " + bad}).status_code == 401


def test_coachee_cannot_open_another_pathway(client):
    assert get(client, "/v1/coachees/CE02/pathway", "coachee", "CE01").status_code == 403


def test_only_partner_opens_portfolio(client):
    for role, subject in [("coach", "C01"), ("sponsor", "SP-CE01"), ("coachee", "CE01")]:
        assert get(client, "/v1/portfolio", role, subject).status_code == 403


# Leak tests: every non-coach payload is scanned for Restricted keys and values
def test_sponsor_pathway_has_no_restricted_data(client):
    reply = get(client, "/v1/coachees/CE02/pathway", "sponsor", "SP-CE02")   # CE02 has an escalation
    assert reply.status_code == 200
    body = reply.json()
    assert_no_restricted(body)
    assert "flags" not in body


def test_coachee_pathway_has_no_restricted_data(client):
    body = get(client, "/v1/coachees/CE17/pathway", "coachee", "CE17").json()   # CE17 has the wellbeing note
    assert_no_restricted(body)


def test_partner_views_have_no_restricted_data(client):
    assert_no_restricted(get(client, "/v1/coachees/CE02/pathway", "partner", "P01").json())
    assert_no_restricted(get(client, "/v1/coaches/C04/caseload", "partner", "P01").json())
    assert_no_restricted(get(client, "/v1/portfolio", "partner", "P01").json())


def test_sponsor_sees_only_their_coachee(client):
    assert get(client, "/v1/coachees/CE03/pathway", "sponsor", "SP-CE02").status_code == 404


# Coach view: own caseload only, escalation banner, ranking
def test_coach_sees_escalation_banner_and_notes(client):
    body = get(client, "/v1/coachees/CE02/pathway", "coach", "C01").json()
    assert body["escalation_banner"] == config.ESCALATION_MESSAGE
    assert "private_note" in body["goals"][0]["trend"][0]


def test_coach_cannot_open_other_coachs_coachee(client):
    assert get(client, "/v1/coachees/CE17/pathway", "coach", "C01").status_code == 404
    assert get(client, "/v1/coaches/C04/caseload", "coach", "C01").status_code == 403


def test_caseload_escalation_on_top_and_capacity_flag(client):
    body = get(client, "/v1/coaches/C04/caseload", "coach", "C04").json()
    assert body["coachees"][0]["coachee_id"] == "CE17"
    assert body["coachees"][0]["flags"][0]["code"] == "F4"
    assert body["capacity"] == {"active": 6, "max": 4, "over_capacity": True, "reason": "F5: 6 active coachees > max 4"}


def test_pathway_gas_formula_traceable(client):
    body = get(client, "/v1/coachees/CE03/pathway", "partner", "P01").json()
    assert body["gas"]["value"] == 1.67
    assert body["gas"]["formula"] == "mean(latest rating per goal) = (2 + 1 + 2) / 3 = 1.67"
    g005 = [g for g in body["goals"] if g["goal_id"] == "G005"][0]
    assert g005["baseline_missing"] is True


def test_portfolio_share_and_splits_sum_to_total(client):
    body = get(client, "/v1/portfolio", "partner", "P01").json()
    assert body["share_at_target"]["formula"].endswith("20 / 20 = 100.0%")
    for dimension in ["role_type", "nat_track"]:
        assert sum(group["n"] for group in body["splits"][dimension]) == 20


def test_data_issues_listed_for_partner(client):
    body = get(client, "/v1/data-issues", "partner", "P01").json()
    assert len(body["issues"]) == 29
    assert get(client, "/v1/data-issues", "sponsor", "SP-CE01").status_code == 403


def test_etag_gives_304_on_revisit(client):
    first = get(client, "/v1/portfolio", "partner", "P01")
    again = client.get("/v1/portfolio", headers={**headers("partner", "P01"), "If-None-Match": first.headers["etag"]})
    assert again.status_code == 304


def test_every_read_carries_as_of_and_snapshot_version(client):
    for path, role, subject in [("/v1/coachees/CE01/pathway", "coachee", "CE01"), ("/v1/coaches/C04/caseload", "coach", "C04"),
                                ("/v1/portfolio", "partner", "P01"), ("/v1/data-issues", "partner", "P01")]:
        body = get(client, path, role, subject).json()
        assert body["as_of"] == "2026-12-10" and body["snapshot_version"] >= 1, path


def test_dev_login_off_closes_the_token_endpoints(client, monkeypatch):
    monkeypatch.setattr(config, "DEV_LOGIN", False)
    assert client.post("/v1/dev/token", json={"role": "partner", "subject": "P01"}).status_code == 404
    assert client.get("/v1/dev/identities").status_code == 404


def test_dev_token_only_for_known_subjects(client):
    assert client.post("/v1/dev/token", json={"role": "coach", "subject": "C04"}).status_code == 200
    assert client.post("/v1/dev/token", json={"role": "sponsor", "subject": "SP-CE17"}).status_code == 200
    for role, subject in [("coach", "C99"), ("coach", "CE01"), ("partner", "' OR 1=1"), ("sponsor", "CE17"), ("admin", "P01")]:
        assert client.post("/v1/dev/token", json={"role": role, "subject": subject}).status_code == 422, (role, subject)


def test_unknown_fields_in_a_body_are_400(client):
    assert client.post("/v1/dev/token", json={"role": "partner", "subject": "P01", "admin": True}).status_code == 400
    reply = client.post("/v1/level-drafts/1/approve", json={"levels": None, "private_note": "x"}, headers=headers("coach", "C04"))
    assert reply.status_code == 400


def test_every_error_is_problem_json(client):
    for reply in [client.get("/v1/nope"), client.delete("/v1/portfolio", headers=headers("partner", "P01")),
                  client.get("/v1/portfolio"), get(client, "/v1/portfolio", "coach", "C04"), client.post("/v1/dev/token", content=b"{bad")]:
        assert reply.headers["content-type"] == "application/problem+json", reply.request.url
        assert reply.json()["status"] == reply.status_code


def test_unexpected_error_is_a_logged_500_without_detail(client, monkeypatch, caplog):
    async def broken(conn, identity):
        raise RuntimeError("secret internals")
    monkeypatch.setattr(main.read_model, "portfolio", broken)
    main.RESPONSE_CACHE.clear()
    caplog.set_level("INFO", logger="api")
    reply = get(client, "/v1/portfolio", "partner", "P01")
    assert reply.status_code == 500 and "secret internals" not in reply.text
    assert any('"event": "error"' in r.getMessage() for r in caplog.records)


def test_if_none_match_weak_and_list_forms(client):
    etag = get(client, "/v1/portfolio", "partner", "P01").headers["etag"]
    for value in ["W/" + etag, '"other", ' + etag, "*"]:
        assert client.get("/v1/portfolio", headers={**headers("partner", "P01"), "If-None-Match": value}).status_code == 304, value
    assert client.get("/v1/portfolio", headers={**headers("partner", "P01"), "If-None-Match": '"other"'}).status_code == 200


def test_invalid_id_is_400(client):
    assert get(client, "/v1/coachees/CE01;drop/pathway", "partner", "P01").status_code == 400
    assert get(client, "/v1/coaches/" + "C" * 41 + "/caseload", "partner", "P01").status_code == 400


def test_out_of_scope_is_403_and_logged(client, caplog):
    caplog.set_level("INFO", logger="api")
    assert get(client, "/v1/portfolio", "coach", "C01").status_code == 403
    denied = [json.loads(r.getMessage()) for r in caplog.records if '"access_denied"' in r.getMessage()]
    assert denied[-1]["role"] == "coach" and denied[-1]["subject"] == "C01" and denied[-1]["path"] == "/v1/portfolio"


def test_large_body_is_413(client):
    reply = client.post("/v1/dev/token", content=b"x" * (main.MAX_BODY_BYTES + 1), headers={"Content-Type": "application/json"})
    assert reply.status_code == 413


def test_health_and_metrics(client):
    assert client.get("/health").json()["status"] == "ok"
    body = client.get("/metrics").json()
    assert body["requests"] > 0 and body["latency_ms"]["p95"] is not None
    assert set(body["issues_by_action"]) <= {"block", "flag", "correct"} and sum(body["issues_by_action"].values()) > 0


def test_unchanged_view_keeps_its_etag_after_another_goal_changes(client):
    # NFR-6: the ETag is a hash of the body, so a view whose data did not change keeps it and still gets a 304
    first = get(client, "/v1/coachees/CE01/pathway", "coachee", "CE01")
    main.RESPONSE_CACHE.clear()
    again = client.get("/v1/coachees/CE01/pathway", headers={**headers("coachee", "CE01"), "If-None-Match": first.headers["etag"]})
    assert again.status_code == 304


# Layer 2 and 3: the database itself, queried as app_user with each identity
def query_as(role, subject, sql):
    with psycopg.connect(config.DATABASE_URL) as conn:
        with conn.transaction():
            conn.execute("SELECT set_config('app.tenant', %s, true), set_config('app.role', %s, true), set_config('app.subject', %s, true)",
                         (config.TENANT_ID, role, subject))
            return conn.execute(sql).fetchall()


def test_rls_restricted_rows_only_for_owning_coach():
    assert query_as("sponsor", "SP-CE02", "SELECT count(*) FROM restricted.session_private")[0][0] == 0
    assert query_as("partner", "P01", "SELECT count(*) FROM restricted.session_private")[0][0] == 0
    assert query_as("coachee", "CE02", "SELECT count(*) FROM restricted.session_private")[0][0] == 0
    owners = query_as("coach", "C01", "SELECT DISTINCT coach_id FROM restricted.session_private")
    assert owners == [("C01",)]


def test_rls_unset_identity_sees_nothing():
    with psycopg.connect(config.DATABASE_URL) as conn:
        assert conn.execute("SELECT count(*) FROM core.coachee").fetchone()[0] == 0


def test_rls_sponsor_sees_one_coachee_and_its_sessions_only():
    assert query_as("sponsor", "SP-CE02", "SELECT coachee_id FROM core.coachee") == [("CE02",)]
    goals = query_as("sponsor", "SP-CE02", "SELECT DISTINCT goal_id FROM core.session ORDER BY 1")
    assert goals == [("G003",), ("G004",)]


def test_app_user_cannot_tamper_or_read_raw():
    with psycopg.connect(config.DATABASE_URL) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE ops.audit_log SET actor = 'x'")
    with psycopg.connect(config.DATABASE_URL) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM raw.csv_row")


def test_note_is_encrypted_at_rest():
    rows = query_as("coach", "C04", "SELECT private_note_enc FROM restricted.session_private LIMIT 1")
    assert b"Private coach note" not in bytes(rows[0][0])


# AI: off switch, Draft label, approval with who and when, audit chain
def test_ai_off_hides_endpoints(client, monkeypatch):
    monkeypatch.setattr(config, "AI_ENABLED", False)
    assert client.post("/v1/goals/" + AI_TEST_GOAL + "/level-drafts", headers=headers("coach", "C04")).status_code == 404
    assert get(client, "/v1/me", "coach", "C04").json()["ai_enabled"] is False


def test_ai_only_for_coach(client):
    assert client.post("/v1/goals/" + AI_TEST_GOAL + "/level-drafts", headers=headers("partner", "P01")).status_code == 404


def test_ai_draft_approve_flow_records_who_and_when(client):
    created = client.post("/v1/goals/" + AI_TEST_GOAL + "/level-drafts", headers=headers("coach", "C04"))
    assert created.status_code == 201
    draft = created.json()
    assert draft["label"] == "Draft" and len(draft["levels"]) == 5

    # The sponsor never sees a pending draft
    sponsor_view = get(client, "/v1/coachees/CE20/pathway", "sponsor", "SP-CE20").json()
    assert "pending_draft" not in json.dumps(sponsor_view)

    # Another coach cannot approve it
    path = "/v1/level-drafts/" + str(draft["draft_id"]) + "/approve"
    assert client.post(path, json={}, headers=headers("coach", "C01")).status_code == 404

    approved = client.post(path, json={}, headers=headers("coach", "C04")).json()
    assert approved["status"] == "approved" and approved["decided_by"] == "C04"
    # Idempotent repeat, conflicting decision refused
    assert client.post(path, json={}, headers=headers("coach", "C04")).json()["decided_at"] == approved["decided_at"]
    assert client.post("/v1/level-drafts/" + str(draft["draft_id"]) + "/reject", headers=headers("coach", "C04")).status_code == 409

    # Coachee sees the approved levels, labelled AI-assisted and approved by the coach
    goal = [g for g in get(client, "/v1/coachees/CE20/pathway", "coachee", "CE20").json()["goals"] if g["goal_id"] == AI_TEST_GOAL][0]
    assert goal["ai_assisted"]["approved_by"] == "C04"
    assert {level["source"] for level in goal["levels"]} == {"ai_draft_approved"}


def test_ai_drafts_are_rate_limited_per_coach(client, monkeypatch):
    monkeypatch.setattr(main, "AI_DRAFTS_PER_MINUTE", 0)
    assert client.post("/v1/goals/" + AI_TEST_GOAL + "/level-drafts", headers=headers("coach", "C04")).status_code == 429
    # A request that never reaches the model does not use the quota
    assert client.post("/v1/goals/G999/level-drafts", headers=headers("coach", "C04")).status_code == 404
    assert client.post("/v1/goals/G001/level-drafts", headers=headers("coach", "C04")).status_code == 404   # C01's goal


def test_draft_endpoints_refuse_other_roles_and_unknown_drafts(client):
    for role, subject in [("sponsor", "SP-CE20"), ("coachee", "CE20"), ("partner", "P01")]:
        assert client.post("/v1/level-drafts/1/approve", json={}, headers=headers(role, subject)).status_code == 404
        assert client.post("/v1/level-drafts/1/reject", headers=headers(role, subject)).status_code == 404
    assert client.post("/v1/level-drafts/999999/approve", json={}, headers=headers("coach", "C04")).status_code == 404
    assert client.post("/v1/level-drafts/abc/approve", json={}, headers=headers("coach", "C04")).status_code == 400


def test_audit_chain_links_each_row_to_the_previous():
    with psycopg.connect(config.DATABASE_URL) as conn:
        rows = conn.execute("SELECT prev_hash, row_hash FROM ops.audit_log ORDER BY seq").fetchall()
    assert len(rows) >= 2
    for i in range(1, len(rows)):
        assert bytes(rows[i][0]) == bytes(rows[i - 1][1])
    assert len(hashlib.sha256(b"").digest()) == len(bytes(rows[0][1]))


def test_ai_gateway_unavailable_returns_503_and_logs_outcome(client, monkeypatch):
    class FakeReply:
        status_code = 503

        def json(self):
            return {"outcome": "unavailable", "detail": "AI is busy; try again shortly",
                    "prompt_version": "gas_levels/v1", "model": "test-model"}

    async def fake_post(self, url, json=None):
        return FakeReply()

    monkeypatch.setattr(main.httpx.AsyncClient, "post", fake_post)
    reply = client.post("/v1/goals/" + AI_TEST_GOAL + "/level-drafts", headers=headers("coach", "C04"))
    assert reply.status_code == 503
    assert reply.json()["detail"] == "AI is busy; try again shortly"


def test_f1_reason_handles_zero_sessions():
    import datetime
    from app import read_model
    summary = read_model.summarise_coachee(
        {"coachee_id": "CE99", "display_name": "New Coachee"},
        [{"goal_id": "G99", "baseline": 0}],
        {}, {}, datetime.date(2026, 12, 10), 1, include_flags=True,
    )
    assert summary["flags"] == [{"code": "F1", "reason": "No session yet"}]


def test_pathway_hides_stale_ai_provenance_when_levels_are_csv(client, monkeypatch):
    from datetime import datetime, timezone
    from app import read_model
    orig_fetch_all = read_model.fetch_all

    async def fake_fetch_all(conn, sql, params=()):
        if "FROM ops.ai_draft" in sql:
            return [{"draft_id": 999, "goal_id": "G001", "levels": [], "status": "approved",
                     "prompt_version": "gas_levels/v1", "model": "test-model", "created_by": "C01",
                     "decided_by": "C01", "decided_at": datetime(2026, 12, 1, tzinfo=timezone.utc)}]
        return await orig_fetch_all(conn, sql, params)

    monkeypatch.setattr(read_model, "fetch_all", fake_fetch_all)
    main.RESPONSE_CACHE.clear()
    body = get(client, "/v1/coachees/CE01/pathway", "coachee", "CE01").json()
    g001 = [g for g in body["goals"] if g["goal_id"] == "G001"][0]
    assert {lv["source"] for lv in g001["levels"]} == {"csv"}
    assert g001["ai_assisted"] is None


def test_contract_reads_quoted_multiline_csv(tmp_path):
    from app.ingest import contract
    files = {
        "coaches.csv": "coach_id,coach_name,languages,max_active_coachees\nC01,Coach One,EN,4\n",
        "coachees.csv": "coachee_id,display_name,bank,sub_sector,location,function,role_type,nationalisation_track,coach_id,sponsor_role,engagement_start,engagement_end\nCE01,One,Bank,Retail,Dubai,Ops,finance,None,C01,VP,2026-01-01,\n",
        "goals.csv": "goal_id,coachee_id,goal_statement,competency,level_minus2,level_minus1,level_0,level_plus1,level_plus2,baseline_rating\nG01,CE01,\"Line one\nline two\",Comp,a,b,c,d,e,0\n",
        "sessions.csv": "session_id,goal_id,coachee_id,session_date,gas_rating,commitments_made,commitments_kept,sponsor_checkin,private_note,escalation_flag\nS01,G01,CE01,2026-02-01,0,1,1,Y,\"note\nline 2\",N\n",
    }
    for name, content in files.items():
        (tmp_path / name).write_text(content, encoding="utf-8-sig")
    rows, _ = contract.read_files(str(tmp_path))
    assert rows["goals.csv"][0]["goal_statement"] == "Line one\nline two"
    assert rows["sessions.csv"][0]["private_note"] == "note\nline 2"


def test_cached_read_uses_draft_stamp_across_workers(client, monkeypatch):
    from app import read_model
    orig = read_model.cache_stamp
    stamps = iter(["1:0:", "2:1:"])

    async def fake_stamp(conn):
        row = dict(await orig(conn))
        row["stamp"] = next(stamps)
        return row

    calls = 0
    orig_pathway = read_model.pathway

    async def counting_pathway(conn, identity, coachee_id):
        nonlocal calls
        calls += 1
        return await orig_pathway(conn, identity, coachee_id)

    monkeypatch.setattr(read_model, "cache_stamp", fake_stamp)
    monkeypatch.setattr(read_model, "pathway", counting_pathway)
    main.RESPONSE_CACHE.clear()
    get(client, "/v1/coachees/CE01/pathway", "coachee", "CE01")
    get(client, "/v1/coachees/CE01/pathway", "coachee", "CE01")
    assert calls == 2
