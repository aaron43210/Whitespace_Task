import { createContext, ReactNode, useCallback, useContext, useState } from "react";
import { Flag, Role } from "./api";

// Plain-language names for the flags. Status colour always comes with an icon and a label.
type Severity = "critical" | "serious" | "warning" | "good";
export const FLAG_INFO: Record<string, { label: string; severity: Severity; icon: string }> = {
  F4: { label: "Escalation", severity: "critical", icon: "!" },
  F1: { label: "No recent session", severity: "serious", icon: "⏱" },
  F3: { label: "Commitments slipping", severity: "warning", icon: "↓" },
  F2: { label: "Progress stalled", severity: "warning", icon: "=" },
  F5: { label: "Over capacity", severity: "serious", icon: "+" },
};

export function StatusBadge({ severity, icon, children, title }: { severity: Severity; icon: string; children: ReactNode; title?: string }) {
  return (
    <span className={"status " + severity} title={title}>
      <span className="dot" aria-hidden="true">{icon}</span>
      {children}
    </span>
  );
}

export function FlagBadge({ flag, withReason = false }: { flag: Flag | string; withReason?: boolean }) {
  const code = typeof flag === "string" ? flag : flag.code;
  const reason = typeof flag === "string" ? undefined : flag.reason;
  const info = FLAG_INFO[code];
  return (
    <StatusBadge severity={info.severity} icon={info.icon} title={reason}>
      {info.label}
      {withReason && reason ? <span className="muted" style={{ fontWeight: 500 }}>· {reason}</span> : null}
    </StatusBadge>
  );
}

// GAS in plain words: 0 is the level the coach and manager agreed as "expected"
export function gasWords(gas: number | null): { text: string; tone: string } {
  if (gas === null) return { text: "No score yet", tone: "" };
  if (gas >= 1) return { text: "Ahead of expected", tone: "good" };
  if (gas >= 0) return { text: "At expected level", tone: "blue" };
  return { text: "Below expected", tone: "" };
}

export const signed = (n: number | null | undefined) => (n === null || n === undefined ? "–" : n > 0 ? "+" + n : String(n));

export function formatDate(iso: string, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", year: "numeric" }) {
  const value = iso.includes("T") ? iso : iso + "T00:00:00";
  return new Date(value).toLocaleDateString("en-GB", opts);
}

const AVATAR_COLOURS: Record<Role, [string, string]> = {
  coach: ["#e8f1fc", "#1757ac"], coachee: ["#e5f5eb", "#0b6b2e"], sponsor: ["#fdf0e6", "#9a4a12"], partner: ["#efeafd", "#4b33b5"],
};

export function Avatar({ name, role }: { name: string; role: Role }) {
  const parts = name.replace(/[()]/g, "").split(" ").filter(Boolean);
  const last = parts[parts.length - 1] ?? "?";
  // "Coachee 01" -> "01"; "Coach Omar" -> "CO"
  const initials = /^\d+$/.test(last) ? last.slice(-2) : (parts[0]?.[0] ?? "?") + (last[0] ?? "");
  const [bg, fg] = AVATAR_COLOURS[role];
  return <span className="avatar" aria-hidden="true" style={{ background: bg, color: fg }}>{initials.toUpperCase()}</span>;
}

// Toast: one short confirmation after an action
const ToastContext = createContext<(text: string) => void>(() => undefined);
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [text, setText] = useState<string | null>(null);
  const show = useCallback((value: string) => {
    setText(value);
    window.setTimeout(() => setText(null), 3200);
  }, []);
  return (
    <ToastContext.Provider value={show}>
      {children}
      {text && <div className="toast" role="status">{text}</div>}
    </ToastContext.Provider>
  );
}

export function Loading() {
  return <div className="card muted">Loading…</div>;
}

export function ErrorCard({ error }: { error: unknown }) {
  return <div className="card" role="alert">Could not load this view: {(error as Error).message}</div>;
}
