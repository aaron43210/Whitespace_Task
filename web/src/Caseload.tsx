import { useQuery } from "@tanstack/react-query";
import { get, Caseload } from "./api";

export function CaseloadView({ coachId, onOpen }: { coachId: string; onOpen: (coacheeId: string) => void }) {
  const caseload = useQuery({ queryKey: ["caseload", coachId], queryFn: () => get<Caseload>("/v1/coaches/" + coachId + "/caseload") });
  if (caseload.isLoading) return <p>Loading…</p>;
  if (caseload.error) return <p role="alert" className="error">{(caseload.error as Error).message}</p>;
  const data = caseload.data!;
  return (
    <div>
      <h2>Caseload: {data.coach.display_name} ({data.coach.coach_id})</h2>
      <p>
        Active coachees {data.capacity.active} of max {data.capacity.max ?? "unknown"}{" "}
        {data.capacity.over_capacity && <span className="badge">F5</span>} {data.capacity.reason}
      </p>
      <p className="muted">{data.severity_formula}. As of {data.as_of}.</p>
      <table>
        <thead>
          <tr><th scope="col">#</th><th scope="col">Coachee</th><th scope="col">GAS</th><th scope="col">Days since last session</th><th scope="col">Severity</th><th scope="col">Why</th></tr>
        </thead>
        <tbody>
          {data.coachees.map((row, i) => (
            <tr key={row.coachee_id} className={row.escalation ? "escalated" : ""}>
              <td>{i + 1}</td>
              <td><button className="link" onClick={() => onOpen(row.coachee_id)}>{row.display_name} ({row.coachee_id})</button></td>
              <td title={row.gas.formula}>{row.gas.value?.toFixed(2)}</td>
              <td>{row.days_since_last ?? "never"}</td>
              <td>{row.severity}</td>
              <td>
                {row.flags.length === 0 ? <span className="muted">no flags</span> : (
                  <ul className="flags">{row.flags.map((f) => <li key={f.code}><span className="badge">{f.code}</span> {f.reason}</li>)}</ul>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
