// API client: every call carries the signed dev token from the role switcher
let token = sessionStorage.getItem("token") ?? "";

export function setToken(value: string) {
  token = value;
  sessionStorage.setItem("token", value);
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const reply = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!reply.ok) {
    let detail = reply.statusText;
    try {
      const problem = await reply.json();
      detail = problem.detail || problem.title || detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(reply.status, detail);
  }
  return reply.json();
}

export const get = <T,>(path: string) => request<T>("GET", path);
export const post = <T,>(path: string, body?: unknown) => request<T>("POST", path, body ?? {});

// Response shapes (subset of what the API returns)
export type Role = "coachee" | "coach" | "sponsor" | "partner";
export interface Me { tenant: string; role: Role; subject: string; ai_enabled: boolean; sponsored_coachee: string | null }
export interface Identity { id: string; label: string }
export interface Figure { value: number | null; formula: string; n: number; batch_id: number }
export interface Flag { code: string; reason: string }
export interface Level { level: number; description: string; source?: string }
export interface TrendPoint {
  session_id: string; date: string; rating: number; commitments_made: number; commitments_kept: number;
  sponsor_checkin: boolean; source_row_no: number; private_note?: string;
}
export interface Goal {
  goal_id: string; statement: string; competency: string; baseline: number | null; baseline_missing: boolean;
  levels: Level[]; latest: { rating: number | null; source: string; label: string | null }; trend: TrendPoint[];
  source_row_no: number; ai_assisted: { approved_by: string; approved_at: string; model: string } | null;
  pending_draft?: { draft_id: number; levels: Level[]; label: string } | null; ai_drafting_allowed?: boolean;
}
export interface Pathway {
  coachee: Record<string, string>; engagement: { start: string; end: string | null }; gas: Figure; goals: Goal[];
  as_of: string; flags?: Flag[]; severity?: number; escalation_banner?: string;
}
export interface CaseloadRow {
  coachee_id: string; display_name: string; gas: Figure; flags: Flag[]; severity: number; days_since_last: number | null;
  commitments: { made: number; kept: number }; escalation?: boolean;
}
export interface Caseload {
  coach: { coach_id: string; display_name: string; languages: string[] };
  capacity: { active: number; max: number | null; over_capacity: boolean; reason: string | null };
  severity_formula: string; coachees: CaseloadRow[]; as_of: string;
}
export interface SplitRow { group: string; n: number; at_target: number; mean_gas: number | null; formula: string }
export interface Portfolio {
  share_at_target: Figure & { inputs: Record<string, number> }; gas_formula: string;
  coachees: { coachee_id: string; display_name: string; coach_id: string; role_type: string; nat_track: string; gas: number; flags: string[] }[];
  splits: Record<string, SplitRow[]>;
  coach_load: { coach_id: string; display_name: string; active: number; max: number | null; over_capacity: boolean }[];
  data_quality: { rule_id: string; action: string; n: number }[]; as_of: string; snapshot_version: number;
}
export interface DataIssue {
  issue_id: number; file: string; row_no: number; row_key: string | null; column_name: string | null;
  bad_value: string | null; rule_id: string; action: string; note: string;
}
