$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $RootDir

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "uv is required"
}

if (-not (Test-Path ".venv")) {
    uv venv --python 3.11 .venv
}

uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
uv run backup-agent run --config deploy/config.example.toml
