# Owner credentials and guest access

## Change the existing owner's email and password in your browser

On your private Windows PC, close any running NexusRAG server and double-click **Set-New-Account.cmd** in the project folder. The launcher reuses or builds the UI and uses the existing signed, one-time desktop launch to open the account form. Enter a new email and password (minimum six characters), confirm, and save. Your old credentials and sessions become invalid only when the change succeeds. No old password, Gmail or OTP is required. If already signed in as the owner, use Change owner account in the sidebar. An anonymous or guest browser cannot change the owner. Six-character passwords are permitted for this localhost demo; a longer unique password is safer, especially on shared or enterprise systems.

### Optional terminal utility

Stop the application first (Ctrl+C for the foreground release). On your private Windows account, after pulling the release and migrating the existing database, run:

```powershell
cd "D:\NexusRAG AI"
.\backend\.venv\Scripts\python.exe scripts\change-owner-credentials.py
```

Enter a new email and a new unique password of at least 6 characters; confirm the password and type YES. Password input is hidden. The utility checks for an existing current file-based SQLite database, creates a verified backup, and updates the sole active owner's existing row in a transaction. The user ID, ownership, memberships, documents and chat history are unchanged. Old password-bound JWTs and launch grants become invalid; pending OTPs are removed. Historical protected backups may still contain the old hashed credentials, so keep backups private. No Gmail configuration is required. The new address is not verified by this local utility; it must be an inbox you control if you use email recovery later.

Build the UI if necessary and use scripts/start-release.ps1 to test normal sign-in with new credentials, or scripts/start-workspace.ps1 for local passwordless launch. Do not publish credentials, .env files or backups.

## Guest demo

The sign-in screen includes Continue as Guest (after initial owner setup). It opens a distinct responsive, read-only demo UI using four built-in synthetic documents. The guest cookie is opaque, short-lived (30 minutes), and never accepted by private API authentication. Starting a guest session clears the browser's ordinary access cookie. The backend does not query the real workspace database or document indexes for guest requests. A fixed lexical retriever selects demo passages, and the existing source-validated local Ollama generation service answers from those passages. It is a lightweight demonstration of retrieval and citation validation, not a benchmark of the full private FAISS/hybrid pipeline. If Ollama is unavailable, the UI reports an error instead of inventing an answer.

Each guest session allows ten questions (attempts count), no uploads, no user/admin actions, and no persistent chat history. Demo questions and answers are stored only in the current page; refresh starts a fresh demo. Session counters are process-local; restart clears them. A global creation limit and one guest generation at a time protect the 8 GB laptop. Guest mode is for the localhost installation, not a public multi-tenant hosted service. Use Back to sign in to end the guest session. Protect the Windows account and browser profile as usual.

No schema migration is added by these features. Automated tests exercise synthetic owner data, guest authorization, session limits and mocked browser/LLM flows; run real browser and local Ollama checks on the Windows installation before presenting the project.
