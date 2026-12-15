import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post, setToken, Identity, Me, Role } from "./api";
import { PathwayView } from "./Pathway";
import { CaseloadView } from "./Caseload";
import { PortfolioView } from "./Portfolio";
import { IssuesView } from "./Issues";

type Screen = { kind: "home" } | { kind: "pathway"; coacheeId: string } | { kind: "caseload"; coachId: string } | { kind: "issues" };

const ROLE_LABELS: Record<Role, string> = { coachee: "Coachee", coach: "Coach", sponsor: "Sponsor", partner: "Partner" };

// Role switcher: picks a role and subject, gets a signed dev token, then reloads every view
function RoleSwitcher({ current, onSwitch }: { current?: Me; onSwitch: () => void }) {
  const identities = useQuery({ queryKey: ["identities"], queryFn: () => get<Record<Role, Identity[]>>("/v1/dev/identities") });
  const [role, setRole] = useState<Role>(current?.role ?? "coach");
  const [subject, setSubject] = useState(current?.subject ?? "");

  const options = identities.data?.[role] ?? [];
  useEffect(() => {
    if (options.length && !options.find((o) => o.id === subject)) setSubject(options[0].id);
  }, [role, options, subject]);

  async function apply() {
    const reply = await post<{ token: string }>("/v1/dev/token", { role, subject });
    setToken(reply.token);
    onSwitch();
  }

  return (
    <div className="switcher" role="group" aria-label="Role switcher">
      <label>
        Role{" "}
        <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
          {(Object.keys(ROLE_LABELS) as Role[]).map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
        </select>
      </label>
      <label>
        As{" "}
        <select value={subject} onChange={(e) => setSubject(e.target.value)}>
          {options.map((o) => <option key={o.id} value={o.id}>{o.id} · {o.label}</option>)}
        </select>
      </label>
      <button onClick={apply} disabled={!subject}>Switch</button>
      <span className="muted">Dev token only. R1 replaces this with single sign-on.</span>
    </div>
  );
}

export default function App() {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: () => get<Me>("/v1/me"), retry: false });
  const [screen, setScreen] = useState<Screen>({ kind: "home" });

  function switched() {
    setScreen({ kind: "home" });
    queryClient.clear();
  }

  const user = me.data;
  const openPathway = (coacheeId: string) => setScreen({ kind: "pathway", coacheeId });

  // Home screen per role (journeys J1-J4 in the PRD)
  let body = <p>Pick a role and press Switch.</p>;
  if (user) {
    if (screen.kind === "pathway") body = <PathwayView coacheeId={screen.coacheeId} me={user} />;
    else if (screen.kind === "caseload") body = <CaseloadView coachId={screen.coachId} onOpen={openPathway} />;
    else if (screen.kind === "issues") body = <IssuesView />;
    else if (user.role === "coach") body = <CaseloadView coachId={user.subject} onOpen={openPathway} />;
    else if (user.role === "partner") body = <PortfolioView onOpen={openPathway} onCaseload={(coachId) => setScreen({ kind: "caseload", coachId })} />;
    else if (user.role === "sponsor") body = <PathwayView coacheeId={user.sponsored_coachee ?? ""} me={user} />;
    else body = <PathwayView coacheeId={user.subject} me={user} />;
  }

  return (
    <div className="app">
      <header>
        <h1>GAS Coaching Pathway Tracker</h1>
        <RoleSwitcher key={user ? user.role + user.subject : "none"} current={user} onSwitch={switched} />
        {user && (
          <nav aria-label="Views">
            <span>Signed in as <strong>{ROLE_LABELS[user.role]} {user.subject}</strong></span>
            <button onClick={() => setScreen({ kind: "home" })}>Home</button>
            {(user.role === "coach" || user.role === "partner") && <button onClick={() => setScreen({ kind: "issues" })}>Data issues</button>}
            <span className="muted">AI: {user.ai_enabled ? "on (drafts need coach approval)" : "off"}</span>
          </nav>
        )}
      </header>
      <main>{body}</main>
    </div>
  );
}
