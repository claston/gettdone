# Um ciclo em primeiro plano. Por padrão, só ensaia uma campanha fictícia.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Python,
    [Parameter(Mandatory)][string]$Lab,
    [switch]$AuthorizedMetadata,
    [DateTimeOffset]$WindowStart,
    [DateTimeOffset]$WindowEnd
)
$ErrorActionPreference = "Stop"
$Python = (Resolve-Path -LiteralPath $Python).Path
$Lab = [System.IO.Path]::GetFullPath($Lab)
Push-Location -LiteralPath (Join-Path $PSScriptRoot "../..")
try {
    if (!$AuthorizedMetadata) {
        & $Python -X utf8 -m scripts.prospective demo --root $Lab
        if ($LASTEXITCODE -ne 0) { throw "Simulação interrompida" }
        return
    }
    if (!$PSBoundParameters.ContainsKey("WindowStart") -or !$PSBoundParameters.ContainsKey("WindowEnd")) {
        throw "Informe os limites autorizados com fuso."
    }
    function Invoke-ProspectiveStep {
        param([string]$Action, [string[]]$Options = @())
        $payload = & $Python -X utf8 -m scripts.prospective $Action --authorized-metadata --root $Lab @Options
        if ($LASTEXITCODE -ne 0) { throw "Verifique o último recibo antes de retomar." }
        $payload | ConvertFrom-Json
    }
    $state = Invoke-ProspectiveStep "resume"
    if ($state.closed) { throw "Campanha encerrada." }
    $receipt = Invoke-ProspectiveStep "receipt"
    if ([DateTimeOffset]::Parse($receipt.deadline) -le [DateTimeOffset]::UtcNow.AddMinutes(2)) {
        throw "Margem de custódia insuficiente. Interrompa e confira o descarte."
    }
    $file = "lote-" + [guid]::NewGuid().ToString("N") + ".json"
    $target = Join-Path $Lab $file
    & $Python -X utf8 -m scripts.prospective.inventory --authorized --start $WindowStart.ToString("o") --end $WindowEnd.ToString("o") --output $target
    if ($LASTEXITCODE -ne 0) { throw "Falha na coleta. Não importe um lote incompleto." }
    $batch = Get-Content -LiteralPath $target -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($batch.rows.Count -gt 0) {
        Invoke-ProspectiveStep "update" @("--input", $file) | Out-Null
    }
    Invoke-ProspectiveStep "inventory"
    Invoke-ProspectiveStep "checkpoint"
    Invoke-ProspectiveStep "report"
}
finally {
    Pop-Location
}
