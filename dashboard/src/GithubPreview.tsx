import {useState} from 'react';
type Preview = {repository:string;branch:string;branches:string[];commit:string;entries:{path:string;type:string}[];truncated:boolean};
export default function GithubPreview(){
 const [url,setUrl]=useState(''), [data,setData]=useState<Preview|null>(null), [busy,setBusy]=useState(false), [error,setError]=useState(''), [filter,setFilter]=useState('');
 const [imported,setImported]=useState('');
 async function importRepo(){
  if(!data || !window.confirm('Download this public commit to a separate temporary folder? No code will run.')) return;
  setBusy(true);setError('');setImported('');
  try {
   const token=location.hash.slice(1)||sessionStorage.getItem('cg')||'';
   const query=new URLSearchParams({url,branch:data.branch,commit:data.commit});
   const res=await fetch('/api/github-import?'+query.toString(),{method:'POST',headers:{Authorization:'Bearer '+token}});
   if(!res.ok) throw new Error('Import rejected: branch changed, unsupported archive, size limit or network error.');
   const result=await res.json();setImported(result.path);
  } catch(e){setError(e instanceof Error?e.message:'Import failed');} finally{setBusy(false);}
 }
 async function load(branch=''){
  setBusy(true);setError('');setData(null);setImported('');
  try {
   const token=location.hash.slice(1)||sessionStorage.getItem('cg')||'';
   const query=new URLSearchParams({url,branch});
   const res=await fetch('/api/github-preview?'+query.toString(),{headers:{Authorization:'Bearer '+token}});
   if(!res.ok) throw new Error('Repository unavailable. Check URL, branch, network or GitHub rate limit.');
   setData(await res.json());
  } catch(e){setError(e instanceof Error?e.message:'Request failed');} finally{setBusy(false);}
 }
 return <div className="cg-panel"><h2>GitHub repository browser</h2><label htmlFor="remote-url">Public GitHub repository URL</label><input id="remote-url" value={url} disabled={busy} onChange={e=>{setUrl(e.target.value);setData(null);setError('');}} placeholder="https://github.com/username/repository"/><button disabled={busy||!url.trim()} onClick={()=>void load()}>{busy?'Loading...':'Connect repository'}</button><p>Read-only remote preview. Agent actions below still target the active local workspace.</p>{error&&<p role="alert">{error}</p>}{data&&<><h3>{data.repository}</h3><label htmlFor="remote-branch">Branch</label><select id="remote-branch" value={data.branch} disabled={busy} onChange={e=>void load(e.target.value)}>{data.branches.map(b=><option key={b}>{b}</option>)}</select><p>Commit: {data.commit.slice(0,12)}</p><button disabled={busy} onClick={()=>void importRepo()}>Import isolated snapshot</button>{imported&&<p>Imported (not active agent target): {imported}</p>}<input aria-label="Filter files" placeholder="Filter files..." value={filter} onChange={e=>setFilter(e.target.value)}/><div style={{maxHeight:300,overflow:'auto'}}>{data.entries.filter(e=>e.path.toLowerCase().includes(filter.toLowerCase())).map(e=><div key={e.path} style={{padding:'5px 0',overflowWrap:'anywhere'}}>{e.type==='tree'?'[DIR] ':e.type==='commit'?'[SUBMODULE] ':'[FILE] '}{e.path}</div>)}</div>{data.truncated&&<p>File listing limited to 1000 entries.</p>}<p>Branch list limited to the first 100 branches plus default.</p></>}</div>;
}
