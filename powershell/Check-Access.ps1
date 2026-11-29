#Requires -Version 7.0
[CmdletBinding()]
param(
    [string]$ApiBaseUrl = $(if ($env:GV_API_BASE_URL) { $env:GV_API_BASE_URL } else { 'https://api.generalvalidation.com' })
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$GvResource = 'api://78d5d8af-9dd6-49dd-b06c-38c3a3c707af'
$GvScope = "$GvResource/.default"

function Get-EntraToken {
    param(
        [Parameter(Mandatory)][string]$Resource,
        [Parameter(Mandatory)][string]$Scope,
        [string]$EnvVarName
    )

    if ($EnvVarName) {
        $existing = [Environment]::GetEnvironmentVariable($EnvVarName)
        if (-not [string]::IsNullOrWhiteSpace($existing)) {
            return $existing.Trim()
        }
    }

    if ($env:AZURE_TENANT_ID -and $env:AZURE_CLIENT_ID -and $env:AZURE_CLIENT_SECRET) {
        $tokenUri = "https://login.microsoftonline.com/$($env:AZURE_TENANT_ID)/oauth2/v2.0/token"
        $resp = Invoke-RestMethod -Method Post -Uri $tokenUri -ContentType 'application/x-www-form-urlencoded' -Body @{
            grant_type    = 'client_credentials'
            client_id     = $env:AZURE_CLIENT_ID
            client_secret = $env:AZURE_CLIENT_SECRET
            scope         = $Scope
        }
        return [string]$resp.access_token
    }

    if (Get-Command az -ErrorAction SilentlyContinue) {
        $token = (& az account get-access-token --resource $Resource --query accessToken --output tsv)
        if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($token)) {
            return $token.Trim()
        }
    }

    throw "Unable to acquire Entra token for '$Resource'. Set $EnvVarName, set AZURE_TENANT_ID/AZURE_CLIENT_ID/AZURE_CLIENT_SECRET, or sign in with Azure CLI."
}

$token = Get-EntraToken -Resource $GvResource -Scope $GvScope -EnvVarName 'GV_ACCESS_TOKEN'
$headers = @{
    Authorization = "Bearer $token"
    Accept        = 'application/json'
}
$base = $ApiBaseUrl.TrimEnd('/')

$access = Invoke-RestMethod -Method Get -Uri "$base/api/v1/organization/access" -Headers $headers
Write-Host "Authenticated as $($access.principal.kind) (effectiveRole=$($access.principal.effectiveRole))"

$pairsResponse = Invoke-RestMethod -Method Get -Uri "$base/api/v1/fabric/pairs" -Headers $headers
$pairs = @($pairsResponse.items)
Write-Host "Active Table Pairs: $($pairs.Count)"
foreach ($pair in $pairs) {
    Write-Host "  - $($pair.id)  $($pair.name)"
}
