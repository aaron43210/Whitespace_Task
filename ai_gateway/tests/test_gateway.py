# Tests for the AI gateway: data firewall, guards, off switch, evals
import os

os.environ["AI_ENABLED"] = "true"
os.environ["LLM_PROVIDER"] = "null"

from fastapi.testclient import TestClient

from app import guards, main
from evals import run_evals

client = TestClient(main.app)
GOOD_INPUT = {"statement": "Improve delegation so that: team closes reconciliations without escalation",
              "competency": "Delegation", "role_type": "finance", "sector": "BFSI", "region": "UAE"}


def test_valid_input_returns_five_ordered_levels():
    reply = client.post("/v1/gas-levels", json=GOOD_INPUT)
    body = reply.json()
    assert body["outcome"] == "ok"
    assert [item["level"] for item in body["levels"]] == [-2, -1, 0, 1, 2]


def test_firewall_rejects_restricted_fields():
    # FR-23: a private note or escalation flag cannot even be sent
    for extra in [{"private_note": "Private coach note"}, {"escalation_flag": "Y"}]:
        reply = client.post("/v1/gas-levels", json={**GOOD_INPUT, **extra})
        assert reply.status_code == 422


def test_wellbeing_topic_is_blocked_not_drafted():
    reply = client.post("/v1/gas-levels", json={**GOOD_INPUT, "statement": "Manage anxiety so that: sleeps better before committee"})
    assert reply.json()["outcome"] == "blocked"


def test_contact_data_is_blocked():
    reply = client.post("/v1/gas-levels", json={**GOOD_INPUT, "statement": "Call ali@bank.example so that: approvals speed up"})
    assert reply.json()["outcome"] == "blocked"


def test_output_guard_rejects_bad_shapes():
    good = [{"level": n, "description": "In 3 of 4 monthly reviews, case " + str(n)} for n in [-2, -1, 0, 1, 2]]
    assert guards.check_output(good) is None
    assert guards.check_output(good[:4]) == "need exactly 5 levels"
    assert "ordered" in guards.check_output(list(reversed(good)))
    duplicate = [dict(item) for item in good]
    duplicate[4]["description"] = duplicate[3]["description"]
    assert "distinct" in guards.check_output(duplicate)
    vague = [dict(item) for item in good]
    vague[2]["description"] = "Things improve"
    assert "not observable" in guards.check_output(vague)


def test_ai_off_returns_404(monkeypatch):
    monkeypatch.setattr(main, "AI_ENABLED", False)
    assert client.post("/v1/gas-levels", json=GOOD_INPUT).status_code == 404


def test_eval_set_passes_the_bar():
    assert run_evals.run() >= run_evals.PASS_BAR
