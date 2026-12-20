# Install only the official standalone binary under the ignored local directory.
$ErrorActionPreference = 'Stop'
$dir = Join-Path $PSScriptRoot '..\.local\node-v24.19.0'
$file = Join-Path $dir 'node.exe'
$expected = '3602f2bb1a10f2cbab4c36886218a33c1ab3db87290e73b033c46c77147d0237'
if (!(Test-Path -LiteralPath $file)) {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $temp = Join-Path $dir ([guid]::NewGuid().ToString() + '.part')
    try {
        Invoke-WebRequest 'https://nodejs.org/dist/v24.19.0/win-x64/node.exe' -OutFile $temp -TimeoutSec 120
        if ((Get-FileHash $temp).Hash -ne $expected) { throw 'Pinned Node hash mismatch' }
        Move-Item -LiteralPath $temp -Destination $file
    } finally {
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp }
    }
}
if ((Get-FileHash $file).Hash -ne $expected) { throw 'Pinned Node hash mismatch' }
& $file --version
