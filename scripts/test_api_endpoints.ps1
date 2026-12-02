param(
    [string]$BaseUrl = "http://127.0.0.1:8000",
    [string]$ChatToken = $env:CHAT_API_TOKEN,
    [string]$AdminToken = $env:ADMIN_TOKEN
)

$ErrorActionPreference = "Stop"
$results = [System.Collections.Generic.List[object]]::new()

function Invoke-ApiTest {
    param(
        [string]$Name,
        [string]$Method,
        [string]$Path,
        [hashtable]$Headers = @{},
        [string]$Body,
        [scriptblock]$Validate
    )

    try {
        $parameters = @{ Uri = "$BaseUrl$Path"; Method = $Method; Headers = $Headers }
        if ($Body) {
            $parameters.ContentType = "application/json"
            $parameters.Body = $Body
        }
        $data = Invoke-RestMethod @parameters
        $validation = & $Validate $data
        $passed = [bool]$validation.Passed
        $notes = [string]$validation.Notes
    }
    catch {
        $data = $null
        $passed = $false
        $notes = $_.Exception.Message
    }

    $answerExists = $null -ne $data -and -not [string]::IsNullOrWhiteSpace([string]$data.answer)
    $usage = if ($null -ne $data -and $null -ne $data.token_usage) {
        $data.token_usage | ConvertTo-Json -Compress -Depth 5
    } else { "n/a" }

    Write-Host "`n[$(if ($passed) {'PASS'} else {'FAIL'})] $Name"
    Write-Host "  answer exists:    $answerExists"
    Write-Host "  model_used:       $(if ($null -ne $data.model_used) {$data.model_used} else {'n/a'})"
    Write-Host "  fallback_used:    $(if ($null -ne $data.fallback_used) {$data.fallback_used} else {'n/a'})"
    Write-Host "  latency_seconds:  $(if ($null -ne $data.latency_seconds) {$data.latency_seconds} else {'n/a'})"
    Write-Host "  token usage:      $usage"
    Write-Host "  notes:            $notes"
    $results.Add([pscustomobject]@{ Endpoint = $Name; Passed = $passed; Notes = $notes })
}

$chatHeaders = @{}
if ($ChatToken) { $chatHeaders["X-Chat-Token"] = $ChatToken }
$adminHeaders = @{}
if ($AdminToken) { $adminHeaders["X-Admin-Token"] = $AdminToken }
$body = @{ message = "What is AOS Online?" } | ConvertTo-Json -Compress

Invoke-ApiTest "GET /health" "GET" "/health" -Validate {
    param($r) @{ Passed = ($r.status -eq "ok"); Notes = "status=$($r.status)" }
}
Invoke-ApiTest "POST /chat" "POST" "/chat" $adminHeaders $body -Validate {
    param($r)
    $fullMetadata = $null -ne $r.PSObject.Properties["primary_model"] -and
        $null -ne $r.PSObject.Properties["token_usage"] -and
        $null -ne $r.PSObject.Properties["fallback_triggered"]
    @{ Passed = (-not [string]::IsNullOrWhiteSpace($r.answer) -and $fullMetadata); Notes = "full metadata=$fullMetadata" }
}
Invoke-ApiTest "POST /wp-chat" "POST" "/wp-chat" $chatHeaders $body -Validate {
    param($r)
    $fields = @($r.PSObject.Properties.Name)
    $simplified = @("answer", "model_used", "fallback_model", "fallback_used", "latency_seconds") | ForEach-Object { $fields -contains $_ }
    @{ Passed = (-not [string]::IsNullOrWhiteSpace($r.answer) -and ($simplified -notcontains $false)); Notes = "WordPress fields present=$($simplified -notcontains $false)" }
}
Invoke-ApiTest "GET /admin/telemetry" "GET" "/admin/telemetry" $adminHeaders -Validate {
    param($r) @{ Passed = ($null -ne $r.total_requests); Notes = "total_requests=$($r.total_requests)" }
}
Invoke-ApiTest "GET /admin/errors?limit=50" "GET" "/admin/errors?limit=50" $adminHeaders -Validate {
    param($r)
    $returned = $null -ne $r.errors
    Write-Host "  recent error logs returned: $returned (count=$(@($r.errors).Count))"
    @{ Passed = $returned; Notes = "recent logs returned=$returned; count=$(@($r.errors).Count)" }
}

Write-Host "`nSummary"
$results | Format-Table Endpoint, Passed, Notes -AutoSize
if ($results.Passed -contains $false) { exit 1 }
exit 0
