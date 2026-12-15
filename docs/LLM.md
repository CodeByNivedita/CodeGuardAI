# Feature 08 · Structured Git proposals

Nivedita Kasaudhan · CodeGuard AI

The backend accepts one short request per call. It returns no shell string, approval, permit or executable. Only git_status and current_branch can be proposed. A later trusted controller must independently resolve the registry action and obtain a fresh Safety Engine decision. Never dispatch a browser-supplied operation directly. No CLI, React, shell or execution changes are included.

## Offline demo

From the repository root in the activated environment run:

    python -m pytest tests/test_llm.py -q

The following Python example injects a synthetic provider. No credential or network is needed. The cloud flag enables the mock transport in this example. With the default transport it allows real network requests.

~~~python
from codeguard.llm import Planner, Settings

def fake(settings, body, deadline):
    return (b'{"choices":[{"finish_reason":"stop","message":{"role":"assistant",'
            b'"content":"{\\"intent\\":\\"current_branch\\"}"}}],'
            b'"usage":{"prompt_tokens":30,"completion_tokens":5,"total_tokens":35}}')

cfg = Settings(model="offline", cloud=True, input_rate=1000000, output_rate=2000000)
result = Planner(cfg, send=fake).propose("Main kis branch par hoon?")
print(result.model_dump(mode="json"))
~~~

## Integration contract

Import Planner, Settings and Proposal from codeguard.llm. Keep one Planner per trusted backend session. Pass only the user text into propose. Serialize Proposal with model_dump(mode="json"). The schema version is "1". Only proposed carries a non-null operation. Handle ambiguous and unsupported locally. Private means cloud disabled or input withheld. Handle timeout, unavailable, audit_failed, invalid_response and budget_exhausted without executing or silently retrying.

Configure host, model and billing rates exclusively in trusted backend code. Never accept provider settings, session identifiers or callbacks from project files, model output or the React client. The default host is api.openai.com. Use only a reviewed HTTPS hostname serving POST /v1/chat/completions on port 443 with JSON object mode, max_completion_tokens and prompt, completion and total token counts. No redirects. Provision CODEGUARD_LLM_API_KEY in the trusted process environment only. Never place credentials in a request, frontend, repository, terminal history or logs. Obtain explicit consent for the selected destination before setting cloud=True. Default cloud=False makes no request.

The local filter withholds entire inputs containing unknown vocabulary, credentials with non-vocabulary characters, paths or control characters. Only normalized allowlisted words are sent. No files, logs, history or environment context are attached. This limited English, Hindi and Hinglish vocabulary can reject legitimate paraphrases. It cannot identify sensitive meanings encoded using permitted words. Submit only non-sensitive Git requests. Examples include "Show my git status", "गिट की स्थिति बताओ" and "Mera current branch batao". A model response must agree with the local operation category. Mixed intents require clarification.

## Limits and history

Set input_rate and output_rate to positive integer micro-USD per million tokens, rounding up using verified provider rates. One USD per million tokens corresponds to 1000000. Demo rates are synthetic. Pricing assumes token-only charges. Do not enable a provider if cost cannot be estimated.

Default limits are 3 attempts, 15000 tokens, 500000 micro-USD, 600 seconds per session and 15 seconds per call. No automatic retries. Reserve encoded request bytes plus 256 framing tokens and 128 output tokens. Reconcile reported usage with estimated cost rounded up. The response limit is 16384 bytes. Local limits cannot guarantee remote billing. Caller timeout does not guarantee immediate cancellation of a remote request or a blocked background network thread. Unknown usage, timeout, overrun or audit failure closes the planner to further billing. Budgets live in memory and reset on a new instance. Do not recreate a planner to bypass a limit.

For an existing active HistoryStore session use Planner(cfg, audit=(store, sid)). The caller owns session start and finish. Only validated usage counters and estimated cost go to USAGE events, including malformed decisions with valid usage. Missing usage cannot be recorded as actual spend. Without audit, planning is ephemeral. No new database schema or runtime dependency. Live provider compatibility and billing require separate opt-in verification.
