"""Narrow local synthesis. Never evaluate project or model text."""
import ast
import json

from codeguard.modules.discovery import require
from codeguard.modules.repository_repair import parse

MODE = 'local-integer-rules-v1'


def infer(rows, targets, scope):
    """Recognize floor division and an offset conditional fed by that division.

    Fit the rounding direction and constant-vs-identity branch to all controls.
    Require one solution and preserve the condition and offset exactly.
    """
    from codeguard.modules.coordinated import source
    helper, caller = targets
    (h, dep, _), (c, link, call) = [
        parse(source(rows, p).replace('\r\n', '\n')) for p in targets]
    require(not dep and link == (helper, h.name) and len(h.body) == 1 and len(c.body) == 2)
    left, right = [a.arg for a in h.args.args]
    div = h.body[0].value
    require(isinstance(div, ast.BinOp) and isinstance(div.op, ast.FloorDiv)
            and isinstance(div.left, ast.Name) and div.left.id == left
            and isinstance(div.right, ast.Name) and div.right.id == right)
    require([a.id for a in call.args] == [a.arg for a in c.args.args] and len(call.args) == 2)
    var = c.body[0].targets[0].id
    cond = c.body[1].value
    require(isinstance(cond, ast.IfExp) and isinstance(cond.test, ast.Compare)
            and len(cond.test.ops) == 1 and isinstance(cond.test.ops[0], (ast.Gt, ast.GtE))
            and isinstance(cond.test.left, ast.Name) and cond.test.left.id == var
            and isinstance(cond.test.comparators[0], ast.Constant)
            and isinstance(cond.orelse, ast.Constant) and isinstance(cond.body, ast.BinOp)
            and isinstance(cond.body.op, ast.Add) and isinstance(cond.body.left, ast.Name)
            and cond.body.left.id == var and isinstance(cond.body.right, ast.Constant))
    limit = cond.test.comparators[0].value
    offset = cond.body.right.value
    inclusive = isinstance(cond.test.ops[0], ast.GtE)
    witnessed = set()
    for test, owner in scope['owners'].items():
        if owner not in targets:
            continue
        n, d = scope['inputs'][test]
        expected = scope['expected_values'][test]
        require(type(expected) is int and n >= 0 and d > 0)
        q, r = divmod(n, d)
        rounded = q + int(r != 0)
        if owner == helper:
            require(rounded == expected)
            if r:
                witnessed.add('round')
            continue
        for value in (q, rounded):
            high = value >= limit if inclusive else value > limit
            require((value + offset if high else value) == expected)
            if high:
                witnessed.add('offset')
            elif value != cond.orelse.value:
                witnessed.add('identity')
    require(witnessed == {'round', 'offset', 'identity'})
    return dict(helper=f'({left} + {right} - 1) // {right}',
                caller=f'{ast.unparse(cond.body)} if {ast.unparse(cond.test)} else {var}')


def verify(payload, trials, targets, scope):
    from codeguard.modules.coordinated import variants
    pair = infer(json.loads(payload)[0], targets, scope)
    require(variants(payload, targets, pair)[0] == trials)
