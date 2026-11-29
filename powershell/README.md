# PowerShell Examples

PowerShell 7+ examples for calling the General Validation v1 REST API and triggering Fabric validation runs.

## Files

- [`Check-Access.ps1`](./Check-Access.ps1) — Verifies your Microsoft Entra token (`GET /api/v1/organization/access`) and lists active Table Pairs.
- [`Invoke-ValidationRun.ps1`](./Invoke-ValidationRun.ps1) — Prepares a Run, starts your Fabric validation pipeline, records the Fabric job ID, polls until completion, prints Test verdicts, and exits non-zero on `failed` or `error`.

## Authentication options

Both scripts resolve Entra bearer tokens in this order:

1. **Pre-acquired tokens** in environment variables:
   - `GV_ACCESS_TOKEN` (resource `api://78d5d8af-9dd6-49dd-b06c-38c3a3c707af`)
   - `FABRIC_ACCESS_TOKEN` (resource `https://api.fabric.microsoft.com`, required by `Invoke-ValidationRun.ps1`)
2. **Entra client credentials**: `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, and `AZURE_CLIENT_SECRET`.
3. **Azure CLI (`az`)**: falls back to `az account get-access-token --resource ...` when signed in via `az login` or managed identity.

## Usage

### Verify access and list Table Pairs (`GV.APIReader` or higher)

```powershell
./powershell/Check-Access.ps1
```

### Run validation for an existing Table Pair (`GV.APIContributor` + Fabric Contributor/Member/Admin)

```powershell
./powershell/Invoke-ValidationRun.ps1 -PairId "<table-pair-uuid>"
```

Optional flags:

- `-RunId "<uuid>"` — client-chosen Run ID for idempotent retries
- `-PollIntervalSeconds 10` — seconds between status polls (default `10`)
- `-TimeoutSeconds 1800` — max wait time before timing out (default `1800`)
- `-NoWait` — exit `0` after starting the Fabric pipeline and recording the job ID

Exit codes:

- `0` — Run `passed` (or `-NoWait` succeeded)
- `1` — Run `failed`
- `2` — Run `error`, timeout, or API/configuration failure
