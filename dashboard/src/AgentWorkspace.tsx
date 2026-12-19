import { useRef, useState } from "react";
import { Activity, ChartNoAxesCombined, ChevronRight, History, ShieldCheck } from "lucide-react";
import { parseRun } from "./agentMetrics";
import "./workspace.css";

type Row = {id: string; time: number; status: string;
  events: {kind: string; timestamp?: number; operation?: string; status?: string}[]};
type Props = {rows: Row[] | null; token: string; offline: boolean; pending: boolean; commands: () => void};
type Proof = {proof: "MATCH" | "CONFLICT" | "INCONCLUSIVE"; kind: string; post_check: string;
  session: string; checks?: number; attempts?: number};
const labels: Record<string, string> = {
  RECOVERY: "Repair", SAFEFIX: "SafeFix", TESTGUARD: "TestGuard", SANDBOX: "Sandbox",
  POLICY: "Policy", USAGE: "Model usage"
};
const has = (r: Row, kind: string) => r.events.some(e => e.kind === kind);
const isRepair = (r: Row) => has(r, "RECOVERY") || has(r, "SAFEFIX") || r.events.some(e => e.kind.startsWith("PATCH_"));
const title = (r: Row) => Object.keys(labels).find(k => has(r,k)) || "";
const pretty = (s: string) => s.toLowerCase().replaceAll("_", " ");
const tone = (s: string) => s === "COMPLETED" ? "aw-ok" : s === "CREATED" ? "" : "aw-warn";
const ms = (n: number) => n.toLocaleString(undefined, {maximumFractionDigits: 2}) + " ms";

function Evidence({row, token, pending}: {row: Row; token: string; pending: boolean}) {
  const [report, setReport] = useState<Proof>();
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState("");
  async function verify() {
    setReport(undefined); setChecking(true); setError("");
    try {
      const response = await fetch("/api/agent-proof", {method: "POST", cache: "no-store",
        headers: {Authorization: "Bearer " + token, "X-CodeGuard-Session": row.id}});
      if (response.status === 409) { setError("Agent busy. Check again after the current task."); return; }
      if (!response.ok) throw Error();
      const result: Proof = await response.json();
      if (result.session !== row.status && result.session !== "UNAVAILABLE") {
        setError("Session changed. Refresh the dashboard."); return;
      }
      setReport(result);
    } catch { setError("Check unavailable. Refresh the dashboard or reopen your private link."); }
    finally { setChecking(false); }
  }
  return <div className="aw-evidence" aria-live="polite">
    <div className="aw-flex"><h2><ShieldCheck/> ProofGuard</h2>
      <button className="aw-action" disabled={pending || checking} onClick={verify}>
        {checking ? "Checking…" : report ? "Check again" : "Check evidence"}</button></div>
    {error && <p role="alert">{error}</p>}
    {!report && !error && <p>Compare the saved repair receipt with this workspace. No tests run.</p>}
    {report && <>
      <strong className={report.proof === "MATCH" && report.kind !== "RESTORED" ? "aw-ok" : "aw-warn"}>
        {report.proof === "MATCH" ? "Receipt matches · " + pretty(report.kind) :
          report.proof === "CONFLICT" ? "Stale or unavailable workspace" : "Evidence inconclusive"}</strong>
      {report.proof === "MATCH" ? <>
        <p>{report.kind === "RESTORED" ? "The patch failed verification. Original files were restored." :
          report.kind === "PROPOSAL" ? "The candidate was checked separately. No patch applied." :
          "The recorded post-check passed for the matching snapshot."}</p>
        <p>{report.checks} checks · {report.attempts} attempt(s) · Post-check {pretty(report.post_check)}</p>
      </> : <p>A diagnosis or declined repair may have no receipt. No verified outcome can be inferred.</p>}
    </>}
  </div>;
}

function Performance() {
  const [run, show] = useState<ReturnType<typeof parseRun>>();
  const [invalid, fail] = useState(false);
  const seq = useRef(0);
  async function read(file: File) {
    const id = ++seq.current;
    show(undefined); fail(false);
    try {
      if (file.size > 65536) throw Error();
      const parsed = parseRun(await file.text());
      if (seq.current === id) show(parsed);
    } catch { if (seq.current === id) fail(true); }
  }
  const max = Math.max(.001, ...(run?.groups.map(g => g.p95) ?? []));
  return <article className="aw-bench">
    <div className="aw-flex"><h2><ChartNoAxesCombined/> Offline benchmarks</h2>
      <label className="aw-action">{run ? "Replace JSON" : "Open JSON"}
        <input className="sr-only" type="file" accept=".json,application/json" onChange={e => {
          const file = e.target.files?.[0]; e.target.value = ""; if (file) void read(file);
        }}/></label></div>
    <p>Unsigned simulation · Read only in this tab · No live verification</p>
    {invalid && <p role="alert">Choose a complete offline.v1 report with 20 cases, up to 64 KiB.</p>}
    {!run ? <div className="aw-empty">Generate a local report in PowerShell from the checkout.
      <pre>python -B -m benchmarks --json | Set-Content -Encoding utf8 "$HOME\Downloads\CodeGuard-run.json"</pre></div> :
      <>
        <div className="aw-metrics">
          <div>Passed<strong>{run.all.passed}/{run.all.total} · {100*run.all.passed/run.all.total}%</strong></div>
          <div>Median<strong>{ms(run.all.p50)}</strong></div>
          <div>p95<strong>{ms(run.all.p95)}</strong></div>
          <div>Total case time<strong>{ms(run.all.sum)}</strong></div>
        </div>
        <div className="aw-legend"><span>● Median</span> <span>● p95</span> · Case duration</div>
        {run.groups.map(g => <div className="aw-chart" key={g.group}>
          <b>{g.group} · {g.passed}/{g.total}</b>
          <div aria-hidden="true"><div style={{width: 100*g.p50/max+"%"}}/><div style={{width: 100*g.p95/max+"%"}}/></div>
          <span>{ms(g.p50)} / {ms(g.p95)}</span>
        </div>)}
        {run.failures.map(f => <p key={f.name} className="aw-warn">{pretty(f.name)} · {f.state}</p>)}
      </>}
  </article>;
}

function Sessions({rows, token, pending}: {rows: Row[]; token: string; pending: boolean}) {
  const [filter, select] = useState("all");
  const [id, pick] = useState("");
  const shown = rows.filter(r => filter === "all" || (filter === "repairs" ? isRepair(r) :
    !["COMPLETED", "CREATED"].includes(r.status)));
  const current = shown.find(r => r.id === id) ?? shown[0];
  return <div className="aw-grid">
    <article><div className="aw-flex"><h2><History/> Sessions</h2>
      <select aria-label="Filter sessions" value={filter} onChange={e => select(e.target.value)}>
        <option value="all">All ({rows.length})</option><option value="repairs">Repairs</option>
        <option value="other">Not completed</option>
      </select></div>
      <div className="aw-list">{shown.map(r =>
        <button key={r.id} aria-pressed={r.id === current?.id} onClick={() => pick(r.id)}>
          <span>{labels[title(r)] || "Session"} <b className={tone(r.status)}>{pretty(r.status)}</b></span>
          <span>{new Date(r.time).toLocaleString()} · {r.id.slice(0,7)}</span>
        </button>)}
        {!shown.length && <p>No matching sessions.</p>}</div>
    </article>
    <article>{current ? <>
      <div className="aw-flex"><h2><Activity/> Session timeline</h2><b className={tone(current.status)}>{current.status}</b></div>
      <p>Recorded events · {new Date(current.time).toLocaleString()}</p>
      <ol>{current.events.map((event, i) => <li key={i}>
        <span>{pretty(event.kind)} {event.operation && " · " + pretty(event.operation)} {event.status}</span>
        <time>{event.timestamp != null ? new Date(event.timestamp).toLocaleTimeString() : "—"}</time>
      </li>)}</ol>
      {current.events.length === 50 && <p>Showing up to 50 recorded events.</p>}
      {isRepair(current) ? <Evidence key={current.id} row={current} token={token} pending={pending}/> :
        <p>ProofGuard checks are available for repair sessions.</p>}
    </> : <p>Choose a session to inspect its recorded steps.</p>}</article>
  </div>;
}

export default function AgentWorkspace({rows, token, offline, pending, commands}: Props) {
  return <div className="aw">
    <div className="aw-flex"><p>Latest 50 sessions · Historical activity · Live publication blocked</p>
      <button className="aw-link" onClick={commands}>Command center <ChevronRight/></button></div>
    {offline || !rows ? <article>Session history unavailable. Refresh after reconnecting.</article> :
      pending ? <article>Waiting for the current operation…</article> :
      !rows.length ? <article>No recorded sessions. Run a supervised task, then refresh.</article> :
      <Sessions rows={rows} token={token} pending={pending}/>}
    <Performance/>
  </div>;
}
