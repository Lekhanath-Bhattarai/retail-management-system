# Builds static\css\app.css from the templates with the Tailwind standalone CLI
# (no Node.js). Run after adding or changing CSS classes in templates/forms.
#
#   .\scripts\build_css.ps1
#
# The CLI is downloaded once into tools\ and verified against the official
# SHA-256 published with the release.

$ErrorActionPreference = "Stop"
$version = "3.4.17"
$sha256 = "67f1c5e3f5a03406a7bf5badf5ada09b79f3ae78ec43450c15f7e983068da346"

$root = Resolve-Path "$PSScriptRoot\.."
$tools = Join-Path $root "tools"
$cli = Join-Path $tools "tailwindcss-$version.exe"

if (-not (Test-Path $cli)) {
    New-Item -ItemType Directory -Force $tools | Out-Null
    $ProgressPreference = "SilentlyContinue"
    $url = "https://github.com/tailwindlabs/tailwindcss/releases/download/v$version/tailwindcss-windows-x64.exe"
    Write-Host "Downloading Tailwind CLI $version ..."
    Invoke-WebRequest -UseBasicParsing $url -OutFile "$cli.partial"
    $actual = (Get-FileHash "$cli.partial" -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $sha256) {
        Remove-Item "$cli.partial"
        throw "Checksum mismatch for Tailwind CLI (got $actual). Not using it."
    }
    Move-Item "$cli.partial" $cli
}

# The CLI logs to stderr; judge it by exit code.
$ErrorActionPreference = "Continue"
Push-Location $root
try {
    & $cli --config tailwind.config.js --input static\src\app.css --output static\css\app.css --minify 2>&1 |
        ForEach-Object { "$_" }
    if ($LASTEXITCODE -ne 0) { throw "Tailwind build failed" }
} finally {
    Pop-Location
}
Write-Host "Built static\css\app.css ($((Get-Item (Join-Path $root 'static\css\app.css')).Length) bytes)"
