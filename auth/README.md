# Microsoft Entra Workload Identity Setup

General Validation authenticates automation workloads with Microsoft Entra application tokens (no static API keys).

- **Full documentation:** https://docs.generalvalidation.com/api/authentication

## Identifiers

| Item | Value |
| --- | --- |
| General Validation API application (client) ID | `78d5d8af-9dd6-49dd-b06c-38c3a3c707af` |
| OAuth2 scope (client credentials / OIDC / MSAL) | `api://78d5d8af-9dd6-49dd-b06c-38c3a3c707af/.default` |
| Resource / audience (Managed Identity / `az account get-access-token`) | `api://78d5d8af-9dd6-49dd-b06c-38c3a3c707af` |
| Microsoft Fabric REST API scope | `https://api.fabric.microsoft.com/.default` |
| Microsoft Fabric REST API resource | `https://api.fabric.microsoft.com` |

## Prerequisites

1. An Owner has activated your Organization and configured your Fabric Environment in the General Validation app.
2. Your workload identity (managed identity or Entra app registration) lives in the **same Microsoft Entra tenant** as your General Validation Organization.
3. For workloads that start Runs in Fabric, your Fabric tenant administrator allows service principals to call Fabric REST APIs, and the workload identity has **Contributor**, **Member**, or **Admin** on the dedicated General Validation Fabric workspace.

## Choose the lowest application role

| Application role | Effective role | Typical use |
| --- | --- | --- |
| `GV.APIReader` | Reader | Check access, list Table Pairs, inspect Run history and Result verdicts |
| `GV.APIContributor` | Contributor | Reader access plus authoring Table Pairs/Tests, preparing Runs, and recording Fabric job submissions |
| `GV.APIOwner` | Owner | Contributor access plus Organization membership and invitation administration |

## Assign an application role

### Option 1: App registration (Entra admin center)

1. Open your workload's app registration in Microsoft Entra admin center.
2. Under **API permissions → Add a permission → APIs my organization uses**, search for `78d5d8af-9dd6-49dd-b06c-38c3a3c707af` (General Validation API).
3. Select **Application permissions**, choose the lowest role needed (`GV.APIReader`, `GV.APIContributor`, or `GV.APIOwner`), and grant admin consent.
4. For GitHub Actions or Azure DevOps, add a **Federated credential** under **Certificates & secrets → Federated credentials** instead of creating a client secret.

### Option 2: Managed identity or service principal via Azure CLI

Use [`assign-app-role.sh`](./assign-app-role.sh) as an Entra administrator with permission to create app role assignments:

```bash
./auth/assign-app-role.sh <workload-service-principal-object-id> GV.APIContributor
```

If the General Validation API service principal does not yet exist in your tenant, create it once first:

```bash
az ad sp create --id 78d5d8af-9dd6-49dd-b06c-38c3a3c707af
```

## Verify access quickly

```bash
gv_access_token="$(
  az account get-access-token \
    --resource "api://78d5d8af-9dd6-49dd-b06c-38c3a3c707af" \
    --query accessToken \
    --output tsv
)"

curl --fail-with-body \
  --header "Authorization: Bearer ${gv_access_token}" \
  "https://api.generalvalidation.com/api/v1/organization/access"
```

Expected response:

```json
{
  "principal": {
    "kind": "service_principal",
    "effectiveRole": "contributor"
  }
}
```
