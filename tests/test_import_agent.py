"""Offline end-to-end HTTP import, consent and proof checks. No remote access."""
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

try:
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect
except ImportError as exc:
    raise unittest.SkipTest("Dashboard dependencies unavailable") from exc
from codeguard.core.orchestrator import Orchestrator
from codeguard.verification import evidence
from dashboard import import_agent as core, github_import
from dashboard.server import create_app, ORIGIN
from scripts import general_repair_demo as demo, advanced_demo as pair
from codeguard.modules.command_guard import CommandGuard
from codeguard.llm import Settings
from scripts.recovery_demo import fake_response


class ImportAgent(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.active = self.base/'local'
        self.active.mkdir()
        self.env = self.enterContext(patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64,
                                                 CODEGUARD_TESTGUARD_DESCRIPTOR='sha256:'+'b'*64))
        self.enterContext(patch.object(evidence, 'FORMAT', 'simulation.import.agent.v1'))
        self.enterContext(patch.object(core, 'Orchestrator',
            side_effect=lambda root: Orchestrator(root, directory=self.base/'private')))
        make = tempfile.mkdtemp
        self.enterContext(patch.object(tempfile, 'mkdtemp', side_effect=lambda **kw: make(dir=self.base, **kw)))
        self.runtime = self.enterContext(patch.object(core, 'verify_runtime'))
        self.worker = self.enterContext(patch.object(core.tg,'execute', side_effect=[
            demo.observation('ASSERT', True), demo.observation('EXPECTED'),
            demo.observation('PASS'), demo.observation('PASS')]))
        self.calls = []
        self.pair = False
        def send(*args):
            self.calls.append(args[1])
            if self.pair:
                return pair.response(pair.FIX)
            if b'counterexample' in args[1]:
                return pair.response({'note':'Inspect the operator'})
            return fake_response(demo.SOURCE.split('\n\n')[0].replace('+ used','- used')+'\n')
        guard = CommandGuard(Settings(model='offline',cloud=True,input_rate=1,output_rate=1),send=send)
        self.client = TestClient(create_app(Orchestrator(self.active,directory=self.base/'local-audit'),
                                            'session',guard), base_url=ORIGIN)
        self.addCleanup(self.client.close)
        self.commit = 'a'*40
        self.enterContext(patch.object(github_import,'preview',
            return_value=dict(repository='sample/repo',commit=self.commit)))
        self.opener = self.enterContext(patch.object(github_import,'build_opener'))
        self.params = dict(url='https://github.com/sample/repo',branch='main',commit=self.commit)
        self.headers = {'Authorization':'Bearer session','Origin':ORIGIN}

    def load(self, extra=None):
        raw = io.BytesIO()
        with zipfile.ZipFile(raw,'w') as z:
            files = {'warehouse/__init__.py':'','warehouse/slots.py':demo.SOURCE,
                     'tests/test_slots.py':demo.TESTS, **(extra or {})}
            for k,v in (pair.FILES if self.pair else files).items():
                z.writestr('repo-ref/'+k,v)
        self.opener.return_value.open.return_value = io.BytesIO(raw.getvalue())
        response = self.client.post('/api/github-import',params=self.params,headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.item = response.json()
        self.src = Path(self.item['path'])/'warehouse/slots.py'

    def run_action(self, action, accept=lambda i:True, handle=None):
        self.reviews = []
        with self.client.websocket_connect('ws://127.0.0.1:8765/import-agent',headers={'Origin':ORIGIN}) as ws:
            ws.send_json(dict(token='session',workspace=handle or self.item['workspace'],action=action,select=0))
            for _ in range(40):
                frame = ws.receive_json()
                if 'result' in frame or 'error' in frame:
                    return frame
                if 'ticket' in frame:
                    self.reviews.append(frame['review'])
                    ws.send_json({'approve':frame['ticket'] if accept(len(self.reviews)) else 'replayed'})
        self.fail('No final frame')

    def test_approved_and_restore(self):
        self.load()
        self.assertEqual(self.item['report']['mode'],'single')
        out = self.run_action('repair')['result']
        self.assertTrue(out['applied'],out)
        self.assertEqual(len(self.reviews),4)
        self.assertEqual(self.worker.call_count,4)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(out['receipt']['proof'],'MATCH')
        self.assertIn('total - used',self.src.read_text())
        self.assertEqual(list(self.active.iterdir()),[])
        reverted = self.run_action('restore')['result']
        self.assertEqual((Path(reverted['path'])/'warehouse/slots.py').read_bytes(),demo.SOURCE.encode())
        self.assertIn('total - used',self.src.read_text())

    def test_cancel_paid(self):
        self.load()
        self.assertEqual(self.run_action('repair',lambda i:i<2)['result']['status'],'CANCELLED')
        self.assertFalse(self.calls)
        self.assertEqual(self.src.read_bytes(),demo.SOURCE.encode())

    def test_decline_write(self):
        self.load()
        out = self.run_action('repair',lambda i:i<4)['result']
        self.assertFalse(out['applied'])
        self.assertEqual(self.src.read_bytes(),demo.SOURCE.encode())

    def test_no_cloud(self):
        self.load()
        self.assertEqual(self.run_action('diagnose')['result']['status'],'SUCCESS')
        self.assertFalse(self.calls)
        self.assertEqual(self.worker.call_count,2)

    def test_drift_and_unknown(self):
        self.load()
        self.assertIn('error',self.run_action('repair',handle=str(self.active)))
        self.src.write_bytes(b'raise RuntimeError()')
        self.assertIn('error',self.run_action('repair'))
        self.assertFalse(self.worker.called)

    def test_unsupported_and_plan(self):
        self.load({'setup.py':'raise RuntimeError()\n','sample.py':'def f(): return 4 // 0'})
        self.assertIn('blocked',self.item['report'])
        self.assertTrue(self.item['report']['findings'])
        self.assertIn('error',self.run_action('repair'))
        self.assertIn('plan',self.run_action('plan')['result'])
        self.assertFalse(self.worker.called)

    def test_boundary(self):
        self.assertEqual(self.client.post('/api/github-import',params=self.params).status_code,403)
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect('ws://127.0.0.1:8765/import-agent',headers={'Origin':'https://example.org'}):
                pass
        with self.client.websocket_connect('ws://127.0.0.1:8765/import-agent',headers={'Origin':ORIGIN}) as ws:
            ws.send_json(dict(token='wrong',workspace='x',action='repair',select=0))
            with self.assertRaises(WebSocketDisconnect):
                ws.receive_json()
        self.assertFalse(self.worker.called)

    def test_no_pins(self):
        os.environ.pop('CODEGUARD_TESTGUARD_DESCRIPTOR')
        self.load()
        self.assertIn('blocked',self.item['report'])
        self.assertIn('error',self.run_action('repair'))
        self.assertFalse(self.worker.called)

    def test_pair(self):
        self.pair = True
        self.worker.side_effect = pair.worker
        self.load()
        self.assertEqual(self.item['report']['mode'], 'linked')
        out = self.run_action('repair')['result']
        self.assertTrue(out['applied'],out)
        self.assertEqual(self.worker.call_count,6)
        self.assertEqual(len(self.calls),1)

    def test_advice_only(self):
        self.load({'setup.py':'raise RuntimeError()'})
        self.assertIn('error', self.run_action('review', lambda _: False))
        self.assertFalse(self.calls)
        result = self.run_action('review')['result']
        self.assertEqual(result['status'],'UNVERIFIED ADVICE')
        self.assertIn('operator',result['advice'])
        self.assertFalse(self.worker.called)
        self.assertEqual(self.src.read_bytes(),demo.SOURCE.encode())

    def test_auth_runtime(self):
        self.load()
        self.runtime.side_effect = core.Stop('Mismatch')
        self.assertIn('error',self.run_action('repair'))
        self.assertFalse(self.worker.called)
        self.assertFalse(self.calls)

    def test_archive_escape(self):
        raw = io.BytesIO()
        with zipfile.ZipFile(raw,'w') as z:
            z.writestr('repo/../outside.py','pass')
        with self.assertRaises(ValueError):
            github_import.extract(raw.getvalue(),self.active)
        self.assertFalse((self.base/'outside.py').exists())

    def test_partial_scan_cannot_execute(self):
        self.load({'hidden/config.py':'def f(): return 1'})
        self.assertTrue(self.item['report']['partial'])
        self.assertNotIn('mode',self.item['report'])
        self.assertIn('error',self.run_action('repair'))
        self.assertFalse(self.worker.called)

    def test_private_snippet(self):
        self.assertFalse(list(core.snippets({'app.py':b'def f(): return "password"'})))

    def test_no_automatic_approval(self):
        self.load()
        self.assertEqual(self.run_action('repair',lambda _:False)['result']['status'],'CANCELLED')
        self.assertFalse(self.worker.called)
        self.assertFalse(self.calls)

    def test_archive_diagnostic(self):
        self.params['commit'] = 'c'*40
        response = self.client.post('/api/github-import',params=self.params,headers=self.headers)
        self.assertEqual(response.status_code,400)
        self.assertIn('Branch changed',response.json()['error'])
        self.assertFalse(self.opener.called)

    def test_static_subset(self):
        import base64
        source = b'def f(): return 3 // 0'
        entries = [dict(path=f'exercises/a{i}.py',sha='b'*40,size=len(source),type='blob',mode='100644')
                   for i in range(10)]
        data = dict(repository='sample/repo',commit=self.commit,entries=entries)
        blob = dict(sha='b'*40,encoding='base64',content=base64.b64encode(source).decode())
        with patch.object(github_import,'preview',return_value=data), patch(
                'dashboard.github_preview.api',return_value=blob) as api:
            response = self.client.post('/api/github-import',
                params=dict(self.params,sample_only='true',folder='exercises'), headers=self.headers)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(api.call_count,8)
            self.assertEqual(len(response.json()['findings']),8)
            self.assertNotIn('workspace',response.json())
        self.assertFalse(self.worker.called)
        self.assertFalse(self.opener.called)

    def test_private_error(self):
        self.assertNotIn('secret-value',github_import.failure(ValueError('secret-value')))
        self.assertIn('filename',github_import.failure(ValueError('Unsupported path')))

    def test_source_view(self):
        from dashboard import python_view as view
        raw = b'def value(): return 8 // 0'
        entry = dict(type='blob', mode='100644', path='exercises/one.py', size=len(raw),
                     sha=view.sha1(b'blob %d\0' % len(raw)+raw, usedforsecurity=False).hexdigest())
        entries = [entry, dict(entry,path='other/skipped.py'), dict(entry,path='exercises/../x.py'),
                   dict(entry,path='exercises/link.py',mode='120000'),dict(entry,path='exercises/movie.png',size=30000000)]
        meta = dict(repository='sample/repo',commit=self.commit,entries=entries,truncated=False)
        with patch.object(view,'preview',return_value=meta),patch.object(view,'build_opener') as op:
            op.return_value.open.return_value=io.BytesIO(raw)
            response=self.client.post('/api/github-import',params=dict(self.params,python_only=True,folder='exercises'),headers=self.headers)
            self.assertEqual(response.status_code,200,response.text)
            self.item=response.json()
            self.assertEqual(op.call_count,1)
            self.assertIn('raw.githubusercontent.com',op.return_value.open.call_args.args[0].full_url)
        report=self.item['report']
        self.assertEqual(report['coverage']['verified'],1)
        self.assertEqual(report['coverage']['excluded'],2)
        self.assertTrue(report['findings'])
        self.assertNotIn('mode',report)
        for action in ['repair','diagnose','restore']:
            self.assertIn('error',self.run_action(action))
        self.assertFalse(self.worker.called)
        self.assertFalse(self.calls)

    def test_blob_drift(self):
        from dashboard import python_view as view
        with patch.object(view,'build_opener') as op:
            op.return_value.open.return_value=io.BytesIO(b'1234')
            self.assertIsNone(view.fetch('owner/repo',self.commit,
                dict(path='file.py',size=4,sha='1'*40),view.monotonic()+1))

    def test_multistack_candidate_approval(self):
        import json
        from hashlib import sha256
        self.load({'src/app.py':'def valid(x):\n    assert (x, "invalid")\n'})
        report=self.item['report']['multi']
        rows=report['findings']
        index=next(i for i,x in enumerate(rows) if x['rule']=='PY003')
        original=Path(self.item['path'])/'src/app.py'
        before=original.read_bytes()
        def action(approve):
            with self.client.websocket_connect('ws://127.0.0.1:8765/import-agent',headers={'Origin':ORIGIN}) as ws:
                ws.send_json(dict(token='session',workspace=self.item['workspace'],action='candidate',select=index))
                frame=ws.receive_json()
                self.assertIn('ticket',frame)
                self.assertIn('Original import stays unchanged',frame['review'])
                ws.send_json({'approve':frame['ticket']} if approve else {'decline':True})
                while True:
                    frame=ws.receive_json()
                    if 'result' in frame or 'error' in frame:
                        return frame
        self.assertIn('error',action(False))
        self.assertEqual(original.read_bytes(),before)
        out=action(True)['result']
        candidate=out['candidate']
        candidate_file=Path(candidate['path'])/'src/app.py'
        self.assertIn(b'assert x, "invalid"',candidate_file.read_bytes())
        self.assertEqual(original.read_bytes(),before)
        self.assertEqual(sha256(candidate_file.read_bytes()).hexdigest(),candidate['candidate_sha256'])
        self.assertEqual(json.loads(Path(candidate['receipt_path']).read_text()),candidate)
        self.assertEqual(candidate['runtime'],'NOT RUN')
        self.assertFalse(self.worker.called)
        self.assertFalse(self.calls)

    def test_candidate_only_for_server_selected_eligible_finding(self):
        self.load({'src/sample.py':'def f(): return 4 // 0'})
        with self.client.websocket_connect('ws://127.0.0.1:8765/import-agent',headers={'Origin':ORIGIN}) as ws:
            ws.send_json(dict(token='session',workspace=self.item['workspace'],action='candidate',select=99999))
            self.assertIn('error',ws.receive_json())
        self.assertFalse(self.worker.called)

    def test_multistack_read_only_projection(self):
        from dashboard import python_view as view
        try:
            import tree_sitter_javascript
        except ImportError:
            self.skipTest('JS parser unavailable')
        raw=b'function f(x){return typeof x === "undefiend";}'
        entry=dict(type='blob',mode='100644',path='src/app.js',size=len(raw),
                   sha=view.sha1(b'blob %d\0'%len(raw)+raw,usedforsecurity=False).hexdigest())
        with patch.object(view,'preview',return_value=dict(repository='sample/repo',commit=self.commit,entries=[entry],truncated=False)),patch.object(view,'build_opener') as op:
            op.return_value.open.return_value=io.BytesIO(raw)
            response=self.client.post('/api/github-import',params=dict(self.params,multi_only='true'),headers=self.headers)
        self.assertEqual(response.status_code,200,response.text)
        self.item=response.json()
        report=self.item['report']['multi']
        self.assertTrue(report['partial'])
        self.assertEqual(report['findings'][0]['rule'],'JS001')
        self.assertFalse(report['findings'][0]['eligible'])
        self.assertIn('error',self.run_action('candidate'))
        self.assertFalse(self.worker.called)
