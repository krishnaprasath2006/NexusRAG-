# Local workspace mode

For the owner of a private Windows PC, password prompts can be skipped without removing authentication from the API. The OS account that can read the installation's private configuration is the trust boundary. Do not enable this mode for a shared or untrusted OS account.

1. Stop the existing server with Ctrl+C (or scripts/stop.ps1 for development services).
2. Pull the latest code, preserving uncommitted changes. Back up and migrate the database using scripts/backup-and-migrate.py. Build frontend with npm.cmd run build.
3. Run scripts/start-workspace.ps1. It starts the compiled loopback server and opens the default browser directly for the sole active owner. If zero or multiple active owners exist, it opens the normal setup/sign-in page rather than choosing an arbitrary identity.
4. Stop the server with Ctrl+C. To open a fresh workspace after logout or expiry, stop and run the launcher again.

No Gmail, OTP or internet is required for desktop launch. No account, password, document or chat history is deleted or changed. Existing password/OTP login remains available using scripts/start-release.ps1. A bare URL in a new browser without a session still requires authentication. The launcher issues a separately signed 90-second grant, passed in a URL fragment (not HTTP query), cleared by the UI and consumed exactly once using the existing durable nonce ledger. The grant is not a session cookie and cannot authorize ordinary API requests. Protect the local OS account, browser profile and private .env files; lock your PC when away. This is not public-network authentication.

CI uses synthetic database tests and mocked browser responses. Real Windows browser opening must be verified locally.
