# Experimental privacy gateway

Use synthetic text for this pilot. The default provider echoes the last masked
message locally. No model download, provider key or external service is needed.
The gateway can miss sensitive information. Review detection quality for your
languages and data before connecting a provider.

## Try a one-time restoration

From an activated environment in the repository root, run the [SDK example](../examples/gateway.py).

```shell
python -m pip install -e .
python examples/gateway.py
```

The example sends `Send the report to nora@example.org.` through the gateway.
Without a session the echo is `Send the report to [REDACTED].`. With a session
the email becomes an opaque placeholder. The example checks the masked reply,
restores the exact sentence once, then deletes the session.

## Run the local HTTP service

Install the API extra and start one worker on loopback. In PowerShell, generate
a temporary key in the current process. Keep the key out of command arguments,
logs and source control.

```powershell
python -m pip install -e ".[api]"
$env:CLOAKIX_GATEWAY_KEY = python -c "import secrets; print(secrets.token_urlsafe(32))"
python -m uvicorn cloakix.api.gateway:from_env --factory --host 127.0.0.1 --port 8001 --no-access-log
```

The factory uses rules for English, Arabic, Urdu, Roman Urdu, Hindi, French,
German and Spanish with GCC, Egypt and Pakistan formats. It grants the demo key
both permissions for tenant `local` and purpose `chat`. The [standard REST
API](api.md) runs separately.

Run the client in a second process with the same `CLOAKIX_GATEWAY_KEY`.
For example, open a child PowerShell window with `Start-Process powershell`
after generating the key and before starting Uvicorn. The child inherits the
key. The following client uses only the Python standard library.

```python
import json
import os
from urllib.request import Request, urlopen

headers = {"Authorization": "Bearer " + os.environ["CLOAKIX_GATEWAY_KEY"],
           "Content-Type": "application/json"}

def call(path, data=None, method="POST"):
    body = json.dumps(data).encode() if data is not None else None
    req = Request("http://127.0.0.1:8001/v1/" + path, body, headers, method=method)
    with urlopen(req, timeout=10) as response:
        return json.load(response) if response.status != 204 else None

text = "Email nora@example.org."
chat = {"messages": [{"role": "user", "content": text}]}
headers["X-Cloakix-Session"] = call("sessions")["session_id"]
try:
    reply = call("chat/completions", chat)
    masked = reply["choices"][0]["message"]["content"]
    assert "nora@example.org" not in masked
    restored = call("restore", {"exchange_id": reply["exchange_id"], "text": masked})
    assert restored["text"] == text
finally:
    call("sessions", method="DELETE")
```

### Routes and limits

All routes except `GET /ready` require a bearer key. Send UTF-8 JSON with unique
field names for chat and restore. Leave session creation and deletion bodies
empty. Supply a session ID only in the `X-Cloakix-Session` header.

| Route | Permission | Result |
|---|---|---|
| `GET /ready` | Public | Reports readiness after detector startup while cleanup is running. |
| `POST /v1/sessions` | Mask | Returns `session_id` and `expires_in` in seconds. |
| `POST /v1/chat/completions` | Mask | Returns a checked assistant message. A session adds an `exchange_id` for later restoration. |
| `POST /v1/restore` | Restore | Accepts the exchange ID and exact masked reply for the same tenant, purpose and session. Consumes the exchange. |
| `DELETE /v1/sessions` | Mask | Deletes the session and outstanding exchanges. |

- Chat accepts text in `system`, `user`, `assistant` and `tool` messages. Include
  retrieval text in a scanned message. Tool results always use irreversible
  replacement. Client-supplied placeholders, structured tools, media and extra
  fields are rejected. The only accepted model alias is `cloakix-local`.
- Without a session, the gateway retains no restoration mappings. With one,
  exact repeats share a placeholder within that session. Only placeholders
  from the current request can appear in the reply. New sensitive values
  detected in the response are redacted. Never resubmit placeholder text as history.
- With a session and both permissions, `"restore": true` consumes the exchange
  immediately and returns restored text. Treat that response as sensitive.
- `"stream": true` returns server-sent events after buffering and checking the
  whole reply. The content event is followed by a stop event and `[DONE]`.
- Defaults allow 60 requests per tenant per minute per process, 256 KiB of
  JSON per chat or restore, 64 messages, 20,000 characters per message or
  reply and 64,000 total input characters. Masked expansion counts toward limits.
- Sessions expire after 300 seconds from creation. The default store allows 128
  active sessions overall and 32 per tenant across all purposes. Set
  `max_per_tenant` on either store to change that limit. Older vault records
  without a tenant digest count against every tenant until expiry. Each session
  allows 16 pending exchanges and 64 KiB of serialized pending data. Access checks
  enforce expiry. The server also runs periodic cleanup.
  SDK applications can call `sessions.cleanup()` when idle and `sessions.close()`
  at shutdown.
- The HTTP server watches for client disconnects during chat. SDK callers can
  pass a `threading.Event` as `cancel=` to `gateway.complete()`. Cancellation
  observed before forwarding or exchange creation stops that step. It cannot
  recall a request already sent to a provider.

## Require placeholder preservation

For copy or editing tasks where every protected value must stay in order, pass
`preserve_placeholders=True` to `gateway.complete()` or include
`"preserve_placeholders": true` in the chat JSON. Supply a session and end the
conversation with a user message. For example, in the HTTP example above,
replace the `chat` assignment with the following code.

```python
chat = {
    "preserve_placeholders": True,
    "messages": [
        {"role": "system", "content": "Copy the entire user message verbatim."},
        {"role": "user", "content": text},
    ],
}
```

The gateway asks the model to preserve placeholders and checks the complete
reply against the final user message, including repeated occurrences. A missing,
extra or reordered token produces `502 placeholder_mismatch`. Forged or malformed
tokens may trigger the existing placeholder checks first. Rejected replies
produce no exchange or streamed content. The gateway never guesses a missing
value. Output blocking, redaction and restore permissions still apply.

The check covers the token sequence. A model can change surrounding words or
punctuation. Leave the option off for summaries or tasks that intentionally
drop or reorder details. The default is off.

## Configure separate roles and policies

Only trusted server code should construct `Access`. A key identifies a tenant,
purpose and permissions. Keep session IDs and exchange IDs private. Each
bearer key must be a distinct random value of 32–256 printable ASCII characters
without whitespace. Use a separate gateway for each destination.

```python
import os
from cloakix import Masker
from cloakix.api.gateway import create_gateway_app
from cloakix.gateway import Access, Gateway, Policy, Rule

policy = Policy(
    Masker(ner=False),
    inbound={"NATIONAL_ID": Rule("block", 0.8)},
    outbound={"EMAIL": Rule("redact")},
)
app = create_gateway_app(Gateway(policy), {
    os.environ["MASK_KEY"]: Access("clinic", "summary"),
    os.environ["RESTORE_KEY"]: Access("clinic", "summary", mask=False, restore=True),
})
```

Use `Gateway(default_policy, tenants={"clinic": policy})` to override the default
per tenant. Gateway decisions consider all overlapping detections before SDK
entity filters. The strongest applicable action wins. Below a threshold, strict
routes still mask detected values. Only local `policy.decisions(text, "input",
strict=False)` can use `allow` or `detect` to weaken that minimum. Recognized
credential patterns block the entire message. Set `require_ner=True` on a policy
with NER enabled to reject a rules-only configuration.

## Optional integrations

Install only the extras you use. The local example uses none of them.

| Extra | How to enable it | Pilot limits |
|---|---|---|
| `.[vault]` | Pass `EncryptedSessions(path, key)` from `cloakix.gateway.encrypted` as `Gateway(policy, sessions=store)`. | SQLite with AES-256-GCM. Supply a separate random 32-byte key. Use `store.rotate(new_key)` to re-encrypt in one transaction. |
| `.[providers]` | Pass `HTTPProvider(dialect, endpoint, model, credential=key_callback)` from `cloakix.gateway.providers` as `provider=` to `Gateway`. | Tested with local Ollama and simulated HTTP responses for `openai` (including compatible servers), `ollama`, `anthropic` and `gemini`. Text only. No tool conversations, redirects, retries or upstream streaming. |
| `.[frameworks]` (Python 3.11+) | Call `invoke_masked(policy, access, messages, runnable.invoke)` from `cloakix.gateway.frameworks`. Pass `graph=True` for a compiled LangGraph message graph. | Rebuilds text messages without client metadata and checks final assistant text. Tool results become redacted user text. Internal graph state and callbacks need separate controls. |

Configure the full trusted provider URL on the server. Gemini includes the model
in its URL. HTTP is allowed only on loopback. The credential callback reads
the provider secret at request time. Calling an adapter directly skips masking.
The [adapter tests](../tests/test_gateway_adapters.py) show offline examples.

### Test with local Ollama

Start a local Ollama server with the model already installed and cloud access
disabled. Run either command from the repository root after installing
`python -m pip install -e ".[providers]"`.

```shell
python -m benchmarks.ollama_gateway --model gemma3:4b
python -m benchmarks.ollama_gateway --model llama3.2:latest
```

The [check](../benchmarks/ollama_gateway.py) uses `127.0.0.1:11434` by default.
Use `--port` for another local port. It checks model metadata, verifies each
masked sentence before forwarding it to `/api/chat`, then reports complete
value recovery and exact copies separately. It runs eight language examples
and four multi-value cases with synthetic inputs, rules-only detection and
preservation enabled. It exits with an error if any example fails to recover
all values. It never pulls models or prints the placeholders.

Whenever a request includes reversible placeholders, the Ollama adapter sets
`temperature` to 0 and `repeat_penalty` to 1.0 to reduce random changes and
allow repeated tokens. Requests without those placeholders use model defaults.

The first request may include model loading and GPU warmup. The loopback
Ollama adapter allows 120 seconds of read inactivity. Other providers keep
the 20-second timeout. A model may omit a placeholder or rewrite surrounding
words. Restoration only substitutes intact, authorized placeholders.

Gateway scans cover internationalized email examples and single-label
mailboxes such as `nora.example@org`. This conservative rule can mask other
text in `name@host` form. See the [local privacy review](phase-2-privacy-review.md)
for tested cases and remaining risks.

## Before deployment

- Review the [remaining Phase 2 checks](../DEVELOPMENT_ROADMAP.md#phase-2).
  Use TLS, an identity and key lifecycle plan, and appropriate deployment-wide
  quotas. In-memory sessions and rate limits are process-local.
- Keep encryption keys outside the database and coordinate rotation with all
  writers. Deletion removes live records. Backups and database rollback require
  separate retention and replay controls. See the [AES-GCM reference](https://cryptography.io/en/latest/hazmat/primitives/aead/).
- The optional `audit(operation, status)` callback receives only an operation
  name and HTTP status. Disable request capture and tracing around raw input,
  credentials and restored output, including proxies and framework callbacks.
  Review [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html).
