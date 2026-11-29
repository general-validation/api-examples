# GitHub Actions (OIDC Workload Identity Federation)

[`validate-fabric.yml`](./validate-fabric.yml) is a self-contained workflow that authenticates to Microsoft Entra via OIDC (no client secrets), prepares a General Validation Run, triggers your Microsoft Fabric validation pipeline, records the Fabric job ID, polls for the verdict, and fails the workflow if any Test fails or errors.

## Prerequisites

1. Create an Entra app registration in the same tenant as your General Validation Organization:
   - Assign the **`GV.APIContributor`** application role for General Validation API (`78d5d8af-9dd6-49dd-b06c-38c3a3c707af`) and grant admin consent.
   - Add a **Federated credential** for **GitHub Actions deploying Azure resources** matching your repository and branch or environment.
2. In Microsoft Fabric:
   - Ensure your Fabric tenant administrator allows service principals to use Fabric REST APIs.
   - Add the app registration's service principal as **Contributor**, **Member**, or **Admin** on the dedicated General Validation Fabric workspace.
3. Add repository (or environment) variables in GitHub (**Settings → Secrets and variables → Actions → Variables**):
   - `AZURE_CLIENT_ID` — your workload app registration's application (client) ID
   - `AZURE_TENANT_ID` — your Microsoft Entra directory (tenant) ID
   - `GV_PAIR_ID` — optional default Table Pair UUID (can also be supplied per dispatch)

## Use in your repository

Copy [`validate-fabric.yml`](./validate-fabric.yml) to `.github/workflows/validate-fabric.yml`.

## Security notes

- No long-lived Entra client secrets are stored in GitHub.
- `azure/login@v2` uses `allow-no-subscriptions: true`, so the workload identity does not need an Azure subscription role.
- `GV_ACCESS_TOKEN`, `FABRIC_ACCESS_TOKEN`, and the one-time `report.token` are all masked via `::add-mask::` and never echoed to logs.
