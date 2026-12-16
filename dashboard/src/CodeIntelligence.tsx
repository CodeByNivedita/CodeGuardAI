import { useState } from "react";
import "./intelligence.css";

type Finding = {
  component: string; path: string; line: number | null; rule: string;
  module: string; target: string; status: string; conditional: boolean; binding_line: number | null;
};
export type Analysis = {
  schema_version: number; status: string; files_read: number; files_parsed: number;
  entries: Finding[]; imports: Finding[]; gaps: Finding[]; omissions: string[]; limitations: string[];
};
const labels: Record<string, string> = {
  complete: "Python analysis complete", partial: "Partial analysis · Review gaps",
  empty: "No visible files", unsupported: "No supported Python source",
};

function Findings({title, items}: {title: string; items: Finding[]}) {
  const [limit, setLimit] = useState(20);
  return <section>
    <h3>{title} · {items.length}</h3>
    {!items.length && <p>No matching evidence.</p>}
    {items.slice(0, limit).map((item, i) => <div key={i} className="ci-row">
      <div><code>{item.path}{item.line ? ":" + item.line : ""}</code>
        <small>{item.component === "." ? "Project root" : item.component}</small></div>
      <div><strong>{item.rule}</strong> {item.module}
        {item.binding_line && <small>Import at line {item.binding_line}</small>}
        {item.target && <code> → {item.target}</code>}</div>
      <span className={["observed", "local"].includes(item.status) && !item.conditional ? "ci-ok" : "doc-warn"}>
        {item.status}{item.conditional && " · conditional / scoped"}
      </span>
    </div>)}
    {limit < items.length && <button onClick={() => setLimit(limit + 20)}>Show more {title.toLowerCase()}</button>}
  </section>;
}

export default function CodeIntelligence({data, locations}: {data: Analysis; locations: string[]}) {
  const [component, select] = useState("");
  const [query, search] = useState("");
  const match = (e: Finding) => (!component || component === e.component) &&
    [e.path, e.target, e.module, e.rule, e.status].join(" ").toLowerCase().includes(query.trim().toLowerCase());
  return <article className="doc-card ci">
    <small>CODE INTELLIGENCE · STATIC PYTHON</small>
    <h2 role="status" className={data.status === "partial" ? "doc-warn" : ""}>{labels[data.status]}</h2>
    <p>{data.files_parsed} of {data.files_read} files parsed · {data.entries.length} entry signals · {data.imports.length} relationships</p>
    <div className="ci-tools">
      <select aria-label="Component" value={component} onChange={e => select(e.target.value)}>
        <option value="">All components</option>
        {locations.map(loc => <option value={loc} key={loc}>{loc === "." ? "Project root" : loc}</option>)}
      </select>
      <input aria-label="Filter evidence" placeholder="Search file, import or status" type="search"
        value={query} onChange={e => search(e.target.value)}/>
    </div>
    <div key={JSON.stringify([component, query])}>
      <Findings title="Entry points" items={data.entries.filter(match)}/>
      <Findings title="Imports" items={data.imports.filter(match)}/>
      <Findings title="Evidence gaps" items={data.gaps.filter(match)}/>
    </div>
    {!!data.omissions.length && <details><summary>Scan omissions · {data.omissions.length}</summary>
      {data.omissions.map(x => <p key={x}>{x}</p>)}</details>}
    {data.limitations.map(x => <p key={x}>{x}</p>)}
  </article>;
}
