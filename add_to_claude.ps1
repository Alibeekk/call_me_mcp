# Adds call_me to the config file Claude Desktop actually reads (merges, keeps other settings).
# Run:  powershell -ExecutionPolicy Bypass -File .\add_to_claude.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

# Microsoft Store / MSIX builds keep config in Claude-Data; classic installs in %APPDATA%\Claude
$msix = Get-ChildItem "$env:LOCALAPPDATA\Claude-Data" -Directory -Filter "claude_*" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($msix) { $dir = $msix.FullName } else { $dir = "$env:APPDATA\Claude" }
if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
$f = Join-Path $dir "claude_desktop_config.json"
Write-Host "Config file: $f"
Write-Host "(If Claude does not pick it up, use Settings > Desktop app > Edit config to see the real location.)"

$cfg = $null
if (Test-Path $f) {
    Copy-Item $f "$f.bak" -Force
    Write-Host "Backup: $f.bak"
    $raw = Get-Content $f -Raw
    if ($raw -and $raw.Trim()) {
        try { $cfg = $raw | ConvertFrom-Json } catch { Write-Host "Old file was not valid JSON - starting fresh." }
    }
}
if (-not $cfg) { $cfg = New-Object PSObject }
if (-not $cfg.PSObject.Properties['mcpServers']) {
    $cfg | Add-Member -MemberType NoteProperty -Name mcpServers -Value (New-Object PSObject)
}
$py  = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$srv = Join-Path $PSScriptRoot "server.py"
if (-not (Test-Path $py)) { throw "Run install.ps1 first (.venv not found)." }
$entry = New-Object PSObject -Property @{ command = $py; args = @($srv) }
$cfg.mcpServers | Add-Member -MemberType NoteProperty -Name call_me -Value $entry -Force

# UTF-8 without BOM (Claude cannot parse a BOM)
$json = $cfg | ConvertTo-Json -Depth 20
[System.IO.File]::WriteAllText($f, $json, (New-Object System.Text.UTF8Encoding $false))
Write-Host "OK"
Write-Host $json
Write-Host ""
Write-Host "Now quit Claude from the tray (right click > Quit) and open it again."
