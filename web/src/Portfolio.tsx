import { useQuery } from "@tanstack/react-query";
import { get, Portfolio } from "./api";

export function PortfolioView({ onOpen, onCaseload }: { onOpen: (id: string) => void; onCaseload: (coachId: string) => void }) {
  const portfolio = useQuery({ queryKey: ["portfolio"], queryFn: () => get<Portfolio>("/v1/portfolio") });
  if (portfolio.isLoading) return <p>Loading…</p>;
  if (portfolio.error) return <p role="alert" className="error">{(portfolio.error as Error).message}</p>;
  const data = portfolio.data!;
  const share = data.share_at_target;
  return (
    <div>
      <h2>Portfolio (as of {data.as_of}, snapshot {data.snapshot_version})</h2>
      <div className="figure">
        <span className="big">{share.value === null ? "n/a" : (100 * share.value).toFixed(0) + "%"} at GAS ≥ 0</span>
        <code>{share.formula}</code>
        <code>{data.gas_formula}</code>
      </div>

      <h3>Coach load</h3>
      <table>
        <thead><tr><th>Coach</th><th>Active</th><th>Max</th><th>Status</th></tr></thead>
        <tbody>
          {data.coach_load.map((c) => (
            <tr key={c.coach_id}>
              <td><button className="link" onClick={() => onCaseload(c.coach_id)}>{c.display_name} ({c.coach_id})</button></td>
              <td>{c.active}</td><td>{c.max ?? "unknown"}</td>
              <td>{c.over_capacity ? <><span className="badge">F5</span> over capacity</> : "ok"}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>Splits</h3>
      <div className="splits">
        {Object.entries(data.splits).map(([dimension, rows]) => (
          <table key={dimension}>
            <caption>{dimension === "role_type" ? "Finance vs non-finance" : "Nationalisation track"}</caption>
            <thead><tr><th>Group</th><th>n</th><th>At GAS ≥ 0</th><th>Mean GAS</th></tr></thead>
            <tbody>
              {rows.map((r) => <tr key={r.group}><td>{r.group}</td><td>{r.n}</td><td>{r.at_target} / {r.n}</td><td>{r.mean_gas?.toFixed(2)}</td></tr>)}
            </tbody>
          </table>
        ))}
      </div>

      <h3>Coachees</h3>
      <table>
        <thead><tr><th>Coachee</th><th>Coach</th><th>Role type</th><th>Track</th><th>GAS</th><th>Flags</th></tr></thead>
        <tbody>
          {[...data.coachees].sort((a, b) => a.gas - b.gas).map((c) => (
            <tr key={c.coachee_id}>
              <td><button className="link" onClick={() => onOpen(c.coachee_id)}>{c.display_name} ({c.coachee_id})</button></td>
              <td>{c.coach_id}</td><td>{c.role_type}</td><td>{c.nat_track}</td><td>{c.gas.toFixed(2)}</td>
              <td>{c.flags.map((f) => <span key={f} className="badge">{f}</span>)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted">Escalations (F4) are visible only to the owning coach, so they are not counted here.</p>

      <h3>Data quality (this batch)</h3>
      <p>{data.data_quality.map((q) => q.rule_id + " " + q.action + " × " + q.n).join(" · ")}</p>
    </div>
  );
}
