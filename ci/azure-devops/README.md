# Azure DevOps Pipelines (Workload Identity Federation)

[`validate-fabric.yml`](./validate-fabric.yml) is a self-contained Azure Pipelines definition using `AzureCLI@2` with a Workload Identity Federation service connection. It prepares a General Validation Run, starts your Microsoft Fabric validation pipeline, records the Fabric job ID, polls for the verdict, and fails the pipeline if validation does not pass.

## Prerequisites

1. Create an **Azure Resource Manager** service connection in Azure DevOps using **Workload identity federation** (automatic or manual).
2. On the underlying Entra service principal:
   - Assign the **`GV.APIContributor`** application role for General Validation API (`78d5d8af-9dd6-49dd-b06c-38c3a3c707af`) and grant admin consent.
   - Add the service principal as **Contributor**, **Member**, or **Admin** on the dedicated General Validation Fabric workspace (with Fabric service principal API access enabled).
3. Update the `azureServiceConnection` and `pairId` parameters (or set them at queue time / via a variable group).

## Security notes

- Workload Identity Federation avoids storing client secrets in Azure DevOps.
- `GV_ACCESS_TOKEN`, `FABRIC_ACCESS_TOKEN`, and the one-time `report.token` stay strictly inside local shell variables (with command tracing disabled) and are never printed to pipeline logs.
