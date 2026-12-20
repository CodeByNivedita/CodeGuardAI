"""Manual integration check. Run from repository root with python -m scripts.testguard_demo."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys

from codeguard.core.orchestrator import Orchestrator
from codeguard.modules.testguard import baseline


def approve(preview):
    print(preview)
    return sys.stdin.isatty() and input('Execute this fixture? Type YES: ') == 'YES'


def main():
    bug = 'def test_bug():\n    assert 1 == 2\n'
    extra = 'def test_other():\n    assert False\n'
    cases = [
        ('REPRODUCED', bug),
        ('PASSED', bug.replace('1 == 2','1 == 1')),
        ('UNRELATED_FAILURE', bug + extra),
        ('UNRELATED_FAILURE', 'def test_bug():\n    pass\n    assert False\n'),
        ('SETUP_OR_TEARDOWN_ERROR','def test_bug(missing_fixture):\n    pass\n'),
        ('COLLECTION','def broken(:\n'),
        ('SKIPPED','def test_bug():\n    import pytest\n    pytest.skip()\n'),
        ('EMPTY','pass\n'),
    ]
    with TemporaryDirectory() as temp:
        root = Path(temp) / 'project'
        root.mkdir()
        agent = Orchestrator(root, directory=root.parent / 'audit')
        path = root / 'test_demo.py'
        for label, source in cases:
            print(label, source, sep='\n')
            path.write_bytes(source.encode())
            protect = 'test_demo.py::test_other' if source.endswith(extra) else ''
            result = baseline(agent, 'test_demo.py::test_bug', 2, protect, confirm=approve)
            print(result.status, result.reason)
            if list(root.iterdir()) != [path] or path.read_bytes() != source.encode():
                raise SystemExit('Disposable project changed.')
            if result.reason != label:
                if result.stdout:
                    print(json.loads(result.stdout).get('cleanup_unknown', ''))
                raise SystemExit('Stopped. Expected ' + label)
        print('All eight live cases passed. Disposable source unchanged.')


if __name__ == '__main__':
    main()
