"""Reviewed disposable Python projects only. The worker runs inside Docker."""
from hashlib import sha256
import json
import re
import subprocess
from uuid import uuid4

from codeguard.execution.sandbox import docker_call

NODE = re.compile(r"(?:[A-Za-z_]\w*/)*test_\w+\.py::test_\w+", re.ASCII)
WORKER = r"""
import base64, json, os, sys, tempfile
from pathlib import Path
out = os.dup(1)
os.set_inheritable(out, False)
os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
os.dup2(1, 2)
import pytest
files, checks, line = json.load(sys.stdin)
discovering = isinstance(line, list)
root = Path(tempfile.mkdtemp(dir='/tmp'))
os.chdir(root)
for name, data in files:
    path = Path(name)
    if path.is_absolute() or '..' in path.parts or path.suffix != '.py':
        sys.exit(3)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(base64.b64decode(data, validate=True))
sys.path.append(str(root))
Path('pytest.ini').write_text('[pytest]')
states = {}
errors = []
collected = []
class Reports:
    def pytest_collectreport(self, report):
        if not report.passed:
            errors.append('COLLECTION' if report.failed else 'SKIPPED')
    def pytest_collection_finish(self, session):
        collected.extend(item.nodeid for item in session.items)
    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_runtest_makereport(self, item, call):
        report = (yield).get_result()
        node = item.nodeid
        phases = states.setdefault(node, {})
        if call.when in phases:
            errors.append('INVALID')
        result = 'PASS'
        if report.skipped or hasattr(report, 'wasxfail') or item.get_closest_marker('xfail'):
            result = 'SKIPPED'
        elif report.failed:
            result = 'ERROR' if call.when != 'call' else 'OTHER'
            if result == 'OTHER' and node in checks and call.excinfo and (discovering or node == checks[0]):
                location = line[checks.index(node)] if discovering else line
                exc = call.excinfo
                frame = exc.traceback[-1]
                if (exc.type is AssertionError and frame.lineno + 1 == location
                        and Path(frame.path).resolve() == root / node.split('::')[0]):
                    result = 'ASSERT' if discovering else 'EXPECTED'
        phases[call.when] = result
rc = int(pytest.main(['-c','pytest.ini','--rootdir=.', '--noconftest',
    '-p','no:cacheprovider','--assert=plain','--capture=no','-q','.'], plugins=[Reports()]))
results = []
for node in checks:
    phases = states.get(node, {})
    values = phases.values()
    if 'ERROR' in values:
        results.append('ERROR')
    elif 'SKIPPED' in values:
        results.append('SKIPPED')
    elif set(phases) == {'setup','call','teardown'}:
        results.append(phases['call'])
    else:
        results.append('MISSING')
scope = 'MATCH' if sorted(collected) == sorted(checks) and set(states) == set(checks) else 'MISMATCH'
if not collected and rc == 5:
    scope = 'EMPTY'
for issue in ('SKIPPED','COLLECTION','INVALID'):
    if issue in errors:
        scope = issue
os.write(out, json.dumps([rc,scope,results,pytest.__version__,sys.version.split()[0]]).encode())
"""
RUNNER = sha256(WORKER.encode()).hexdigest()


def decode(raw, size, discovery=False):
    if len(raw) > 2048:
        raise ValueError
    rc, scope, rows, pytest_version, python_version = json.loads(raw)
    if (type(rc) is not int or rc not in range(6) or type(rows) is not list
            or len(rows) != size or 'EXPECTED' in rows[1:]
            or (discovery and 'EXPECTED' in rows)
            or any(x not in ('PASS','OTHER','EXPECTED','ERROR','MISSING','SKIPPED')
                   and not (discovery and x == 'ASSERT') for x in rows)
            or not all(re.fullmatch(r'[0-9]+(?:\.[0-9]+){1,3}', v)
                       for v in (pytest_version, python_version))):
        raise ValueError
    status = 'INCONCLUSIVE'
    if rc == 2 and scope != 'COLLECTION':
        status = 'INTERRUPTED'
    elif rc in (0, 1, 2, 5):
        if scope in ('COLLECTION','EMPTY','SKIPPED','MISMATCH'):
            status = scope
        elif scope == 'MATCH' and 'MISSING' not in rows:
            if 'ERROR' in rows:
                status = 'SETUP_OR_TEARDOWN_ERROR'
            elif 'SKIPPED' in rows:
                status = 'SKIPPED'
            elif rc == 1 and 'OTHER' in rows:
                status = 'UNRELATED_FAILURE'
            elif discovery and rc == 1 and size >= 2 and rows.count('ASSERT') == 1 and rows.count('PASS') == size - 1:
                status = 'LOCATED'
            elif (discovery == 'pair' and rc == 1 and size >= 4
                  and rows.count('ASSERT') == 2 and rows.count('PASS') == size - 2):
                status = 'PAIR_LOCATED'
            elif rc == 1 and rows[0] == 'EXPECTED':
                status = 'REPRODUCED'
            elif rc == 0 and set(rows) == {'PASS'}:
                status = 'PASSED'
    return dict(status=status, results=rows, counts={x: rows.count(x) for x in sorted(set(rows))},
                pytest=pytest_version, python=python_version, exit=rc)


def execute(payload, image, size, *, discovery=False):
    def run(call):
        name = 'codeguard-test-' + uuid4().hex
        args = ['run','--name',name,'--pull=never','--interactive','--network=none',
                '--read-only','--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777',
                '--user=65534:65534','--cap-drop=ALL','--security-opt=no-new-privileges',
                '--memory=256m','--memory-swap=256m','--cpus=0.5','--pids-limit=32',
                '--log-driver=none','--env=PYTEST_DISABLE_PLUGIN_AUTOLOAD=1',
                '--env=PYTEST_ADDOPTS=', '--env=PYTEST_PLUGINS=', '--env=TZ=UTC',
                '--entrypoint=/usr/local/bin/python',image,'-I','-B','-c',WORKER]
        result = dict(status='INCONCLUSIVE')
        cleaned = False
        try:
            proc = call(args, payload, timeout=30)
            if proc.returncode == 0:
                result = decode(proc.stdout, size, discovery)
        except subprocess.TimeoutExpired:
            result = dict(status='TIMEOUT')
        except KeyboardInterrupt:
            result = dict(status='INTERRUPTED')
        except (OSError, ValueError, TypeError, RecursionError):
            pass
        finally:
            try:
                cleaned = call(['rm','--force',name]).returncode == 0
            except (OSError, subprocess.TimeoutExpired, KeyboardInterrupt):
                pass
        if not cleaned:
            return dict(status='INCONCLUSIVE', cleanup_unknown=name, prior=result['status'])
        return result

    result = docker_call(run)
    return result if isinstance(result, dict) else dict(status='INCONCLUSIVE')
