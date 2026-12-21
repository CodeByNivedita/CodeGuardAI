"""Every feature must still work on the second run, and on the tenth.

The bugs these cover all had the same shape: something is created once,
consumed once and never refilled, so the dashboard works briefly after a
restart and then refuses everything. Each test here fails without its fix.
"""
import json
import shutil
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from codeguard.core.orchestrator import Orchestrator
from codeguard.llm import Settings
from codeguard.modules.command_guard import CommandGuard
from dashboard import task_agent as t

READ_TASKS = ('analyse', 'security')
WRITE_TASKS = ('fix', 'feature', 'refactor', 'tests')

EDITS = {
    'fix': [{'path': 'calc.py', 'old': 'return a - b', 'new': 'return a + b'}],
    'feature': [{'path': 'calc.py', 'old': 'def add(a, b):',
                 'new': 'def double(a):\n    return a * 2\n\n\ndef add(a, b):'}],
    'refactor': [{'path': 'calc.py', 'old': 'def add(a, b):\n    return a - b',
                  'new': 'def add(a, b):\n    """Add two numbers."""\n    return a - b'}],
    'tests': [{'path': 'tests/test_calc.py', 'old': '',
               'new': 'from calc import add\n\n\ndef test_add():\n    assert add(2, 1) == 3\n'}],
}
PROMPTS = {'fix': 'calc.py add returns the wrong value',
           'feature': 'add a double helper to calc.py',
           'refactor': 'document add in calc.py',
           'tests': 'add tests for calc.py add',
           'analyse': '', 'security': ''}


def reply(edits, body=b''):
    """A provider reply with usage in proportion to the request, as a real one
    would be: a prompt is never more tokens than it is bytes."""
    inputs = max(1, len(body) // 4)
    outputs = 300
    return json.dumps({
        'choices': [{'finish_reason': 'stop',
                     'message': {'role': 'assistant',
                                 'content': json.dumps({'summary': 'change', 'edits': edits})}}],
        'usage': {'prompt_tokens': inputs, 'completion_tokens': outputs,
                  'total_tokens': inputs + outputs},
    }).encode()


@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'calc.py').write_text('def add(a, b):\n    return a - b\n')
    (root / 'risk.py').write_text('def evaluate(x):\n    return eval(x)\n')
    return root


@pytest.fixture
def session(project, tmp_path):
    queue = []

    def send(settings, body, deadline):
        return reply(queue.pop(0), body)

    cfg = Settings(model='test', cloud=True, max_calls=10,
                   input_rate=1000000, output_rate=2000000)
    guard = CommandGuard(cfg, send=send)
    controller = Orchestrator(project, directory=tmp_path / 'audit')
    return SimpleNamespace(controller=controller, guard=guard, queue=queue)


def run(session, task, item=None):
    if task in EDITS:
        session.queue.append(list(EDITS[task]))
    return t.run_task(session.controller, item, task, PROMPTS[task], None,
                      session.guard, Mock(return_value=True), lambda *a: None)


@pytest.mark.parametrize('task', WRITE_TASKS + READ_TASKS)
def test_feature_survives_repeated_runs(session, task):
    """Three runs of the same feature, one after another, with no restart."""
    folders = []
    try:
        for attempt in range(3):
            result = run(session, task)
            if result.get('folder'):
                folders.append(result['folder'])
            assert 'STATIC' in result['status'] or 'CANDIDATE' in result['status'], (
                'run %d of %s returned %s' % (attempt + 1, task, result['status']))
    finally:
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)
    if task in EDITS:            # read-only tasks never open an audit session
        assert session.controller.store.list_sessions(status='CREATED') == []


def test_every_feature_in_one_server_run(session):
    """All six features back to back, sharing one guard and one store."""
    folders = []
    try:
        for task in WRITE_TASKS + READ_TASKS:
            result = run(session, task)
            if result.get('folder'):
                folders.append(result['folder'])
            assert 'STATIC' in result['status'] or 'CANDIDATE' in result['status'], (
                '%s returned %s' % (task, result['status']))
    finally:
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)


def test_a_task_that_fails_does_not_block_the_next_one(session):
    """A provider failure must not wedge the audit session or the budget."""
    session.guard._planner._send = Mock(side_effect=ConnectionError('provider down'))
    with pytest.raises(t.TaskError):
        run(session, 'fix')
    session.queue.clear()

    session.guard._planner._send = lambda s, b, d: reply(EDITS['fix'], b)
    result = run(session, 'fix')
    try:
        assert 'CANDIDATE' in result['status']
    finally:
        shutil.rmtree(result['folder'], ignore_errors=True)


# ----------------------------------------------------- imported sessions

def test_a_session_in_steady_use_does_not_expire():
    """The window is idle time. It used to run from the import, so a session
    being worked on died exactly one hour in with "Import expired"."""
    item = SimpleNamespace(created=monotonic())
    for _ in range(6):                      # three hours, used every half hour
        item.created -= 1800
        if getattr(item, 'used', None):
            item.used -= 1800
        assert t.session_is_live(item), 'an actively used session expired'


def test_an_abandoned_session_still_expires():
    item = SimpleNamespace(created=monotonic() - t.IMPORT_IDLE_SECONDS - 1)
    assert not t.session_is_live(item)
    assert not t.session_is_live(None)


# ------------------------------------------------- split files stay editable

def _packet(rows):
    return [{'path': p, 'line': n, 'source': s} for p, n, s in rows]


def test_anchor_from_an_earlier_chunk_of_a_split_file_is_accepted():
    """Retrieval shares a large file as several rows. An anchor taken from any
    of them is legitimate; only the last row used to be remembered."""
    head = 'def first(a):\n    return a\n'
    tail = 'def second(b):\n    return b\n'
    files = {'big.py': (head + '\n' * 40 + tail).encode()}
    packet = _packet([('big.py', 1, head.rstrip('\n')),
                      ('big.py', 43, tail.rstrip('\n'))])
    proposal = {'summary': 'use the first helper',
                'edits': [{'path': 'big.py', 'old': 'def first(a):',
                           'new': 'def first(a):\n    """Return a."""'}]}

    summary, changes = t.validate_changes('fix', files, packet, proposal)

    assert summary == 'use the first helper'
    assert b'Return a.' in changes['big.py'][1]


def test_numbered_edit_resolves_against_the_matching_chunk():
    head = 'def first(a):\n    return a\n'
    tail = 'def second(b):\n    return b\n'
    files = {'big.py': (head + '\n' * 40 + tail).encode()}
    packet = _packet([('big.py', 1, head.rstrip('\n')),
                      ('big.py', 43, tail.rstrip('\n'))])
    proposal = {'summary': 'rename the second helper',
                'edits': [{'path': 'big.py', 'start_line': 43, 'end_line': 43,
                           'new': 'def renamed(b):'}]}

    _, changes = t.validate_changes('fix', files, packet, proposal)

    assert b'def renamed(b):' in changes['big.py'][1]
    assert b'def first(a):' in changes['big.py'][1]


def test_a_line_outside_every_chunk_is_still_refused():
    files = {'big.py': b'def first(a):\n    return a\n'}
    packet = _packet([('big.py', 1, 'def first(a):\n    return a')])
    proposal = {'summary': 'guess', 'edits': [{'path': 'big.py', 'start_line': 900,
                                               'end_line': 901, 'new': 'x = 1'}]}
    with pytest.raises(t.TaskError, match='outside displayed source range'):
        t.validate_changes('fix', files, packet, proposal)


# ------------------------------------------- a repeated anchor is placeable

def test_an_anchor_that_repeats_in_the_file_is_placed_by_its_window():
    """A helper whose signature appears twice is ordinary. The model only sees
    one window of it, so the window decides which occurrence it meant."""
    body = ('class A:\n    def _get(self, key):\n        return 1\n\n\n'
            'class B:\n    def _get(self, key):\n        return 2\n')
    files = {'dup.py': body.encode()}
    packet = _packet([('dup.py', 6, 'class B:\n    def _get(self, key):\n        return 2')])
    proposal = {'summary': 'document B._get',
                'edits': [{'path': 'dup.py', 'old': '    def _get(self, key):',
                           'new': '    # second copy\n    def _get(self, key):'}]}

    _, changes = t.validate_changes('fix', files, packet, proposal)

    after = changes['dup.py'][1].decode()
    assert after.index('# second copy') > after.index('class B:'), 'edited the wrong copy'
    assert after.count('# second copy') == 1


def test_an_anchor_repeated_inside_one_window_is_still_refused():
    body = 'def f():\n    x = 1\n    x = 1\n'
    files = {'dup.py': body.encode()}
    packet = _packet([('dup.py', 1, body.rstrip('\n'))])
    proposal = {'summary': 'ambiguous', 'edits': [{'path': 'dup.py', 'old': '    x = 1',
                                                   'new': '    x = 2'}]}
    with pytest.raises(t.TaskError, match='ambiguous'):
        t.validate_changes('fix', files, packet, proposal)


def test_two_edits_to_one_file_both_land():
    """A real fix often touches a constant near the top of a file and the
    logic that uses it further down - two honest hunks, one file. The
    validator used to reject the second as a 'duplicate edit path' and
    block the whole proposal; both must now survive, in one diff."""
    body = 'SEP = "-"\n\n\ndef slug(text):\n    return text.replace(" ", SEP)\n'
    files = {'core.py': body.encode()}
    packet = _packet([('core.py', 1, body.rstrip('\n'))])
    proposal = {'summary': 'fix separator handling',
                'edits': [{'path': 'core.py', 'old': 'SEP = "-"', 'new': 'SEP = "_"'},
                          {'path': 'core.py', 'old': 'return text.replace(" ", SEP)',
                           'new': 'return text.replace(" ", SEP).strip(SEP)'}]}

    _, changes = t.validate_changes('fix', files, packet, proposal)

    before, after = changes['core.py']
    assert before == files['core.py'], 'the diff must still show the true original'
    after_text = after.decode()
    assert 'SEP = "_"' in after_text
    assert '.strip(SEP)' in after_text


def test_a_second_edit_to_a_brand_new_path_is_refused():
    """Two edits proposing to create the same new file is a contradiction,
    not a legitimate two-hunk patch, so it is still refused."""
    proposal = {'summary': 'two creations', 'edits': [
        {'path': 'new.py', 'old': '', 'new': 'A = 1\n'},
        {'path': 'new.py', 'old': '', 'new': 'B = 2\n'},
    ]}
    with pytest.raises(t.TaskError, match='protected|exists'):
        t.validate_changes('feature', {}, [], proposal, occupied=set())


# --------------------------------------- a change task always gets a source

def _index(files):
    from codeguard.intelligence import index_sources_cached
    return index_sources_cached(files)[0]


@pytest.mark.parametrize('task', ['fix', 'feature', 'refactor'])
def test_a_change_task_is_never_shown_only_tests(task):
    """Tests are protected, so a packet of pure tests cannot produce any
    accepted edit, however good the model is. When an implementation exists
    it must be pulled in even though the tests rank far above it."""
    from codeguard.intelligence import Retriever

    chatter = '\n'.join('    # indentation indentation indentation' for _ in range(12))
    files = {
        'app/engine.py': (b'def fix_indentation(value):\n'
                          b'    return value.expandtabs(4)\n'),
        'tests/samples/alpha.py': ('def sample_alpha():\n%s\n    return 1\n'
                                   % chatter).encode(),
        'tests/samples/beta.py': ('def sample_beta():\n%s\n    return 2\n'
                                  % chatter).encode(),
        'tests/test_samples.py': ('def test_indentation():\n%s\n    assert True\n'
                                  % chatter).encode(),
    }
    packet = Retriever(files, _index(files)).retrieve('indentation', None, task=task)

    assert packet.rows, 'retrieval returned nothing at all'
    shared = [row['path'] for row in packet.rows]
    assert any(not row['is_test'] for row in packet.rows), (
        'only test files were shared for %s: %s' % (task, shared))


def test_a_commit_with_no_editable_source_says_so():
    """When there really is nothing to edit, the packet explains it rather
    than leaving the model to fail without a reason."""
    from codeguard.intelligence import Retriever

    files = {'tests/test_only.py': b'def test_indentation():\n    assert True\n'}
    packet = Retriever(files, _index(files)).retrieve('indentation', None, task='fix')

    assert all(row['is_test'] for row in packet.rows)
    assert 'NO_EDITABLE_SOURCE' in [gap.code for gap in packet.gaps]
