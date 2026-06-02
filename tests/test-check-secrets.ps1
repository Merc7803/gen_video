$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Checker = Join-Path $ProjectRoot "scripts\check-secrets.ps1"
$TempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("gen-video-check-secrets-" + [guid]::NewGuid())
$Failures = 0

function Assert-Equal {
    param(
        [string]$Name,
        [int]$Expected,
        [int]$Actual,
        [string[]]$Output
    )

    if ($Expected -eq $Actual) {
        Write-Host "[PASS] $Name" -ForegroundColor Green
        return
    }

    $script:Failures += 1
    Write-Host "[FAIL] $Name" -ForegroundColor Red
    Write-Host "  Expected exit code: $Expected"
    Write-Host "  Actual exit code:   $Actual"
    if ($Output) {
        Write-Host "  Output:"
        $Output | ForEach-Object { Write-Host "    $_" }
    }
}

function New-FixtureRepo {
    param([string]$Name)

    $Repo = Join-Path $TempRoot $Name
    New-Item -ItemType Directory -Path $Repo -Force | Out-Null
    & git -C $Repo init --quiet
    & git -C $Repo config user.email "test@example.com"
    & git -C $Repo config user.name "Secret Checker Test"
    Set-Content -LiteralPath (Join-Path $Repo ".gitignore") -Value ".env"
    Set-Content -LiteralPath (Join-Path $Repo ".env.example") -Value ("OPENAI_" + "API_KEY=")
    & git -C $Repo add .gitignore .env.example
    & git -C $Repo commit --quiet -m "fixture"
    return $Repo
}

function Invoke-Checker {
    param(
        [string]$Repo,
        [switch]$IncludeWorkingTree
    )

    if (-not (Test-Path -LiteralPath $Checker)) {
        return @{
            ExitCode = 127
            Output = @("Missing checker script: $Checker")
        }
    }

    $Arguments = @(
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-File", $Checker,
        "-ProjectRoot", $Repo
    )
    if ($IncludeWorkingTree) {
        $Arguments += "-IncludeWorkingTree"
    }

    $PreviousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $Output = @(& powershell @Arguments 2>&1 | ForEach-Object { "$_" })
    } finally {
        $ErrorActionPreference = $PreviousErrorActionPreference
    }
    return @{
        ExitCode = $LASTEXITCODE
        Output = $Output
    }
}

try {
    New-Item -ItemType Directory -Path $TempRoot -Force | Out-Null

    $Repo = New-FixtureRepo "allows-placeholder"
    $Result = Invoke-Checker $Repo
    Assert-Equal "allows tracked .env.example placeholders" 0 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "rejects-tracked-env"
    Set-Content -LiteralPath (Join-Path $Repo ".env") -Value ("OPENAI_" + "API_KEY=local-secret")
    & git -C $Repo add --force .env
    & git -C $Repo commit --quiet -m "track env by mistake"
    $Result = Invoke-Checker $Repo
    Assert-Equal "rejects tracked .env files" 1 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "rejects-tracked-secret"
    Set-Content -LiteralPath (Join-Path $Repo "notes.txt") -Value ("OPENAI_" + "API_KEY=" + "sk-live-example-value")
    & git -C $Repo add notes.txt
    & git -C $Repo commit --quiet -m "track secret by mistake"
    $Result = Invoke-Checker $Repo
    Assert-Equal "rejects tracked secret values" 1 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "working-tree-mode"
    Set-Content -LiteralPath (Join-Path $Repo "notes.txt") -Value ("OPENAI_" + "API_KEY=" + "sk-live-example-value")
    $Result = Invoke-Checker $Repo
    Assert-Equal "default mode ignores untracked files" 0 $Result.ExitCode $Result.Output
    $Result = Invoke-Checker $Repo -IncludeWorkingTree
    Assert-Equal "working tree mode rejects untracked secret values" 1 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "ignored-local-env"
    Set-Content -LiteralPath (Join-Path $Repo ".env") -Value ("OPENAI_" + "API_KEY=" + "sk-live-local-value")
    $Result = Invoke-Checker $Repo -IncludeWorkingTree
    Assert-Equal "working tree mode ignores local .env files" 0 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "unicode-file-name"
    Set-Content -LiteralPath (Join-Path $Repo "ghi-chu-tiếng-việt.md") -Value "safe documentation"
    $Result = Invoke-Checker $Repo -IncludeWorkingTree
    Assert-Equal "working tree mode supports Unicode file names" 0 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "empty-placeholder"
    Set-Content -LiteralPath (Join-Path $Repo "example.env.txt") -Value (("OPENAI_" + "API_KEY="), "LOG_LEVEL=INFO")
    & git -C $Repo add example.env.txt
    & git -C $Repo commit --quiet -m "track empty placeholder"
    $Result = Invoke-Checker $Repo
    Assert-Equal "allows empty secret placeholders before normal config" 0 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "private-key"
    Set-Content -LiteralPath (Join-Path $Repo "private.pem") -Value ("-----BEGIN " + "PRIVATE KEY-----")
    & git -C $Repo add private.pem
    & git -C $Repo commit --quiet -m "track private key by mistake"
    $Result = Invoke-Checker $Repo
    Assert-Equal "rejects tracked private key material" 1 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "github-token"
    Set-Content -LiteralPath (Join-Path $Repo "token.txt") -Value ("gh" + "p_1234567890abcdefghijklmnop")
    & git -C $Repo add token.txt
    & git -C $Repo commit --quiet -m "track GitHub token by mistake"
    $Result = Invoke-Checker $Repo
    Assert-Equal "rejects tracked GitHub tokens" 1 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "env-example-secret"
    Set-Content -LiteralPath (Join-Path $Repo ".env.example") -Value ("OPENAI_" + "API_KEY=" + "sk-live-should-be-rejected")
    & git -C $Repo add .env.example
    & git -C $Repo commit --quiet -m "track secret in env template by mistake"
    $Result = Invoke-Checker $Repo
    Assert-Equal "rejects secret values in .env.example" 1 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "generic-secret"
    Set-Content -LiteralPath (Join-Path $Repo "notes.txt") -Value ("AWS_SECRET_" + "ACCESS_KEY=" + "example-sensitive-value")
    & git -C $Repo add notes.txt
    & git -C $Repo commit --quiet -m "track generic secret by mistake"
    $Result = Invoke-Checker $Repo
    Assert-Equal "rejects generic secret assignments" 1 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "mixed-case-code-variable"
    Set-Content -LiteralPath (Join-Path $Repo "script.ps1") -Value ('$Generic' + 'SecretAssignmentPattern = ''safe-pattern''')
    & git -C $Repo add script.ps1
    & git -C $Repo commit --quiet -m "track safe code variable"
    $Result = Invoke-Checker $Repo
    Assert-Equal "allows mixed-case code variables containing Secret" 0 $Result.ExitCode $Result.Output
} finally {
    if (Test-Path -LiteralPath $TempRoot) {
        $ResolvedTempRoot = (Resolve-Path -LiteralPath $TempRoot).Path
        $SystemTempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
        if (-not $ResolvedTempRoot.StartsWith($SystemTempRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to remove test fixture outside temp directory: $ResolvedTempRoot"
        }
        Remove-Item -LiteralPath $ResolvedTempRoot -Recurse -Force
    }
}

if ($Failures -gt 0) {
    Write-Host "$Failures test(s) failed." -ForegroundColor Red
    exit 1
}

Write-Host "All secret checker tests passed." -ForegroundColor Green
