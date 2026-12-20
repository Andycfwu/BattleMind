# Dot-source for this terminal only. Prefer user-installed tools, then Codex bundles.
$runtimeRoot = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies'
foreach ($entry in @('node\bin', 'native\git\cmd', 'bin\fallback')) {
    $candidate = Join-Path $runtimeRoot $entry
    if (Test-Path -LiteralPath $candidate) { $env:PATH = "$candidate;$env:PATH" }
}
$evalNode = Join-Path $PSScriptRoot '..\.local\node-v24.19.0'
$binary = Join-Path $evalNode 'node.exe'
if (Test-Path -LiteralPath $binary) {
    if ((Get-FileHash $binary).Hash -ne '3602f2bb1a10f2cbab4c36886218a33c1ab3db87290e73b033c46c77147d0237') {
        throw 'Unexpected local Node binary'
    }
    $env:PATH = "$evalNode;$env:PATH"
}
