param(
    [switch]$NoPath,
    [switch]$NoEditable
)

$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$binDir = Join-Path $repoRoot "bin"

Write-Host "Installing dev-tools-cli from $repoRoot" -ForegroundColor Cyan

$pythonCmd = $null
if (Get-Command python -ErrorAction SilentlyContinue) {
    $pythonCmd = "python"
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $pythonCmd = "py"
} else {
    throw "Python 3.10+ was not found in PATH."
}

if (-not $NoEditable) {
    & $pythonCmd -m pip install --no-build-isolation --no-deps -e $repoRoot
}

if (-not $NoPath) {
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $parts = if ($userPath) { $userPath.Split(";", [System.StringSplitOptions]::RemoveEmptyEntries) } else { @() }
    if ($parts -notcontains $binDir) {
        $newPath = if ($userPath) { "$userPath;$binDir" } else { $binDir }
        [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
        Write-Host "Added $binDir to User PATH. Restart your terminal to use bin/*.bat globally." -ForegroundColor Green
    } else {
        Write-Host "$binDir is already in User PATH." -ForegroundColor Yellow
    }
}
