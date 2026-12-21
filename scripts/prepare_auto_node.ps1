param(
    [Parameter(Mandatory=$true)][string]$Repository,
    [Parameter(Mandatory=$true)][string]$Commit,
    [Parameter(Mandatory=$true)][string]$NodeBaseDigest
)
$ErrorActionPreference = 'Stop'
if ($Repository -notmatch '^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$' -or $Repository -match '/\.\.?$' -or $Commit -notmatch '^[a-f0-9]{40}$' -or $NodeBaseDigest -notmatch '^sha256:[a-f0-9]{64}$') {
    throw 'Enter valid public owner/repo, exact commit and independently verified official node image digest.'
}
$Docker = 'C:\Program Files\Docker\Docker\resources\bin\docker.exe'
if (!(Test-Path -LiteralPath $Docker)) { throw 'Docker Desktop executable not found.' }
$context = Join-Path $env:TEMP ("CodeGuardNode-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $context | Out-Null
try {
    $url = "https://raw.githubusercontent.com/$Repository/$Commit/package.json"
    Invoke-WebRequest -UseBasicParsing -Uri $url -MaximumRedirection 0 -OutFile (Join-Path $context 'package.json')
    if ((Get-Item (Join-Path $context 'package.json')).Length -gt 131072) { throw 'Manifest too large.' }
    Write-Host "Review exact dependency manifest for $Repository @ $Commit :"
    Get-Content -LiteralPath (Join-Path $context 'package.json')
    Write-Host "This will build a trusted, repo-specific npm cache using the independently verified official Node base digest: $NodeBaseDigest."
    Write-Host 'Network access is used during cache preparation only; npm lifecycle scripts are disabled. No repository tests execute during preparation.'
    if ((Read-Host 'Type BUILD to approve the dependency-cache build') -cne 'BUILD') { throw 'Cancelled.' }
    @'
ARG NODE_BASE
FROM ${NODE_BASE}
WORKDIR /opt/codeguard/deps
COPY package.json .
RUN npm install --ignore-scripts --no-audit --no-fund --cache /opt/codeguard/npm-cache && rm -rf node_modules && chmod -R a+rX /opt/codeguard/npm-cache
'@ | Set-Content -LiteralPath (Join-Path $context 'Dockerfile') -Encoding ascii
    $tag = "codeguard-auto-node:" + $Commit.Substring(0,12)
    & $Docker build --platform linux/amd64 --build-arg "NODE_BASE=node:22-bookworm-slim@$NodeBaseDigest" -t $tag $context
    if ($LASTEXITCODE -ne 0) { throw 'Docker cache build failed.' }
    $info = (& $Docker image inspect $tag | ConvertFrom-Json)[0]
    if ($LASTEXITCODE -ne 0 -or $info.Id -notmatch '^sha256:[a-f0-9]{64}$' -or $info.Descriptor.digest -notmatch '^sha256:[a-f0-9]{64}$' -or $info.Os -ne 'linux' -or $info.Architecture -ne 'amd64' -or $info.Config.Volumes) {
        throw 'Image identity incomplete, unsupported or has declared volumes. Do not bypass this check.'
    }
    Write-Host "New locally built image ID: $($info.Id)"
    Write-Host "New image descriptor: $($info.Descriptor.digest)"
    if ((Read-Host 'Type TRUST to enroll this newly built runtime for this PowerShell session') -cne 'TRUST') { throw 'Runtime not enrolled.' }
    $env:CODEGUARD_AUTO_NODE_IMAGE = $info.Id
    $env:CODEGUARD_AUTO_NODE_DESCRIPTOR = $info.Descriptor.digest
    Write-Host 'Trusted Node runtime configured for this PowerShell session. Start dashboard.launch from this same terminal.' -ForegroundColor Green
} finally {
    Remove-Item -LiteralPath $context -Recurse -Force
}
