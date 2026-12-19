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

// ── SF User Picker (dropdown from avatar in global header) ───────────────────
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
        <span style={{ lineHeight: 1.2 }}>
          <b style={{ fontSize: 12 }}>{name}</b>
          <br />
          <span style={{ fontSize: 11, opacity: 0.7 }}>{ROLE_NAMES[me.role]}</span>
        </span>
        <span aria-hidden="true" style={{ fontSize: 10, opacity: 0.7 }}>▾</span>
      </button>
      {open && (
        <div className="picker-pop" role="listbox" aria-label="Switch person">
          <div className="picker-pop-header">Switch User</div>
          <div className="picker-pop-body">
            <input autoFocus placeholder="🔍  Search people…" value={search}
              onChange={(e) => setSearch(e.target.value)} aria-label="Search people" />
            {ROLE_ORDER.map((role) => {
              const people = (identities[role] ?? []).filter((p) =>
                (p.id + " " + p.label).toLowerCase().includes(search.toLowerCase()));
              if (people.length === 0) return null;
              return (
                <div key={role}>
                  <div className="picker-group">{ROLE_NAMES[role]}</div>
                  {people.map((p) => (
                    <button key={p.id} className="picker-item" role="option"
                      aria-selected={me.role === role && me.subject === p.id}
                      onClick={() => { setOpen(false); setSearch(""); onSwitch(role, p.id); }}>
                      <Avatar name={p.label} role={role} />
                      <span className="picker-name">
                        {p.label}
                        <br />
                        <span className="muted" style={{ fontSize: 11 }}>{p.id}</span>
                      </span>
                      <span className="role-chip">{ROLE_NAMES[role]}</span>
                    </button>
                  ))}
                </div>
              );
            })}
            <p className="muted small" style={{ margin: "8px 12px 6px", fontSize: 11 }}>
              Demo sign-in. A production deployment uses company single sign-on.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

// ── SF Welcome screen ────────────────────────────────────────────────────────
const ROLE_META: { role: Role; desc: (identities: Identities) => string; iconBg: string }[] = [
  { role: "coach", iconBg: "#1B5FA8", desc: () => "Who needs attention before my next sessions, and why?" },
  { role: "partner", iconBg: "#1B7A44", desc: (ids) => {
    const n = ids.coachee.length;
    return `Caseload and outcomes across all ${n} coachee${n === 1 ? "" : "s"}.`;
  } },
  { role: "sponsor", iconBg: "#7B5AAA", desc: () => "Agreed goals and progress. Never sees private notes." },
  { role: "coachee", iconBg: "#B85C1A", desc: () => "Where am I on each goal, and what did I commit to?" },
];

function roleIcon(role: Role, id: string, label: string) {
  if (role === "coachee") return id.slice(-2);
  if (role === "partner") return "WS";
  if (role === "sponsor") return "SP";
  const parts = label.replace(/[()]/g, "").split(" ").filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts[parts.length - 1]?.[0] ?? "")).toUpperCase() || id.slice(0, 2);
}

function Welcome({ identities, loading, error, onSwitch }: {
  identities?: Identities; loading: boolean; error: boolean;
  onSwitch: (role: Role, subject: string) => void;
}) {
  const cards = identities
    ? ROLE_META.flatMap((meta) => {
        const first = identities[meta.role]?.[0];
        if (!first) return [];
        return [{
          role: meta.role, subject: first.id, name: first.label,
          desc: meta.desc(identities), icon: roleIcon(meta.role, first.id, first.label), iconBg: meta.iconBg,
        }];
      })
    : [];
  return (
    <div className="wrap">
      <div className="sf-welcome">
        <h1>Coaching Pathways</h1>
        <p>Goal Attainment Scaling for BFSI middle managers in the UAE and Saudi Arabia.<br />Select a role to explore the tool.</p>
        {loading && <p className="muted">Loading available roles…</p>}
        {error && <p className="muted">Demo sign-in is disabled on this server.</p>}
        {cards.length > 0 && (
          <div className="role-cards">
            {cards.map((c) => (
              <button key={c.role} className="role-card" onClick={() => onSwitch(c.role, c.subject)}>
                <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
                  <span style={{
                    width: 40, height: 40, borderRadius: 8,
                    background: c.iconBg, color: "#fff",
                    display: "grid", placeItems: "center",
                    fontSize: 14, fontWeight: 900,
                  }}>{c.icon}</span>
                  <span className="role-chip">{ROLE_NAMES[c.role]}</span>
                </div>
                <h2>{c.name}</h2>
                <p>{c.desc}</p>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// ── SF Waffle icon ───────────────────────────────────────────────────────────
function WaffleIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" fill="currentColor" aria-hidden="true">
      <circle cx="2.5" cy="2.5" r="2"/><circle cx="9" cy="2.5" r="2"/><circle cx="15.5" cy="2.5" r="2"/>
      <circle cx="2.5" cy="9"   r="2"/><circle cx="9" cy="9"   r="2"/><circle cx="15.5" cy="9"   r="2"/>
      <circle cx="2.5" cy="15.5" r="2"/><circle cx="9" cy="15.5" r="2"/><circle cx="15.5" cy="15.5" r="2"/>
    </svg>
  );
}

function Shell() {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: () => get<Me>("/v1/me"), retry: false });
  const identities = useQuery({ queryKey: ["identities"], queryFn: () => get<Identities>("/v1/dev/identities"), staleTime: Infinity });
  const [route, go] = useRoute();
  const [globalSearch, setGlobalSearch] = useState("");

  async function onSwitch(role: Role, subject: string) {
    await switchTo(role, subject);
    queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "identities" });
    go("");
    await me.refetch();
  }

  const user = me.data;
  const [page, id] = route;
  const back = () => window.history.back();

  let screen;
  if (!user) screen = <Welcome identities={identities.data} loading={identities.isLoading} error={identities.isError} onSwitch={onSwitch} />;
  else if (page === "coachee" && id) screen = <PathwayView key={id} coacheeId={id} me={user} onBack={user.role === "coach" || user.role === "partner" ? back : undefined} />;
  else if (page === "coach" && id) screen = <CoachHome key={id} coachId={id} isOwner={user.role === "coach"} onOpen={(c) => go("coachee/" + c)} onBack={back} />;
  else if (page === "issues") screen = <DataQuality key={id ?? "all"} initialAction={id} />;
  else if (user.role === "coach") screen = <CoachHome coachId={user.subject} isOwner onOpen={(c) => go("coachee/" + c)} />;
  else if (user.role === "partner") screen = <Overview nav={{ pathway: (c) => go("coachee/" + c), caseload: (c) => go("coach/" + c), issues: (a) => go("issues" + (a ? "/" + a : "")) }} />;
  else if (user.role === "sponsor") screen = <PathwayView coacheeId={user.sponsored_coachee ?? ""} me={user} />;
  else screen = <PathwayView coacheeId={user.subject} me={user} />;

  const homeLabel = user?.role === "coach" ? "My Coachees" : user?.role === "partner" ? "Overview" : "My Pathway";

  return (
    <>
      {/* ── Global Header ── */}
      <header className="sf-global-header">
        <button className="sf-waffle" aria-label="App Launcher" title="App Launcher"><WaffleIcon /></button>
        <div className="sf-brand-logo">
          <span className="sf-brand-mark">WS</span>
          White Spaces
        </div>
        <div className="sf-global-search">
          <span className="sf-search-icon" aria-hidden="true">🔍</span>
          <input
            type="search"
            placeholder="Search coachees, goals, sessions…"
            aria-label="Global search"
            value={globalSearch}
            onChange={(e) => setGlobalSearch(e.target.value)}
          />
        </div>
        <div className="sf-header-spacer" />
        <div className="sf-header-actions">
          <button className="sf-icon-btn" title="Help &amp; Training" aria-label="Help">❓</button>
          <button className="sf-icon-btn" title="Notifications" aria-label="Notifications">🔔</button>
          {user && identities.data && (
            <PersonPicker me={user} identities={identities.data} onSwitch={onSwitch} />
          )}
        </div>
      </header>

      {/* ── App Nav Bar ── */}
      <nav className="sf-nav-bar" aria-label="Application">
        {user && (
          <button
            className="sf-nav-tab"
            aria-current={!page || page === "coachee" || page === "coach" ? "page" : undefined}
            onClick={() => go("")}
          >
            {homeLabel}
          </button>
        )}
        {user && (user.role === "coach" || user.role === "partner") && (
          <button
            className="sf-nav-tab"
            aria-current={page === "issues" ? "page" : undefined}
            onClick={() => go("issues")}
          >
            Data Quality
          </button>
        )}
        <div className="sf-nav-right">
          {user?.role === "coach" && (
            <span className="sf-ai-pill">
              AI {user.ai_enabled ? "✓ On · approval required" : "✗ Off"}
            </span>
          )}
        </div>
      </nav>

      {/* ── Page content ── */}
      <div className="sf-page">
        <main>{screen}</main>
      </div>
    </>
  );
}

export default function App() {
  return <ToastProvider><Shell /></ToastProvider>;
}
