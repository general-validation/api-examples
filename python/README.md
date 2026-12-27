# Python Examples

Zero-dependency Python 3.10+ examples for the General Validation v1 REST API.

## Files

- [`gv_client.py`](./gv_client.py) — Small client wrapper for Microsoft Entra token acquisition, RFC 9457 (`application/problem+json`) error handling, `429`/`503` retries, and the prepare → start → record → poll workflow.
- [`check_access.py`](./check_access.py) — Verifies your Entra token against `GET /api/v1/organization/access` and lists active Table Pairs.
- [`run_validation.py`](./run_validation.py) — Prepares a Run, starts your Fabric validation pipeline, records the Fabric job ID, polls until completion, prints per-Test verdicts, and exits non-zero on failure or error.
- [`tests/test_gv_client.py`](./tests/test_gv_client.py) — Offline unit tests validating request payloads, header extraction, secret redaction, retry handling, and exit codes.

## Authentication options

`gv_client.py` resolves bearer tokens in this order:

1. **Pre-acquired tokens** (recommended in GitHub Actions / Azure DevOps with OIDC):
   - `GV_ACCESS_TOKEN` (for `api://78d5d8af-9dd6-49dd-b06c-38c3a3c707af`)
   - `FABRIC_ACCESS_TOKEN` (for `https://api.fabric.microsoft.com`, required by `run_validation.py`)
2. **Entra client credentials** (using Python stdlib, no extra packages required):
   - `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`
3. **`azure-identity` `DefaultAzureCredential`** (optional — ideal for Azure Managed Identity, Workload Identity Federation, or local `az login`):
   ```bash
   pip install -r python/requirements.txt
   ```

## Usage

### 1. Check access and list Table Pairs (`GV.APIReader` or higher)

```bash
python3 python/check_access.py
```

### 2. Run validation for an existing Table Pair (`GV.APIContributor` + Fabric Contributor/Member/Admin)

```bash
python3 python/run_validation.py --pair-id "<table-pair-uuid>"
```

Exit codes:

- `0` — Run `passed` (or `--no-wait` submitted cleanly)
- `1` — Run `failed` (one or more Tests failed)
- `2` — Run ended in `error`, timed out, or encountered an API/configuration failure

### 3. Run validation with inline source/target tables and a test set

Create a JSON request file (matching `POST /api/v1/fabric/runs` in the [run validation guide](https://docs.generalvalidation.com/api/run-validation)):

```json
{
  "source": {
    "workspace_id": "<source-workspace-id>",
    "lakehouse_id": "<source-lakehouse-id>",
    "path": "Tables/dbo/orders",
    "format": "delta"
  },
  "target": {
    "workspace_id": "<target-workspace-id>",
    "lakehouse_id": "<target-lakehouse-id>",
    "path": "Tables/silver/orders",
    "format": "delta"
  },
  "test_set_id": "<test-set-uuid>"
}
```

Then run:

```bash
python3 python/run_validation.py --request-file ./run-request.json
```

## Run the unit tests

```bash
python3 -m unittest discover -s python/tests -v
```
