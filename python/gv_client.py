"""Minimal stdlib client for the General Validation v1 API and Fabric pipeline trigger.

Canonical OpenAPI specification:
  https://docs.generalvalidation.com/api/openapi.json
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Any, Callable

DEFAULT_API_BASE_URL = "https://api.generalvalidation.com"
DEFAULT_FABRIC_API_BASE_URL = "https://api.fabric.microsoft.com"

GV_API_CLIENT_ID = "78d5d8af-9dd6-49dd-b06c-38c3a3c707af"
GV_API_SCOPE = f"api://{GV_API_CLIENT_ID}/.default"
FABRIC_API_SCOPE = "https://api.fabric.microsoft.com/.default"

TERMINAL_RUN_STATUSES = frozenset({"passed", "failed", "error"})
RETRYABLE_HTTP_STATUSES = frozenset({429, 503})


@dataclass
class ApiProblemError(RuntimeError):
    """Structured error parsed from RFC 9457 application/problem+json responses."""

    status: int
    code: str | None
    title: str | None
    detail: str | None
    request_id: str | None
    problem_type: str | None = None
    diagnostics: dict[str, Any] | None = None

    def __str__(self) -> str:
        parts = [f"HTTP {self.status}"]
        if self.code:
            parts.append(self.code)
        if self.detail:
            parts.append(self.detail)
        elif self.title:
            parts.append(self.title)
        if self.request_id:
            parts.append(f"(requestId={self.request_id})")
        return ": ".join(parts[:2]) + (f" - {' '.join(parts[2:])}" if len(parts) > 2 else "")


def mask_secret(value: str) -> None:
    """Register a secret with CI log masking when running in GitHub Actions."""
    if not value:
        return
    if os.environ.get("GITHUB_ACTIONS", "").lower() == "true":
        print(f"::add-mask::{value}", flush=True)


def acquire_token(
    scope: str,
    *,
    env_var: str | None = None,
    timeout: float = 30.0,
) -> str:
    """Acquire a Microsoft Entra bearer token for the given scope.

    Resolution order:
    1. Pre-acquired token in `env_var` (for example, `GV_ACCESS_TOKEN`).
    2. OAuth2 client credentials via `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, and
       `AZURE_CLIENT_SECRET`.
    3. `azure.identity.DefaultAzureCredential` when `azure-identity` is installed.
    """
    if env_var:
        direct = os.environ.get(env_var, "").strip()
        if direct:
            return direct

    tenant_id = os.environ.get("AZURE_TENANT_ID", "").strip()
    client_id = os.environ.get("AZURE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("AZURE_CLIENT_SECRET", "").strip()
    if tenant_id and client_id and client_secret:
        token_url = f"https://login.microsoftonline.com/{urllib.parse.quote(tenant_id)}/oauth2/v2.0/token"
        form = urllib.parse.urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
                "scope": scope,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            token_url,
            data=form,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", errors="replace")
            finally:
                exc.close()
            try:
                err = json.loads(body)
                desc = err.get("error_description") or err.get("error") or body
            except json.JSONDecodeError:
                desc = body
            raise RuntimeError(
                f"Microsoft Entra token request failed (HTTP {exc.code}): {desc}"
            ) from None
        token = data.get("access_token")
        if not token:
            raise RuntimeError("Microsoft Entra token response did not include access_token.")
        return str(token)

    try:
        from azure.identity import DefaultAzureCredential  # type: ignore[import-not-found]
    except ImportError:
        env_hint = f"set {env_var}, " if env_var else ""
        raise RuntimeError(
            f"Unable to acquire Entra token for scope '{scope}'. "
            f"Either {env_hint}set AZURE_TENANT_ID/AZURE_CLIENT_ID/AZURE_CLIENT_SECRET, "
            "or install azure-identity for DefaultAzureCredential."
        ) from None

    credential = DefaultAzureCredential()
    return credential.get_token(scope).token


def _parse_retry_after(headers: Any, default_delay: float) -> float:
    raw = headers.get("Retry-After") if headers else None
    if raw is not None:
        try:
            seconds = float(raw)
            if seconds > 0:
                return min(seconds, 60.0)
        except ValueError:
            pass
    return default_delay


def _extract_problem(exc: urllib.error.HTTPError) -> ApiProblemError:
    raw = exc.read().decode("utf-8", errors="replace")
    header_request_id = exc.headers.get("X-Request-Id") if exc.headers else None
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        payload = {}
    if isinstance(payload, dict) and any(k in payload for k in ("code", "detail", "title", "requestId")):
        return ApiProblemError(
            status=int(payload.get("status") or exc.code),
            code=payload.get("code"),
            title=payload.get("title"),
            detail=payload.get("detail"),
            request_id=payload.get("requestId") or header_request_id,
            problem_type=payload.get("type"),
            diagnostics=payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else None,
        )
    return ApiProblemError(
        status=exc.code,
        code=None,
        title=exc.reason,
        detail=raw.strip() or None,
        request_id=header_request_id,
    )


def _request(
    method: str,
    url: str,
    *,
    bearer_token: str,
    json_body: dict[str, Any] | None = None,
    timeout: float = 30.0,
    max_retries: int = 3,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[int, dict[str, str], Any]:
    headers = {
        "Authorization": f"Bearer {bearer_token}",
        "Accept": "application/json",
    }
    data: bytes | None = None
    if json_body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(json_body).encode("utf-8")

    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                parsed = json.loads(raw) if raw.strip() else None
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, resp_headers, parsed
        except urllib.error.HTTPError as exc:
            try:
                if exc.code in RETRYABLE_HTTP_STATUSES and attempt < max_retries:
                    delay = _parse_retry_after(exc.headers, default_delay=float(2 ** attempt))
                    sleep_fn(delay)
                    continue
                raise _extract_problem(exc) from None
            finally:
                exc.close()

    raise RuntimeError(f"Request {method} {url} exhausted retries.")


class GeneralValidationClient:
    """Thin client for the General Validation v1 REST API."""

    def __init__(
        self,
        bearer_token: str,
        *,
        base_url: str = DEFAULT_API_BASE_URL,
        timeout: float = 30.0,
        max_retries: int = 3,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.bearer_token = bearer_token
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.sleep_fn = sleep_fn

    def _call(self, method: str, path: str, *, json_body: dict[str, Any] | None = None) -> Any:
        _, _, payload = _request(
            method,
            f"{self.base_url}{path}",
            bearer_token=self.bearer_token,
            json_body=json_body,
            timeout=self.timeout,
            max_retries=self.max_retries,
            sleep_fn=self.sleep_fn,
        )
        return payload

    def get_access(self) -> dict[str, Any]:
        return self._call("GET", "/api/v1/organization/access")

    def get_settings(self) -> dict[str, Any] | None:
        return self._call("GET", "/api/v1/fabric/settings")

    def list_pairs(self) -> list[dict[str, Any]]:
        page = self._call("GET", "/api/v1/fabric/pairs")
        return list(page.get("items", []))

    def prepare_run(
        self,
        *,
        pair_id: str | None = None,
        payload: dict[str, Any] | None = None,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        if pair_id and payload:
            raise ValueError("Provide either pair_id or payload, not both.")
        body: dict[str, Any]
        if payload is not None:
            body = dict(payload)
            body.setdefault("id", run_id or str(uuid.uuid4()))
        elif pair_id:
            body = {"id": run_id or str(uuid.uuid4()), "pair_id": pair_id}
        else:
            raise ValueError("Either pair_id or payload is required.")
        return self._call("POST", "/api/v1/fabric/runs", json_body=body)

    def regenerate_report_token(self, run_id: str) -> str:
        resp = self._call("POST", f"/api/v1/fabric/runs/{urllib.parse.quote(run_id)}:regenerate-report-token")
        return str(resp["token"])

    def record_submission(self, run_id: str, job_id: str) -> dict[str, Any]:
        return self._call(
            "POST",
            f"/api/v1/fabric/runs/{urllib.parse.quote(run_id)}/submission",
            json_body={"job_id": job_id},
        )

    def get_run(self, run_id: str) -> dict[str, Any]:
        return self._call("GET", f"/api/v1/fabric/runs/{urllib.parse.quote(run_id)}")

    def wait_for_run(
        self,
        run_id: str,
        *,
        poll_interval_seconds: float = 10.0,
        timeout_seconds: float = 1800.0,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> dict[str, Any]:
        deadline = monotonic_fn() + timeout_seconds
        while True:
            run = self.get_run(run_id)
            if run.get("status") in TERMINAL_RUN_STATUSES:
                return run
            remaining = deadline - monotonic_fn()
            if remaining <= 0:
                raise TimeoutError(
                    f"Run {run_id} did not reach a terminal status within {timeout_seconds:.0f}s "
                    f"(last status: {run.get('status')})."
                )
            self.sleep_fn(min(poll_interval_seconds, remaining))


def extract_job_id_from_location(location: str | None) -> str:
    """Extract the Fabric job instance ID from the last path segment of the Location header."""
    if not location:
        raise RuntimeError("Fabric pipeline start response did not include a Location header.")
    parsed = urllib.parse.urlparse(location.strip())
    segments = [seg for seg in parsed.path.split("/") if seg]
    if not segments:
        raise RuntimeError(f"Could not extract Fabric job_id from Location header: {location!r}")
    return segments[-1]


def start_fabric_validation_pipeline(
    *,
    fabric_token: str,
    workspace_id: str,
    pipeline_id: str,
    run_id: str,
    payload_base64: str,
    report_token: str,
    fabric_base_url: str = DEFAULT_FABRIC_API_BASE_URL,
    timeout: float = 30.0,
    max_retries: int = 3,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str:
    """Start the General Validation pipeline in Fabric and return its Fabric job instance ID."""
    url = (
        f"{fabric_base_url.rstrip('/')}/v1/workspaces/{urllib.parse.quote(workspace_id)}"
        f"/items/{urllib.parse.quote(pipeline_id)}/jobs/instances?jobType=Pipeline"
    )
    body = {
        "executionData": {
            "parameters": {
                "mode": "run",
                "payload_base64": payload_base64,
                "run_id": run_id,
                "report_token": report_token,
            }
        }
    }
    _, headers, _ = _request(
        "POST",
        url,
        bearer_token=fabric_token,
        json_body=body,
        timeout=timeout,
        max_retries=max_retries,
        sleep_fn=sleep_fn,
    )
    return extract_job_id_from_location(headers.get("location"))
