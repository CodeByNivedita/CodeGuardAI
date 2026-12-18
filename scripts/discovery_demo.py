"""Disposable real Docker test with deterministic offline OpenAI response."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from codeguard.modules.discovery import discover
from scripts.recovery_demo import SOURCE, TESTS, fixture, offline, fake_response
from scripts.safe_patch_demo import confirm


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    options = parser.parse_args()
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / 'project'
        agent = fixture(root)
        fixed = SOURCE.replace('-', '+')
        planner = offline(lambda *_: fake_response(fixed))
        print('REAL Docker. Simulated OpenAI only, no charge. Temporary files only.')
        print(SOURCE, TESTS, sep='\n')
        outcome = discover(agent, 'Addition ka bug diagnose karo aur verified fix dikhao.',
                           'Hinglish', planner=planner, confirm=confirm,
                           apply=options.apply, progress=print)
        print(outcome.status, outcome.reason, outcome.stdout)
        expected = fixed if options.apply else SOURCE
        if (outcome.status != 'SUCCESS' or (root / 'calc.py').read_bytes() != expected.encode()
                or (root / 'test_calc.py').read_bytes() != TESTS.encode()
                or 'test_calc.py::test_sum' not in outcome.stdout
                or '"line": 4' not in outcome.stdout):
            raise SystemExit('Demo incomplete. Inspect the outcome above.')
        print('APPLICATION VERIFIED' if options.apply else 'PROPOSAL VERIFIED, ORIGINAL UNCHANGED')


if __name__ == '__main__':
    main()
