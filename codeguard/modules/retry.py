"""Side-effect-free routing. The graph cannot call the planner or patch controller."""
import json
import os
from dataclasses import dataclass
from typing import TypedDict

from codeguard.execution.testguard import decode
from codeguard.modules.discovery import require


def exact(result, size, baseline=None):
    raw = json.dumps([result['exit'], 'MATCH', result['results'], result['pytest'], result['python']])
    try:
        decoded = decode(raw, size, discovery='pair')
    except (TypeError, ValueError) as error:
        raise RuntimeError from error
    if json.dumps(result, sort_keys=True) != json.dumps(decoded, sort_keys=True):
        raise RuntimeError
    if baseline and any(result[k] != baseline[k] for k in ('python', 'pytest')):
        raise RuntimeError


@dataclass(frozen=True)
class Feedback:
    role: str
    position: int
    line: int


def remaining(result, scope, failed, targets):
    require(result['status'] == 'LOCATED')
    pos = result['results'].index('ASSERT')
    check = scope['checks'][pos]
    require(check in failed)
    role = ('helper', 'caller')[targets.index(scope['owners'][check])]
    return Feedback(role, pos, scope['assertions'][check])


class State(TypedDict):
    attempt: int
    outcome: str
    decision: str


def classify(state):
    eligible = state['attempt'] == 1 and state['outcome'] == 'confirmed'
    return {'decision': 'retry' if eligible else 'stop'}


def private():
    require(not any(k.upper().startswith(('LANGSMITH_', 'LANGCHAIN_', 'LANGGRAPH_'))
                    for k in os.environ))


def compile_graph():
    private()
    from importlib.metadata import version
    require(version('langgraph') == '1.3.4')
    from langgraph.graph import StateGraph, START, END
    graph = StateGraph(State)
    graph.add_node('classify', classify)
    graph.add_node('retry', lambda s: {'decision': 'retry'})
    graph.add_edge(START, 'classify')
    graph.add_conditional_edges('classify', lambda s: s['decision'], {'retry': 'retry', 'stop': END})
    graph.add_edge('retry', END)
    return graph.compile(checkpointer=False)


def decide(graph, attempt, outcome):
    state = State(attempt=attempt, outcome=outcome, decision='stop')
    expected = classify(state)['decision']
    if graph is not None:
        private()
        from langsmith import tracing_context
        with tracing_context(enabled=False):
            result = graph.invoke(state, config={'callbacks': [], 'recursion_limit': 5})
        require(result == dict(state, decision=expected))
    return expected
