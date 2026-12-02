param(
    [ValidateSet('offline', 'ajustes', 'nova-analise')][string]$Modo = 'offline',
    [ValidatePattern('^\d{8}$')][string]$Edicao = '20261116',
    [ValidateSet('desempenho', 'edicoes')][string]$Corpus = 'desempenho'
)
$ErrorActionPreference = 'Stop'
$sspRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$envPath = (Resolve-Path (Join-Path $sspRoot '../../.env')).Path
$edicaoPath = Join-Path $PSScriptRoot "$Corpus/$Edicao"
if (-not (Test-Path -LiteralPath (Join-Path $edicaoPath 'coleta-local.json'))) {
    throw "Edicao nao preparada: $edicaoPath"
}
$mountPath = $sspRoot.Replace('\', '/') + ':/ssp'
$dockerArgs = @('run', '--rm', '--env-file', $envPath, '--entrypoint', 'python', '-v', $mountPath, '-w', '/ssp')
if ($Modo -eq 'offline') { $dockerArgs += @('--network', 'none') }
$dockerArgs += @('prompta-ssp-local-dashboard:latest', '-u', '-B',
    'tests/verificar_fluxo_real_sem_envio.py', "dev/$Corpus/$Edicao", '--coleta-local')
if ($Modo -eq 'offline') { $dockerArgs += '--somente-cache' }
if ($Modo -eq 'nova-analise') { $dockerArgs += '--sem-cache' }
Write-Host "Modo: $Modo | Corpus: $Corpus | Edicao fixa: $Edicao | SEM envio de email"
& docker @dockerArgs
exit $LASTEXITCODE
