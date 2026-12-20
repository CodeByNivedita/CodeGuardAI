import {useEffect, useRef, useState} from 'react'
import './repoAgent.css'
import RepositoryFindings, {type MultiReport,type Candidate} from './RepositoryFindings'

type Report = {
  multi?:MultiReport; coverage?:{folder:string;kind?:string;listed:number;verified:number;excluded:number;unavailable:number;listing_truncated:boolean}; options?:string[]; python?:number; classes?:number; functions?:number; imports?:string[]
  findings?:string[]; blocked?:string; mode?:'single'|'linked'; checks?:string[]
  source?:Record<string,string>; selectors?:{test:string;line:number}[]
}
export type Imported = {workspace:string; path:string; commit:string; repository:string; report:Report; cloud:boolean}
type Review = {review:string;ticket:string}
type Result = {
  status:string; advice?:string; observed?:Record<string,string>; reason?:string; session?:string; path?:string; applied?:boolean
  preserved?:string; report?:Report; pending?:boolean; plan?:unknown; limitations?:string[]
  candidate?:Candidate; history?:Candidate[]; receipt?:{proof:string;kind:string;post_check:string;checks?:number;attempts?:number}
}
type Frame = {progress?:string;error?:string;result?:Result} & Partial<Review>

export default function RepoAgent({initial,onBusy}:{initial:Imported;onBusy:(busy:boolean)=>void}){
  const [repo,setRepo]=useState(initial)
  const [run,setRun]=useState('')
  const [log,setLog]=useState<string[]>([])
  const [review,setReview]=useState<Review|null>(null)
  const [answer,setAnswer]=useState('')
  const [result,setResult]=useState<Result|null>(null)
  const [error,setError]=useState('')
  const [selected,setSelected]=useState(0)
  const [choice,setChoice]=useState(0)
  const [applied,setApplied]=useState(false)
  const [trusted,setTrusted]=useState(false)
  const [history,setHistory]=useState<Candidate[]>([])
  const socket=useRef<WebSocket|null>(null)
  const prompt=useRef<HTMLDivElement>(null)
  const r=repo.report
  useEffect(()=>()=>{const w=socket.current;socket.current=null; w?.close()},[])
  useEffect(()=>{if(review)prompt.current?.scrollIntoView({block:'nearest'})},[review])

  function start(action:string,findingIndex?:number){
    if(socket.current)return
    const ws=new WebSocket('ws://'+location.host+'/import-agent')
    socket.current=ws
    onBusy(true);setRun(action);setError('');setLog([]);setReview(null);setResult(null)
    let finished=false
    ws.onopen=()=>ws.send(JSON.stringify({token:sessionStorage.getItem('cg')||location.hash.slice(1),
      workspace:repo.workspace,action,select:action==='candidate'?findingIndex:action==='review'?choice:selected}))
    ws.onmessage=event=>{
      if(socket.current!==ws)return
      const f:Frame=JSON.parse(event.data)
      if(f.progress)setLog(old=>[...old,f.progress!])
      if(f.ticket&&f.review){setAnswer('');setReview({ticket:f.ticket,review:f.review})}
      if(f.error){setError(f.error);finished=true}
      const out=f.result
      if(out){
        finished=true;setResult(out)
        if(out.history)setHistory(out.history)
        if(out.applied)setApplied(true)
        if(out.report&&out.path){
          setRepo({...repo,report:out.report,path:out.path})
          setApplied(false);setTrusted(false);setSelected(0);setHistory([])
        }
      }
    }
    ws.onclose=()=>{
      if(socket.current!==ws)return
      if(!finished)setError('Connection closed. Check local history and pending patches before retrying.')
      socket.current=null;setReview(null);setRun('');onBusy(false)
    }
  }

  function decide(yes:boolean){
    const ws=socket.current
    if(!review||!ws||ws.readyState!==WebSocket.OPEN)return
    if(yes&&answer!==review.ticket.slice(0,8))return
    ws.send(JSON.stringify(yes?{approve:review.ticket}:{decline:true}))
    setReview(null);setAnswer('')
  }
  const proof=result?.receipt
  return <section className="ra" aria-label="Imported repository agent">
    <div className="ra-top"><strong>{repo.repository} · {repo.commit.slice(0,12)}</strong>
      <span>Local copy · publication blocked</span></div>
    <code>{repo.path}</code>
    {r.multi&&<RepositoryFindings report={r.multi} busy={!!run} onApply={index=>start('candidate',index)} history={history}/>}
    {r.python!==undefined&&<div className="ra-stats">{[['Python files',r.python],['Functions',r.functions],['Classes',r.classes],['Eligible tests',r.checks?.length??0]].map(([name,n])=>
      <div key={name}><b>{n}</b>{name}</div>)}</div>}
    {r.coverage?<p>{r.coverage.folder} · {r.coverage.verified} of {r.coverage.listed} listed {r.coverage.kind??'Python'} files verified · {r.coverage.excluded} excluded · {r.coverage.unavailable} unavailable. {r.coverage.listing_truncated?'GitHub listing truncated. Select a folder for focused review.':''}</p>:<p>Python runtime workflow below requires independent Docker approvals. Static candidate copies never run repository code.</p>}
    {!!r.imports?.length&&<details><summary>Imports</summary><p>{r.imports.join(', ')}</p></details>}
    {!r.multi&&!!r.findings?.length&&<pre>{r.findings.join('\n')}</pre>}
    {r.blocked&&<details><summary>Python runtime repair eligibility</summary><p role="alert">{r.blocked}</p></details>}
    {!applied&&!!r.selectors?.length&&<details><summary>Trace a reported assertion</summary>
      <select aria-label="Reported assertion" disabled={!!run} value={selected} onChange={e=>setSelected(Number(e.target.value))}>
        {r.selectors.map((item,i)=><option key={i} value={i}>{item.test} · line {item.line}</option>)}</select>
      <button disabled={!!run} onClick={()=>start('plan')}>Show static plan</button></details>}
    {!applied&&!!r.options?.length&&<details><summary>AI review · one function, no file changes</summary>
      <p>Choose a function for a paid second opinion. You can inspect the exact request before sending. No tests or changes.</p>
      <select aria-label="Function to review" value={choice} disabled={!!run} onChange={e=>setChoice(Number(e.target.value))}>
        {r.options.map((name,i)=><option key={i} value={i}>{name}</option>)}</select>
      <button disabled={!!run||!repo.cloud} onClick={()=>start('review')}>Preview AI request</button>
      {!repo.cloud&&<p>AI is disabled for this dashboard session.</p>}</details>}
    {!applied&&r.mode&&!r.blocked&&<>
      <details><summary>Review Python source and protected tests · {r.mode==='linked'?'linked files':'single function'}</summary>
        {Object.entries(r.source??{}).map(([name,code])=><div key={name}><strong>{name}</strong><pre>{code||'(empty)'}</pre></div>)}</details>
      <label><input type="checkbox" disabled={!!run} checked={trusted} onChange={e=>setTrusted(e.target.checked)}/> I reviewed this source and trust it for isolated tests.</label>
      <div className="ra-actions">
        <button disabled={!trusted||!!run} onClick={()=>start('diagnose')}>Find failures · Docker</button>
        <button className="ra-primary" disabled={!trusted||!repo.cloud||!!run} onClick={()=>start('repair')}>Find &amp; repair with AI</button>
      </div>
      <p>{repo.cloud?'Repair reruns diagnosis. Each paid proposal, candidate and file write needs approval.':'AI disabled. Start the dashboard with trusted model settings to enable repair.'}</p>
    </>}
    {applied&&<button disabled={!!run} onClick={()=>start('restore')}>Switch to original copy · keep repaired files</button>}
    <div role="status">{run&&(review?'Waiting for your approval':'Working on '+run+'…')}</div>
    {log.length>0&&<pre>{log.join('\n')}</pre>}
    {review&&<div className="ra-review" ref={prompt}>
      <strong>Review this step · expires in 90 seconds</strong>
      <pre dir="ltr">{review.review}</pre>
      <label>Type <b>{review.ticket.slice(0,8)}</b> to approve only this step
        <input autoComplete="off" value={answer} onChange={e=>setAnswer(e.target.value)}/></label>
      <div className="ra-actions"><button onClick={()=>decide(false)}>Decline</button>
        <button className="ra-primary" disabled={answer!==review.ticket.slice(0,8)} onClick={()=>decide(true)}>Approve this step</button></div>
    </div>}
    {error&&<p role="alert">{error}</p>}
    {result&&<div className="ra-result"><strong>{result.status}</strong> {result.reason}
      {result.plan!=null&&<pre>{JSON.stringify({plan:result.plan,limitations:result.limitations},null,2)}</pre>}
      {result.observed&&<pre>{Object.entries(result.observed).map(([id,state])=>state+'  '+id).join('\n')}</pre>}
      {result.advice&&<pre>{result.advice}</pre>}
      {proof&&<p>Historical proof {proof.proof} · {proof.kind} · Post-check {proof.post_check}
        {proof.checks!=null&&<> · {proof.checks} checks · {proof.attempts} attempts</>}</p>}
      {result.candidate&&<><ul>{result.candidate.checks.map(x=><li key={x}>{x}</li>)}</ul><p>Project runtime tests: {result.candidate.runtime}</p><code>{result.candidate.path}</code></>}
      {result.session&&<code>Local session {result.session}</code>}
      {result.pending&&<p role="alert">Pending patch. Preserve this folder and use patch-recover.</p>}
      {result.preserved&&<code>Repaired files kept at {result.preserved}</code>}
    </div>}
  </section>
}
