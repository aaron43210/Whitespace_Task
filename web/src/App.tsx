import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { get, Identity, Me, post, Role, setToken } from "./api";
import { CoachHome } from "./CoachHome";
import { DataQuality } from "./DataQuality";
import { Overview } from "./Overview";
import { PathwayView } from "./Pathway";
import { Avatar, ToastProvider } from "./ui";

type Identities = Record<Role, Identity[]>;
const ROLE_NAMES: Record<Role, string> = { coach: "Coach", coachee: "Coachee", sponsor: "Sponsor", partner: "Partner" };
const ROLE_ORDER: Role[] = ["coach", "partner", "sponsor", "coachee"];

// Hash routes so the browser back button works: #/, #/coachee/CE02, #/coach/C04, #/issues/block
function useRoute(): [string[], (path: string) => void] {
  const read = () => window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const [parts, setParts] = useState(read);
  useEffect(() => {
    const onChange = () => { setParts(read()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return [parts, (path: string) => { window.location.hash = "/" + path; }];
}

async function switchTo(role: Role, subject: string) {
  const reply = await post<{ token: string }>("/v1/dev/token", { role, subject });
  setToken(reply.token);
}

// "Viewing as" picker: every demo person grouped by role, searchable
function PersonPicker({ me, identities, onSwitch }: { me: Me; identities: Identities; onSwitch: (role: Role, subject: string) => void }) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const name = identities[me.role]?.find((i) => i.id === me.subject)?.label ?? me.subject;
  return (
    <div className="picker" ref={box}>
      <button className="picker-button" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="listbox">
        <Avatar name={name} role={me.role} />
        <span style={{ textAlign: "start", lineHeight: 1.15 }}><b>{name}</b><br /><span className="small" style={{ opacity: 0.75 }}>Viewing as {ROLE_NAMES[me.role].toLowerCase()}</span></span>
        <span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="picker-pop" role="listbox" aria-label="Switch person">
          <input autoFocus placeholder="Search people" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search people" />
          {ROLE_ORDER.map((role) => {
            const people = (identities[role] ?? []).filter((p) => (p.id + " " + p.label).toLowerCase().includes(search.toLowerCase()));
            if (people.length === 0) return null;
            return (
              <div key={role}>
                <div className="picker-group">{ROLE_NAMES[role]}</div>
                {people.map((p) => (
                  <button key={p.id} className="picker-item" role="option" aria-selected={me.role === role && me.subject === p.id}
                    onClick={() => { setOpen(false); setSearch(""); onSwitch(role, p.id); }}>
                    <Avatar name={p.label} role={role} />
                    <span style={{ flex: 1 }}>{p.label}<br /><span className="muted small">{p.id}</span></span>
                    <span className="role-chip">{ROLE_NAMES[role]}</span>
                  </button>
                ))}
              </div>
            );
          })}
          <p className="muted small" style={{ margin: "8px 6px 0" }}>Demo sign-in only. A real deployment uses single sign-on.</p>
        </div>
      )}
    </div>
  );
}

// First visit: one click into each role's main journey
function Welcome({ onSwitch }: { onSwitch: (role: Role, subject: string) => void }) {
  const cards: { role: Role; subject: string; name: string; text: string }[] = [
    { role: "coach", subject: "C04", name: "Coach Omar", text: "Who needs attention before my next sessions, and why?" },
    { role: "partner", subject: "P01", name: "White Spaces partner", text: "Caseload and outcomes across all coachees." },
    { role: "sponsor", subject: "SP-CE02", name: "Sponsor of Coachee 02", text: "Agreed goals and progress, never private notes." },
    { role: "coachee", subject: "CE01", name: "Coachee 01", text: "Where am I on each goal, and what did I commit to?" },
  ];
  return (
    <>
      <section className="hero"><div className="wrap welcome">
        <h1>Coaching pathways, scored the same way every time</h1>
        <p>Goal Attainment Scaling for BFSI managers in the UAE and Saudi Arabia. Pick who you are to start.</p>
      </div></section>
      <div className="wrap content">
        <div className="role-cards">
          {cards.map((c) => (
            <button key={c.role} className="card role-card" onClick={() => onSwitch(c.role, c.subject)}>
              <Avatar name={c.name} role={c.role} />
              <div><span className="role-chip">{ROLE_NAMES[c.role]}</span></div>
              <h2 style={{ marginBlock: "8px 4px" }}>{c.name}</h2>
              <p className="muted small" style={{ margin: 0 }}>{c.text}</p>
            </button>
          ))}
        </div>
      </div>
    </>
  );
}

function Shell() {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: () => get<Me>("/v1/me"), retry: false });
  const identities = useQuery({ queryKey: ["identities"], queryFn: () => get<Identities>("/v1/dev/identities"), staleTime: Infinity });
  const [route, go] = useRoute();

  async function onSwitch(role: Role, subject: string) {
    await switchTo(role, subject);
    queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "identities" });
    go("");
    await me.refetch();
  }

  const user = me.data;
  const [page, id] = route;
  const back = () => window.history.back();

  // Pick the screen from the role and the route
  let screen;
  if (!user) screen = <Welcome onSwitch={onSwitch} />;
  else if (page === "coachee" && id) screen = <PathwayView key={id} coacheeId={id} me={user} onBack={user.role === "coach" || user.role === "partner" ? back : undefined} />;
  else if (page === "coach" && id) screen = <CoachHome key={id} coachId={id} isOwner={user.role === "coach"} onOpen={(c) => go("coachee/" + c)} onBack={back} />;
  else if (page === "issues") screen = <DataQuality key={id ?? "all"} initialAction={id} />;
  else if (user.role === "coach") screen = <CoachHome coachId={user.subject} isOwner onOpen={(c) => go("coachee/" + c)} />;
  else if (user.role === "partner") screen = <Overview nav={{ pathway: (c) => go("coachee/" + c), caseload: (c) => go("coach/" + c), issues: (a) => go("issues" + (a ? "/" + a : "")) }} />;
  else if (user.role === "sponsor") screen = <PathwayView coacheeId={user.sponsored_coachee ?? ""} me={user} />;
  else screen = <PathwayView coacheeId={user.subject} me={user} />;

  const home = user?.role === "coach" ? "My coachees" : user?.role === "partner" ? "Overview" : "Pathway";
  return (
    <>
      <header className="topbar">
        <div className="wrap">
          <div className="brand"><span className="brand-mark" aria-hidden="true">WS</span>White Spaces <small>Coaching pathways</small></div>
          <nav className="nav" aria-label="Main">
            {user && <button aria-current={page === undefined || page === "coachee" || page === "coach" ? "page" : undefined} onClick={() => go("")}>{home}</button>}
            {user && (user.role === "coach" || user.role === "partner") && (
              <button aria-current={page === "issues" ? "page" : undefined} onClick={() => go("issues")}>Data quality</button>
            )}
          </nav>
          {user && user.role === "coach" && <span className="pill" style={{ background: "rgba(255,255,255,0.12)", color: "#fff" }}>AI {user.ai_enabled ? "on · drafts need your approval" : "off"}</span>}
          {user && identities.data && <PersonPicker me={user} identities={identities.data} onSwitch={onSwitch} />}
        </div>
      </header>
      <main>{screen}</main>
    </>
  );
}

export default function App() {
  return <ToastProvider><Shell /></ToastProvider>;
}
