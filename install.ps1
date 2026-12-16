$ErrorActionPreference = "Stop"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv…"
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}
Write-Host "Installing NETWATCH…"
uv tool install --upgrade --force --from "git+https://github.com/michaelkage/NETWATCH.git@feat/cross-platform-foundation" netwatch-monitor
Write-Host "Installed. Open a new terminal and launch with: netwatch"
