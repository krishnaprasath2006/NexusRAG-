# Optional email OTP password recovery

NexusRAG remains offline-first. Login, documents and AI inference work locally without email. Password recovery is an optional exception requiring an internet connection and authenticated TLS SMTP. Only the recovery recipient, code and standard email metadata go to the configured mail provider; no documents, prompts or passwords are sent.

## Update an existing installation

Stop the server (Ctrl+C for compiled release; scripts/stop.ps1 for development). Preserve local edits and secrets. Pull the updated source, then run from the repository root:

```powershell
.\backend\.venv\Scripts\python.exe scripts\backup-and-migrate.py
if ($LASTEXITCODE -ne 0) { throw "Migration failed; do not start the new release." }
Push-Location frontend
npm.cmd run build
Pop-Location
```

Migration 0003 adds only the password recovery table. The migration helper first verifies an SQLite backup. Existing accounts and knowledge bases remain unchanged. Existing sessions issued by older builds must sign in again because new tokens are bound to the current password hash.

## Configure the email sender once

For Gmail, enable Google 2-Step Verification and create an app password if your account supports it: https://myaccount.google.com/apppasswords . An organization's policies or account security settings may make app passwords unavailable. Do not use your normal Google password or send an app password to chat.

```powershell
.\backend\.venv\Scripts\python.exe scripts\configure-recovery-email.py
.\scripts\start-release.ps1
```

The helper asks for a Gmail sender address and an app password using hidden terminal input. It writes a separate ignored .env.recovery file, without overwriting .env or existing recovery settings. The sender need not be the recipient. If using another SMTP provider, create .env.recovery locally with these keys and provider-approved settings:

```dotenv
SMTP_HOST=smtp.example.test
SMTP_PORT=465
SMTP_SECURITY=ssl
SMTP_USERNAME=sender@example.test
SMTP_PASSWORD=replace-with-provider-app-password
SMTP_FROM=sender@example.test
```

Use ssl for implicit TLS or starttls for a TLS upgrade; no plaintext SMTP is supported. Keep this file restricted to the OS account that runs the app. Environment variables can override settings. Do not commit secrets.

## Reset a password

Open http://127.0.0.1:8000 (or your configured UI URL), click Forgot password, enter your existing registered email, click Send OTP. Enter the six-digit email code, then set and confirm a password of at least 12 characters. Sign in with the new password. The request message does not disclose whether an email is registered. Check inbox/spam and server logs if delivery fails; the UI cannot guarantee a provider accepted or delivered the message.

If you forgot the registered email too, the local OS owner can run the read-only scripts/list-accounts.py with the project's Python interpreter. There is no unauthenticated browser account listing or password recovery bypass. If the registered address is inaccessible, email OTP cannot recover that account.

## Security and validation

- Random six-digit codes expire in ten minutes; five submitted attempts per code, one use, 60-second account resend cooldown.
- SQLite stores only a keyed code digest, random nonce and timing/attempt metadata. The account cooldown and attempt counts persist across restarts. An additional shared process-local request budget applies to all addresses (eight requests per 15 minutes; resets on restart).
- Successful password reset updates the Argon2id hash atomically and invalidates all previous JWTs for that account; old hashes and plaintext passwords are never returned. TLS SMTP credentials are used only for sending.
- Generic responses for unknown addresses/cooldown; no OTP in API output, logs or repository. Delivery occurs after the response and failures are logged generically. This is not a public-network recovery service.
- Automated tests use synthetic accounts and mocked mail delivery. To verify real delivery, configure SMTP on the target machine and request a code to your own registered inbox. This has not been exercised by GitHub CI.
