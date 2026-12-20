"""Bounded offline project verification. No host mounts, host scripts or network."""
import base64
import io
from hashlib import sha256
import json
import os
import re
import stat
import subprocess
import zipfile
from pathlib import PurePosixPath
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4
from urllib.request import Request, build_opener

from codeguard.execution.sandbox import CLI, HOST
from dashboard.github_preview import NoRedirect

LIMIT=20_000_000
MAX_ENTRIES=3000

class RuntimeUnavailable(ValueError):
    pass

def need(condition,message):
    if not condition: raise RuntimeUnavailable(message)

def download(repo,commit):
    need(re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+',repo) and repo.split('/')[1] not in ('.','..')
         and re.fullmatch(r'[a-f0-9]{40}',commit),'Invalid pinned repository.')
    req=Request(f'https://codeload.github.com/{repo}/zip/{commit}',headers={'User-Agent':'CodeGuardAI'})
    with build_opener(NoRedirect()).open(req,timeout=20) as response:
        raw=response.read(LIMIT+1)
    need(len(raw)<=LIMIT,'Runtime archive exceeds the download limit.')
    return raw

def unpack(raw):
    """Read safe Linux paths into memory only, not into a Windows checkout."""
    files={};seen=set();total=0;prefix=None
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        need(len(z.infolist())<=MAX_ENTRIES,'Runtime archive entry limit.')
        for entry in z.infolist():
            need(entry.orig_filename == entry.filename, 'Unsafe archive path normalization.')
            parts=entry.orig_filename.rstrip('/').split('/')
            if prefix is None:prefix=parts[0]
            need(parts[0]==prefix and all(p and p not in ('.','..') and p.lower()!='.git'
                 and '\\' not in p and all(c.isprintable() for c in p)
                 and len(p.encode())<=200 for p in parts),'Unsafe archive path.')
            mode=stat.S_IFMT(entry.external_attr>>16)
            need(mode in (0,stat.S_IFREG,stat.S_IFDIR),'Archive contains a special file or symlink.')
            path='/'.join(parts[1:])
            if not path: continue
            need(len(path.encode())<=512 and path.casefold() not in seen,'Duplicate or ambiguous archive path.')
            seen.add(path.casefold())
            if entry.is_dir():continue
            total+=entry.file_size
            need(total<=LIMIT,'Runtime expanded archive exceeds limit.')
            files[path]=z.read(entry)
    need(files,'Runtime archive is empty.')
    # Prevent a file acting as a parent of another file.
    for path in files:
        need(not any('/'.join(path.split('/')[:i]) in files for i in range(1,len(path.split('/')))),'Conflicting archive paths.')
    return files

def selection(files):
    if 'package.json' in files:
        try:
            package=json.loads(files['package.json'])
            if isinstance(package.get('scripts',{}).get('test'),str):
                return 'node'
        except (ValueError,TypeError,AttributeError): pass
    if any(p.startswith('tests/') and p.endswith('.py') for p in files):
        return 'python'
    raise RuntimeUnavailable('No supported root npm test or Python tests/ layout found.')

def patch(files,changes):
    updated=dict(files)
    for path,(before,after) in changes.items():
        need((before is None and path not in updated) or (before is not None and updated.get(path)==before),
             'Runtime archive differs from approved source baseline.')
        updated[path]=after
    need(sum(map(len,updated.values()))<=LIMIT,'Patched runtime snapshot exceeds limit.')
    return updated

# Fixed workers are selected by trusted host policy. Repo-defined npm test / pytest
# runs only inside the isolated container, with bounded output, no mounts/network.
NODE_WORKER=r"""
const fs=require('node:fs'), path=require('node:path'), cp=require('node:child_process');
const root='/work/project'; fs.mkdirSync(root,{recursive:true});
const data=JSON.parse(fs.readFileSync(0,'utf8'));
for(const [name,raw] of Object.entries(data)){
  const dest=path.join(root,name); if(!dest.startsWith(root+'/'))process.exit(91);
  fs.mkdirSync(path.dirname(dest),{recursive:true});fs.writeFileSync(dest,Buffer.from(raw,'base64'));
}
const env={PATH:'/usr/local/bin:/usr/bin:/bin',HOME:'/tmp',CI:'true',npm_config_cache:'/tmp/npm-cache',npm_config_offline:'true'};
function run(args, timeout){
 const r=cp.spawnSync('npm',args,{cwd:root,env,encoding:'utf8',timeout,maxBuffer:1048576});
 return {code:r.status, timed:!!r.error, output:String(r.stdout||'').slice(-1500)+'\n'+String(r.stderr||'').slice(-1500)};
}
if(fs.existsSync('/opt/codeguard/npm-cache'))fs.cpSync('/opt/codeguard/npm-cache','/tmp/npm-cache',{recursive:true});
const install=run([fs.existsSync(root+'/package-lock.json')?'ci':'install','--offline','--ignore-scripts','--no-audit','--no-fund'],75000);
if(install.code!==0){console.log(JSON.stringify({status:'DEPENDENCIES_UNAVAILABLE',detail:'Offline npm installation failed; prepare a trusted cached runtime image.',output:install.output}));process.exit(0);}
const test=run(['test'],75000);
console.log(JSON.stringify({status:test.timed?'TIMEOUT':test.code===0?'PASS':'FAIL',detail:'npm test',output:test.output}));
"""
PYTHON_WORKER=r"""
import base64,json,os,pathlib,subprocess,sys
root=pathlib.Path('/work/project');root.mkdir(parents=True)
data=json.load(sys.stdin)
for name,raw in data.items():
    dest=root.joinpath(*name.split('/'))
    if root not in dest.parents:raise ValueError('path')
    dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(base64.b64decode(raw,validate=True))
env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/tmp','PYTHONDONTWRITEBYTECODE':'1','PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1'}
try:
    with open('/tmp/test-output','wb') as log:
        p=subprocess.run([sys.executable,'-B','-m','pytest','-q','tests'],cwd=root,env=env,stdout=log,stderr=log,timeout=75)
    with open('/tmp/test-output','rb') as log:
        log.seek(max(0,os.fstat(log.fileno()).st_size-3000));out=log.read(3000).decode('utf-8','replace')
    status='PASS' if p.returncode==0 else 'NO_TESTS' if p.returncode==5 else 'FAIL'
    if 'No module named pytest' in out or 'ModuleNotFoundError' in out:status='DEPENDENCIES_UNAVAILABLE'
    print(json.dumps({'status':status,'detail':'pytest -q tests','output':out}))
except subprocess.TimeoutExpired:print(json.dumps({'status':'TIMEOUT','detail':'pytest timeout','output':''}))
"""
STATUSES={'PASS','FAIL','NO_TESTS','TIMEOUT','DEPENDENCIES_UNAVAILABLE'}

def pins(kind):
    prefix='CODEGUARD_AUTO_NODE_' if kind=='node' else 'CODEGUARD_TESTGUARD_'
    values=tuple(os.environ.get(prefix+s,'') for s in ('IMAGE','DESCRIPTOR'))
    need(all(re.fullmatch(r'sha256:[a-f0-9]{64}',x) for x in values),
         f'Trusted {kind} runtime image and descriptor are not configured.')
    return values

def docker_call(operation):
    """Bound both host-side Docker output and elapsed time."""
    if os.name!='nt' or not CLI.is_file():return 'UNAVAILABLE'
    with TemporaryDirectory() as folder:
        def call(args,payload=None,timeout=5):
            argv=[str(CLI),'--host',HOST,'--config',folder,*args]
            proc=subprocess.Popen(argv,cwd=folder,
                env={'SystemRoot':os.environ['SystemRoot'],'TEMP':folder,'TMP':folder},
                stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            parts=[]; exceeded=[]
            def read():
                total=0
                try:
                    while True:
                        block=proc.stdout.read(4096)
                        if not block:break
                        total+=len(block)
                        if total>65536:
                            exceeded.append(True);proc.kill();break
                        parts.append(block)
                except (OSError,ValueError):pass
            def write():
                try:
                    proc.stdin.write(payload);proc.stdin.close()
                except (OSError,ValueError):pass
            reader=Thread(target=read,daemon=True);reader.start()
            writer=None
            if payload is not None:writer=Thread(target=write,daemon=True);writer.start()
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill();proc.wait();raise
            finally:
                reader.join(2)
                if writer:writer.join(2)
                if proc.stdout:proc.stdout.close()
            return subprocess.CompletedProcess(argv,proc.returncode if not exceeded else 99,b''.join(parts),None)
        return operation(call)

def execute(files,kind):
    image,descriptor=pins(kind)
    worker=NODE_WORKER if kind=='node' else PYTHON_WORKER
    executable='/usr/local/bin/node' if kind=='node' else '/usr/local/bin/python'
    arguments=['-e',worker] if kind=='node' else ['-I','-B','-c',worker]
    payload=json.dumps({k:base64.b64encode(v).decode('ascii') for k,v in files.items()},separators=(',',':')).encode()
    def operation(call):
        inspected=call(['image','inspect',image],timeout=12)
        need(inspected.returncode==0,'Pinned runtime image unavailable.')
        entries=json.loads(inspected.stdout)
        need(len(entries)==1,'Unexpected runtime metadata.')
        info=entries[0];config=info.get('Config') or {}
        need(info.get('Id')==image and (info.get('Descriptor') or {}).get('digest')==descriptor
             and info.get('Os')=='linux' and info.get('Architecture')=='amd64' and not config.get('Volumes'),
             'Runtime identity mismatch or unsupported image.')
        name='codeguard-auto-'+uuid4().hex
        args=['run','--name',name,'--pull=never','--interactive','--network=none','--read-only',
              '--cap-drop=ALL','--security-opt=no-new-privileges','--user=65534:65534',
              '--memory=768m','--memory-swap=768m','--cpus=1','--pids-limit=64','--log-driver=none',
              '--tmpfs','/work:rw,nosuid,nodev,size=384m,mode=1777','--tmpfs','/tmp:rw,nosuid,nodev,size=256m,mode=1777',
              '--entrypoint='+executable,image,*arguments]
        result={'status':'UNAVAILABLE','detail':'No valid runtime report.','output':''}
        cleaned=False
        try:
            proc=call(args,payload,timeout=170)
            if proc.returncode==0 and len(proc.stdout)<=12000:
                row=json.loads(proc.stdout)
                if (type(row) is dict and set(row)=={'status','detail','output'} and row['status'] in STATUSES
                    and type(row['detail']) is str and type(row['output']) is str):
                    result=dict(status=row['status'],detail=row['detail'][:200],output=row['output'][:3000])
        except subprocess.TimeoutExpired:
            result={'status':'TIMEOUT','detail':'Container exceeded time limit.','output':''}
        except (OSError,ValueError,TypeError,KeyError):pass
        finally:
            try: cleaned=call(['rm','--force',name],timeout=12).returncode==0
            except (OSError,subprocess.TimeoutExpired):pass
        return result if cleaned else {'status':'CLEANUP_UNKNOWN','detail':'Inspect Docker container '+name,'output':''}
    result=docker_call(operation)
    need(isinstance(result,dict),'Trusted Windows Docker Desktop is unavailable.')
    return dict(result,image_id=image,descriptor=descriptor)

def verify(archive,repo,commit,changes,emit):
    try:
        raw=archive if archive is not None else download(repo,commit)
        files=unpack(raw);candidate=patch(files,changes);kind=selection(files)
        emit('Detected '+kind+' test runner; checking original pinned snapshot')
        baseline=execute(files,kind)
        if baseline['status'] not in ('PASS','FAIL'):
            return {'status':'BLOCKED','baseline':baseline,'candidate':None}
        emit('Running existing test suite on isolated candidate')
        after=execute(candidate,kind)
        return {'status':after['status'],'baseline':baseline,'candidate':after,'runner':kind,
                'archive_sha256':sha256(raw).hexdigest(),
                'changes':[{'path':path,'before_sha256':sha256(before).hexdigest() if before is not None else None,
                            'after_sha256':sha256(after_bytes).hexdigest()} for path,(before,after_bytes) in changes.items()]}
    except (RuntimeUnavailable,OSError,zipfile.BadZipFile,ValueError,KeyError,TypeError) as e:
        return {'status':'BLOCKED','baseline':None,'candidate':None,
                'detail':str(e) if isinstance(e,RuntimeUnavailable) else 'Unable to prepare the bounded runtime snapshot.'}
