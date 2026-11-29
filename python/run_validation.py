#!/usr/bin/env python3
"""Prepare a General Validation Run, start it in Microsoft Fabric, record the job, and poll for the verdict."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

from gv_client import (
    ApiProblemError,
    DEFAULT_API_BASE_URL,
    DEFAULT_FABRIC_API_BASE_URL,
    FABRIC_API_SCOPE,
    GV_API_SCOPE,
    GeneralValidationClient,
    acquire_token,
    mask_secret,
    start_fabric_validation_pipeline,
)


def _format_test_results(run: dict[str, Any]) -> list[str]:
    result = run.get("result")
    if not isinstance(result, dict):
        return []
    lines: list[str] = []
    for item in result.get("results", []):
        counts: list[str] = []
        if item.get("compared_count") is not None:
            counts.append(f"compared={item['compared_count']}")
        if item.get("mismatch_count") is not None:
            counts.append(f"mismatches={item['mismatch_count']}")
        suffix = f" ({', '.join(counts)})" if counts else ""
        lines.append(
            f"  - [{item['status']}] {item['function']} "
            f"reason={item['reason_code']}{suffix} (test_id={item['test_id']})"
        )
    return lines


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prepare, trigger in Microsoft Fabric, and wait for a General Validation Run."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--pair-id", help="UUID of an existing Table Pair to validate.")
    target.add_argument(
        "--request-file",
        type=Path,
        help="Path to a JSON request body for POST /api/v1/fabric/runs (for example, inline source/target + test_set_id).",
    )
    parser.add_argument(
        "--run-id",
        help="Optional client-chosen UUID for idempotent Run preparation.",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=10.0,
        help="Seconds between GET /api/v1/fabric/runs/{run_id} polls (default: 10).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=1800.0,
        help="Maximum seconds to wait for a terminal Run status (default: 1800).",
    )
    parser.add_argument(
        "--no-wait",
        action="store_true",
        help="Exit after starting the Fabric pipeline and recording the submission.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        gv_token = acquire_token(GV_API_SCOPE, env_var="GV_ACCESS_TOKEN")
        fabric_token = acquire_token(FABRIC_API_SCOPE, env_var="FABRIC_ACCESS_TOKEN")
        mask_secret(gv_token)
        mask_secret(fabric_token)

        api_base_url = os.environ.get("GV_API_BASE_URL", DEFAULT_API_BASE_URL)
        fabric_base_url = os.environ.get("FABRIC_API_BASE_URL", DEFAULT_FABRIC_API_BASE_URL)

        client = GeneralValidationClient(gv_token, base_url=api_base_url)

        if args.request_file:
            payload = json.loads(args.request_file.read_text(encoding="utf-8"))
            prepared = client.prepare_run(payload=payload, run_id=args.run_id)
        else:
            prepared = client.prepare_run(pair_id=args.pair_id, run_id=args.run_id)

        run_id = prepared["id"]
        pair_id = prepared["pair_id"]
        settings = prepared["settings"]

        report = prepared.get("report")
        if isinstance(report, dict) and report.get("token"):
            report_token = str(report["token"])
        else:
            # Idempotent retry of a prepared Run omits report.token; regenerate until submission.
            report_token = client.regenerate_report_token(run_id)
        mask_secret(report_token)

        print(f"Prepared Run {run_id} for Table Pair {pair_id} (charge={prepared.get('charge')}).")

        job_id = start_fabric_validation_pipeline(
            fabric_token=fabric_token,
            workspace_id=settings["workspace_id"],
            pipeline_id=settings["pipeline_id"],
            run_id=run_id,
            payload_base64=prepared["payload_base64"],
            report_token=report_token,
            fabric_base_url=fabric_base_url,
        )
        print(f"Started Fabric validation pipeline (job_id={job_id}).")

        client.record_submission(run_id, job_id)
        print(f"Recorded Fabric job submission for Run {run_id}.")

        if args.no_wait:
            return 0

        final_run = client.wait_for_run(
            run_id,
            poll_interval_seconds=args.poll_interval,
            timeout_seconds=args.timeout,
        )
        status = final_run.get("status")
        print(f"Run {run_id} finished with status={status}.")
        for line in _format_test_results(final_run):
            print(line)

        if status == "passed":
            return 0
        if status == "failed":
            return 1

        error_code = final_run.get("error_code")
        if error_code:
            print(f"Run error_code={error_code}", file=sys.stderr)
        return 2
    except (ApiProblemError, TimeoutError, ValueError, OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
