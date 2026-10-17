param(
    [ValidateSet('setup', 'check', 'verify', 'remove', 'update')][string]$Action = 'setup',
    [string]$Sh1Root,
    [string]$ShcRoot,
    [string]$Store,
    [string]$Library,
    [ValidateSet('all', 'european', 'required')][string]$Profile = 'all',
    [ValidateSet('keep', 'enable', 'disable')][string]$Editor = 'keep',
    [string]$Requirements,
    [string]$Catalog,
    [string]$ApiSharedArchive,
    [string]$FrameworkPackage,
    [string]$LogFile,
    [string]$ResultFile,
    [switch]$GraphicsOnly
)
$ErrorActionPreference = 'Stop'
$taskExe = Join-Path $PSScriptRoot 'LandscapeFrameworkInstaller/LandscapeFrameworkInstaller.exe'
if (-not (Test-Path -LiteralPath $taskExe -PathType Leaf)) { throw 'Extract the complete setup ZIP before running this script.' }
$taskStem = 'headless-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fffffff')
$taskLogRoot = Join-Path $env:LOCALAPPDATA 'LandscapeFramework/Logs'
if (-not $LogFile) { $LogFile = Join-Path $taskLogRoot ($taskStem + '.log') }
if (-not $ResultFile) { $ResultFile = [IO.Path]::ChangeExtension($LogFile, '.json') }
$taskArgs = @('--headless', $Action, '--profile', $Profile, '--editor', $Editor)
$taskPaths = [ordered]@{
    '--sh1-root' = $Sh1Root; '--shc-root' = $ShcRoot; '--store' = $Store; '--library' = $Library
    '--requirements' = $Requirements; '--catalog' = $Catalog; '--apishared-archive' = $ApiSharedArchive
    '--framework-package' = $FrameworkPackage; '--log-file' = $LogFile; '--result-file' = $ResultFile
}
foreach ($taskPair in $taskPaths.GetEnumerator()) {
    if ($taskPair.Value) {
        $taskArgs += $taskPair.Key
        $taskArgs += [IO.Path]::GetFullPath($taskPair.Value)
    }
}
if ($GraphicsOnly) { $taskArgs += '--graphics-only' }
# Start-Process waits for a windowed EXE too. Escape Windows command-line quotes
# and trailing backslashes; no shell command text is evaluated by the child.
$taskQuoted = @($taskArgs | ForEach-Object {
    '"' + (($_ -replace '(\\*)"', '$1$1\"') -replace '(\\+)$', '$1$1') + '"'
})
$taskProcess = Start-Process -FilePath $taskExe -ArgumentList ($taskQuoted -join ' ') -WindowStyle Hidden -Wait -PassThru
if (Test-Path -LiteralPath $ResultFile -PathType Leaf) {
    Get-Content -LiteralPath $ResultFile -Raw | Write-Output
}
Write-Output "Setup log: $LogFile"
exit $taskProcess.ExitCode
