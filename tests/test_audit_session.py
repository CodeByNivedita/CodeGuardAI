"""Regression: one task must not block every later task.

run_task opens an audit session for the paid AI request. The history
database holds a unique index over active sessions per project, so a
session left in CREATED makes every later start_session fail, which the
dashboard reported as "Local audit history could not be opened" with a
misleading hint about folder permissions.
"""
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from codeguard.storage import HistoryStore
from dashboard import task_agent as t


def _guard():
    g = Mock()
    g.repository_task.return_value = (
        {'summary': 'Proposed change',
         'edits': [{'path': 'calc.py', 'old': 'return a - b', 'new': 'return a + b'}]},
        None)
    return g


@pytest.fixture
def controller(tmp_path):
    project = tmp_path / 'project'
    project.mkdir()
    (project / 'calc.py').write_text('def add(a, b):\n    return a - b\n')
    store = HistoryStore(project, directory=tmp_path / 'private')
    return SimpleNamespace(root=project, store=store)


def _run(controller):
    return t.run_task(controller, None, 'fix', 'calc.py change add', None,
                      _guard(), Mock(return_value=True), Mock())


def test_consecutive_tasks_each_open_an_audit_session(controller):
    folders = []
    try:
        for _ in range(3):
            result = _run(controller)
            folders.append(result['folder'])
            assert result['status'].startswith('CANDIDATE STAGED')
    finally:
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)
    assert len(controller.store.list_sessions()) == 3
    assert controller.store.list_sessions(status='CREATED') == []


def test_stale_session_from_a_crashed_task_is_recovered(controller):
    store = controller.store
    store.migrate()
    stale = store.start_session()
    result = _run(controller)
    try:
        assert result['status'].startswith('CANDIDATE STAGED')
    finally:
        shutil.rmtree(result['folder'], ignore_errors=True)
    assert store.get_session(stale).status == 'INTERRUPTED'
    assert store.list_sessions(status='CREATED') == []


def test_failed_task_still_closes_its_session(controller):
    g = _guard()
    g.repository_task.return_value = (None, 'unavailable')
    with pytest.raises(t.TaskError):
        t.run_task(controller, None, 'fix', 'calc.py change add', None, g,
                   Mock(return_value=True), Mock())
    assert controller.store.list_sessions(status='CREATED') == []
    result = _run(controller)
    try:
        assert result['status'].startswith('CANDIDATE STAGED')
    finally:
        shutil.rmtree(result['folder'], ignore_errors=True)
