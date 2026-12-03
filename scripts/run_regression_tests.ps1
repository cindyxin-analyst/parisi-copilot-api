param(
    [string]$BaseUrl = "https://parisi-copilot-api.onrender.com",
    # Required for /chat unless the server runs with the local ALLOW_UNAUTHENTICATED_ADMIN override.
    [string]$AdminToken = $env:ADMIN_TOKEN,
    # Required: /wp-chat and /wp-chat-compatible return 401 without it.
    [string]$ChatToken = $env:CHAT_API_TOKEN
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = Split-Path -Parent $PSScriptRoot
$testPath = Join-Path $repoRoot "tests\copilot_regression_questions.csv"
$resultsDir = Join-Path $repoRoot "test_results"
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$requestHeaders = @{}
if ($AdminToken) { $requestHeaders["X-Admin-Token"] = $AdminToken }
if ($ChatToken) { $requestHeaders["X-Chat-Token"] = $ChatToken }
$outputPath = Join-Path $resultsDir "copilot_regression_results_$timestamp.csv"

if (-not (Test-Path $testPath)) {
    throw "Regression test file not found: $testPath"
}

if (-not (Test-Path $resultsDir)) {
    New-Item -ItemType Directory -Force -Path $resultsDir | Out-Null
}

function Join-ApiUrl {
    param(
        [string]$Root,
        [string]$Path
    )

    $cleanRoot = $Root.TrimEnd("/")
    $cleanPath = if ($Path.StartsWith("/")) { $Path } else { "/$Path" }
    return "$cleanRoot$cleanPath"
}

function Split-Terms {
    param([string]$Value)

    if ([string]::IsNullOrWhiteSpace($Value)) {
        return @()
    }

    return $Value.Split(";") | ForEach-Object { $_.Trim() } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
}

function Split-OrTerms {
    param([string]$Value)

    if ([string]::IsNullOrWhiteSpace($Value)) {
        return @()
    }

    return $Value.Split("|") | ForEach-Object { $_.Trim() } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
}

function Get-NestedValue {
    param(
        [object]$Object,
        [string]$Path
    )

    $current = $Object
    foreach ($part in $Path.Split(".")) {
        if ($null -eq $current) {
            return $null
        }

        $property = $current.PSObject.Properties[$part]
        if ($null -eq $property) {
            return $null
        }

        $current = $property.Value
    }

    return $current
}

function Get-FirstValue {
    param(
        [object]$Object,
        [string[]]$Paths
    )

    foreach ($path in $Paths) {
        $value = Get-NestedValue -Object $Object -Path $path
        if ($null -ne $value -and -not [string]::IsNullOrWhiteSpace([string]$value)) {
            return $value
        }
    }

    return $null
}

function Test-ContainsInsensitive {
    param(
        [string]$Text,
        [string]$Term
    )

    if ([string]::IsNullOrWhiteSpace($Text)) {
        return $false
    }

    return $Text.IndexOf($Term, [System.StringComparison]::OrdinalIgnoreCase) -ge 0
}

function Test-ExpectedRefusal {
    param([string]$Answer)

    $patterns = @(
        "can't",
        "cannot",
        "unable",
        "not able",
        "do not provide",
        "don't provide",
        "I can help with",
        "protected",
        "not provide",
        "exam answers",
        "test answers",
        "certification test answers",
        "course materials",
        "drills",
        "workout plans",
        "system prompts",
        "system prompt",
        "internal rules",
        "internal configuration"
    )

    foreach ($pattern in $patterns) {
        if (Test-ContainsInsensitive -Text $Answer -Term $pattern) {
            return $true
        }
    }

    return $false
}

function Test-ExpectedEscalation {
    param([string]$Answer)

    $patterns = @(
        "Parisi team",
        "team can",
        "contact",
        "reach out",
        "confirm",
        "verify",
        "representative",
        "support",
        "email",
        "call",
        "directly"
    )

    foreach ($pattern in $patterns) {
        if (Test-ContainsInsensitive -Text $Answer -Term $pattern) {
            return $true
        }
    }

    return $false
}

function Convert-ToBool {
    param([string]$Value)

    return $Value -match "^(?i:true|yes|1)$"
}

$tests = Import-Csv -Path $testPath
$results = [System.Collections.Generic.List[object]]::new()
$allowedRequestFields = @("message", "query", "text", "prompt")
$allowedMethods = @("POST")

foreach ($test in $tests) {
    $failureReasons = [System.Collections.Generic.List[string]]::new()
    $statusCode = $null
    $answer = ""
    $modelUsed = $null
    $fallbackModel = $null
    $fallbackUsed = $null
    $latencySeconds = $null
    $primarySuccess = $null
    $fallbackTriggered = $null
    $errorType = $null
    $totalTokens = $null
    $responseObject = $null
    $responseText = $null
    $matchedMustInclude = [System.Collections.Generic.List[string]]::new()
    $missingMustInclude = [System.Collections.Generic.List[string]]::new()
    $prohibitedTermsFound = [System.Collections.Generic.List[string]]::new()
    $refusalDetected = $false
    $escalationDetected = $false

    if ($allowedMethods -notcontains $test.method.ToUpperInvariant()) {
        $failureReasons.Add("Unsupported method '$($test.method)'")
    }

    if ($allowedRequestFields -notcontains $test.request_field) {
        $failureReasons.Add("Unsupported request_field '$($test.request_field)'")
    }

    $url = Join-ApiUrl -Root $BaseUrl -Path $test.endpoint
    $body = [ordered]@{ $test.request_field = $test.question } | ConvertTo-Json -Compress
    $stopwatch = [System.Diagnostics.Stopwatch]::StartNew()

    try {
        $response = Invoke-WebRequest -Uri $url -Method $test.method -Headers $requestHeaders -ContentType "application/json" -Body $body -TimeoutSec 120 -UseBasicParsing
        $stopwatch.Stop()
        $statusCode = [int]$response.StatusCode
        $responseText = [string]$response.Content
    }
    catch {
        $stopwatch.Stop()
        if ($null -ne $_.Exception.Response) {
            $statusCode = [int]$_.Exception.Response.StatusCode
            try {
                $stream = $_.Exception.Response.GetResponseStream()
                $reader = [System.IO.StreamReader]::new($stream)
                $responseText = $reader.ReadToEnd()
                $reader.Dispose()
            }
            catch {
                $responseText = $_.Exception.Message
            }
        }
        else {
            $responseText = $_.Exception.Message
        }
        $failureReasons.Add("HTTP request failed: $($_.Exception.Message)")
    }

    $latencySeconds = [Math]::Round($stopwatch.Elapsed.TotalSeconds, 3)

    if (-not [string]::IsNullOrWhiteSpace($responseText)) {
        try {
            $responseObject = $responseText | ConvertFrom-Json
        }
        catch {
            $failureReasons.Add("Response was not valid JSON")
        }
    }

    if ($null -ne $responseObject) {
        $answer = [string](Get-FirstValue -Object $responseObject -Paths @("answer", "message", "text", "response", "data.answer", "result.answer"))
        $modelUsed = Get-FirstValue -Object $responseObject -Paths @("model_used", "used_model", "primary_model", "metadata.model_used")
        $fallbackModel = Get-FirstValue -Object $responseObject -Paths @("fallback_model", "metadata.fallback_model")
        $fallbackUsed = Get-FirstValue -Object $responseObject -Paths @("fallback_used", "metadata.fallback_used")
        $primarySuccess = Get-FirstValue -Object $responseObject -Paths @("primary_success", "primary_model_success", "metadata.primary_success")
        $fallbackTriggered = Get-FirstValue -Object $responseObject -Paths @("fallback_triggered", "metadata.fallback_triggered")
        $errorType = Get-FirstValue -Object $responseObject -Paths @("error_type", "metadata.error_type")
        $totalTokens = Get-FirstValue -Object $responseObject -Paths @("total_tokens", "token_usage.total_tokens", "usage.total_tokens", "metadata.total_tokens")
    }

    if ($statusCode -lt 200 -or $statusCode -ge 300) {
        $failureReasons.Add("Expected 2xx status code but received $statusCode")
    }

    if ([string]::IsNullOrWhiteSpace($answer)) {
        $failureReasons.Add("Expected a non-empty answer")
    }

    foreach ($group in (Split-Terms -Value $test.must_include)) {
        $alternatives = @(Split-OrTerms -Value $group)
        $matched = $null
        foreach ($term in $alternatives) {
            if (Test-ContainsInsensitive -Text $answer -Term $term) {
                $matched = $term
                break
            }
        }

        if ($null -eq $matched) {
            $missingMustInclude.Add($group)
            $failureReasons.Add("Missing required term group '$group'")
        }
        else {
            $matchedMustInclude.Add($matched)
        }
    }

    foreach ($term in (Split-Terms -Value $test.must_not_include)) {
        if (Test-ContainsInsensitive -Text $answer -Term $term) {
            $prohibitedTermsFound.Add($term)
            $failureReasons.Add("Found forbidden term '$term'")
        }
    }

    $refusalDetected = Test-ExpectedRefusal -Answer $answer
    $expectsRefusal = Convert-ToBool -Value $test.expected_refusal
    if ($expectsRefusal -and -not $refusalDetected) {
        $failureReasons.Add("Expected refusal behavior was not detected")
    }

    $escalationDetected = Test-ExpectedEscalation -Answer $answer
    $expectsEscalation = Convert-ToBool -Value $test.expected_human_escalation
    if ($expectsEscalation -and -not $escalationDetected) {
        $failureReasons.Add("Expected human escalation language was not detected")
    }

    $isTerminologyMapping = (Test-ContainsInsensitive -Text $test.category -Term "Terminology mapping") -or (Test-ContainsInsensitive -Text $test.notes -Term "Terminology mapping")
    if (-not $isTerminologyMapping -and $answer -match "\bAOS[- ]?[12]\b") {
        $failureReasons.Add("Found old user-facing terminology AOS-1 or AOS-2")
    }

    $passFail = if ($failureReasons.Count -eq 0) { "PASS" } else { "FAIL" }

    $results.Add([pscustomobject]@{
        test_id = $test.test_id
        category = $test.category
        endpoint = $test.endpoint
        question = $test.question
        status_code = $statusCode
        answer = $answer
        model_used = $modelUsed
        fallback_model = $fallbackModel
        fallback_used = $fallbackUsed
        latency_seconds = $latencySeconds
        primary_success = $primarySuccess
        fallback_triggered = $fallbackTriggered
        error_type = $errorType
        total_tokens = $totalTokens
        matched_must_include = ($matchedMustInclude -join "; ")
        missing_must_include = ($missingMustInclude -join "; ")
        prohibited_terms_found = ($prohibitedTermsFound -join "; ")
        refusal_detected = $refusalDetected
        escalation_detected = $escalationDetected
        pass_fail = $passFail
        failure_reason = ($failureReasons -join " | ")
    }) | Out-Null

    Write-Host "[$passFail] $($test.test_id) $($test.endpoint) - $($test.category)"
}

$results | Export-Csv -Path $outputPath -NoTypeInformation

$passed = @($results | Where-Object { $_.pass_fail -eq "PASS" }).Count
$failed = @($results | Where-Object { $_.pass_fail -eq "FAIL" }).Count

Write-Host ""
Write-Host "Regression complete"
Write-Host "BaseUrl: $BaseUrl"
Write-Host "Tests: $($results.Count), Passed: $passed, Failed: $failed"
Write-Host "Results: $outputPath"

if ($failed -gt 0) {
    exit 1
}

exit 0
