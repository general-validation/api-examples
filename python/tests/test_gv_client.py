"""Offline unit tests for gv_client.py and run_validation.py."""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gv_client  # noqa: E402
import run_validation  # noqa: E402


class FakeResponse:
    def __init__(self, status: int, body: object = None, headers: dict[str, str] | None = None) -> None:
        self.status = status
        self._raw = b"" if body is None else json.dumps(body).encode("utf-8")
        self.headers = Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def make_http_error(
    url: str,
    status: int,
    body: dict[str, object],
    headers: dict[str, str] | None = None,
) -> urllib.error.HTTPError:
    msg = Message()
    for key, value in (headers or {}).items():
        msg[key] = value
    return urllib.error.HTTPError(
        url,
        status,
        f"HTTP {status}",
        msg,
        io.BytesIO(json.dumps(body).encode("utf-8")),
    )


class GvClientTests(unittest.TestCase):
    def test_extract_job_id_from_location(self) -> None:
        location = (
            "https://api.fabric.microsoft.com/v1/workspaces/ws-1/items/pipe-1"
            "/jobs/instances/11111111-2222-3333-4444-555555555555?api-version=1"
        )
        self.assertEqual(
            gv_client.extract_job_id_from_location(location),
            "11111111-2222-3333-4444-555555555555",
        )

    def test_start_fabric_pipeline_sends_documented_parameters(self) -> None:
        captured: list[tuple[str, str, dict[str, object]]] = []

        def fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
            captured.append((req.get_method(), req.full_url, json.loads(req.data.decode("utf-8"))))
            return FakeResponse(
                202,
                headers={
                    "Location": "https://api.fabric.microsoft.com/v1/workspaces/ws/items/pipe/jobs/instances/job-abc"
                },
            )

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            job_id = gv_client.start_fabric_validation_pipeline(
                fabric_token="fabric-tok",
                workspace_id="ws-123",
                pipeline_id="pipe-456",
                run_id="run-789",
                payload_base64="ZW5jb2RlZA==",
                report_token="a" * 64,
            )

        self.assertEqual(job_id, "job-abc")
        method, url, body = captured[0]
        self.assertEqual(method, "POST")
        self.assertEqual(
            url,
            "https://api.fabric.microsoft.com/v1/workspaces/ws-123/items/pipe-456/jobs/instances?jobType=Pipeline",
        )
        self.assertEqual(
            body,
            {
                "executionData": {
                    "parameters": {
                        "mode": "run",
                        "payload_base64": "ZW5jb2RlZA==",
                        "run_id": "run-789",
                        "report_token": "a" * 64,
                    }
                }
            },
        )

    def test_retries_429_using_retry_after(self) -> None:
        calls = 0
        sleeps: list[float] = []

        def fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
            nonlocal calls
            calls += 1
            if calls == 1:
                raise make_http_error(
                    req.full_url,
                    429,
                    {"code": "rate.limited", "detail": "Too many requests", "requestId": "req-1"},
                    headers={"Retry-After": "3"},
                )
            return FakeResponse(200, {"principal": {"kind": "service_principal", "effectiveRole": "reader"}})

        client = gv_client.GeneralValidationClient("tok", sleep_fn=sleeps.append)
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            access = client.get_access()

        self.assertEqual(calls, 2)
        self.assertEqual(sleeps, [3.0])
        self.assertEqual(access["principal"]["effectiveRole"], "reader")

    def test_parses_rfc9457_problem_without_leaking_token(self) -> None:
        secret_token = "super-secret-bearer-token"

        def fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
            raise make_http_error(
                req.full_url,
                403,
                {
                    "type": "https://docs.generalvalidation.com/errors/auth.forbidden",
                    "title": "Forbidden",
                    "status": 403,
                    "code": "auth.forbidden",
                    "detail": "Missing GV.APIContributor role.",
                    "instance": "/api/v1/fabric/runs",
                    "requestId": "req-xyz",
                },
            )

        client = gv_client.GeneralValidationClient(secret_token)
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            with self.assertRaises(gv_client.ApiProblemError) as ctx:
                client.prepare_run(pair_id="pair-1")

        self.assertEqual(ctx.exception.code, "auth.forbidden")
        self.assertEqual(ctx.exception.request_id, "req-xyz")
        self.assertNotIn(secret_token, str(ctx.exception))


class RunValidationCliTests(unittest.TestCase):
    def _run_cli(
        self,
        *,
        final_status: str,
        omit_initial_report_token: bool = False,
    ) -> tuple[int, str, str, list[tuple[str, str]]]:
        report_token = "f" * 64
        gv_token = "gv-secret-token"
        fabric_token = "fabric-secret-token"
        requests_seen: list[tuple[str, str]] = []
        poll_count = 0

        def fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
            nonlocal poll_count
            requests_seen.append((req.get_method(), req.full_url))

            if req.full_url.endswith("/api/v1/fabric/runs") and req.get_method() == "POST":
                return FakeResponse(
                    201,
                    {
                        "id": "run-1",
                        "pair_id": "pair-1",
                        "status": "prepared",
                        "charge": "free",
                        "payload_base64": "cGF5bG9hZA==",
                        "report": None if omit_initial_report_token else {"token": report_token},
                        "settings": {"workspace_id": "ws-1", "pipeline_id": "pipe-1"},
                    },
                )
            if req.full_url.endswith("/api/v1/fabric/runs/run-1:regenerate-report-token"):
                return FakeResponse(200, {"token": report_token})
            if "api.fabric.microsoft.com" in req.full_url:
                return FakeResponse(
                    202,
                    headers={
                        "Location": "https://api.fabric.microsoft.com/v1/workspaces/ws-1/items/pipe-1/jobs/instances/job-999"
                    },
                )
            if req.full_url.endswith("/api/v1/fabric/runs/run-1/submission"):
                body = json.loads(req.data.decode("utf-8"))
                self.assertEqual(body, {"job_id": "job-999"})
                return FakeResponse(200, {"id": "run-1", "status": "submitted", "job_id": "job-999"})
            if req.full_url.endswith("/api/v1/fabric/runs/run-1") and req.get_method() == "GET":
                poll_count += 1
                if poll_count == 1:
                    return FakeResponse(200, {"id": "run-1", "status": "submitted"})
                result = None
                if final_status in {"passed", "failed"}:
                    result = {
                        "run_id": "run-1",
                        "pair_id": "pair-1",
                        "status": final_status,
                        "results": [
                            {
                                "test_id": "test-1",
                                "function": "COUNT_ROWS",
                                "status": final_status,
                                "reason_code": "equal" if final_status == "passed" else "different",
                                "compared_count": 100,
                                "mismatch_count": 0 if final_status == "passed" else 4,
                            }
                        ],
                    }
                return FakeResponse(
                    200,
                    {
                        "id": "run-1",
                        "status": final_status,
                        "error_code": "execution_failed" if final_status == "error" else None,
                        "result": result,
                    },
                )
            raise AssertionError(f"Unexpected request: {req.get_method()} {req.full_url}")

        stdout = io.StringIO()
        stderr = io.StringIO()
        env = {
            "GV_ACCESS_TOKEN": gv_token,
            "FABRIC_ACCESS_TOKEN": fabric_token,
        }
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch("urllib.request.urlopen", side_effect=fake_urlopen),
            mock.patch("time.sleep", return_value=None),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            code = run_validation.main(["--pair-id", "pair-1", "--poll-interval", "0.01"])

        out_text = stdout.getvalue()
        err_text = stderr.getvalue()
        for secret in (report_token, gv_token, fabric_token):
            self.assertNotIn(secret, out_text)
            self.assertNotIn(secret, err_text)
        return code, out_text, err_text, requests_seen

    def test_passed_run_exits_zero(self) -> None:
        code, out_text, _, _ = self._run_cli(final_status="passed")
        self.assertEqual(code, 0)
        self.assertIn("COUNT_ROWS", out_text)
        self.assertIn("status=passed", out_text)

    def test_failed_run_exits_one(self) -> None:
        code, out_text, _, _ = self._run_cli(final_status="failed")
        self.assertEqual(code, 1)
        self.assertIn("mismatches=4", out_text)

    def test_errored_run_exits_two(self) -> None:
        code, _, err_text, _ = self._run_cli(final_status="error")
        self.assertEqual(code, 2)
        self.assertIn("execution_failed", err_text)

    def test_regenerates_report_token_on_idempotent_retry(self) -> None:
        code, _, _, seen = self._run_cli(final_status="passed", omit_initial_report_token=True)
        self.assertEqual(code, 0)
        self.assertTrue(any(url.endswith(":regenerate-report-token") for _, url in seen))


if __name__ == "__main__":
    unittest.main()
