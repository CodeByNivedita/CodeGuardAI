import CodeIntelligence, { type Analysis } from "./CodeIntelligence";
import { useEffect, useRef, useState } from "react";
import { ScanLine, FolderTree, RefreshCw } from "lucide-react";
import "./doctor.css";

type Component = {
  location: string;
  files: string[];
  signals: string[];
  dependencies: { name: string; constraint: string; evidence: string }[];
  findings: string[];
};
type Report = {
  project: string;
  status: "complete" | "partial" | "empty" | "unsupported";
  entries: number;
  manifests_read: number;
  dependency_count: number;
  components: Component[];
  limitations: string[];
  omissions: string[];
};
const captions = {
  complete: "Complete within supported scope",
  partial: "Partial scan · Some evidence is missing",
  empty: "No visible project files found",
  unsupported: "Unknown stack · No supported signals found",
};

export default function RepositoryDoctor({project, token, online}: {
  project: string; token: string; online: boolean;
}) {
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [stamp, setStamp] = useState("");
  const [analysis, setAnalysis] = useState<Analysis>();
  const request = useRef<AbortController | null>(null);
  useEffect(() => {
    setReport(undefined);
    setAnalysis(undefined);
    setBusy(false);
    setError("");
    setStamp("");
    return () => { request.current?.abort(); };
  }, [project, token, online]);
  async function scan(code: boolean) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const {signal} = controller;
    setAnalysis(undefined);
    setReport(undefined);
    setError("");
    setBusy(true);
    try {
      const response = await fetch(code ? "/api/code-intelligence" : "/api/inventory", {
        signal,
        method: "POST", headers: {Authorization: "Bearer " + token}, cache: "no-store",
      });
      if (signal.aborted) return;
      if (response.status === 403) return setError("Scan denied. Check the local session and project root.");
      if (response.status === 409) return setError("Another operation is running. Retry when it finishes.");
      if (!response.ok) throw Error();
      const payload = await response.json();
      if (signal.aborted) return;
      const result: Report = code ? payload.inventory : payload;
      if (code && payload.schema_version !== 1) throw Error();
      if (result.project !== project) throw Error();
      if (code) setAnalysis(payload);
      setReport(result);
      setStamp(new Date().toLocaleTimeString());
    } catch {
      if (!signal.aborted) setError("Scan failed. Check the local server and retry.");
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }
  return <div className="doctor">
    <div className="doc-head">
      <div><small>LOCAL PROJECT · READ ONLY</small><h2>{project}</h2>
        <p>Inspect inventory or analyze Python source locally. No scripts, uploads or edits.</p></div>
      <div className="ci-actions">
      <button className="ci-secondary" onClick={() => scan(false)} disabled={busy || !online}>
        {busy ? <RefreshCw className="animate-spin"/> : <ScanLine/>}
        {busy ? "Scanning…" : stamp || error ? "Rescan" : "Scan repository"}
      </button>
      <button onClick={() => scan(true)} disabled={busy || !online}>
        {analysis ? "Reanalyze" : "Analyze code"}
      </button></div>
    </div>
    <div aria-live="polite">{error || (busy && "Checking local evidence…")}</div>
    {report && online && <>
      {analysis && <CodeIntelligence data={analysis} locations={report.components.map(c => c.location)}/>}
      <div role="status" className={report.status === "partial" ? "doc-warn" : ""}>
        Inventory · <strong>{captions[report.status]}</strong> · Snapshot at {stamp} · Rescan after changes
      </div>
      <div className="doc-stats">
        {Object.entries({"Entries seen": report.entries, Components: report.components.length,
          "Manifests read": report.manifests_read, Declarations: report.dependency_count})
          .map(([title, value]) => <div key={title}><small>{title}</small><h2>{value}</h2></div>)}
      </div>
      {report.limitations.map(line => <p key={line}>{line}</p>)}
      {!!report.omissions.length && <details className="doc-warn"><summary>
        Missing evidence ({report.omissions.length})</summary>
        {report.omissions.map(line => <div key={line}>{line}</div>)}</details>}
      {report.components.map(c => <div className="doc-card" key={c.location}>
        <h2><FolderTree/>{c.location === "." ? "Project root" : c.location}</h2>
        <p>{c.files.join(" · ")}</p>
        <div className="doc-tags">{c.signals.map(s => <span key={s}>{s}</span>)}</div>
        {c.findings.map(s => <div className="doc-warn" key={s}>{s}</div>)}
        {c.dependencies.length > 0 && <details><summary>Declared dependencies ({c.dependencies.length})</summary>
          {c.dependencies.map((d,i) => <div className="doc-row" key={i}>
            <strong>{d.name}</strong><code>{d.constraint}</code><small>{d.evidence}</small>
          </div>)}</details>}
      </div>)}
    </>}
  </div>;
}
