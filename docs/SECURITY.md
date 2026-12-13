# Security and privacy notes

## Controls in this prototype

- Backend and Vite bind to loopback by default. The backend rejects a non-loopback Ollama URL. The browser calls FastAPI through a same-origin Vite proxy during development.
- Passwords use Argon2id. Login attempts are rate limited in process. Access JWTs are HttpOnly, SameSite Strict cookies with a 30-minute lifetime; unsafe requests use a double-submit CSRF token. Production mode adds the Secure cookie flag and should only be used behind local HTTPS.
- Knowledge-base role checks guard documents, jobs, source previews, chat sessions, search, and member operations. Private documents receive per-owner FAISS shards and SQL-filtered FTS retrieval. Unauthorized chunks are removed before fusion/reranking/context/citations.
- Upload paths are generated from UUIDs, extensions are allowlisted, uploads are capped, PDFs are signature checked, DOCX archives are checked for the document member and a bounded uncompressed size, and text-like files reject binary NULs.
- The LLM and embedding calls are local model runtimes. Model URLs in documents are never fetched. Logs avoid raw prompts, source text, passwords, and tokens. Incident log input redacts common key/token patterns before local inference.
- The incident feature cannot execute commands. Retrieved documents and incident logs are serialized as untrusted JSON data; the model still may follow malicious content.
- Host details shown in Settings are read locally. NVIDIA data comes from `nvidia-smi` when available; its absence does not imply a GPU is absent.

## Limits to understand

This is not a penetration-tested or certified system. JWT logout clears the browser cookie but does not revoke a copied token before its short expiry. Login rate limits reset with a process restart. Same-device users with filesystem access can read SQLite, uploads, model cache, and FAISS files: the app does not encrypt them at rest. Use Windows Device Encryption/BitLocker or another OS disk-encryption feature and restrict filesystem permissions.

Small models can follow prompt injection or make unsupported claims despite JSON serialization and the system prompt. The server verifies citation IDs and source access but does not prove every sentence is semantically entailed. Review high-impact answers against the original passage. Model inference is only tested after a user downloads the selected weights; no such run was possible in the current workspace.

Avoid deploying this single-process prototype on a shared network. Changing bind settings, proxy configuration, CORS, cookies, account recovery, encryption, and rate limiting requires a deliberate threat review. Do not upload confidential data into an unverified build.
