#!/usr/bin/env python3
"""Verify Entra authentication against the General Validation API and list Table Pairs."""

from __future__ import annotations

import os
import sys

from gv_client import (
    ApiProblemError,
    DEFAULT_API_BASE_URL,
    GV_API_SCOPE,
    GeneralValidationClient,
    acquire_token,
)


def main() -> int:
    try:
        token = acquire_token(GV_API_SCOPE, env_var="GV_ACCESS_TOKEN")
        base_url = os.environ.get("GV_API_BASE_URL", DEFAULT_API_BASE_URL)
        client = GeneralValidationClient(token, base_url=base_url)

        access = client.get_access()
        principal = access["principal"]
        print(
            f"Authenticated as {principal['kind']} "
            f"(effectiveRole={principal['effectiveRole']})"
        )

        pairs = client.list_pairs()
        print(f"Active Table Pairs: {len(pairs)}")
        for pair in pairs:
            print(f"  - {pair['id']}  {pair['name']}")
        return 0
    except (ApiProblemError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
