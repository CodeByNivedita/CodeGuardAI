import RepoAgent, {type Imported} from './RepoAgent'
import {useEffect,useState} from 'react'
import {GitBranch,GitFork,LoaderCircle,ScanSearch} from 'lucide-react'

type Preview = {repository:string;branch:string;branches:string[];commit:string;entries:{path:string;type:string}[];truncated:boolean}
export default function GithubPreview({onImported,initial=null}:{onImported?:(repo:Imported|null)=>void;initial?:Imported|null}={}){
 const [url,setUrl]=useState(''),[data,setData]=useState<Preview|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[filter,setFilter]=useState('')
 const [imported,setImported]=useState<Imported|null>(initial),[running,setRunning]=useState(false),[folder,setFolder]=useState(''),[stage,setStage]=useState(''),[notice,setNotice]=useState('')
 useEffect(()=>{onImported?.(imported)},[imported,onImported])
 const auth=()=>({Authorization:'Bearer '+(location.hash.slice(1)||sessionStorage.getItem('cg')||'')})
 async function snapshot(meta:Preview, sourceOnly=false, selectedFolder=''){
  setStage(sourceOnly?'Fetching commit-pinned source files and checking parsers…':'Downloading pinned commit and scanning supported languages…')
  const args=new URLSearchParams({url,branch:meta.branch,commit:meta.commit,multi_only:String(sourceOnly),folder:selectedFolder})
  const res=await fetch('/api/github-import?'+args,{method:'POST',headers:auth()})
  if(!res.ok){
   const detail=await res.json().catch(()=>({}))
   throw new Error(detail.error||(res.status===409?'Dashboard busy. Retry shortly.':'Import refused (HTTP '+res.status+').'))
  }
  setImported(await res.json())
 }
 async function importRepo(sourceOnly=false){
  if(!data)return
  setBusy(true);setError('');setNotice('');setImported(null)
  try{await snapshot(data,sourceOnly,sourceOnly?folder:'')}
  catch(e){setError(e instanceof Error?e.message:'Scan failed.')}
  finally{setBusy(false);setStage('')}
 }
 async function load(branch=''){
  setBusy(true);setError('');setNotice('');setData(null);setFolder('');setImported(null);setStage('Resolving GitHub repository, branch and commit…')
  try{
   const res=await fetch('/api/github-preview?'+new URLSearchParams({url,branch}),{headers:auth()})
   if(!res.ok){const detail=await res.json().catch(()=>({}));throw new Error(detail.error||'Repository unavailable. Check public access, URL, branch, connectivity or GitHub rate limit.')}
   const meta:Preview=await res.json();setData(meta)
   try{await snapshot(meta)}
   catch(e){setNotice('Full archive import failed: '+(e instanceof Error?e.message:'Unavailable')+' Attempting verified source scan. Existing-file patch overlays may be staged; runtime and original writes remain blocked.')
    try{await snapshot(meta,true)}catch(e){throw new Error('Source scan also failed: '+(e instanceof Error?e.message:'Unavailable')+'. Select a smaller folder or retry.')}
   }
  }catch(e){setError(e instanceof Error?e.message:'Request failed.')}
  finally{setBusy(false);setStage('')}
 }
 return <div className="cg-panel">
  <div className="cg-github-title"><GitFork size={23}/><div><h2>GitHub repository agent</h2><p>Connect a public repository to automatically discover supported code and potential bugs.</p></div></div>
  <label htmlFor="remote-url">GitHub repository URL</label>
  <div className="cg-connect"><input id="remote-url" value={url} disabled={running||busy} onChange={e=>{setFolder('');setImported(null);setUrl(e.target.value);setData(null);setError('');setNotice('')}} placeholder="https://github.com/username/repository" onKeyDown={e=>{if(e.key==='Enter'&&!running&&!busy&&url.trim())void load()}}/>
   <button className="cg-connect-button" disabled={running||busy||!url.trim()} onClick={()=>void load()}>{busy?<LoaderCircle className="cg-spin" size={18}/>:<ScanSearch size={18}/>} Connect &amp; scan</button></div>
  <p>Original import remains read-only. Approve a separate candidate or eligible Python runtime repair. No automatic code execution or publication.</p>
  {stage&&<div className="cg-scan-progress" role="status"><LoaderCircle className="cg-spin" size={18}/><div><strong>{stage}</strong><div className="cg-progress-track"><span/></div></div></div>}
  {notice&&<p role="status" className="cg-scan-notice">{notice}</p>}
  {error&&<div role="alert" className="cg-scan-error">{error}</div>}
  {!data&&imported&&<RepoAgent key={imported.workspace} initial={imported} onBusy={setRunning}/>}
  {data&&<>
   <div className="cg-repo-meta"><div><strong>{data.repository}</strong><span>Commit {data.commit.slice(0,12)} · {data.entries.length}{data.truncated?'+':''} listed entries</span></div><label><GitBranch size={16}/> <select aria-label="Branch" value={data.branch} disabled={running||busy} onChange={e=>void load(e.target.value)}>{data.branches.map(b=><option key={b}>{b}</option>)}</select></label></div>
   {imported&&<RepoAgent key={imported.workspace} initial={imported} onBusy={setRunning}/>}
   <details><summary>Repository files &amp; scan options</summary>
    <div className="cg-import-options"><button disabled={running||busy} onClick={()=>void importRepo()}>Reimport full archive</button>
     <select aria-label="Source scan folder" disabled={busy||running} value={folder} onChange={e=>setFolder(e.target.value)}><option value="">All listed folders</option>{data.entries.filter(e=>e.type==='tree'&&!e.path.includes('/')).map(e=><option key={e.path} value={e.path}>{e.path}</option>)}</select>
     <button disabled={busy||running} onClick={()=>void importRepo(true)}>Scan selected sources</button></div>
    <input aria-label="Filter files" placeholder="Filter files..." value={filter} onChange={e=>setFilter(e.target.value)}/>
    <div className="cg-file-list">{data.entries.filter(e=>e.path.toLowerCase().includes(filter.toLowerCase())).map(e=><div key={e.path}>{e.type==='tree'?'[DIR] ':e.type==='commit'?'[SUBMODULE] ':'[FILE] '}{e.path}</div>)}</div>
    {data.truncated&&<p>File listing limited to 1,000 entries. Full archive scan has independent source limits.</p>}
   </details>
  </>}
 </div>
}
