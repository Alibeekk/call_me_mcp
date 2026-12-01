# call_me MCP - Windows install script
# Run:  powershell -ExecutionPolicy Bypass -File .\install.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

# Find a Python that actually runs (py launcher may point to a removed version)
$candidates = @(
    "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
    "python",
    "py"
)
$base = $null
foreach ($c in $candidates) {
    try {
        $v = & $c -c "import sys, venv; print(sys.version.split()[0])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $v) { $base = $c; Write-Host "Python found: $c ($v)"; break }
    } catch { }
}
if (-not $base) { throw "No working Python found. Install Python 3.10+ from python.org" }

Write-Host "1) Creating virtual environment (.venv)..."
if (Test-Path ".venv" -PathType Container) {
    if (-not (Test-Path ".venv\Scripts\python.exe")) { Remove-Item -Recurse -Force ".venv" }
}
if (-not (Test-Path ".venv")) { & $base -m venv .venv }
if (-not (Test-Path ".venv\Scripts\python.exe")) { throw "venv was not created." }

Write-Host "2) Installing mcp library..."
& .\.venv\Scripts\python.exe -m pip install --upgrade pip -q
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt -q
& .\.venv\Scripts\python.exe -c "import mcp; print('mcp OK')"

if (-not (Test-Path "config.json")) {
    Copy-Item config.example.json config.json
    Write-Host "3) config.json created - put your token and chat_id in it."
} else {
    Write-Host "3) config.json already exists."
}

$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
$srv = (Resolve-Path .\server.py).Path
$block = @{ mcpServers = @{ call_me = @{ command = $py; args = @($srv) } } } | ConvertTo-Json -Depth 5
Write-Host ""
Write-Host "Block for claude_desktop_config.json:"
Write-Host $block
Write-Host ""
Write-Host "Next:  .\.venv\Scripts\python.exe server.py --get-chat-id"
