# General Validation API Examples

Runnable examples for automating [General Validation](https://generalvalidation.com) source-to-target reconciliation in Microsoft Fabric using the public v1 REST API and Microsoft Entra workload identities.

- **API documentation:** https://docs.generalvalidation.com/api/overview
- **Author Table Pairs and Tests:** https://docs.generalvalidation.com/api/author-tests
- **Run validation from code:** https://docs.generalvalidation.com/api/run-validation
- **Connect an AI agent (MCP):** https://docs.generalvalidation.com/validate-data/connect-your-agent
- **Canonical OpenAPI specification (3.1):** https://docs.generalvalidation.com/api/openapi.json
- **API base URL:** `https://api.generalvalidation.com`

> This repository does not mirror `openapi.json`. Always generate typed clients or inspect schemas directly from the canonical URL (`https://docs.generalvalidation.com/api/openapi.json`) so your tooling stays aligned with the current contract.

## Repository layout

| Directory | What it covers |
| --- | --- |
| [`auth/`](./auth/) | Microsoft Entra workload identity setup and app role assignment (`GV.APIReader`, `GV.APIContributor`, `GV.APIOwner`) |
| [`python/`](./python/) | Zero-dependency Python 3.10+ client and CLI scripts (`check_access.py`, `run_validation.py`) with optional `azure-identity` support and unit tests |
| [`powershell/`](./powershell/) | PowerShell 7+ scripts (`Check-Access.ps1`, `Invoke-ValidationRun.ps1`) for Entra auth, preparing Runs, starting Fabric pipelines, and polling verdicts |
| [`ci/github-actions/`](./ci/github-actions/) | Self-contained GitHub Actions workflow using OIDC Workload Identity Federation (`azure/login`) — no client secrets |
| [`ci/azure-devops/`](./ci/azure-devops/) | Self-contained Azure Pipelines YAML using `AzureCLI@2` Workload Identity Federation |
| [`codegen/`](./codegen/) | One-liners to generate typed TypeScript, Python, and C# clients directly from `https://docs.generalvalidation.com/api/openapi.json` |

## Authentication at a glance

General Validation uses Microsoft Entra bearer tokens and does not issue API keys.

| Setting | Value |
| --- | --- |
| API application (client) ID | `78d5d8af-9dd6-49dd-b06c-38c3a3c707af` |
| OAuth2 scope (client credentials / OIDC) | `api://78d5d8af-9dd6-49dd-b06c-38c3a3c707af/.default` |
| Resource / audience (Managed Identity / `az`) | `api://78d5d8af-9dd6-49dd-b06c-38c3a3c707af` |
| Application roles (cumulative) | `GV.APIReader`, `GV.APIContributor`, `GV.APIOwner` |
| Fabric REST API resource (to start Runs) | `https://api.fabric.microsoft.com` |

See [`auth/README.md`](./auth/README.md) and the [API authentication docs](https://docs.generalvalidation.com/api/authentication) for setup instructions.

## Interactive authoring with the MCP server vs. API automation

- **Interactive agent authoring (MCP server):** Connect coding agents to General Validation's metadata-only MCP server (https://docs.generalvalidation.com/validate-data/connect-your-agent) to discover Fabric Tables, create and edit Table Pairs and eighteen deterministic Tests, and read Run verdicts. No customer table rows or exact aggregate values reach the AI model provider, and agents cannot delete Table Pairs or Tests, change test sets, or start Runs over MCP.
- **Unattended CI and pipeline execution (this repository):** Use the Python, PowerShell, GitHub Actions, and Azure Pipelines examples below with Microsoft Entra workload identities to prepare Runs, invoke your Fabric validation pipeline, and poll verdicts automatically.

## How a validation Run works via API

General Validation is a metadata-only SaaS. Because the API holds no access to your Fabric tenant or OneLake, your workload starts the validation pipeline in your own Fabric workspace:

1. **Prepare the Run** — `POST /api/v1/fabric/runs` with a client-chosen UUID and either `pair_id` or inline `source`/`target` tables and `test_set_id`. Returns `payload_base64`, a one-time `report.token`, and `settings` (`workspace_id`, `pipeline_id`).
2. **Start the Fabric pipeline** — `POST https://api.fabric.microsoft.com/v1/workspaces/{workspace_id}/items/{pipeline_id}/jobs/instances?jobType=Pipeline` with your Fabric bearer token and parameters `mode="run"`, `payload_base64`, `run_id`, and `report_token`.
3. **Record the Fabric job** — extract `job_id` from the last path segment of Fabric's `Location` response header and call `POST /api/v1/fabric/runs/{run_id}/submission`.
4. **Poll for the verdict** — `GET /api/v1/fabric/runs/{run_id}` until `status` is `passed`, `failed`, or `error`, then inspect `result.results`.

> Treat `report.token` and bearer tokens as secrets. Keep them out of logs, CI outputs, and source control.

## Quick one-liner: generate a typed client

TypeScript:

```bash
npx openapi-typescript https://docs.generalvalidation.com/api/openapi.json -o src/gv-api.d.ts
```

C# (Microsoft Kiota):

```bash
kiota generate -l CSharp -c GeneralValidationClient -n GeneralValidation.ApiClient -d https://docs.generalvalidation.com/api/openapi.json -o ./src/Generated
```

See [`codegen/README.md`](./codegen/README.md) for Python, OpenAPI Generator, and Postman/Bruno instructions.

## Data boundary and security

Exact table values and mismatched rows remain in your Results Lakehouse in OneLake. The API returns only configuration, Run status, and Result metadata (verdicts, compared/mismatch counts, and reason codes).

- Security architecture: https://docs.generalvalidation.com/administration/security
- Report a security issue: security@generalvalidation.com

## License

MIT — see [`LICENSE`](./LICENSE).
