"""Real TestGuard Docker, deterministic offline model response, disposable files."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from codeguard.core.orchestrator import Orchestrator
from codeguard.llm import Planner, Settings
from codeguard.modules.recovery import recover

SOURCE = 'def add(a, b):\n    return a - b\n'
TESTS = ('from calc import add\n\ndef test_sum():\n    assert add(3, 2) == 5\n'
         '\ndef test_zero():\n    assert add(4, 0) == 4\n')
ARGS = ('calc.py', 'test_calc.py::test_sum', 4, 'test_calc.py::test_zero',
        'Return the sum of the two integers.', 'Hinglish')


def fixture(root):
    root.mkdir()
    (root / 'calc.py').write_bytes(SOURCE.encode())
    (root / 'test_calc.py').write_bytes(TESTS.encode())
    return Orchestrator(root, directory=root.parent / 'audit')


def fake_response(code):
    content = json.dumps(dict(cause='Subtraction ki jagah addition chahiye.', code=code))
    return json.dumps(dict(choices=[dict(finish_reason='stop', message=dict(
        role='assistant', content=content))], usage=dict(prompt_tokens=50, completion_tokens=40,
                                                        total_tokens=90))).encode()


def offline(send):
    return Planner(Settings(model='offline', cloud=True, input_rate=1, output_rate=1), send=send)


def main():
    def confirm(message):
        print('Demo only. OpenAI is simulated, no charge. Docker is REAL.')
        print(message)
        return sys.stdin.isatty() and input('Type YES to approve: ') == 'YES'

    with TemporaryDirectory() as tmp:
        root = Path(tmp) / 'project'
        agent = fixture(root)
        print(SOURCE, TESTS, sep='\n')
        planner = offline(lambda *_: fake_response(SOURCE.replace('-', '+')))
        result = recover(agent, planner, *ARGS, confirm=confirm)
        print(result.status, result.reason, result.stdout)
        if ({p.name: p.read_bytes() for p in root.iterdir()} !=
                {'calc.py': SOURCE.encode(), 'test_calc.py': TESTS.encode()}):
            raise SystemExit('Workspace changed')
        if result.status != 'SUCCESS':
            raise SystemExit('Verification incomplete')
        print('Verified in Docker. Original files unchanged.')


if __name__ == '__main__':
    main()
