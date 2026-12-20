"""Static data dependencies and direct test evidence. Never execute target expressions."""
import ast
import json

from codeguard.modules.discovery import require


def bind(call, fn, scalar):
    names = [a.arg for a in fn.args.args]
    require(len(call.args) <= len(names) and all(map(scalar, call.args)))
    values = dict(zip(names, call.args))
    for kw in call.keywords:
        require(kw.arg in names and kw.arg not in values and scalar(kw.value))
        values[kw.arg] = kw.value
    require(len(values) == len(names))
    return [ast.literal_eval(values[k]) for k in names]


def _reads(expr):
    return {node.id for node in ast.walk(expr) if isinstance(node, ast.Name)}


def trace(fn):
    needed = _reads(fn.body[-1].value)
    lines = [fn.body[-1].lineno]
    guards = []
    for stmt in reversed(fn.body[:-1]):
        if isinstance(stmt, ast.If):
            guards.append(stmt.lineno)
            needed.update(_reads(stmt))
        elif stmt.targets[0].id in needed:
            needed.remove(stmt.targets[0].id)
            needed.update(_reads(stmt.value))
            lines.append(stmt.lineno)
    return dict(data_lines=sorted(lines), guard_lines=sorted(guards),
                parameters=[a.arg for a in fn.args.args if a.arg in needed])


def context(scope, target, fn):
    args = scope['inputs'][target]
    selected = []
    for check in scope['checks']:
        if (check == target or scope['owners'][check] != scope['owners'][target]
                or scope['symbols'][check] != scope['symbols'][target]):
            continue
        other = scope['inputs'][check]
        changed = [i for i, (a, b) in enumerate(zip(args, other))
                   if type(a) is not type(b) or a != b]
        if not changed:
            continue
        distance = sum(abs(args[i]-other[i]) for i in changed
                       if type(args[i]) is type(other[i]) is int)
        selected.append(((len(changed), distance, check), other,
                         scope['expected_values'][check]))
    require(selected)
    ranked = sorted(selected, key=lambda row: row[0])
    controls = []
    for _, inputs, expected in ranked:
        # Extra cloud context is limited to numbers and booleans.
        if all(type(x) in (int, bool) for x in [*inputs, expected]):
            controls.append([inputs, expected])
            if len(controls) == 3:
                break
    return dict(static_dependencies=trace(fn), passing_examples=controls,
                related_checks=len(selected), test_modules=len({r[0][2].split('::')[0] for r in ranked}))


def retry_feedback(result, count):
    require(result['status'] == 'REPRODUCED' and result['exit'] == 1
            and result['results'] == ['EXPECTED'] + ['PASS'] * (count-1)
            and 'cleanup_unknown' not in result and count >= 2)
    return dict(failure='Same assertion still fails', protected_passed=count-1,
                guidance='Trace failing inputs and controls. Reconsider the operator or boundary.')


def review(packet):
    from codeguard.llm.advice import safe
    def check(value):
        if type(value) is dict:
            for key, item in value.items():
                require(safe(key))
                check(item)
        elif type(value) is list:
            for item in value:
                check(item)
        else:
            require(type(value) in (int, bool) or (type(value) is str and safe(value)))

    check(packet)
    text = json.dumps(packet, ensure_ascii=True)
    require(len(text) <= 6000)
    return 'OpenAI | One paid proposal. Review all outgoing task data.\n' + text
