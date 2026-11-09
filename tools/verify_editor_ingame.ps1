<#
.SYNOPSIS
    Windowless in-game self-test of the Landscape Framework editor (src/LandscapeFramework.Game/EditorSelfTest.cs).

.DESCRIPTION
    Tests the Landscape Framework build that is INSTALLED in the game, on a private desktop the owner never sees:
      1. Refuses when the game is running, Steam is not, the BepInEx console is on, available RAM is low, or the
         shared install lock is held by another session.
      2. Copies BepInEx\LogOutput.log and the game's user settings (*.cfg) into the run folder and lists Saves.
      3. Starts the game with -batchmode -nosound --landscape-verify-editor <run>\out on a private desktop inside a
         kill-on-close job (tools/HiddenDesktopProcess.cs). Any window on the owner's desktop stops the run at once.
         Available RAM under 2.5 GB also stops it (INCOMPLETE, not FAIL).
      4. The plugin opens a disposable editor map (never saved), drives the dropdown, tool buttons and clicks,
         writes result.txt / result.json and screenshots to <run>\out, then quits.
      5. Afterwards: user settings files that changed are put back, Saves must be unchanged, LogOutput.log of the
         run is copied to the run folder, the lock is released.

    Evidence: local\ingame-tests\<stamp>\ (overall.txt, out\result.txt, out\*.png, unity.log, LogOutput.log).
#>
[CmdletBinding()]
param(
    [string]$GamePath = "C:\Program Files (x86)\Steam\steamapps\common\Stronghold Crusader Definitive Edition",
    [string]$Session = 'lf-editor-selftest',
    [string]$LockTool = 'C:\Users\danjo\source\repos\shcde-byzantine-mod\tools\game_install\install_lock.py',
    [string]$ExpectedVersion = '',
    [int]$TimeoutSeconds = 1200
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$processName = 'Stronghold Crusader Definitive Edition'

# ---- Preflight ----
if (Get-Process -Name $processName -ErrorAction SilentlyContinue) { throw 'The game is running (the owner may be playing). Nothing was touched.' }
if (-not (Get-Process -Name steam -ErrorAction SilentlyContinue)) { throw 'Steam must already be running. This script will not open it.' }
$exe = Join-Path $GamePath "$processName.exe"
$bepinex = Join-Path $GamePath 'BepInEx'
$bepLog = Join-Path $bepinex 'LogOutput.log'
$plugin = Join-Path $bepinex 'plugins\LandscapeFramework'
$bepCfg = Get-Content -LiteralPath (Join-Path $bepinex 'config\BepInEx.cfg') -Raw
$console = [regex]::Match($bepCfg, '(?ms)^\[Logging\.Console\]\s*\r?\n(?<body>.*?)(?=^\[|\z)').Groups['body'].Value
if ($console -match '(?m)^Enabled\s*=\s*true\s*$') { throw 'BepInEx console is enabled; a windowless run needs it off.' }
$installed = (Get-Content -LiteralPath (Join-Path $plugin 'info.json') -Raw | ConvertFrom-Json).Version
if ($ExpectedVersion -and $installed -ne $ExpectedVersion) { throw "Installed Landscape Framework is $installed, expected $ExpectedVersion." }
$os = Get-CimInstance Win32_OperatingSystem
if ($os.FreePhysicalMemory / 1MB -lt 6) { throw ("Only {0:N1} GB RAM available; the editor needs about 5 GB. Try later." -f ($os.FreePhysicalMemory / 1MB)) }
$appInfo = Get-Content -LiteralPath (Join-Path $GamePath "$processName`_Data\app.info")
$userData = Join-Path $env:USERPROFILE ("AppData\LocalLow\" + $appInfo[0] + "\" + $appInfo[1])

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$run = Join-Path $repo "local\ingame-tests\$stamp"
$out = Join-Path $run 'out'
New-Item -ItemType Directory -Path $out -Force | Out-Null
$notes = New-Object System.Collections.Generic.List[string]
function Note([string]$line) { $script:notes.Add($line); Write-Host $line }

# ---- Lock ----
$lockOut = & py -3 $LockTool acquire --game $GamePath --session $Session --purpose "Landscape Framework $installed windowless editor self-test (game run on a private desktop; no files installed or changed)" --minutes 30 2>&1
if ($LASTEXITCODE -ne 0) { throw "Install lock not acquired: $lockOut" }
$token = ($lockOut | Select-Object -Last 1).ToString().Trim()
Note "Lock acquired (session $Session); run folder $run"

function Get-SavesListing { (Get-ChildItem -LiteralPath (Join-Path $userData 'Saves') -File -Recurse -ErrorAction SilentlyContinue | Sort-Object FullName | ForEach-Object { "$($_.FullName)|$($_.Length)|$($_.LastWriteTimeUtc.Ticks)" }) -join "`n" }
$game = $null; $windowHits = 0; $privateWindows = @{}; $incomplete = ''; $finalAt = $null
$oldApp = $env:SteamAppId; $oldGame = $env:SteamGameId
$userCfgDir = Join-Path $run 'userdata-before'
$userFiles = @(); $userBefore = @{}; $savesBefore = ''
try {
    if (Get-Process -Name $processName -ErrorAction SilentlyContinue) { throw 'The game started while the lock was being taken; nothing was touched.' }
    if (Test-Path -LiteralPath $bepLog) { Copy-Item -LiteralPath $bepLog -Destination (Join-Path $run 'LogOutput.before.log') }
    New-Item -ItemType Directory -Path $userCfgDir -Force | Out-Null
    $userFiles = @(Get-ChildItem -LiteralPath $userData -File -Filter '*.cfg' -ErrorAction SilentlyContinue)
    foreach ($f in $userFiles) { Copy-Item -LiteralPath $f.FullName -Destination $userCfgDir; $userBefore[$f.Name] = (Get-FileHash -LiteralPath $f.FullName).Hash }
    $savesBefore = Get-SavesListing

    if (-not ('HiddenDesktopProcess' -as [type])) { Add-Type -Path (Join-Path $PSScriptRoot 'HiddenDesktopProcess.cs') }
    $arguments = '-batchmode -nosound -silent-crashes --landscape-verify-editor "' + $out + '" -logFile "' + (Join-Path $run 'unity.log') + '"'
    $env:SteamAppId = '3024040'; $env:SteamGameId = '3024040'
    $launchAt = Get-Date
    $game = [HiddenDesktopProcess]::Start($exe, $arguments, $GamePath)
    $env:SteamAppId = $oldApp; $env:SteamGameId = $oldGame
    Note "Game PID $($game.Pid) on private desktop $($game.DesktopName); Landscape Framework $installed"
    $deadline = $launchAt.AddSeconds($TimeoutSeconds); $lastNote = Get-Date
    $result = Join-Path $out 'result.txt'
    while (-not $game.WaitForExit(250)) {
        $visible = $game.WindowsOnUserDesktop()
        if ($visible.Count -gt 0) { $windowHits++; $game.Kill(); throw "A game window appeared on the owner's desktop; stopped at once: $($visible -join '; ')" }
        $main = Get-Process -Id $game.Pid -ErrorAction SilentlyContinue
        if ($main -and $main.MainWindowHandle -ne [IntPtr]::Zero) { $windowHits++; $game.Kill(); throw "The game's main window appeared on the owner's desktop; stopped at once." }
        foreach ($w in $game.WindowsOnPrivateDesktop()) { $privateWindows[$w] = $true }
        $free = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB
        if ($free -lt 2.5) { $incomplete = ("available RAM fell to {0:N1} GB" -f $free); $game.Kill(); break }
        if ((Get-Date) -gt $deadline) { $game.Kill(); throw "Timed out after $TimeoutSeconds s; see $run" }
        if (-not $finalAt -and (Test-Path -LiteralPath $result)) { $finalAt = Get-Date }
        if ($finalAt -and ((Get-Date) - $finalAt).TotalSeconds -ge 45) { Note 'Result written 45 s ago and the game has not quit; ending its process tree.'; $game.Kill(); break }
        if (((Get-Date) - $lastNote).TotalSeconds -ge 30) {
            $lastNote = Get-Date
            $last = (Select-String -LiteralPath $bepLog -Pattern 'LF_TEST' -ErrorAction SilentlyContinue | Select-Object -Last 1).Line
            Note ("[{0:HH:mm:ss}] running {1:N0} s; {2:N1} GB free; last: {3}" -f (Get-Date), ((Get-Date) - $launchAt).TotalSeconds, $free, $last)
        }
    }
    Note "Game ended after $([int]((Get-Date) - $launchAt).TotalSeconds) s"
}
finally {
    $env:SteamAppId = $oldApp; $env:SteamGameId = $oldGame
    if ($game) { $game.Dispose() }
    Start-Sleep -Milliseconds 500
    if (Test-Path -LiteralPath $bepLog) { Copy-Item -LiteralPath $bepLog -Destination (Join-Path $run 'LogOutput.log') }
    $restored = @()
    foreach ($f in $userFiles) {
        $now = (Get-FileHash -LiteralPath $f.FullName -ErrorAction SilentlyContinue).Hash
        if ($now -ne $userBefore[$f.Name]) { Copy-Item -LiteralPath (Join-Path $userCfgDir $f.Name) -Destination $f.FullName -Force; $restored += $f.Name }
    }
    if ($restored.Count) { Note "Game settings files put back: $($restored -join ', ')" }
    & py -3 $LockTool release --game $GamePath --token $token | Out-Null
    Note 'Lock released.'
}

$savesSame = (Get-SavesListing) -eq $savesBefore
$driver = if (Test-Path -LiteralPath (Join-Path $out 'result.txt')) { Get-Content -LiteralPath (Join-Path $out 'result.txt') } else { @('FAIL the self-test wrote no result') }
$ok = $driver[0].StartsWith('PASS') -and $windowHits -eq 0 -and $savesSame -and -not $incomplete
$verdict = if ($incomplete) { "INCOMPLETE ($incomplete)" } elseif ($ok) { 'PASS' } else { 'FAIL' }
$overall = @("OVERALL $verdict", "window hits on the owner's desktop: $windowHits; private-desktop windows: $(($privateWindows.Keys | Sort-Object) -join '; ')",
    "Saves unchanged: $savesSame", '') + $notes + @('', '--- self-test (out\result.txt) ---') + $driver
Set-Content -LiteralPath (Join-Path $run 'overall.txt') -Value $overall -Encoding utf8
Write-Host "OVERALL $verdict"
Write-Host "Evidence: $run"
if (-not $ok) { exit 1 }
