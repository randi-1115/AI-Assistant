$ErrorActionPreference = 'Stop'

$bash = Join-Path $env:ProgramFiles 'Git\bin\bash.exe'
if (-not (Test-Path $bash)) {
    $git = (Get-Command git.exe -ErrorAction SilentlyContinue).Source
    if ($git) {
        $bash = Join-Path (Split-Path (Split-Path $git)) 'bin\bash.exe'
    }
}
if (-not (Test-Path $bash)) {
    throw "Git Bash not found. Install Git for Windows or run deploy/stop_trial.sh from Git Bash."
}

$script = (Join-Path $PSScriptRoot 'stop_trial.sh') -replace '\\', '/'
& $bash $script
exit $LASTEXITCODE
