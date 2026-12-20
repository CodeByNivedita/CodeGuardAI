import GithubPreview from './GithubPreview';
import {useState} from 'react';
import {Bug, PlusCircle, ShieldCheck, ScanSearch, FlaskConical, CodeXml, ArrowRight} from 'lucide-react';
import './home.css';
const tasks = [
 {name:'Fix Bug',desc:'Review pasted Python with SafeFix',icon:Bug,mode:'fix'},
 {name:'Add Feature',desc:'Discuss an implementation plan',icon:PlusCircle,mode:'ask'},
 {name:'Security Audit',desc:'Inspect local safety policy',icon:ShieldCheck,mode:'policy'},
 {name:'Analyse Code',desc:'Ask about the local repository',icon:ScanSearch,mode:'repo'},
 {name:'Generate Tests',desc:'Ask for test suggestions',icon:FlaskConical,mode:'ask'},
 {name:'Refactor Code',desc:'Ask for refactoring advice',icon:CodeXml,mode:'ask'},
] as const;
export default function WorkspaceHome({project,busy,onTask,onDashboard}:{project:string;busy:boolean;onTask:(mode:string,prompt:string)=>void;onDashboard:()=>void}) {
 const [selected,select]=useState(0), [prompt,setPrompt]=useState('');
 return <div className="cg-home">
 <div className="cg-intro"><span className="cg-eyebrow"><ShieldCheck/> HUMAN-SUPERVISED DEVELOPMENT</span><h1>Build with confidence.</h1><p>Your AI developer workspace for analysis, repair and verified changes.</p><button onClick={onDashboard}>View dashboard <ArrowRight/></button></div>
 <GithubPreview/><div className="cg-panel"><strong>Active local agent workspace: {project}</strong></div>
 <h2>What are we working on today?</h2><div className="cg-tasks">{tasks.map((t,i)=><button key={t.name} aria-pressed={selected===i} className={selected===i?'cg-selected':''} onClick={()=>select(i)}><t.icon/><strong>{t.name}</strong><span>{t.desc}</span></button>)}</div>
 <div className="cg-panel"><label htmlFor="cg-task">{tasks[selected].name}</label><textarea id="cg-task" rows={4} maxLength={tasks[selected].mode==='repo'?256:1800} value={prompt} onChange={e=>setPrompt(e.target.value)} placeholder={selected===0?'Paste Python code for supervised review...':'Describe your task...'}/><div className="cg-actions"><span>{tasks[selected].mode==='ask'?'Ask  -  advice only':tasks[selected].mode==='fix'?'SafeFix  -  approval required':tasks[selected].mode==='repo'?'Local repository  -  read only':'Read-only policy view'}</span><button disabled={busy||(tasks[selected].mode!=='policy'&&!prompt.trim())} onClick={()=>onTask(tasks[selected].mode,prompt)}> {tasks[selected].mode==='policy'?'View policy':'Review in command center'} <ArrowRight/></button></div><p>No task runs automatically. Existing consent and approval controls apply.</p></div>
 </div>;
}
