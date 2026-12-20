import io,json,stat,zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from dashboard import auto_runtime as r
from dashboard import task_agent as t
from test_repository_task_center import archive,local,guard

def test_linux_archive_only_and_baseline():
    files={'lib/response.js':b'const x = 1;\n','fixture/a:b!':b'hi','package.json':b'{"scripts":{"test":"node --test"}}'}
    raw=archive(files)
    assert r.unpack(raw)==files
    assert r.selection(files)=='node'
    with pytest.raises(r.RuntimeUnavailable,match='baseline'):
        r.patch(files,{'lib/response.js':(b'wrong',b'new')})

def test_unsafe_archive_paths_and_symlinks():
    for name in ['../escape','a/../../x','.git/config','a\\evil']:
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, 'w') as z:
            filename = 'repo/' + name
            info = zipfile.ZipInfo(filename)
            info.filename = filename
            z.writestr(info, b'bad')
        with pytest.raises(r.RuntimeUnavailable):
            r.unpack(raw.getvalue())
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        info=zipfile.ZipInfo('repo/link')
        info.external_attr=(stat.S_IFLNK|0o777)<<16
        z.writestr(info,'/tmp')
    with pytest.raises(r.RuntimeUnavailable):r.unpack(b.getvalue())

def test_offline_runner_flags_and_cleanup(monkeypatch):
    image='sha256:'+'a'*64;descriptor='sha256:'+'b'*64
    monkeypatch.setenv('CODEGUARD_AUTO_NODE_IMAGE',image)
    monkeypatch.setenv('CODEGUARD_AUTO_NODE_DESCRIPTOR',descriptor)
    calls=[]
    def call(args,payload=None,timeout=5):
        calls.append((args,payload,timeout))
        if args[:2]==['image','inspect']:
            data=[dict(Id=image,Descriptor={'digest':descriptor},Os='linux',Architecture='amd64',Config={})]
            return SimpleNamespace(returncode=0,stdout=json.dumps(data).encode())
        if args[0]=='run':
            assert set(['--network=none','--read-only','--pull=never','--cap-drop=ALL','--user=65534:65534'])<=set(args)
            assert all(x not in args for x in ['--privileged','--volume','--mount'])
            assert json.loads(payload)['package.json']
            return SimpleNamespace(returncode=0,stdout=b'{"status":"PASS","detail":"npm test","output":"ok"}')
        return SimpleNamespace(returncode=0,stdout=b'')
    monkeypatch.setattr(r,'docker_call',lambda op:op(call))
    assert r.execute({'package.json':b'{}'},'node')['status']=='PASS'
    assert calls[-1][0][:2]==['rm','--force']

def test_verify_baseline_and_candidate(monkeypatch):
    files={'package.json':b'{"scripts":{"test":"node --test"}}','app.js':b'const x=1;'}
    outcomes=iter([{'status':'FAIL','output':'bad'},{'status':'PASS','output':'ok'}])
    mock=Mock(side_effect=lambda *args:next(outcomes))
    monkeypatch.setattr(r,'execute',mock)
    out=r.verify(archive(files),'sample/repo','a'*40,{'app.js':(files['app.js'],b'const x=2;')},Mock())
    assert out['baseline']['status']=='FAIL' and out['status']=='PASS'
    assert mock.call_args_list[0].args[0]['app.js']==b'const x=1;'
    assert mock.call_args_list[1].args[0]['app.js']==b'const x=2;'

def test_auto_one_consent_retry_and_stage(local,monkeypatch):
    from time import monotonic
    files={'lib/view.js':b'function render(name){ return name; }\n','package.json':b'{"scripts":{"test":"node --test"}}'}
    item=SimpleNamespace(archive=archive(files),repo='example/app',commit='a'*40,created=monotonic())
    g=Mock();g.repository_task.side_effect=[
         ({'summary':'first','edits':[{'path':'lib/view.js','old':'return name;','new':'return name.toLowerCase();'}]},None),
         ({'summary':'second','edits':[{'path':'lib/view.js','old':'return name;','new':'return name.trim();'}]},None)]
    baseline={'status':'PASS','output':'ok'}
    verify=Mock(side_effect=[{'status':'FAIL','baseline':baseline,'candidate':{'status':'FAIL','output':'trim failed'}},
            {'status':'PASS','baseline':baseline,'candidate':{'status':'PASS','output':'ok'}}])
    monkeypatch.setattr(r,'verify',verify)
    confirm=Mock(return_value=True)
    out=t.run_task(local,item,'feature','lib/view.js render trim',None,g,confirm,Mock(),automatic=True)
    try:
        assert confirm.call_count==1
        assert g.repository_task.call_count==2
        assert out['runtime']=='PASS'
        assert (Path(out['candidate'])/'lib/view.js').read_text().endswith('return name.trim(); }\n')
        assert (Path(out['folder'])/'runtime-evidence.json').exists()
    finally:
        import shutil;shutil.rmtree(out['folder'])

def test_missing_runtime_does_not_claim_pass(local,monkeypatch):
    from time import monotonic
    item=SimpleNamespace(archive=None,verified_sources={'a.py':b'def f(): return 1\n'},repo='example/repo',
                         commit='a'*40,created=monotonic())
    monkeypatch.setattr(r,'verify',lambda *args:{'status':'BLOCKED','baseline':None,'candidate':None,'detail':'No runtime'})
    g=guard([{'path':'a.py','old':'return 1','new':'return 2'}])
    out=t.run_task(local,item,'feature','a.py update',None,g,lambda _:True,Mock(),automatic=True)
    try:assert out['runtime']=='BLOCKED' and 'NOT VERIFIED' in out['status']
    finally:
        import shutil;shutil.rmtree(out['folder'])
