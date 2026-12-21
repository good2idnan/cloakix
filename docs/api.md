# REST API

For chat and reversible sessions, run the separate [experimental gateway](gateway.md).
The standard masking server does not expose session or restoration routes.

## Run

```bash
docker build -t cloakix .
docker run --read-only --tmpfs /tmp:rw,nosuid,nodev,size=128m \
  --cap-drop ALL --security-opt no-new-privileges \
  -p 127.0.0.1:8000:8000 -e CLOAKIX_API_KEY cloakix
```

Set `CLOAKIX_API_KEY` in the calling environment first, for example to the output of
`python -c "import secrets; print(secrets.token_urlsafe(32))"`. The server refuses to
listen on an address other than localhost without a key. Pass `--allow-no-key` only
when a trusted proxy authenticates every request.
Without Docker run `pip install "cloakix[ner,api]"`, then
`cloakix serve --host 127.0.0.1 --port 8000`.
Interactive docs are served at `http://localhost:8000/docs`.

Use the [local file commands](documents.md) for Office, PDF and batch jobs.
The image serves text requests and ships the Arabic and English models.
It runs as UID 65532 in a minimal Debian runtime. Use the HTTP health
endpoint for diagnostics. The runtime omits a shell, package manager
and SQLite extension. Run the optional SQLite gateway on a full Python
installation. See the [review and offline tests](phase-4-security-review.md).
The [playground](phase-4-validation.md#local-playground) is a separate loopback app.

## Endpoints

All three POST routes accept the optional `language_hint` field. It must match an
enabled language and applies to every text in a batch. See the
[multilingual pilot](multilingual.md) for configuration and examples.
An injected masker also exposes its [registered entity types](custom-packs.md).

| Method | Path | Body | Returns |
|---|---|---|---|
| `POST` | `/v1/mask` | `{"text", "operator"?, "known"?}` | `masked_text` + `entities` |
| `POST` | `/v1/mask/batch` | `{"texts": [...], "operator"?}` (≤ 100) | `results[]` |
| `POST` | `/v1/analyze` | `{"text", "known"?}` | `entities` only |
| `GET` | `/v1/entities` | | supported types |
| `GET` | `/health` | | `{"status": "ok"}` |

## Example

```http
POST /v1/mask
Content-Type: application/json
X-API-Key: change-me

{"text": "اسمي أحمد، جوالي 0551234567"}
```

```json
{
  "masked_text": "اسمي <PERSON_1>، جوالي <PHONE_1>",
  "entities": [
    {"type": "PERSON", "start": 5,  "end": 9,  "score": 0.9719, "recognizer": "ner_ar"},
    {"type": "PHONE",  "start": 17, "end": 27, "score": 1.0,    "recognizer": "phone_sa"}
  ]
}
```

`start`/`end` are character offsets into the text you sent. Original values are never returned
or logged, and validation errors (HTTP 422) report only the field and the reason, never the text.

`known` accepts up to 200 values (each up to 200 characters), keyed by identifier type such as
`PERSON`, `PHONE` or `MRN`.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `CLOAKIX_LANGUAGES` | `ar,en` | Language packs |
| `CLOAKIX_REGIONS` | `gcc,eg` | Regions |
| `CLOAKIX_DOMAINS` | `healthcare` | Domains |
| `CLOAKIX_NER` | `auto` | `auto`, `true` or `false` |
| `CLOAKIX_MULTILINGUAL_NER` | `false` | Set to `true` for the experimental shared model with compatible languages and NER enabled. |
| `CLOAKIX_OPERATOR` | `tag` | Default operator |
| `CLOAKIX_API_KEY` | *(none)* | If set, required in the `X-API-Key` header. Required to listen beyond localhost. |
| `CLOAKIX_MAX_TEXT_LENGTH` | `20000` | Maximum characters per text |
| `CLOAKIX_MAX_BATCH_SIZE` | `100` | Maximum texts per batch |
| `CLOAKIX_MAX_KNOWN_VALUES` | `200` | Maximum `known` values per request |
| `CLOAKIX_MAX_BATCH_CHARS` | `100000` | Maximum total characters per batch request |

The key is checked before the request body is read. `/health`, `/v1/entities` and the
interactive docs stay public. Bodies are limited to 12 bytes per allowed character plus
64 KB, about 1.3 MB with the defaults. Larger bodies get HTTP 413.

Run the API inside your own network. Put a TLS-terminating proxy in front of it if it is
reachable from other machines, with rate limits.

**Capacity:** with the NER models, one worker processes roughly 4,000 characters per second
on a CPU (a typical comment takes about 40 ms). Requests share the models, so for parallel
traffic run more workers or containers (`cloakix serve --workers 2`, ~700 MB RAM each).
