"""Regression: per-task limits must not be spent once for the whole server run.

The dashboard builds one CommandGuard when the server starts and reuses it for
every task. Settings bound ONE approved task (calls, tokens, spend, wall
clock), so unless the window is refilled per approved task, the second task of
a server run - or any task started more than session_seconds after launch -
is refused as budget_exhausted before a request is ever sent.
"""
import json
from time import monotonic
from unittest.mock import Mock

import pytest

from codeguard.llm import Planner, Settings
from codeguard.modules.command_guard import CommandGuard


def config(**changes):
    return Settings(**dict(dict(model='test', cloud=True, input_rate=1000000,
                                output_rate=2000000), **changes))


def reply(payload=None):
    content = json.dumps(payload or {'summary': 'fix', 'edits': []})
    return json.dumps(dict(
        choices=[dict(message=dict(role='assistant', content=content),
                      finish_reason='stop')],
        usage=dict(prompt_tokens=30, completion_tokens=5, total_tokens=35))).encode()


def packet():
    return {'task': 'fix', 'prompt': 'x' * 2000, 'sources': []}


def test_second_task_is_not_refused_as_budget_exhausted():
    send = Mock(return_value=reply())
    guard = CommandGuard(config(), send=send)
    audit = (Mock(), 'a' * 32)

    guard.begin_task()
    first, error = guard.repository_task(packet(), audit=audit)
    assert error is None and first['summary'] == 'fix'

    guard.begin_task()
    second, error = guard.repository_task(packet(), audit=audit)
    assert error is None, 'second approved task was refused: %s' % error
    assert second['summary'] == 'fix'
    assert send.call_count == 2


def test_task_started_after_the_session_window_still_runs():
    send = Mock(return_value=reply())
    guard = CommandGuard(config(session_seconds=1), send=send)
    audit = (Mock(), 'a' * 32)

    # The server has been up longer than one budget window.
    guard._planner._end = monotonic() - 1
    _, error = guard.repository_task(packet(), audit=audit)
    assert error == 'budget_exhausted', 'expected the stale window to refuse'

    guard.begin_task()
    result, error = guard.repository_task(packet(), audit=audit)
    assert error is None, 'approved task still blocked by the stale window'
    assert result['summary'] == 'fix'


def test_a_failed_call_does_not_latch_the_guard_shut():
    send = Mock(side_effect=[ConnectionError('provider down'), reply()])
    guard = CommandGuard(config(), send=send)
    audit = (Mock(), 'a' * 32)

    guard.begin_task()
    _, error = guard.repository_task(packet(), audit=audit)
    assert error.split(':', 1)[0] == 'unavailable'
    assert 'provider down' in error, 'the real cause must reach the caller'

    guard.begin_task()
    result, error = guard.repository_task(packet(), audit=audit)
    assert error is None, 'guard stayed closed after one failed call: %s' % error
    assert result['summary'] == 'fix'


def test_begin_task_refills_every_limit():
    planner = Planner(config(), send=Mock(return_value=reply()))
    planner._calls, planner._tokens, planner._cost = 99, 10**9, 10**9
    planner._closed = True
    planner._end = monotonic() - 1

    planner.begin_task()

    assert (planner._calls, planner._tokens, planner._cost) == (0, 0, 0)
    assert planner._closed is False
    assert planner._end > monotonic()


def test_provider_http_status_reaches_the_caller():
    """401 vs 404 vs 429 must not all read as a bare 'unavailable'."""
    from http.client import HTTPSConnection
    from unittest.mock import patch
    from codeguard.llm import provider

    class Response:
        status = 401
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b''

    conn = Mock()
    conn.getresponse.return_value = Response()
    with patch.dict('os.environ', {'CODEGUARD_LLM_API_KEY': 'sk-test'}), \
         patch.object(provider, 'HTTPSConnection', Mock(return_value=conn)):
        guard = CommandGuard(config(), send=provider.complete)
        guard.begin_task()
        _, error = guard.repository_task(packet(), audit=(Mock(), 'a' * 32))

    assert error.split(':', 1)[0] == 'unavailable'
    assert '401' in error, 'the HTTP status must reach the caller: %s' % error


def test_missing_api_key_says_so():
    from unittest.mock import patch
    from codeguard.llm import provider

    with patch.dict('os.environ', {}, clear=True):
        guard = CommandGuard(config(), send=provider.complete)
        guard.begin_task()
        _, error = guard.repository_task(packet(), audit=(Mock(), 'a' * 32))

    assert 'CODEGUARD_LLM_API_KEY' in error, error


def test_a_full_size_request_still_leaves_room_for_the_retry():
    """One task may propose up to three times; a near-limit payload must not
    spend the whole token allowance on its first request."""
    def send(settings, body, deadline):
        inputs = max(1, len(body) // 4)      # a prompt is never more tokens than bytes
        return json.dumps(dict(
            choices=[dict(message=dict(role='assistant',
                                       content=json.dumps({'summary': 's', 'edits': []})),
                          finish_reason='stop')],
            usage=dict(prompt_tokens=inputs, completion_tokens=300,
                       total_tokens=inputs + 300))).encode()

    big = {'task': 'fix', 'prompt': 'x' * 400,
           'sources': [{'path': 'a.py', 'source': 'y' * 8600}]}
    assert 8000 < len(json.dumps(big)) <= 9500, 'payload should sit near the limit'

    guard = CommandGuard(config(), send=send)
    guard.begin_task()
    for attempt in (1, 2, 3):
        _, error = guard.repository_task(big, audit=(Mock(), 'a' * 32))
        assert error is None, 'attempt %d of one task was refused: %s' % (attempt, error)
