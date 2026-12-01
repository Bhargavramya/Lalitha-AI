# Adds Lalitha as a connector in the Claude desktop app (makes a backup of Claude's settings first).
$app = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path $app ".venv\Scripts\python.exe"
$script = Join-Path $app "lalitha_mcp.py"

$candidates = @((Join-Path $env:APPDATA "Claude\claude_desktop_config.json"))
Get-ChildItem (Join-Path $env:LOCALAPPDATA "Packages") -Directory -Filter "Claude*" -ErrorAction SilentlyContinue | ForEach-Object {
  $candidates += (Join-Path $_.FullName "LocalCache\Roaming\Claude\claude_desktop_config.json")
}
$targets = $candidates | Where-Object { Test-Path (Split-Path $_ -Parent) }
if (-not $targets) { $targets = @($candidates[0]); New-Item -ItemType Directory -Force -Path (Split-Path $candidates[0] -Parent) | Out-Null }

foreach ($cfg in $targets) {
  $data = @{}
  if (Test-Path $cfg) {
    Copy-Item $cfg "$cfg.backup-before-lalitha" -Force
    try { $data = Get-Content $cfg -Raw | ConvertFrom-Json -AsHashtable } catch {
      $obj = Get-Content $cfg -Raw | ConvertFrom-Json
      $data = @{}; $obj.PSObject.Properties | ForEach-Object { $data[$_.Name] = $_.Value }
    }
  }
  if (-not $data.ContainsKey("mcpServers") -or $null -eq $data["mcpServers"]) { $data["mcpServers"] = @{} }
  $servers = $data["mcpServers"]
  if ($servers -isnot [hashtable]) { $h = @{}; $servers.PSObject.Properties | ForEach-Object { $h[$_.Name] = $_.Value }; $servers = $h }
  $servers["lalitha"] = @{ command = $py; args = @($script) }
  $data["mcpServers"] = $servers
  $json = $data | ConvertTo-Json -Depth 20
  [System.IO.File]::WriteAllText($cfg, $json, (New-Object System.Text.UTF8Encoding $false))
  Write-Host "Lalitha connector added to: $cfg"
}
Write-Host ""
Write-Host "Now fully quit the Claude app (right-click its icon near the clock > Quit) and open it again."
