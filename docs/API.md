# API guide

FastAPI OpenAPI UI: `http://127.0.0.1:8000/docs`. Responses use cookies; unsafe requests require the CSRF token returned by `/auth/csrf` (the frontend handles this automatically). Errors use a safe `detail.code` and `detail.message`; request IDs are returned in `X-Request-ID`.

```powershell
$api = 'http://127.0.0.1:8000/api/v1'
$csrf = Invoke-RestMethod "$api/auth/csrf" -SessionVariable session
$token = Read-Host 'Setup token from .env'
Invoke-RestMethod "$api/auth/bootstrap" -Method Post -WebSession $session -Headers @{'X-CSRF-Token'=$csrf.csrf_token} -ContentType 'application/json' -Body (@{bootstrap_token=$token;email='owner@example.test';password='replace-with-a-long-password';display_name='Local Owner'} | ConvertTo-Json)
```

The bootstrap token and password above are prompts/examples only. Generate secrets with `scripts/new-secrets.ps1`; do not use example values as credentials.

```powershell
# Create a knowledge base
$csrf = Invoke-RestMethod "$api/auth/csrf" -WebSession $session
$kb = Invoke-RestMethod "$api/knowledge-bases" -Method Post -WebSession $session -Headers @{'X-CSRF-Token'=$csrf.csrf_token} -ContentType 'application/json' -Body (@{name='Operations';description='Synthetic runbooks'} | ConvertTo-Json)

# Upload and watch its durable job
$csrf = Invoke-RestMethod "$api/auth/csrf" -WebSession $session
$upload = Invoke-RestMethod "$api/knowledge-bases/$($kb.id)/documents" -Method Post -WebSession $session -Headers @{'X-CSRF-Token'=$csrf.csrf_token} -Form @{file=Get-Item '.\demo_data\deployment_runbook.md';visibility='kb'}
Invoke-RestMethod "$api/jobs/$($upload.job_id)" -WebSession $session
Invoke-RestMethod "$api/knowledge-bases/$($kb.id)/jobs" -WebSession $session

# Search; results contain only authorized source passages
$csrf = Invoke-RestMethod "$api/auth/csrf" -WebSession $session
Invoke-RestMethod "$api/search" -Method Post -WebSession $session -Headers @{'X-CSRF-Token'=$csrf.csrf_token} -ContentType 'application/json' -Body (@{kb_id=$kb.id;query='What should I check for a 503 after a deployment?';mode='hybrid';top_k=5} | ConvertTo-Json)
```

For a shell-friendly multipart curl example (run after the session cookies have been saved in `cookies.txt`):

```sh
curl -b cookies.txt -c cookies.txt -H "X-CSRF-Token: $CSRF" \
  -F "file=@demo_data/deployment_runbook.md" -F "visibility=kb" \
  http://127.0.0.1:8000/api/v1/knowledge-bases/$KB_ID/documents
```

The owner can inspect `/system/metrics`, while any authenticated user can inspect `/models/status` for the configured local model and detected CPU/RAM/NVIDIA hardware. The application intentionally does not accept arbitrary model URLs, remote source URLs, command execution requests, or external inference provider settings.
