$app = Split-Path -Parent $MyInvocation.MyCommand.Path
$pyw = Join-Path $app ".venv\Scripts\pythonw.exe"
$script = Join-Path $app "jarvis.py"
$icon = Join-Path $app "lalitha.ico"
$shell = New-Object -ComObject WScript.Shell

$places = @(
  [Environment]::GetFolderPath("Startup"),
  [Environment]::GetFolderPath("Desktop")
)
foreach ($p in $places) {
  $old = Join-Path $p "Jarvis.lnk"
  if (Test-Path $old) { Remove-Item $old -Force }
  $lnk = $shell.CreateShortcut((Join-Path $p "Lalitha.lnk"))
  $lnk.TargetPath = $pyw
  $lnk.Arguments = "`"$script`""
  $lnk.WorkingDirectory = $app
  if (Test-Path $icon) { $lnk.IconLocation = $icon }
  $lnk.Description = "Lalitha - offline voice assistant"
  $lnk.Save()
}
Write-Host "Shortcuts created (Startup + Desktop)."
