param(
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [switch]$IncludeWorkingTree
)

$ErrorActionPreference = "Stop"
$AllowedEnvFiles = @(".env.example")
$SecretAssignmentPattern = '(?i)\b(?:OPENAI_API_KEY|PEXELS_API_KEY|UNSPLASH_ACCESS_KEY|ELEVENLABS_API_KEY|GOOGLE_APPLICATION_CREDENTIALS|HEYGEN_API_KEY|PICTORY_API_KEY|SYNTHESIA_API_KEY|DID_API_KEY|YOUTUBE_CLIENT_ID|YOUTUBE_CLIENT_SECRET|YOUTUBE_REFRESH_TOKEN)[ \t]*=[ \t]*(?![ \t]*(?:$|<[^>]+>))\S+'
$GenericSecretAssignmentPattern = '\b[A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY|CLIENT_SECRET)[A-Z0-9_]*[ \t]*=[ \t]*(?![ \t]*(?:$|<[^>]+>))\S+'
$PrivateKeyPattern = '-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----'
$GitHubTokenPattern = '\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b'
$Findings = @()

function Get-RepoFiles {
    $Files = @(& git -C $ProjectRoot -c core.quotepath=false ls-files)
    if ($LASTEXITCODE -ne 0) {
        throw "Unable to list tracked files in $ProjectRoot"
    }

    if ($IncludeWorkingTree) {
        $UntrackedFiles = @(& git -C $ProjectRoot -c core.quotepath=false ls-files --others --exclude-standard)
        if ($LASTEXITCODE -ne 0) {
            throw "Unable to list untracked files in $ProjectRoot"
        }
        $Files += $UntrackedFiles
    }

    return @($Files | Sort-Object -Unique)
}

foreach ($RelativePath in Get-RepoFiles) {
    $NormalizedPath = $RelativePath.Replace("\", "/")
    $FileName = Split-Path -Leaf $NormalizedPath
    if ($FileName -like ".env*" -and $AllowedEnvFiles -notcontains $FileName) {
        $Findings += "Tracked environment file is not allowed: $NormalizedPath"
        continue
    }

    $FullPath = Join-Path $ProjectRoot $RelativePath
    if (-not (Test-Path -LiteralPath $FullPath -PathType Leaf)) {
        continue
    }

    $Content = Get-Content -LiteralPath $FullPath -Raw -ErrorAction SilentlyContinue
    if ($null -eq $Content) {
        continue
    }

    if ($Content -match $PrivateKeyPattern) {
        $Findings += "Private key material found in: $NormalizedPath"
    }
    if ($Content -match $GitHubTokenPattern) {
        $Findings += "GitHub token found in: $NormalizedPath"
    }
    if ($Content -match $SecretAssignmentPattern -or $Content -cmatch $GenericSecretAssignmentPattern) {
        $Findings += "Secret-like value found in: $NormalizedPath"
    }
}

if ($Findings.Count -gt 0) {
    Write-Host "Secret check failed:" -ForegroundColor Red
    $Findings | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}

Write-Host "Secret check passed." -ForegroundColor Green
