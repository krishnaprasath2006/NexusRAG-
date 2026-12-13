"""Short local first-owner pairing code: never exposed through HTTP."""
from collections import defaultdict, deque
import hashlib
import hmac
import time

_failures: dict[str, deque[float]] = defaultdict(deque)


def owner_setup_code(secret: str) -> str | None:
    if not secret or len(secret) < 32 or secret.startswith("replace-"):
        return None
    code = hmac.new(secret.encode("utf-8"), b"nexusrag-local-owner-setup-v1", hashlib.sha256).hexdigest()[:12].upper()
    return f"{code[:6]}-{code[6:]}"


def _client_key(request) -> str:
    return request.client.host if request.client else "unknown"


def setup_allowed(request) -> bool:
    key = _client_key(request)
    now = time.monotonic()
    failures = _failures[key]
    while failures and failures[0] < now - 900:
        failures.popleft()
    return len(failures) < 5


def record_setup_failure(request) -> None:
    _failures[_client_key(request)].append(time.monotonic())


def clear_setup_failures(request) -> None:
    _failures.pop(_client_key(request), None)
