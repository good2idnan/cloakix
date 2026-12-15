# Phase 2 privacy and security review

15 December 2026 · Windows · Python 3.12 · Local text gateway

**Continue the synthetic-data pilot.** Production approval remains
open. This review covers the code in this checkout, two session backends and
a local Ollama server. It does not establish regulatory compliance or
independent assurance. See the [release checks](../DEVELOPMENT_ROADMAP.md#phase-2).

## Trust boundaries

- An application that constructs SDK `Access` objects is trusted. The separate
  [HTTP gateway](gateway.md) derives tenant, purpose and permissions from
  server-configured bearer keys. Treat possession of a key as access to its
  whole assigned scope. There is no additional end-user identity check.
- Prompts, history, retrieved text, tool results and model output are untrusted.
  Structured tool calls and media remain unsupported. Caller-supplied detectors,
  framework code, destinations and credential callbacks are trusted application
  code. Each destination should use its own gateway and session store.
- The provider sees masked text and context. A consistent placeholder reveals
  that a value repeats within a session. Undetected values and identifying
  context can still leave the process. A successful copy check measures
  fidelity on known examples, not detection recall.
- Restored replies contain sensitive text. The default route retains no
  restoration mappings. For reversible sessions, protect bearer keys,
  session IDs, exchange IDs and replies throughout their lifetime.

## Findings and changes

| Area | Finding | Local fix and verification |
|---|---|---|
| Input and output | Some internationalized addresses remained visible in whole or in part. Several translated password labels passed through. | Extend gateway email matching and credential rules. Test accented, decomposed, Arabic, Urdu, Hindi and apostrophe forms, plus labels in several languages. Verify both directions. |
| HTTP requests and provider replies | A JSON field could occur more than once. Session endpoints ignored request bodies. | Reject duplicate keys, unsupported encodings and ambiguous content headers. Require empty session creation and deletion bodies. Turn off automatic slash redirects. |
| Error reporting | Custom detector exceptions could carry input text. An audit callback failure lacked the normal cache directive. | Replace detector errors with a fixed failure and apply `Cache-Control: no-store` to error responses. Inspect synthetic markers in captured logs, audit events and errors. |
| Tenant resources | One tenant could consume the default session pool. | Limit each tenant to 32 of 128 active sessions by default, across purposes. Test concurrent creation, quota recovery and separate tenant rate windows. |
| Session lifetime | Scanning could outlive session revocation. Work could finish after the caller disconnected. | Recheck the session before forwarding. Check cancellation before sending and issuing an exchange. Test both stores, an in-flight cancellation and an ASGI disconnect. |
| Encrypted storage | An existing database with missing key metadata could initialize another key check. | Initialize the schema and key check atomically. Refuse an existing store with a missing check. Retest expiry, isolation, tampering, concurrent restoration, restart and interrupted rotation. |
| Frameworks | Model callbacks and checkpoint stores extend beyond the final response scan. | Observe a local LangGraph run with masked retrieval, history and tool messages. Check callback records and saved state for synthetic input markers. Reject unsupported tool data. |

The [privacy tests](../tests/test_gateway_privacy.py) complement the
[SDK and HTTP checks](../tests/test_gateway.py) and
[storage and adapter checks](../tests/test_gateway_adapters.py).
The review used [OWASP REST guidance](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html)
for request validation and errors, [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)
for sensitive fields, and [OWASP storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cryptographic_Storage_Cheat_Sheet.html)
for key separation and lifecycle.

## Verification

The offline suite passed **551 tests with 97% statement coverage**, including
29 new privacy checks. The gateway also passed Ruff's security rules. No
external provider credentials or customer data were used.

Each model received 15 synthetic HTTP cases and 12 SDK cases on Ollama 0.40.18
with cloud access disabled. The HTTP run added addresses with an accented
name, Hindi local part and Arabic domain. Six credential prompts per model
were blocked before forwarding and are excluded from the table.

| Model | Masked requests | Protected occurrences restored | Exact sentences |
|---|---:|---:|---:|
| Gemma 3 4B | 27/27 | 43/43 | 27/27 |
| Llama 3.2 | 27/27 | 43/43 | 26/27 |

Llama changed surrounding text in one four-address list. Both models preserved
the address order. Every second HTTP restoration attempt was denied.

For the local regression checks, install the optional dependencies into an
activated development environment and run the following commands at the
repository root. Keep tracing disabled. The full model suite also requires
the prepared offline language assets.

```shell
python -m pip install -e ".[dev,vault,providers,frameworks]"
python -m pytest -q tests/test_gateway.py tests/test_gateway_adapters.py tests/test_gateway_privacy.py
ruff check --select S src/cloakix/gateway src/cloakix/api/gateway.py
```

The [Ollama instructions](gateway.md#test-with-local-ollama) reproduce the
12 SDK checks per model. The [CI job](../.github/workflows/ci.yml)
runs gateway regression tests with simulated providers.

## Residual risks and deployment checks

1. **Independent review and identity.** Review sensitivity rules, tenant and
   user boundaries, key distribution, rotation and revocation. Test TLS and
   shared limits at the deployed ingress. Process-local limits do not coordinate
   independent workers. Configure the per-tenant limit below the shared pool.
2. **Storage.** The deployment owner must verify external key custody,
   retention, backups, restore procedures and rollback detection. Restoring
   an older database can revive a consumed exchange before expiry. Encryption
   alone cannot detect replacement of the entire database with an old copy.
3. **Cancellation.** Disconnect detection is cooperative. Already-sent text
   cannot be recalled and a synchronous provider may keep computing. Test
   disconnect propagation and worker timeouts through the actual proxy.
4. **Frameworks and observability.** The local graph used a benign synthetic
   assistant reply. Model-generated data can reach intermediate nodes,
   callbacks or checkpoints before the wrapper sees the final response.
   Inspect those components, HTTP access logs, metrics and traces in staging
   before handling sensitive data. Keep unreviewed capture disabled.
5. **Other providers.** OpenAI-compatible, Anthropic and Gemini coverage uses
   simulated responses. Validate the selected versions with synthetic data
   and check longer editing workflows before enabling external destinations.
