<#
.SYNOPSIS
    RETIRED (2026-12-04): run the Byzantine self-test runner's scenario L1 instead.

.DESCRIPTION
    This script started the game itself, outside the shared launch rules in shcde-byzantine-mod
    CONVENTIONS.md section 10 (private desktop, install lock, WORK_LOG claim, memory floors, restore).
    The same check, Landscape Framework's own --landscape-verify-editor self-test
    (src/LandscapeFramework.Game/EditorSelfTest.cs), now runs through the maintained runner:

        pwsh -NoProfile -NonInteractive -File <shcde-byzantine-mod>\tools\selftest\run_headless.ps1 -Scenario L1 -WorkLogClaim "<claim>"

    The runner tests the Landscape Framework build that is installed in the game and keeps result.txt,
    result.json and the screenshots in its run folder (lf-out). Under -byz-selftest the self-test leaves
    the exit to the runner (Landscape Framework 0.3.10 and later). Add -L1AcceptedCells for the APIShared
    #203 profile. First qualifying run: run-20261204-094050 (PASS 35/35, Landscape Framework 0.3.11).
#>
[CmdletBinding()]
param([Parameter(ValueFromRemainingArguments = $true)] $Ignored)
throw ('tools/verify_editor_ingame.ps1 is retired: it launched the game outside the shared launch rules. ' +
    'Run shcde-byzantine-mod tools/selftest/run_headless.ps1 -Scenario L1 instead (see Get-Help on this file). ' +
    'Nothing was started or changed.')
