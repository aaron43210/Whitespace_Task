# End-to-end smoke test: drives the running stack through Caddy, like the browser does.
# It follows the demo script (PRD v1 section 15): role switch, coach flags, escalation only for the coach,
# sponsor without private data, AI draft, approve, then (with --ai-off) the AI switch.
# Run with the stack up:  python3 e2e/smoke.py            (AI_ENABLED=true)
#                         python3 e2e/smoke.py --ai-off   (after restarting with AI_ENABLED=false)
import gzip
import json
import sys
import urllib.error
import urllib.request

BASE = "http://localhost:8080"
RESTRICTED_MARKERS = ['"private_note"', '"escalation"', '"escalation_banner"', "Refer under"]
failures = []


def call(method, path, token=None, body=None, extra_headers=None):
    """Purpose: one HTTP call. Returns (status, headers, parsed JSON or raw text)."""
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    headers.update(extra_headers or {})
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as reply:
            status, reply_headers, raw = reply.status, reply.headers, reply.read()
    except urllib.error.HTTPError as error:
        status, reply_headers, raw = error.code, error.headers, error.read()
    if reply_headers.get("Content-Encoding") == "gzip":
        raw = gzip.decompress(raw)
    raw = raw.decode()
    try:
        return status, reply_headers, json.loads(raw)
    except ValueError:
        return status, reply_headers, raw


def check(name, condition):
    print(("PASS " if condition else "FAIL ") + name)
    if not condition:
        failures.append(name)


def token(role, subject):
    status, headers, body = call("POST", "/v1/dev/token", body={"role": role, "subject": subject})
    return body["token"]


def no_restricted(payload):
    text = json.dumps(payload)
    return not any(marker in text for marker in RESTRICTED_MARKERS)


def run_reads():
    # Web app and security headers
    status, headers, page = call("GET", "/")
    check("web app served", status == 200 and "<div id=\"root\">" in page)
    check("security headers set", headers.get("X-Frame-Options") == "DENY" and "default-src 'self'" in headers.get("Content-Security-Policy", ""))
    check("deep link falls back to the app", call("GET", "/some/deep/link")[0] == 200)

    # Role switcher lists every role
    status, headers, ids = call("GET", "/v1/dev/identities")
    check("role switcher lists 4 roles", status == 200 and set(ids) == {"coach", "coachee", "sponsor", "partner"})

    # Partner: portfolio with formula, splits summing to the total, data issues
    partner = token("partner", "P01")
    status, headers, portfolio = call("GET", "/v1/portfolio", partner)
    check("partner portfolio formula 20 / 20", status == 200 and portfolio["share_at_target"]["formula"].endswith("20 / 20 = 100.0%"))
    for dimension in ["role_type", "nat_track"]:
        check("split " + dimension + " sums to 20", sum(g["n"] for g in portfolio["splits"][dimension]) == 20)
    check("partner portfolio has no restricted data", no_restricted(portfolio))
    status, headers, again = call("GET", "/v1/portfolio", partner, extra_headers={"If-None-Match": headers["ETag"]})
    check("unchanged view returns 304", status == 304)
    status, headers, issues = call("GET", "/v1/data-issues", partner)
    check("data issues listed (29)", status == 200 and len(issues["issues"]) == 29)

    # Coach: escalation first, reasons with numbers, capacity flag
    coach = token("coach", "C04")
    status, headers, caseload = call("GET", "/v1/coaches/C04/caseload", coach)
    top = caseload["coachees"][0]
    check("coach caseload: escalated CE17 first", status == 200 and top["coachee_id"] == "CE17" and top["flags"][0]["code"] == "F4")
    check("coach sees 'Refer under the wellbeing protocol'", top["flags"][0]["reason"] == "Refer under the wellbeing protocol")
    check("coach F5 over capacity 6 > 4", caseload["capacity"]["reason"] == "F5: 6 active coachees > max 4")
    check("coach responses are not stored by caches", headers.get("Cache-Control") == "private, no-store")
    status, headers, coach_view = call("GET", "/v1/coachees/CE17/pathway", coach)
    check("coach pathway has banner and notes", coach_view.get("escalation_banner") == "Refer under the wellbeing protocol"
          and '"private_note"' in json.dumps(coach_view))

    # Sponsor and coachee: same pathway, no restricted data; scope enforced
    status, headers, sponsor_view = call("GET", "/v1/coachees/CE17/pathway", token("sponsor", "SP-CE17"))
    check("sponsor sees CE17 pathway", status == 200 and len(sponsor_view["goals"]) > 0)
    check("sponsor pathway has no private note or escalation", no_restricted(sponsor_view))
    check("sponsor cannot open another coachee", call("GET", "/v1/coachees/CE03/pathway", token("sponsor", "SP-CE17"))[0] == 404)
    coachee = token("coachee", "CE03")
    status, headers, own = call("GET", "/v1/coachees/CE03/pathway", coachee)
    check("coachee GAS formula (2 + 1 + 2) / 3 = 1.67", own["gas"]["formula"] == "mean(latest rating per goal) = (2 + 1 + 2) / 3 = 1.67")
    check("coachee pathway has no restricted data", no_restricted(own))
    check("coachee cannot open another pathway (403)", call("GET", "/v1/coachees/CE01/pathway", coachee)[0] == 403)
    check("coachee cannot open the portfolio (403)", call("GET", "/v1/portfolio", coachee)[0] == 403)
    check("invalid id is 400", call("GET", "/v1/coachees/CE01%20x/pathway", coachee)[0] == 400)
    check("no token is 401", call("GET", "/v1/portfolio")[0] == 401)
    check("ops endpoints are not exposed through the proxy", call("GET", "/metrics")[1].get("Content-Type", "").startswith("text/html"))
    return coach, coach_view


# Expected status for every read endpoint and role. 404 = hidden by row-level security (existence not revealed)
MATRIX = {
    #                                  partner coach(C04) sponsor(CE17) coachee(CE03)
    "/v1/portfolio":                   (200, 403, 403, 403),
    "/v1/data-issues":                 (200, 200, 403, 403),
    "/v1/coaches/C04/caseload":        (200, 200, 403, 403),
    "/v1/coaches/C01/caseload":        (200, 403, 403, 403),
    "/v1/coaches/C99/caseload":        (404, 403, 403, 403),
    "/v1/coachees/CE17/pathway":       (200, 200, 200, 403),
    "/v1/coachees/CE03/pathway":       (200, 404, 404, 200),
    "/v1/coachees/CE21/pathway":       (404, 404, 404, 403),   # CE21 blocked at ingest (unknown coach)
    "/v1/me":                          (200, 200, 200, 200),
}


def run_matrix():
    identities = [("partner", "P01"), ("coach", "C04"), ("sponsor", "SP-CE17"), ("coachee", "CE03")]
    tokens = [token(role, subject) for role, subject in identities]
    for path, expected in MATRIX.items():
        actual = tuple(call("GET", path, t)[0] for t in tokens)
        check("matrix " + path + " " + str(expected), actual == expected)
        if actual != expected:
            print("     got", actual)
    # Errors are problem+json; unknown subjects get no token; no server software in headers
    for method, path in [("GET", "/v1/nope"), ("DELETE", "/v1/portfolio"), ("GET", "/v1/portfolio")]:
        status, headers, body = call(method, path, tokens[0] if method == "DELETE" else None)
        check(method + " " + path + " -> problem+json " + str(status), headers.get("Content-Type") == "application/problem+json")
    check("no token for an unknown subject", call("POST", "/v1/dev/token", body={"role": "coach", "subject": "C99"})[0] == 422)
    status, headers, body = call("GET", "/v1/portfolio", tokens[0], extra_headers={"Accept-Encoding": "gzip"})
    check("no Server or Via header", "Server" not in headers and "Via" not in headers)
    check("gzip on the wire", headers.get("Content-Encoding") == "gzip")
    status = call("GET", "/v1/portfolio", tokens[0], extra_headers={"Accept-Encoding": "gzip", "If-None-Match": headers["ETag"]})[0]
    check("gzip ETag gives 304", status == 304)


def run_ai(coach, coach_view):
    status, headers, me = call("GET", "/v1/me", coach)
    check("AI shown to the coach", me["ai_enabled"] is True)
    goal = [g for g in coach_view["goals"] if g["ai_drafting_allowed"]][0]
    status, headers, draft = call("POST", "/v1/goals/" + goal["goal_id"] + "/level-drafts", coach)
    check("AI draft created, labelled Draft, 5 levels", status == 201 and draft["label"] == "Draft" and len(draft["levels"]) == 5)
    sponsor = token("sponsor", "SP-CE17")
    check("sponsor never sees a pending draft", "pending_draft" not in json.dumps(call("GET", "/v1/coachees/CE17/pathway", sponsor)[2]))
    edited = [dict(level) for level in draft["levels"]]
    edited[2]["description"] = "Most cases (3 in 4) each month, edited by the coach"
    path = "/v1/level-drafts/" + str(draft["draft_id"]) + "/approve"
    check("another coach cannot approve", call("POST", path, token("coach", "C01"), body={})[0] == 404)
    status, headers, approved = call("POST", path, coach, body={"levels": edited})
    check("coach edits and approves; who and when recorded", status == 200 and approved["decided_by"] == "C04" and approved["decided_at"])
    status, headers, after = call("GET", "/v1/coachees/CE17/pathway", sponsor)
    goal_after = [g for g in after["goals"] if g["goal_id"] == goal["goal_id"]][0]
    check("sponsor sees the edited levels, approved by C04", goal_after["ai_assisted"]["approved_by"] == "C04"
          and goal_after["levels"][2]["description"] == edited[2]["description"])


def run_ai_off():
    coach = token("coach", "C04")
    check("AI hidden from the coach", call("GET", "/v1/me", coach)[2]["ai_enabled"] is False)
    check("AI endpoint is 404", call("POST", "/v1/goals/G001/level-drafts", coach)[0] == 404)
    check("reads still work with AI off", call("GET", "/v1/coaches/C04/caseload", coach)[0] == 200)


if __name__ == "__main__":
    if "--ai-off" in sys.argv:
        run_ai_off()
    else:
        coach, coach_view = run_reads()
        run_matrix()
        run_ai(coach, coach_view)
    print(("All checks passed" if not failures else str(len(failures)) + " check(s) failed"))
    sys.exit(1 if failures else 0)
