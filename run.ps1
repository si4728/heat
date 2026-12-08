param([string]$ListenHost, [int]$Port, [switch]$NoBrowser, [switch]$HealthCheck,
      [ValidateSet("on", "off")][string]$UsageMonitor)
$ErrorActionPreference = "Stop"
$AppDir = $PSScriptRoot
$Python = Join-Path $AppDir ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) { throw "Run iris2/setup.ps1 first" }
$Arguments = @((Join-Path $AppDir "server.py"), "--start-mariadb")
if ($PSBoundParameters.ContainsKey("ListenHost")) { $Arguments += @("--host", $ListenHost) }
if ($PSBoundParameters.ContainsKey("Port")) { $Arguments += @("--port", $Port) }
if ($PSBoundParameters.ContainsKey("UsageMonitor")) { $Arguments += @("--usage-monitor", $UsageMonitor.ToLowerInvariant()) }
if ($NoBrowser) { $Arguments += "--no-browser" }
if ($PSBoundParameters.ContainsKey("HealthCheck")) {
    if ($HealthCheck) { $Arguments += "--health-check" }
    else { $Arguments += "--no-health-check" }
}
& $Python @Arguments
exit $LASTEXITCODE
