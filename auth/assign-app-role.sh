#!/usr/bin/env bash
set -euo pipefail

# Assign a General Validation API application role to an Entra service principal
# or managed identity in your tenant.
#
# Usage:
#   ./auth/assign-app-role.sh <caller-service-principal-object-id> [GV.APIReader|GV.APIContributor|GV.APIOwner]
#
# Requires an authenticated `az` session with permission to manage Microsoft
# Graph app role assignments (for example, Application Administrator or Cloud
# Application Administrator).

GV_API_CLIENT_ID="78d5d8af-9dd6-49dd-b06c-38c3a3c707af"
CALLER_OBJECT_ID="${1:-}"
API_ROLE="${2:-GV.APIReader}"

if [[ -z "${CALLER_OBJECT_ID}" ]]; then
  echo "Usage: $0 <caller-service-principal-object-id> [GV.APIReader|GV.APIContributor|GV.APIOwner]" >&2
  exit 2
fi

case "${API_ROLE}" in
  GV.APIReader|GV.APIContributor|GV.APIOwner) ;;
  *)
    echo "Error: role must be GV.APIReader, GV.APIContributor, or GV.APIOwner (got '${API_ROLE}')." >&2
    exit 2
    ;;
esac

RESOURCE_SP_ID="$(
  az ad sp show --id "${GV_API_CLIENT_ID}" --query id --output tsv 2>/dev/null || true
)"

if [[ -z "${RESOURCE_SP_ID}" ]]; then
  echo "General Validation API service principal not found in this tenant." >&2
  echo "Create it once with: az ad sp create --id ${GV_API_CLIENT_ID}" >&2
  exit 1
fi

APP_ROLE_ID="$(
  az rest --method GET \
    --url "https://graph.microsoft.com/v1.0/servicePrincipals/${RESOURCE_SP_ID}?%24select=appRoles" \
    --query "appRoles[?value=='${API_ROLE}' && contains(allowedMemberTypes, 'Application')].id | [0]" \
    --output tsv
)"

if [[ -z "${APP_ROLE_ID}" || "${APP_ROLE_ID}" == "null" ]]; then
  echo "Error: could not resolve appRoleId for '${API_ROLE}' on service principal '${RESOURCE_SP_ID}'." >&2
  exit 1
fi

echo "Assigning role ${API_ROLE} (${APP_ROLE_ID}) on resource ${RESOURCE_SP_ID} to principal ${CALLER_OBJECT_ID}..."

az rest --method POST \
  --url "https://graph.microsoft.com/v1.0/servicePrincipals/${CALLER_OBJECT_ID}/appRoleAssignments" \
  --headers "Content-Type=application/json" \
  --body "{\"principalId\":\"${CALLER_OBJECT_ID}\",\"resourceId\":\"${RESOURCE_SP_ID}\",\"appRoleId\":\"${APP_ROLE_ID}\"}"

echo "Done."
