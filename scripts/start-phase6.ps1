param(
    [int]$Port = 8766,
    [int]$Seconds = 900
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
. .\scripts\env.ps1
$env:PYTHONPATH = ".local/value-api"
$env:PYTHONUTF8 = '1'
Write-Host "Recorded analysis at http://127.0.0.1:$Port/ for at most $Seconds seconds. Ctrl+C to stop."
& .\.venv\Scripts\python.exe -B -m battlemind.analysis_room --port $Port --seconds $Seconds
exit $LASTEXITCODE
