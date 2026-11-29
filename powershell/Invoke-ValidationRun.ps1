#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$PairId,
    [string]$RunId = [guid]::NewGuid().ToString(),
    [int]$PollIntervalSeconds = 10,
    [int]$TimeoutSeconds = 1800,
    [switch]$NoWait,
    [string]$ApiBaseUrl = $(if ($env:GV_API_BASE_URL) { $env:GV_API_BASE_URL } else { 'https://api.generalvalidation.com' }),
    [string]$FabricApiBaseUrl = $(if ($env:FABRIC_API_BASE_URL) { $env:FABRIC_API_BASE_URL } else { 'https://api.fabric.microsoft.com' })
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$GvResource = 'api://78d5d8af-9dd6-49dd-b06c-38c3a3c707af'
$GvScope = "$GvResource/.default"
$FabricResource = 'https://api.fabric.microsoft.com'
$FabricScope = "$FabricResource/.default"

function Protect-CiSecret {
    param([string]$Value)
    if ([string]::IsNullOrEmpty($Value)) { return }
    if ($env:GITHUB_ACTIONS -eq 'true') {
        Write-Host "::add-mask::$Value"
    }
}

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

function Invoke-ApiJson {
    param(
        [Parameter(Mandatory)][string]$Method,
        [Parameter(Mandatory)][string]$Uri,
        [Parameter(Mandatory)][hashtable]$Headers,
        [object]$Body = $null,
        [int]$MaxRetries = 3
    )

    for ($attempt = 0; $attempt -le $MaxRetries; $attempt++) {
        try {
            $params = @{
                Method  = $Method
                Uri     = $Uri
                Headers = $Headers
            }
            if ($null -ne $Body) {
                $params['ContentType'] = 'application/json'
                $params['Body'] = ($Body | ConvertTo-Json -Depth 10 -Compress)
            }
            return Invoke-RestMethod @params
        }
        catch {
            $resp = $_.Exception.Response
            if ($null -ne $resp) {
                $statusCode = [int]$resp.StatusCode
                if (($statusCode -eq 429 -or $statusCode -eq 503) -and $attempt -lt $MaxRetries) {
                    $delay = [math]::Pow(2, $attempt)
                    if ($resp.Headers.Contains('Retry-After')) {
                        $rawRetry = ($resp.Headers.GetValues('Retry-After') | Select-Object -First 1)
                        $parsed = 0
                        if ([int]::TryParse($rawRetry, [ref]$parsed) -and $parsed -gt 0) {
                            $delay = [math]::Min($parsed, 60)
                        }
                    }
                    Start-Sleep -Seconds $delay
                    continue
                }

                $errDetail = $_.ErrorDetails.Message
                if ($errDetail) {
                    try {
                        $problem = $errDetail | ConvertFrom-Json
                        throw "HTTP $statusCode $($problem.code): $($problem.detail) (requestId=$($problem.requestId))"
                    }
                    catch [System.ArgumentException] {
                        throw "HTTP ${statusCode}: $errDetail"
                    }
                }
            }
            throw
        }
    }
}

try {
    $gvToken = Get-EntraToken -Resource $GvResource -Scope $GvScope -EnvVarName 'GV_ACCESS_TOKEN'
    $fabricToken = Get-EntraToken -Resource $FabricResource -Scope $FabricScope -EnvVarName 'FABRIC_ACCESS_TOKEN'
    Protect-CiSecret $gvToken
    Protect-CiSecret $fabricToken

    $gvBase = $ApiBaseUrl.TrimEnd('/')
    $fabricBase = $FabricApiBaseUrl.TrimEnd('/')
    $gvHeaders = @{
        Authorization = "Bearer $gvToken"
        Accept        = 'application/json'
    }

    # 1. Prepare the Run
    $prepared = Invoke-ApiJson -Method Post -Uri "$gvBase/api/v1/fabric/runs" -Headers $gvHeaders -Body @{
        id      = $RunId
        pair_id = $PairId
    }

    $actualRunId = [string]$prepared.id
    $reportToken = if ($null -ne $prepared.report -and $prepared.report.token) {
        [string]$prepared.report.token
    }
    else {
        # Idempotent retry omits report.token; issue a replacement before starting the job.
        $regen = Invoke-ApiJson -Method Post -Uri "$gvBase/api/v1/fabric/runs/${actualRunId}:regenerate-report-token" -Headers $gvHeaders
        [string]$regen.token
    }
    Protect-CiSecret $reportToken

    Write-Host "Prepared Run $actualRunId for Table Pair $($prepared.pair_id) (charge=$($prepared.charge))."

    # 2. Start the validation pipeline in Microsoft Fabric
    $workspaceId = [string]$prepared.settings.workspace_id
    $pipelineId = [string]$prepared.settings.pipeline_id
    $fabricUri = "$fabricBase/v1/workspaces/$workspaceId/items/$pipelineId/jobs/instances?jobType=Pipeline"
    $fabricBody = @{
        executionData = @{
            parameters = @{
                mode           = 'run'
                payload_base64 = [string]$prepared.payload_base64
                run_id         = $actualRunId
                report_token   = $reportToken
            }
        }
    } | ConvertTo-Json -Depth 10 -Compress

    $fabricResponse = Invoke-WebRequest -Method Post -Uri $fabricUri -ContentType 'application/json' -Headers @{
        Authorization = "Bearer $fabricToken"
    } -Body $fabricBody

    $location = ($fabricResponse.Headers['Location'] | Select-Object -First 1)
    if ([string]::IsNullOrWhiteSpace($location)) {
        throw 'Fabric pipeline start response did not include a Location header.'
    }
    $locationPath = ([uri]$location).AbsolutePath.TrimEnd('/')
    $jobId = ($locationPath -split '/')[-1]
    Write-Host "Started Fabric validation pipeline (job_id=$jobId)."

    # 3. Record the Fabric job ID in General Validation
    $null = Invoke-ApiJson -Method Post -Uri "$gvBase/api/v1/fabric/runs/$actualRunId/submission" -Headers $gvHeaders -Body @{
        job_id = $jobId
    }
    Write-Host "Recorded Fabric job submission for Run $actualRunId."

    if ($NoWait) {
        exit 0
    }

    # 4. Poll until terminal status
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ($true) {
        $run = Invoke-ApiJson -Method Get -Uri "$gvBase/api/v1/fabric/runs/$actualRunId" -Headers $gvHeaders
        $status = [string]$run.status
        if ($status -in @('passed', 'failed', 'error')) {
            Write-Host "Run $actualRunId finished with status=$status."
            if ($null -ne $run.result -and $null -ne $run.result.results) {
                foreach ($item in $run.result.results) {
                    Write-Host "  - [$($item.status)] $($item.function) reason=$($item.reason_code) compared=$($item.compared_count) mismatches=$($item.mismatch_count) (test_id=$($item.test_id))"
                }
            }
            if ($status -eq 'passed') { exit 0 }
            if ($status -eq 'failed') { exit 1 }
            if ($run.error_code) {
                [Console]::Error.WriteLine("Run error_code=$($run.error_code)")
            }
            exit 2
        }

        if ((Get-Date) -ge $deadline) {
            throw "Run $actualRunId did not reach a terminal status within ${TimeoutSeconds}s (last status: $status)."
        }
        Start-Sleep -Seconds $PollIntervalSeconds
    }
}
catch {
    [Console]::Error.WriteLine("Error: $($_.Exception.Message)")
    exit 2
}
