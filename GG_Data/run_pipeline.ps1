[CmdletBinding()]
param([string]$Plan, [switch]$Status, [switch]$Help, [string]$DatasetVersion)
$ErrorActionPreference = 'Stop'
$pipelineFolder = $PSScriptRoot
$pipelineConfig = Get-Content -LiteralPath (Join-Path $pipelineFolder 'current.json') -Raw | ConvertFrom-Json
$pipelineCodeRoot = if ([IO.Path]::IsPathRooted($pipelineConfig.code_root)) { $pipelineConfig.code_root } else { Join-Path $PSScriptRoot $pipelineConfig.code_root }
$pipelineEntry = Join-Path $pipelineCodeRoot 'run.py'
if ((Get-FileHash -LiteralPath $pipelineEntry -Algorithm SHA256).Hash.ToLowerInvariant() -ne $pipelineConfig.entrypoint_sha256) {
    throw 'The selected code changed. Review and update pipeline/current.json before running.'
}
$pipelineRegistry = Get-Content -LiteralPath (Join-Path $pipelineFolder 'data_versions.json') -Raw | ConvertFrom-Json
if ($DatasetVersion -and $null -eq $pipelineRegistry.versions.PSObject.Properties[$DatasetVersion]) { throw 'Unknown data version.' }
if ($Status -or (-not $Plan -and -not $Help)) {
    $pipelineSelected = if ($DatasetVersion) { $pipelineRegistry.versions.$DatasetVersion } else { $null }
    [ordered]@{ implementation=$pipelineConfig.implementation; code_root=$pipelineCodeRoot;
        code_checkpoint=$pipelineConfig.code_checkpoint; archive=$pipelineConfig.legacy_archive;
        data_versions=@($pipelineRegistry.versions.PSObject.Properties.Name); selected_data_version=$pipelineSelected;
        explicit_plan_required=$true; data_processing_started=$false } | ConvertTo-Json -Depth 10
    return
}
if ($Help) { $pipelineArgument = '--help' } else {
    $pipelineArgument = (Resolve-Path -LiteralPath $Plan).Path
    $pipelinePlan = Get-Content -LiteralPath $pipelineArgument -Raw | ConvertFrom-Json
    if ($DatasetVersion -and $pipelinePlan.data_version -ne $DatasetVersion) { throw 'Plan data_version differs from the selected version.' }
}
$pipelineEnvNames = @('PYTHONPATH','PYTHONDONTWRITEBYTECODE','PYTHONIOENCODING','RAPIDFUZZ_IMPLEMENTATION')
$pipelinePreviousEnv = @{}
foreach ($pipelineName in $pipelineEnvNames) { $pipelinePreviousEnv[$pipelineName]=[Environment]::GetEnvironmentVariable($pipelineName,'Process') }
try {
    $pipelineResolvedPaths = @($pipelineConfig.runtime.python_paths | ForEach-Object { if ([IO.Path]::IsPathRooted($_)) { $_ } else { Join-Path $PSScriptRoot $_ } } | Where-Object { Test-Path -LiteralPath $_ })
    $pipelinePythonExe = if ($pipelineConfig.runtime.python_executable -and (Test-Path -LiteralPath $pipelineConfig.runtime.python_executable)) { $pipelineConfig.runtime.python_executable } else { 'python' }
    $env:PYTHONPATH = (@($pipelineCodeRoot,(Join-Path $pipelineFolder 'runtime_shims')) + $pipelineResolvedPaths + @($pipelinePreviousEnv['PYTHONPATH'])) -join [IO.Path]::PathSeparator
    $env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONIOENCODING='utf-8'; $env:RAPIDFUZZ_IMPLEMENTATION='python'
    $pipelineRuntimePaths = @($pipelineCodeRoot) + $pipelineResolvedPaths
    $pipelineBootstrap = "import sys; sys.path[:]=sys.argv[3:]; import runpy; sys.addaudithook(lambda e,a: (_ for _ in ()).throw(RuntimeError('Offline pipeline blocked network acquisition')) if e=='socket.connect' else None); sys.argv=[sys.argv[1],sys.argv[2]]; runpy.run_path(sys.argv[0],run_name='__main__')"
    & $pipelinePythonExe -B -c $pipelineBootstrap $pipelineEntry $pipelineArgument @pipelineRuntimePaths
    $pipelineExitCode=$LASTEXITCODE
} finally {
    foreach ($pipelineName in $pipelineEnvNames) { [Environment]::SetEnvironmentVariable($pipelineName,$pipelinePreviousEnv[$pipelineName],'Process') }
}
exit $pipelineExitCode
