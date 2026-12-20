import json
from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
from codeguard.modules.command_guard import CommandGuard
from codeguard.llm import Settings
from codeguard.core.orchestrator import Orchestrator
from dashboard.import_agent import review_only


class ReviewDiagnostics(TestCase):
    def run_case(self, response, expected):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/'project').mkdir()
            controller = Orchestrator(root/'project',directory=root/'audit')
            controller.store.migrate()
            calls = []
            def send(cfg,body,deadline):
                calls.append(body)
                return json.dumps(response).encode()
            guard = CommandGuard(Settings(model='offline',cloud=True,input_rate=1,output_rate=1),send=send)
            data = review_only(controller,guard,'def inc(x): return x+1',lambda _:True,lambda:None)
            self.assertEqual(len(calls),1)
            self.assertIn(expected,data['reason'])
            self.assertNotIn('hidden-marker',str(data))
            self.assertFalse(data['advice'])
            self.assertEqual(data['status'],'INCONCLUSIVE')
            if 'usage' in response:
                self.assertIn('10 input, 5 output',data['reason'])

    def test_categories(self):
        for finish,content,extra,expected in [
            ('length','hidden-marker',{},'Output limit'),
            ('stop','hidden-marker password',{},'privacy'),
            ('stop','',{},'empty'),
            ('stop','hidden-marker',{'refusal':'declined'},'declined'),
            ('stop','hidden-marker',{'extra':True},'format'),
            ('content_filter','hidden-marker',{},'filtered')]:
            with self.subTest(expected=expected):
                self.run_case(dict(choices=[dict(finish_reason=finish,message=dict(
                    role='assistant',content=content,**extra))],usage=dict(prompt_tokens=10,
                    completion_tokens=5,total_tokens=15)),expected)

    def test_missing_usage(self):
        self.run_case({},'usage data')
