// Load test (NFR-1, NFR-2): 500 requests/s for 30 s through Caddy, mixed partner and coach reads.
// Run: docker run --rm -i --network whitespaces_toola_default grafana/k6 run - < loadtest/k6.js
import http from "k6/http";
import { check } from "k6";

const BASE = __ENV.BASE || "http://web:8080";

export const options = {
  scenarios: {
    reads: { executor: "constant-arrival-rate", rate: 500, timeUnit: "1s", duration: "30s", preAllocatedVUs: 50, maxVUs: 200 },
  },
  thresholds: { http_req_failed: ["rate==0"], http_req_duration: ["p(95)<50"] },
};

function token(role, subject) {
  const reply = http.post(BASE + "/v1/dev/token", JSON.stringify({ role, subject }), { headers: { "Content-Type": "application/json" } });
  return reply.json("token");
}

export function setup() {
  return { partner: token("partner", "P01"), coach: token("coach", "C04") };
}

export default function (tokens) {
  const pick = Math.random();
  let reply;
  if (pick < 0.4) reply = http.get(BASE + "/v1/portfolio", { headers: { Authorization: "Bearer " + tokens.partner } });
  else if (pick < 0.7) reply = http.get(BASE + "/v1/coaches/C04/caseload", { headers: { Authorization: "Bearer " + tokens.coach } });
  else reply = http.get(BASE + "/v1/coachees/CE17/pathway", { headers: { Authorization: "Bearer " + tokens.coach } });
  check(reply, { "status 200": (r) => r.status === 200 });
}
