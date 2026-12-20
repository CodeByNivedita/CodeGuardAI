from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import io, json, zipfile, shutil
import pytest
from dashboard import task_agent as t

def archive(files):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as z:
        for name,raw in files.items():z.writestr('repo/'+name,raw)
    return stream.getvalue()

@pytest.fixture
def local(tmp_path):
    (tmp_path/'calc.py').write_text('def add(a, b):\n    return a - b\n')
    (tmp_path/'risk.py').write_text('def evaluate(x):\n    return eval(x)\n')
    return SimpleNamespace(root=tmp_path,store=Mock(start_session=Mock(return_value='abc')))

def guard(edits):
    g=Mock()
    g.repository_task.return_value=({'summary':'Proposed change','edits':edits},None)
    return g

@pytest.mark.parametrize('task', ['analyse','security'])
def test_offline_read_only(local,task):
    result=t.run_task(local,None,task,'',None,None,Mock(),Mock())
    assert result['runtime']=='NOT RUN'
    assert result['status'].startswith('STATIC')
    if task=='security':assert result['security'][0]['path']=='risk.py'

@pytest.mark.parametrize('task,old,new', [
    ('fix','return a - b','return a + b'),
    ('feature','return a - b','return (a - b) * 2'),
    ('refactor','return a - b','return a + (-b)'),
])
def test_approved_real_edits(local,task,old,new):
    g=guard([{'path':'calc.py','old':old,'new':new}])
    approve=Mock(return_value=True)
    result=t.run_task(local,None,task,'calc.py change add',None,g,approve,Mock())
    try:
        assert approve.call_count==2
        assert result['status'].startswith('CANDIDATE STAGED')
        assert new in (Path(result['candidate'])/'calc.py').read_text()
        assert 'return a - b' in (local.root/'calc.py').read_text()
        assert result['runtime']=='NOT RUN'
        assert (Path(result['folder'])/'evidence.json').exists()
    finally:shutil.rmtree(result['folder'])

def test_generate_new_test(local):
    g=guard([{'path':'tests/test_calc.py','old':'','new':'from calc import add\ndef test_add():\n    assert add(2, 1) == 3\n'}])
    result=t.run_task(local,None,'tests','test calc.py add',None,g,lambda _:True,Mock())
    try:
        assert (Path(result['candidate'])/'tests/test_calc.py').exists()
        assert not (local.root/'tests').exists()
    finally:shutil.rmtree(result['folder'])

def test_decline_and_invalid(local):
    g=guard([{'path':'calc.py','old':'return a - b','new':'return a + b'}])
    with pytest.raises(t.TaskError,match='declined'):
        t.run_task(local,None,'fix','calc.py add',None,g,lambda _:False,Mock())
    g.repository_task.assert_not_called()
    approvals=iter([True,False])
    result=t.run_task(local,None,'fix','calc.py add',None,g,lambda _:next(approvals),Mock())
    assert result['status']=='PATCH DECLINED'
    assert 'candidate' not in result
    g=guard([{'path':'../calc.py','old':'return a - b','new':'return a + b'}])
    with pytest.raises(t.TaskError,match='Protected'):
        t.run_task(local,None,'fix','calc.py add',None,g,lambda _:True,Mock())

def test_github_issue_actual_javascript_candidate(local,monkeypatch):
    from time import monotonic
    pytest.importorskip('tree_sitter_javascript')
    files={'lib/view.js':b'function render(name){ return name; }\n','package.json':b'{}'}
    item=SimpleNamespace(archive=archive(files),repo='example/app',commit='a'*40,created=monotonic())
    issue=Mock(return_value={'number':7,'title':'render returns wrong name','body':'lib/view.js needs trim','state':'open'})
    monkeypatch.setattr(t,'github_issue',issue)
    g=guard([{'path':'lib/view.js','old':'return name;','new':'return name.trim();'}])
    out=t.run_task(local,item,'fix','',7,g,lambda _:True,Mock())
    try:
        issue.assert_called_once_with('example/app',7)
        assert out['issue']['number']==7
        assert (Path(out['candidate'])/'lib/view.js').read_text().endswith('return name.trim(); }\n')
        assert (Path(out['candidate'])/'package.json').exists()
        assert out['runtime']=='NOT RUN'
    finally:shutil.rmtree(out['folder'])

def test_guard_rejects_protected_test_updates(local):
    files={'tests/test_a.py':b'assert False\n'}
    packet=[{'path':'tests/test_a.py','source':'assert False'}]
    edits={'summary':'bad','edits':[{'path':'tests/test_a.py','old':'assert False','new':'assert True'}]}
    with pytest.raises(t.TaskError):t.validate_changes('fix',files,packet,edits)

def test_parser_failure(local):
    files={'calc.py':b'return 1\n'}
    with pytest.raises(t.TaskError):
        t.validate_changes('fix',files,[{'path':'calc.py','source':'return 1'}],
            {'summary':'bad','edits':[{'path':'calc.py','old':'return 1','new':'def ('}]})

def test_socket_end_to_end(local):
    from fastapi.testclient import TestClient
    from dashboard.server import create_app, ORIGIN
    from codeguard.core.orchestrator import Orchestrator
    from codeguard.modules.command_guard import CommandGuard
    from codeguard.llm import Settings
    response={'choices':[{'finish_reason':'stop','message':{'role':'assistant','content':json.dumps({
        'summary':'Wrong operator','edits':[{'path':'calc.py','old':'return a - b','new':'return a + b'}]})}}],
        'usage':{'prompt_tokens':100,'completion_tokens':50,'total_tokens':150}}
    send=Mock(return_value=json.dumps(response).encode())
    cfg=Settings(model='offline',cloud=True,input_rate=1,output_rate=1)
    service=Orchestrator(local.root,directory=local.root.parent/'task-audit')
    app=create_app(service,'session',CommandGuard(cfg,send=send))
    with TestClient(app,base_url=ORIGIN) as c:
        with c.websocket_connect('ws://127.0.0.1:8765/repository-task',headers={'origin':ORIGIN}) as ws:
            ws.send_json(dict(token='session',workspace='',task='fix',prompt='calc.py add',issue=None))
            approvals=0
            for _ in range(12):
                frame=ws.receive_json()
                assert 'error' not in frame,frame
                if 'ticket' in frame:
                    approvals+=1;ws.send_json({'approve':frame['ticket']})
                if 'result' in frame:break
            out=frame['result']
            try:
                assert approvals==2
                assert send.call_count==1
                assert (Path(out['candidate'])/'calc.py').exists()
            finally:shutil.rmtree(out['folder'])

def test_diff_handles_no_final_newline():
    assert '\\ No newline at end of file' in t.render_diff({'a.js':(b'let a=1;',b'let a=2;')})

def test_source_only_can_stage_verified_existing_file(local,monkeypatch):
    from time import monotonic
    from types import MappingProxyType
    pytest.importorskip('tree_sitter_javascript')
    files={'lib/response.js':b'function render(name){ return name; }\n'}
    item=SimpleNamespace(archive=None,verified_sources=MappingProxyType(files),
        repo='example/app',commit='b'*40,created=monotonic(),root=local.root)
    monkeypatch.setattr(t,'github_issue',lambda *args:{'number':7,'title':'render issue','body':'render needs trim','state':'open'})
    g=guard([{'path':'lib/response.js','old':'return name;','new':'return name.trim();'}])
    approvals=Mock(return_value=True)
    result=t.run_task(local,item,'fix','lib/response.js render',7,g,approvals,Mock())
    try:
        assert approvals.call_count==2
        assert result['candidate_scope']=='CHANGED FILES ONLY'
        assert result['partial'] and result['runtime']=='NOT RUN'
        assert (Path(result['candidate'])/'lib/response.js').read_bytes()==b'function render(name){ return name.trim(); }\n'
        assert files['lib/response.js']==b'function render(name){ return name; }\n'
        assert not (local.root/'lib').exists()
    finally:shutil.rmtree(result['folder'])

def test_source_only_refuses_unverified_new_path(local):
    from time import monotonic
    item=SimpleNamespace(archive=None,verified_sources={'calc.py':b'def add(a,b): return a+b\n'},
        repo='example/app',commit='b'*40,created=monotonic())
    g=guard([{'path':'new.py','old':'','new':'def foo(): return 1\n'}])
    with pytest.raises(t.TaskError,match='New path'):
        t.run_task(local,item,'feature','calc.py new feature',None,g,lambda _:True,Mock())

def test_explicit_render_definition_ranked():
    other='\n'.join(['res.send(); callback(error);']*100)
    files={'lib/response.js':(other+'\nres.render = function render(view, options, callback) {\n  this.send(view);\n};\n').encode()}
    packet=t.choose_sources(files,'Inspect lib/response.js specifically res.render() then res.send()',None)
    assert 'res.render = function render' in packet[0]['source']

def test_numbered_edit_resolves_exact_source_without_model_copy(local):
    files={'calc.py':b'def add(a,b):\n    return a-b\n'}
    packet=[{'path':'calc.py','line':1,'source':'def add(a,b):\n    return a-b'}]
    proposal={'summary':'Correct operator','edits':[{'path':'calc.py','start_line':2,'end_line':2,'new':'    return a+b'}]}
    _,changes=t.validate_changes('fix',files,packet,proposal)
    assert changes['calc.py'][1]==b'def add(a,b):\n    return a+b\n'
    proposal['edits'][0]['end_line']=3
    with pytest.raises(t.TaskError,match='outside'):
        t.validate_changes('fix',files,packet,proposal)

def test_numbered_edit_rejects_withheld_line():
    files={'calc.py':b'def add(a,b):\n    return a-b\n'}
    packet=[{'path':'calc.py','line':1,'source':'def add(a,b):\n[withheld by privacy filter]'}]
    proposal={'summary':'Wrong context','edits':[{'path':'calc.py','start_line':2,'end_line':2,'new':'    return a+b'}]}
    with pytest.raises(t.TaskError,match='redacted'):
        t.validate_changes('fix',files,packet,proposal)

def test_retry_invalid_anchor_then_numbered_valid_patch(local):
    g=Mock()
    g.repository_task.side_effect=[
        ({'summary':'Wrong old text','edits':[{'path':'calc.py','old':'return z','new':'return a+b'}]},None),
        ({'summary':'Corrected','edits':[{'path':'calc.py','start_line':2,'end_line':2,'new':'    return a + b'}]},None)]
    approvals=Mock(return_value=True)
    result=t.run_task(local,None,'fix','calc.py add',None,g,approvals,Mock())
    try:
        assert g.repository_task.call_count==2
        assert approvals.call_count==3
        assert (Path(result['candidate'])/'calc.py').read_text().endswith('    return a + b\n')
    finally:shutil.rmtree(result['folder'])
