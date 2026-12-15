# Security and privacy notes

## Controls in the local-first release candidate

- Backend and Vite bind to loopback by default. The backend rejects a non-loopback Ollama URL. The browser calls FastAPI through a same-origin Vite proxy during development.
- Passwords use Argon2id. Login attempts are rate limited in process. Access JWTs are HttpOnly, SameSite Strict cookies with a 30-minute lifetime; unsafe requests use a double-submit CSRF token. Production mode adds the Secure cookie flag and should only be used behind local HTTPS.
- Knowledge-base role checks guard documents, jobs, source previews, chat sessions, search, and member operations. Private documents receive per-owner FAISS shards and SQL-filtered FTS retrieval. Unauthorized chunks are removed before fusion/reranking/context/citations.
- Upload paths are generated from UUIDs, extensions are allowlisted, uploads are capped, PDFs are signature checked, DOCX archives are checked for the document member and a bounded uncompressed size, and text-like files reject binary NULs.
- The LLM and embedding calls are local model runtimes. Model URLs in documents are never fetched. Logs avoid raw prompts, source text, passwords, and tokens. Incident log input redacts common key/token patterns before local inference.
- The incident feature cannot execute commands. Retrieved documents and incident logs are serialized as untrusted JSON data; the model still may follow malicious content.
- Host details shown in Settings are read locally. NVIDIA data comes from `nvidia-smi` when available; its absence does not imply a GPU is absent.

- The API rejects non-loopback Host headers, adds no-store, nosniff, no-referrer and frame-denial headers. Compiled local-release mode additionally uses a same-origin Content Security Policy and disables interactive API documentation. This is defense in depth, not a sandbox for untrusted document parsers.
- Local generation is serialized, with a bounded 20-second queue wait before returning a retryable service error. Incident descriptions and log text pass through common-pattern redaction before retrieval and inference; redaction is not comprehensive.

## Limits to understand

This is not a penetration-tested or certified system. Logout records the token's session ID in SQLite and rejects that token until expiration; revocation persists across restart. Login rate limits reset with a process restart. Same-device users with filesystem access can read SQLite, uploads, model cache, and FAISS files: the app does not encrypt them at rest. Use Windows Device Encryption/BitLocker or another OS disk-encryption feature and restrict filesystem permissions.

Small models can follow prompt injection or make unsupported claims despite JSON serialization and the system prompt. The server verifies authorized citation IDs and exact normalized evidence quotes; it cannot prove the evidence is true, relevant, complete, or semantically sufficient. Review high-impact answers against the original passage. Real inference requires installed local model weights and must be revalidated on the target machine after each release.

Do not expose this single-process local application on a shared network or the public internet. Changing bind settings, proxy configuration, CORS, cookies, account recovery, encryption, and rate limiting requires a deliberate threat review. Do not upload confidential data into an unverified build.
