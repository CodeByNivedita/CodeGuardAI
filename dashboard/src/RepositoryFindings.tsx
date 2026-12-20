import {useMemo,useState} from 'react'
import {AlertTriangle,CheckCircle2,Code2,FileSearch,ShieldCheck} from 'lucide-react'

export type Finding = {id:string; path:string; language:string; line:number; rule:string; title:string; detail:string;
 status:'verified'|'suspected'|'unresolved'; severity:'high'|'medium'|'low'; evidence:{line:number;text:string}[];
 reproduction:string; check:string; diff:string|null; eligible:boolean}
export type Coverage = {language:string;scanned:number;parsed:number;parser_errors:number;unavailable:number;skipped:number;verification:string}
export type MultiReport = {error?:string;findings?:Finding[];coverage?:Coverage[];scanned?:number;manifests?:string[];frameworks?:string[];omitted?:number;total_findings?:number;partial?:boolean}
export type Candidate = {finding:string;file:string;rule:string;commit:string;baseline_sha256:string;candidate_sha256:string;path:string;checks:string[];runtime:string;status:string;receipt_path:string}

export function Diff({diff}:{diff:string}){
 return <div className="rf-diff" aria-label="Proposed unified code diff">{diff.split('\n').map((line,i)=><div key={i} className={line.startsWith('+++')||line.startsWith('---')||line.startsWith('@@')?'rf-diff-meta':line.startsWith('+')?'rf-add':line.startsWith('-')?'rf-remove':''}>{line||' '}</div>)}</div>
}

export default function RepositoryFindings({report,busy,onApply,history}:{report:MultiReport;busy:boolean;onApply:(index:number)=>void;history:Candidate[]}){
 const [status,setStatus]=useState('all'),[language,setLanguage]=useState('all'),[query,setQuery]=useState(''),[chosen,setChosen]=useState('')
 const rows=report.findings??[]
 const visible=useMemo(()=>rows.map((row,index)=>({row,index})).filter(({row})=>
  (status==='all'||row.status===status)&&(language==='all'||row.language===language)&&
  (row.title+' '+row.path+' '+row.rule).toLowerCase().includes(query.toLowerCase()))
  .sort((a,b)=>['high','medium','low'].indexOf(a.row.severity)-['high','medium','low'].indexOf(b.row.severity)),[rows,status,language,query])
 const current=visible.find(({row})=>row.id===chosen)??visible[0]
 const f=current?.row
 const number=(s:string)=>rows.filter(r=>r.status===s).length
 if(report.error)return <p role="alert">{report.error}</p>
 return <section className="rf" aria-label="Automatic repository findings">
  <div className="rf-heading"><div><span className="rf-kicker"><FileSearch size={15}/> AUTOMATIC ANALYSIS</span><h3>Repository findings</h3><p>Static rules and parser checks across supported source files.</p></div>
   <span className="rf-done"><CheckCircle2 size={16}/>{report.partial?'Partial source scan':'Scan complete'}</span></div>
  <div className="rf-metrics">
   <div><span>Files inspected</span><strong>{report.scanned??0}</strong></div>
   <div><span>Verified static</span><strong className="rf-ok">{number('verified')}</strong></div>
   <div><span>Suspected</span><strong className="rf-warn">{number('suspected')}</strong></div>
   <div><span>Unresolved</span><strong>{number('unresolved')}</strong></div>
  </div>
  {(!!report.omitted||report.partial||(report.total_findings??0)>rows.length)&&<div className="rf-notice"><AlertTriangle size={17}/><span>{report.partial?'Read-only source projection; not the entire repository. ':''}{report.omitted??0} supported files skipped/unavailable. {report.total_findings??0} findings detected, {rows.length} displayed. No clean-repository guarantee.</span></div>}
  <details className="rf-coverage"><summary>Technology coverage &amp; dependencies</summary>
   {!!report.frameworks?.length&&<div className="rf-frameworks">{report.frameworks.map(x=><span key={x}>{x}</span>)}</div>}
   <div className="rf-coverage-scroll"><table><thead><tr><th>Language</th><th>Parsed</th><th>Parser errors</th><th>Skipped / unavailable</th><th>Verification capability</th></tr></thead><tbody>{report.coverage?.map(c=><tr key={c.language}><td>{c.language}</td><td>{c.parsed}</td><td>{c.parser_errors}</td><td>{c.skipped+c.unavailable}</td><td>{c.verification}</td></tr>)}</tbody></table></div>
   {!!report.manifests?.length&&<p>Manifest files: {report.manifests.join(', ')}</p>}
   <p>No dependency installation, type checking, database access or build performed. Header files use the C++ grammar; SQL dialect and framework-specific behavior may need review.</p>
  </details>
  <div className="rf-filters">
   <select aria-label="Finding status" value={status} onChange={e=>setStatus(e.target.value)}><option value="all">All statuses</option><option value="verified">Verified static</option><option value="suspected">Suspected</option><option value="unresolved">Unresolved</option></select>
   <select aria-label="Finding language" value={language} onChange={e=>setLanguage(e.target.value)}><option value="all">All languages</option>{report.coverage?.map(c=><option key={c.language}>{c.language}</option>)}</select>
   <input aria-label="Search findings" placeholder="Search file or rule..." value={query} onChange={e=>setQuery(e.target.value)}/>
  </div>
  <div className="rf-layout">
   <div className="rf-list" aria-label="Findings list">{visible.length?visible.map(({row})=><button key={row.id} className={'rf-finding '+(row.id===f?.id?'rf-active':'')} aria-pressed={row.id===f?.id} onClick={()=>setChosen(row.id)}>
    <div className="rf-row"><span className={'rf-severity rf-'+row.severity}>{row.severity}</span><span className={'rf-label rf-'+row.status}>{row.status==='verified'?'Verified static':row.status}</span></div>
    <strong>{row.title}</strong><span className="rf-file">{row.path}:{row.line}</span>
   </button>):<div className="rf-empty">{rows.length?'No findings match these filters.':'No findings from the currently supported rules. This does not prove the repository is bug-free.'}</div>}</div>
   {f&&current&&<div className="rf-detail"><div className="rf-row"><span className="rf-kicker">{f.language} · {f.rule}</span><span className={'rf-severity rf-'+f.severity}>{f.severity}</span></div>
    <h4>{f.title}</h4><p>{f.detail}</p>
    <div className="rf-code-head"><Code2 size={16}/><span>{f.path}:{f.line}</span></div>
    <div className="rf-code">{f.evidence.map(l=><div key={l.line} className={l.line===f.line?'rf-code-focus':''}><span>{l.line}</span><code>{l.text||' '}</code></div>)}</div>
    <h5>Evidence &amp; reproduction</h5><p>{f.reproduction}</p><p className="rf-muted">Repository runtime test: not run · {f.check}</p>
    {f.diff?<><h5>Suggested fix</h5><Diff diff={f.diff}/>{f.eligible?<><p className="rf-muted">Review the exact diff. Approval creates a separate candidate and rechecks the parser and this rule.</p><button className="ra-primary rf-apply" disabled={busy} onClick={()=>onApply(current.index)}>Review &amp; approve candidate</button></>:<p className="rf-muted">Suggestion only. Candidate creation is not eligible for this source.</p>}</>:<p className="rf-muted">No safe deterministic fix. Investigate before editing.</p>}
   </div>}
  </div>
  {history.length>0&&<div className="rf-history"><h4><ShieldCheck size={19}/> Candidate repair history</h4>{history.map((c,i)=><details key={c.candidate_sha256+'-'+i}><summary>{c.file} · {c.status}</summary><ul>{c.checks.map(s=><li key={s}>{s}</li>)}</ul><p>Project tests: {c.runtime}. Original import unchanged.</p><code>{c.path}</code><code>Verification receipt: {c.receipt_path}</code><code>Before SHA-256: {c.baseline_sha256}</code><code>After SHA-256: {c.candidate_sha256}</code></details>)}</div>}
 </section>
}
