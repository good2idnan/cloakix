# Security Policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems, and never include real
personal data in a report. Use GitHub's private vulnerability reporting
("Security" tab → "Report a vulnerability") with:

- a description of the problem and its impact;
- steps to reproduce, using fictitious data only;
- the Cloakix version.

We aim to reply within 5 working days.

## A missed identifier is a security issue

If Cloakix fails to mask an identifier format that it claims to support, report it privately
as above. Replace real values with fictitious ones that have the same format.

## Using Cloakix safely

- See [document limits](docs/documents.md) before processing files. Keep inputs,
  outputs and temporary files private. Batch filenames are preserved. Review
  hidden sheets, unselected fields and OCR transcriptions before sharing.
- Process untrusted documents in isolated, resource-limited workers with current
  libraries and a trusted executable search path. Keep network access disabled
  after provisioning models and local OCR. Check for abandoned temporary files.
- Keep the playground on loopback. Use synthetic input. The browser, extensions
  and clipboard can retain text outside the application's control.

- Cloakix reduces the risk of exposing identifiers. It does **not** guarantee that every
  identifier is found. For high-risk releases, add human review.
- Masked text that you can link back to a person (for example with the `hash` operator and
  its key) is **pseudonymized**, not anonymized, under GDPR, Saudi PDPL and similar laws.
- Run the API inside your own network, set `CLOAKIX_API_KEY`, and do not log request bodies.
- Keep `CLOAKIX_HASH_KEY` in a secrets manager; anyone with the key can link hashed tokens.
