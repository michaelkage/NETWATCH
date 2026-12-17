$ErrorActionPreference = "Stop"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv…"
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}
Write-Host "Installing NETWATCH Desktop…"
uv tool install --upgrade --force --with "PySide6>=6.7" --from "git+https://github.com/michaelkage/NETWATCH.git@main" netwatch-monitor

$netwatchBin = (uv tool dir --bin).Trim()
if (Test-Path $netwatchBin) {
    if (($env:Path -split ";") -notcontains $netwatchBin) {
        $env:Path = "$netwatchBin;$env:Path"
    }

    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $userEntries = @($userPath -split ";" | Where-Object { $_ })
    if ($userEntries -notcontains $netwatchBin) {
        $updatedUserPath = (@($userEntries) + $netwatchBin) -join ";"
        [Environment]::SetEnvironmentVariable("Path", $updatedUserPath, "User")
    }
}

if (-not (Get-Command netwatch -ErrorAction SilentlyContinue)) {
    Write-Warning "NETWATCH installed, but its executable was not found on PATH. Open a new terminal or run: uv tool update-shell"
} else {
    Write-Host "Installed. Launch with: netwatch"
}
