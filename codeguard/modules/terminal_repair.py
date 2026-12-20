"""Closed repair vocabulary. Only a complete Do request can reach discovery."""
import base64
import json
import re

from codeguard.core.orchestrator import Outcome
from codeguard.modules.discovery import discover, inspect_fixture
from codeguard.modules.smart_terminal import parse_question
from codeguard.security.inventory import identity
from codeguard.modules.repository_repair import TOPICS

# The request itself never becomes a provider instruction.
OPERATIONS = {
    "addition": ("जोड़", "a + b"), "subtraction": ("घटाव", "a - b"),
    "multiplication": ("गुणा", "a * b"), "division": ("भाग", "a / b"),
    "comparison": ("तुलना", "comparison"),
}
FORMS = {
    "English": (
        "diagnose {x}|diagnose the {x} bug|find the {x} bug",
        "fix {x}|fix the {x} bug|repair {x}|show a verified fix for {x}|"
        "diagnose {x} and show a verified fix|diagnose the {x} bug and show a verified fix",
        "fix {x} and apply the verified fix|apply the verified fix for {x}|"
        "fix the {x} bug and apply the verified fix"),
    "Hinglish": (
        "{x} ka bug diagnose karo|{x} ka bug check karo",
        "{x} ka bug fix karo|{x} sahi karo|{x} ka bug diagnose karo aur verified fix dikhao",
        "{x} ka verified fix apply karo|{x} ka bug fix karo aur apply karo"),
    "Hindi": (
        "{x} की समस्या जाँचो|{x} की गलती ढूँढो|{x} की जाँच करो",
        "{x} की गलती ठीक करो|{x} की समस्या जाँचो और सत्यापित सुधार दिखाओ|"
        "{x} की गलती का सुधार दिखाओ",
        "{x} का सत्यापित सुधार लागू करो|{x} की गलती ठीक करो और लागू करो"),
}
OPERATIONS.update({k: (v[1], v[2]) for k, v in TOPICS.items()})
PAIR = "two-file discount"
OPERATIONS[PAIR] = ("दो फ़ाइलों की छूट", "round down and cap")
ROUTES = {}
for operation, (hindi, _) in OPERATIONS.items():
    for language, forms in FORMS.items():
        for stage, group in zip(("diagnose", "proposal", "apply"), forms):
            for phrase in group.split("|"):
                key = phrase.format(x=hindi if language == "Hindi" else operation)
                ROUTES[key] = (operation, language, stage)

SIGNAL = re.compile(
    r"\b(?:bugs?|fix(?:es|ed|ing)?|repair\w*|diagnos\w*|fail\w*|broken|errors?|"
    r"discount|shipping|late fee|apply|patch|addition|subtraction|multiplication|division|comparison|sahi|theek)\b"
    r"|छूट|शिपिंग|विलंब|जोड़|घटाव|गुणा|भाग|तुलना|गलती|सुधार|बग|त्रुटि|ठीक|विफल|खराब")
GUIDE = ("Use one clear request, e.g. do diagnose addition. "
         "Sirf ek request dein. एक स्पष्ट अनुरोध दें।")


def advice(root, expected, phrase):
    topics = [k for k, (_, label, _) in TOPICS.items() if k in phrase or label in phrase]
    topic = topics[0] if len(topics) == 1 else None
    goal = TOPICS[topic][2] if topic else None
    try:
        scope, payload = inspect_fixture(root, expected, goal)
        files = dict(json.loads(payload)[0])
        source = base64.b64decode(files[scope["file"]]).decode("ascii")
        expression = source.splitlines()[-1].strip()
        hint = ""
        for name, (label, example) in OPERATIONS.items():
            if name in phrase or label in phrase:
                hint = f" For {name}, compare with {example}." if name != "comparison" else ""
                break
        evidence = (f"Local function {scope['function']}, {len(scope['assertions'])} assertions. "
                    f"Static expression: {expression}.{hint}")
    except (ValueError, SyntaxError, OSError, RuntimeError, RecursionError):
        evidence = "No supported local evidence. Check the fixture and TestGuard settings."
    if topic:
        if re.search("[ऀ-ॿ]", phrase):
            return evidence + " विफलता की पुष्टि नहीं हुई। do " + TOPICS[topic][1] + " की जाँच करो"
        return evidence + " Failure unconfirmed. No tests run. Example: do diagnose " + topic
    if re.search("[ऀ-ॿ]", phrase):
        return evidence + " विफलता की पुष्टि नहीं हुई। जाँच के लिए लिखें do जोड़ की जाँच करो"
    if re.search(r"\b(ka|karo|kyu|kyun|hai|dikhao)\b", phrase):
        return evidence + " Failure confirm nahi hua. Example: do addition ka bug diagnose karo"
    return evidence + " Failure unconfirmed. No tests run. Example: do diagnose addition"


def route(text, execute, root, expected, controller, guard, confirm, progress):
    phrase = re.sub(r"[.।]$", "", " ".join(text.lower().split()))
    from codeguard.modules import advanced
    if phrase in advanced.REQUESTS:
        lang, stage = advanced.REQUESTS[phrase]
        if not execute:
            return Outcome("SUCCESS", reason="No execution. Use do diagnose linked tests.")
        if identity(root) != expected or (stage != "diagnose" and guard is None):
            return Outcome("DENIED", reason="Check project identity and cloud permission.")
        from codeguard.modules.coordinated import run
        return run(controller, expected, lang, stage, guard, confirm, progress, "local", linked=True)
    from codeguard.modules.general_repair import GOAL, REQUESTS
    if phrase in REQUESTS:
        lang, stage = REQUESTS[phrase]
        if not execute:
            return Outcome("SUCCESS", reason="No tests run. Use do diagnose failing tests.")
        if stage != "diagnose" and guard is None:
            return Outcome("DENIED", reason="A proposed change requires separate cloud consent.")
        if identity(root) != expected:
            return Outcome("CONFLICT", reason="Project changed.")
        return discover(controller, GOAL, lang, confirm=confirm, progress=progress,
                        planner=None if stage == "diagnose" else guard, apply=stage == "apply")
    impacts = {'show repository impact': 'Repository impact',
               'repo ka impact dikhao': 'In files par asar ho sakta hai',
               'प्रभाव दिखाओ': 'इन फ़ाइलों पर असर पड़ सकता है'}
    if phrase in impacts:
        from codeguard.modules.impact import advice as impact
        return Outcome("SUCCESS", reason=impact(root, expected, impacts[phrase]))
    mode = None
    for suffix in (' with retry', ' retry ke saath', ' दोबारा प्रयास सहित'):
        for graph in (' langgraph', ''):
            if phrase.endswith(suffix + graph):
                key = phrase.removesuffix(suffix + graph)
                candidate = ROUTES.get(key)
                if not candidate or candidate[0] != PAIR or candidate[2] == 'diagnose':
                    return Outcome("INVALID_INPUT", reason=GUIDE)
                phrase, mode = key, graph.strip() or 'local'
                break
    intent = ROUTES.get(phrase)
    if intent is None and (parse_question(text) or not SIGNAL.search(phrase)):
        return None  # Existing repository advice or Git policy.
    if intent and intent[0] == PAIR and not execute:
        return Outcome("SUCCESS", reason={
            "English": "No tests run. Use do diagnose two-file discount.",
            "Hinglish": "Test nahi chala. Use do two-file discount ka bug diagnose karo.",
            "Hindi": "जाँच नहीं चली। लिखें do दो फ़ाइलों की छूट की जाँच करो"
        }[intent[1]])
    if not execute:
        return Outcome("SUCCESS", reason=advice(root, expected, phrase))
    if not intent:
        return Outcome("INVALID_INPUT", reason=GUIDE)
    op, lang, stage = intent
    if stage != "diagnose" and guard is None:
        return Outcome("DENIED", reason="Proposal needs shell --cloud. For local diagnosis: do diagnose " + op)
    if identity(root) != expected:
        return Outcome("CONFLICT", reason="Project changed. Reopen the shell.")
    if op == PAIR:
        from codeguard.modules.coordinated import run
        return run(controller, expected, lang, stage, guard, confirm, progress, mode)
    progress(f"{lang} / {op} / {stage} | One module, 2-32 tests, one reproducible failure.")
    goal = TOPICS[op][2] if op in TOPICS else "Correct the " + op + " operation."
    return discover(controller, goal, lang,
                    planner=None if stage == "diagnose" else guard,
                    apply=stage == "apply", confirm=confirm, progress=progress)
