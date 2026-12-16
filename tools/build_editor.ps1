param(
    [Parameter(Mandatory = $true)][string]$GameDir,
    [Parameter(Mandatory = $true)][string]$ApiSharedDir,
    [Parameter(Mandatory = $true)][string]$OutputDirectory
)
$ErrorActionPreference = 'Stop'
$taskRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$taskGameRoot = [IO.Path]::GetFullPath($GameDir).TrimEnd([IO.Path]::DirectorySeparatorChar)
$taskApiRoot = [IO.Path]::GetFullPath($ApiSharedDir)
$taskOutputRoot = [IO.Path]::GetFullPath($OutputDirectory)
if ($taskOutputRoot -eq $taskGameRoot -or $taskOutputRoot.StartsWith($taskGameRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Build output must be outside the game installation.'
}
if (Test-Path -LiteralPath $taskOutputRoot) { throw 'Build output already exists; choose a new directory.' }
$taskStatus = @(git -C $taskRepo status --porcelain=v1)
if ($LASTEXITCODE -ne 0 -or $taskStatus.Count -gt 0) { throw 'Build from a clean committed source checkout.' }
$taskCommit = (git -C $taskRepo rev-parse HEAD).Trim()
Push-Location $taskRepo
try {
    dotnet build src/LandscapeFramework.Game/LandscapeFramework.Game.csproj --configuration Release "-p:GameDir=$taskGameRoot" "-p:ApiSharedDir=$taskApiRoot"
    if ($LASTEXITCODE -ne 0) { throw 'Runtime build failed.' }
    $taskDependencyPaths = @(
        (Join-Path $taskGameRoot 'BepInEx/core/BepInEx.dll'),
        (Join-Path $taskGameRoot 'BepInEx/plugins/000shcdese/SHCDESE.dll'),
        (Join-Path $taskApiRoot 'APIShared.dll'),
        (Join-Path $taskGameRoot 'Stronghold Crusader Definitive Edition_Data/Managed/Assembly-CSharp.dll'),
        (Join-Path $taskGameRoot 'Stronghold Crusader Definitive Edition_Data/Managed/com.rlabrecque.steamworks.net.dll'),
        (Join-Path $taskGameRoot 'Stronghold Crusader Definitive Edition_Data/Managed/Noesis.NoesisGUI.dll'),
        (Join-Path $taskGameRoot 'Stronghold Crusader Definitive Edition_Data/Managed/UnityEngine.dll'),
        (Join-Path $taskGameRoot 'Stronghold Crusader Definitive Edition_Data/Managed/UnityEngine.CoreModule.dll'),
        (Join-Path $taskGameRoot 'Stronghold Crusader Definitive Edition_Data/Managed/UnityEngine.AudioModule.dll'),
        (Join-Path $taskGameRoot 'Stronghold Crusader Definitive Edition_Data/Managed/UnityEngine.ImageConversionModule.dll'),
        (Join-Path $taskGameRoot 'Stronghold Crusader Definitive Edition_Data/Managed/UnityEngine.TilemapModule.dll'),
        (Join-Path $taskGameRoot 'Stronghold Crusader Definitive Edition_Data/Plugins/x86_64/CrusaderDE.dll'),
        (Join-Path $taskGameRoot 'BepInEx/core/Mono.Cecil.dll'),
        (Join-Path $taskGameRoot 'BepInEx/core/MonoMod.RuntimeDetour.dll'),
        (Join-Path $taskGameRoot 'BepInEx/core/MonoMod.Utils.dll'),
        (Join-Path $taskGameRoot 'BepInEx/plugins/000shcdese/R3.dll'),
        (Join-Path $taskGameRoot 'BepInEx/plugins/000shcdese/RedBird.Abstractions.dll'),
        (Join-Path $taskGameRoot 'BepInEx/plugins/000shcdese/RedBird.Core.dll'),
        (Join-Path $taskGameRoot 'BepInEx/plugins/000shcdese/RedBird.X64.dll'),
        (Join-Path $taskGameRoot 'BepInEx/plugins/000shcdese/RedBird.Backends.NativeX64.dll'),
        (Join-Path $taskGameRoot 'BepInEx/plugins/000shcdese/Microsoft.Extensions.Logging.Abstractions.dll'),
        (Join-Path $taskGameRoot 'BepInEx/plugins/000shcdese/System.Text.Json.dll'),
        (Join-Path $taskGameRoot 'BepInEx/plugins/000shcdese/System.Memory.dll')
    )
    $taskDependencies = @($taskDependencyPaths | ForEach-Object {
        [ordered]@{ name = [IO.Path]::GetFileName($_); sha256 = (Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash.ToLowerInvariant() }
    })
    $taskPluginOutput = Join-Path $taskOutputRoot 'BepInEx/plugins/LandscapeFramework'
    New-Item -ItemType Directory -Path $taskPluginOutput | Out-Null
    foreach ($taskAssembly in @('LandscapeFramework.Game.dll', 'LandscapeFramework.Core.dll')) {
        Copy-Item -LiteralPath (Join-Path $taskRepo "src/LandscapeFramework.Game/bin/Release/net481/$taskAssembly") -Destination (Join-Path $taskPluginOutput $taskAssembly)
    }
    foreach ($taskNotice in @('LICENSE', 'NOTICE')) {
        Copy-Item -LiteralPath (Join-Path $taskRepo $taskNotice) -Destination (Join-Path $taskOutputRoot $taskNotice)
    }
    [ordered]@{
        GUID = 'Ensrick.LandscapeFramework'; Name = 'Landscape Framework'; Author = 'Ensrick'; Version = '0.3.8'
        Description = 'Local SH1 graphics and source media library with European mixed editor prototype. Campaign and appearance conversion pending.'
        SupportedGameVersions = @('2.8.0.2')
    } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $taskPluginOutput 'info.json') -Encoding utf8
    @'
Landscape Framework 0.3.8 local content and mixed editor prototype

Requires BepInEx 5, SHCDE-SE 2.14.1 and APIShared 0.9.2.
The editor presentation prototype is disabled by default. No game was installed,
launched or modified by this build. Native placement/render acceptance is pending.
Generated graphics packs are separate local outputs and are not in this package.
See docs/MIXED_EDITOR.md in the source repository before previewing.
'@ | Set-Content -LiteralPath (Join-Path $taskOutputRoot 'README.txt') -Encoding utf8
    $taskFiles = @(Get-ChildItem -LiteralPath $taskOutputRoot -File -Recurse | ForEach-Object {
        [ordered]@{ path = [IO.Path]::GetRelativePath($taskOutputRoot, $_.FullName).Replace('\', '/'); sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
    })
    [ordered]@{
        schema = 1; source_commit = $taskCommit; sdk = (dotnet --version).Trim(); feature_state = 'mixed-editor-prototype'
        placement_ready = $false; placement_adapter_built = $true; owner_accepted = $false; installed = $false; game_launched = $false; dependencies = $taskDependencies; files = $taskFiles
    } | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $taskOutputRoot 'build-receipt.json') -Encoding utf8
    Write-Output "Built code-only editor prototype from $taskCommit. Receipt: $(Join-Path $taskOutputRoot 'build-receipt.json')"
}
finally { Pop-Location }
