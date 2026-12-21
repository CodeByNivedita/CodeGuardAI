r"""Find out exactly why the AI request failed.

Run from the CodeGuardAI checkout, in the SAME terminal where you launch the
dashboard (so it sees the same environment variables):

    .\.venv\Scripts\python.exe check_provider.py

It makes one small, cheap request to your configured model and prints the real
cause instead of the dashboard's blanket "unavailable".
"""
import json
import os
import sys
from time import monotonic

from codeguard.llm import provider
from codeguard.llm.schemas import Settings

KEY = os.environ.get('CODEGUARD_LLM_API_KEY', '')
MODEL = os.environ.get('CODEGUARD_LLM_MODEL', '')
HOST = os.environ.get('CODEGUARD_LLM_HOST', 'api.openai.com')

print('key set       :', 'yes (%d chars, starts %s)' % (len(KEY), KEY[:7] + '...')
      if KEY else 'NO  <- CODEGUARD_LLM_API_KEY is empty in this terminal')
print('model         :', MODEL or 'NO  <- CODEGUARD_LLM_MODEL is empty')
print('host          :', HOST)
print('input rate    :', os.environ.get('CODEGUARD_LLM_INPUT_RATE', 'NOT SET'))
print('output rate   :', os.environ.get('CODEGUARD_LLM_OUTPUT_RATE', 'NOT SET'))
print()

if not KEY or not MODEL:
    sys.exit('Set the variables in the same terminal as the dashboard, then retry.\n'
             'The dashboard reads them once at startup, so restart it after setting them.')

settings = Settings(model=MODEL, host=HOST, cloud=True, input_rate=1, output_rate=1)
body = json.dumps({
    'model': MODEL, 'n': 1, 'max_completion_tokens': 16,
    'response_format': {'type': 'json_object'},
    'messages': [{'role': 'system', 'content': 'Reply with JSON {"ok": true}.'},
                 {'role': 'user', 'content': 'ping'}],
}).encode()

try:
    raw = provider.complete(settings, body, monotonic() + 30)
except Exception as exc:
    text = str(exc) or type(exc).__name__
    print('RESULT        : FAILED ->', text)
    print()
    if 'HTTP 401' in text:
        print('401 = the API key is rejected. Wrong key, revoked, or wrong account.')
    elif 'HTTP 404' in text:
        print('404 = the model name is wrong. CODEGUARD_LLM_MODEL is', repr(MODEL))
        print('      Check the exact spelling against your provider dashboard.')
    elif 'HTTP 429' in text:
        print('429 = rate limited, or the account has no quota left.')
    elif 'HTTP 400' in text:
        print('400 = the model rejected the request shape. Often a model that')
        print('      does not support response_format json_object.')
    elif 'HTTP 402' in text or 'HTTP 403' in text:
        print('Payment or permission problem on the provider account.')
    else:
        print('Not an HTTP status, so the request never reached the provider.')
        print('Usual causes: no internet, a corporate proxy or firewall, or DNS.')
        print('The app makes a direct HTTPS connection and does NOT use proxy')
        print('environment variables, so a proxy-only network will fail here.')
    sys.exit(1)

data = json.loads(raw)
usage = data.get('usage', {})
print('RESULT        : OK')
print('reply         :', data['choices'][0]['message']['content'][:120])
print('tokens        : in=%s out=%s' % (usage.get('prompt_tokens'), usage.get('completion_tokens')))
print()
print('The provider works. If the dashboard still says "unavailable", restart it')
print('from this same terminal so it picks up these variables.')
