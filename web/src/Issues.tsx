import { useQuery } from "@tanstack/react-query";
import { get, DataIssue } from "./api";

export function IssuesView() {
  const issues = useQuery({ queryKey: ["issues"], queryFn: () => get<{ batch_id: number; issues: DataIssue[] }>("/v1/data-issues") });
  if (issues.isLoading) return <p>Loading…</p>;
  if (issues.error) return <p role="alert" className="error">{(issues.error as Error).message}</p>;
  const data = issues.data!;
  return (
    <div>
      <h2>Data issues (batch {data.batch_id}): {data.issues.length}</h2>
      <p className="muted">Every bad row is listed with the rule that caught it and what the tool did: block (not used), flag (used, marked) or correct (fixed, with a note). Row = file line, header is line 1.</p>
      <table>
        <thead><tr><th>File:row</th><th>Key</th><th>Column</th><th>Value</th><th>Rule</th><th>Action</th><th>Note</th></tr></thead>
        <tbody>
          {data.issues.map((i) => (
            <tr key={i.issue_id}>
              <td>{i.file}:{i.row_no}</td><td>{i.row_key}</td><td>{i.column_name}</td><td>{i.bad_value === "" ? "(empty)" : i.bad_value}</td>
              <td>{i.rule_id}</td><td><span className={"badge action-" + i.action}>{i.action}</span></td><td>{i.note}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
