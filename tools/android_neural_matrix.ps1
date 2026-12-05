#requires -Version 5.1
<#
.SYNOPSIS
Runs a bounded LSFG/MAKO tuning matrix through the real Android setup UI.
.DESCRIPTION
For the observed AYN Thor 1920x1080 main display and existing Continue/save/Load
route. The operator must select the requested engine, fixed 2x, 960x540, import
its assets, and explicitly supply the CURRENT tuning tuple. This script changes
only the three Generation tuning rows. It does not write preferences, clear
logcat, install packages, force-stop the game, change saves, or remove assets.

Every case must start a new game PID. If the current tuple already equals the
first case and a game process exists, close that game through the app first.
The loading route is three long A presses after 15 seconds, 1.8 seconds apart,
then 18 seconds settling and 12 seconds measurement. Review the saved title and
cave screenshots: native gameplay is Canvas and its scene cannot be read from
UIAutomator. Runtime verification is not a visual-quality or scanout verdict.

All input explicitly targets logical display 0. Any nonzero ADB exit or timeout
aborts immediately; the failure path writes local evidence only. No subsequent
ADB command, recovery screenshot, or reconnect is attempted. stdout and stderr
are drained separately, so successful adb progress on stderr is not a PS5 error.
.NOTES
Hardware execution and the display-0 dumpsys focus format remain unverified at
introduction. Run a single reviewed case first; unknown focus fails closed.
.EXAMPLE
.\tools\android_neural_matrix.ps1 -AdbPath C:\tools\adb.exe -Serial 192.168.1.2:44749 `
  -EvidenceDir C:\projects\totk-fg-evidence -Engine LSFG -StartCase 1 -EndCase 16 `
  -InitialQuality Performance -InitialFlow 50 -InitialPrecision Auto -ExpectedVersionCode 10104
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$AdbPath,
    [Parameter(Mandatory=$true)][string]$Serial,
    [Parameter(Mandatory=$true)][string]$EvidenceDir,
    [Parameter(Mandatory=$true)][ValidateSet('LSFG','MAKO')][string]$Engine,
    [ValidateRange(1,16)][int]$StartCase = 1,
    [ValidateRange(1,16)][int]$EndCase = 16,
    [Parameter(Mandatory=$true)][ValidateSet('Performance','Quality')][string]$InitialQuality,
    [Parameter(Mandatory=$true)][ValidateSet(25,50,75,100)][int]$InitialFlow,
    [Parameter(Mandatory=$true)][ValidateSet('Auto','FP32')][string]$InitialPrecision,
    [Parameter(Mandatory=$true)][ValidateRange(1,2147483647)][int]$ExpectedVersionCode,
    [ValidatePattern('^[A-Za-z0-9_.]+$')][string]$PackageName = 'com.aure.totk.test'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($EndCase -lt $StartCase) { throw 'EndCase must be at least StartCase.' }
$Engine = $Engine.ToUpperInvariant()
$InitialQuality = if ($InitialQuality -eq 'Performance') { 'Performance' } else { 'Quality' }
$InitialPrecision = if ($InitialPrecision -eq 'Auto') { 'Auto' } else { 'FP32' }
$script:AdbExe = (Resolve-Path -LiteralPath $AdbPath).Path
if (-not (Test-Path -LiteralPath $script:AdbExe -PathType Leaf)) { throw 'AdbPath must be an executable file.' }
$script:AdbFailed = $false
$script:Utf8 = New-Object System.Text.UTF8Encoding($false)
$script:RunDir = Join-Path $EvidenceDir ('neural-{0}-{1}-{2}' -f $Engine.ToLowerInvariant(),
    [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss'), [Guid]::NewGuid().ToString('N').Substring(0,8))
[void][IO.Directory]::CreateDirectory($script:RunDir)
$script:ReceiptPath = Join-Path $script:RunDir 'receipts.jsonl'
$script:CommandPath = Join-Path $script:RunDir 'commands.jsonl'
$script:CaseDir = $script:RunDir
$script:UiSequence = 0
$script:ActiveCase = $null
$script:GameProcessId = 0
$script:OutputText = '60 fps ' + [char]0x00B7 + ' 2' + [char]0x00D7
$script:SummaryPattern = '30\s*' + [char]0x2192 + '\s*60 fps target\s*' +
    [char]0x00B7 + '\s*960\s*' + [char]0x00D7 + '\s*540(?:\s|' + [char]0x00B7 + '|$)'

function Write-JsonLine([string]$Path, $Value) {
    [IO.File]::AppendAllText($Path, (($Value | ConvertTo-Json -Depth 10 -Compress) + "`n"), $script:Utf8)
}
function Save-Text([string]$Path, [string]$Value) {
    [IO.File]::WriteAllText($Path, $Value, $script:Utf8)
}
function Say([string]$Message) {
    Write-Host ('[{0}] {1}' -f [DateTime]::UtcNow.ToString('HH:mm:ss'), $Message)
}
function Quote-NativeArgument([string]$Value) {
    # Windows CommandLineToArgvW convention, including trailing backslashes.
    return '"' + [regex]::Replace([regex]::Replace($Value, '(\\*)"', '$1$1\"'), '(\\+)$', '$1$1') + '"'
}
function Invoke-Adb {
    param([Parameter(Mandatory=$true)][string[]]$Arguments,
          [ValidateRange(1,30)][int]$TimeoutSeconds = 20,
          [string]$BinaryPath = '')
    if ($script:AdbFailed) { throw 'ADB failure latch is set; further device commands are prohibited.' }
    $argsForProcess = @('-s', $Serial) + $Arguments
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $script:AdbExe
    $start.Arguments = (($argsForProcess | ForEach-Object { Quote-NativeArgument $_ }) -join ' ')
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $start
    $stream = $null
    $temporary = $null
    $processStarted = $false
    $record = [ordered]@{ utc=[DateTime]::UtcNow.ToString('o'); args=$argsForProcess; exitCode=$null; ok=$false }
    try {
        $processStarted = $proc.Start()
        if (-not $processStarted) { throw 'Failed to start adb.' }
        $errorRead = $proc.StandardError.ReadToEndAsync()
        if ($BinaryPath) {
            if ([IO.File]::Exists($BinaryPath)) { throw 'Refusing to overwrite a previous screenshot.' }
            $temporary = $BinaryPath + '.' + [Guid]::NewGuid().ToString('N') + '.partial'
            $stream = [IO.File]::Open($temporary, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
            $outputRead = $proc.StandardOutput.BaseStream.CopyToAsync($stream)
        } else { $outputRead = $proc.StandardOutput.ReadToEndAsync() }
        if (-not $proc.WaitForExit($TimeoutSeconds * 1000)) {
            throw ('ADB timed out after {0}s: {1}' -f $TimeoutSeconds, ($Arguments -join ' '))
        }
        $record.exitCode = $proc.ExitCode
        if (-not ($errorRead.Wait(3000)) -or -not ($outputRead.Wait(3000))) {
            throw 'ADB exited but its redirected streams did not close within the bounded drain time.'
        }
        $stderr = $errorRead.GetAwaiter().GetResult()
        if ($BinaryPath) { [void]$outputRead.GetAwaiter().GetResult(); $stdout = '' }
        else { $stdout = $outputRead.GetAwaiter().GetResult() }
        if ($proc.ExitCode -ne 0) {
            throw ('ADB exit {0}: {1}; stderr: {2}; stdout: {3}' -f $proc.ExitCode,
                ($Arguments -join ' '), $stderr.Trim(), $stdout.Trim())
        }
        if ($BinaryPath) {
            $stream.Dispose(); $stream = $null
            if ((Get-Item -LiteralPath $temporary).Length -lt 8) { throw 'Screenshot output is empty or truncated.' }
            $bytes = [IO.File]::ReadAllBytes($temporary)
            if ([BitConverter]::ToString($bytes,0,8) -ne '89-50-4E-47-0D-0A-1A-0A') {
                throw 'Screenshot output is not a PNG.'
            }
            if ($bytes.Length -lt 24) { throw 'Screenshot has no complete PNG dimensions.' }
            if ([BitConverter]::ToString($bytes,$bytes.Length-12,12) -ne '00-00-00-00-49-45-4E-44-AE-42-60-82') {
                throw 'Screenshot PNG is truncated or has unexpected trailing output.'
            }
            $width = [int]$bytes[16]*16777216 + [int]$bytes[17]*65536 + [int]$bytes[18]*256 + [int]$bytes[19]
            $height = [int]$bytes[20]*16777216 + [int]$bytes[21]*65536 + [int]$bytes[22]*256 + [int]$bytes[23]
            if ($width -ne 1920 -or $height -ne 1080) { throw "Unexpected main-screen dimensions ${width}x${height}." }
            [IO.File]::Move($temporary, $BinaryPath)
            $temporary = $null
        }
        $record.ok = $true
        if ($stderr.Trim()) { $record['stderr'] = $stderr.Trim() }
        return $stdout
    } catch {
        $script:AdbFailed = $true
        $record['error'] = $_.Exception.Message
        throw
    } finally {
        if ($processStarted -and -not $proc.HasExited) {
            try { $proc.Kill(); [void]$proc.WaitForExit(1000) } catch { } # A local exit race must not hide the ADB failure.
        }
        if ($null -ne $stream) { $stream.Dispose() }
        if ($temporary -and [IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
        $proc.Dispose()
        Write-JsonLine $script:CommandPath $record
    }
}
function Assert-Online {
    $state = (Invoke-Adb -Arguments @('get-state') -TimeoutSeconds 10).Trim()
    if ($state -ne 'device') { throw "Selected serial is not online: $state" }
}
function Get-GameProcessId {
    # ps succeeds when no matching game exists; no nonzero exit is ignored.
    $processes = Invoke-Adb -Arguments @('shell','ps','-A','-o','PID,NAME')
    $found = @([regex]::Matches($processes, ('(?m)^\s*(\d+)\s+' + [regex]::Escape($PackageName) + '\s*$')))
    if ($found.Count -gt 1) { throw 'More than one exact game process exists.' }
    if ($found.Count -eq 0) { return 0 }
    return [int]$found[0].Groups[1].Value
}
function Assert-GameAlive([int]$Expected) {
    $actual = Get-GameProcessId
    if ($actual -ne $Expected) { throw "Game PID changed or exited: expected $Expected, observed $actual." }
}
function Get-MainFocus {
    $windows = Invoke-Adb -Arguments @('shell','dumpsys','window','displays')
    $block = [regex]::Match($windows, '(?ms)^\s*Display:\s+mDisplayId=0\b.*?(?=^\s*Display:\s+mDisplayId=\d+\b|\z)')
    if (-not $block.Success) { throw 'Cannot identify display 0 in dumpsys window displays; inspect the device before proceeding.' }
    $focus = [regex]::Match($block.Value, '(?m)^\s*mCurrentFocus=(.+)$')
    if (-not $focus.Success -or $focus.Groups[1].Value -notmatch ('(?<![A-Za-z0-9_.])' + [regex]::Escape($PackageName) + '/')) {
        throw ('Display 0 is not focused on the selected package: ' + $focus.Value.Trim())
    }
    return $focus.Groups[1].Value.Trim()
}
function Send-Key([int]$Code, [switch]$LongPress) {
    $keyArgs = @('shell','input','-d','0','keyevent')
    if ($LongPress) { $keyArgs += '--longpress' }
    [void](Invoke-Adb -Arguments ($keyArgs + [string]$Code))
    Start-Sleep -Milliseconds 180
}
function Save-Shot([string]$Name) {
    $path = Join-Path $script:CaseDir ($Name + '.png')
    # Default screencap is the observed main display; input's -d is a logical
    # display ID and must not be reused as screencap's physical-display ID.
    [void](Invoke-Adb -Arguments @('exec-out','screencap','-p') -BinaryPath $path)
    return $path
}
function Read-Ui([switch]$AllowOtherPackage) {
    $script:UiSequence++
    $name = 'ui-{0:d4}' -f $script:UiSequence
    $remote = '/data/local/tmp/totk-neural-' + [IO.Path]::GetFileName($script:RunDir) + '-' + $name + '.xml'
    $dump = Invoke-Adb -Arguments @('shell','uiautomator','dump',$remote)
    if ($dump -notmatch 'UI (hierarchy|hierchary) dumped to:') { throw ('UIAutomator did not confirm a dump: ' + $dump.Trim()) }
    $local = Join-Path $script:CaseDir ($name + '.xml')
    [void](Invoke-Adb -Arguments @('pull',$remote,$local))
    [xml]$doc = [IO.File]::ReadAllText($local)
    if (-not $AllowOtherPackage -and @($doc.SelectNodes('//node') | Where-Object { $_.GetAttribute('package') -eq $PackageName }).Count -eq 0) {
        throw 'UIAutomator returned another display/package; no UI action was taken.'
    }
    return $doc
}
function Ui-Nodes($Document, [string]$Text) {
    return @($Document.SelectNodes('//node') | Where-Object {
        $_.GetAttribute('package') -eq $PackageName -and $_.GetAttribute('text') -ceq $Text
    })
}
function Has-Text($Document, [string]$Text) { return @(Ui-Nodes $Document $Text).Count -gt 0 }
function Assert-Text($Document, [string]$Text) {
    if (-not (Has-Text $Document $Text)) { throw ('Expected exact UI text is absent: ' + $Text) }
}
function Tap-Text($Document, [string]$Text) {
    $nodes = @(Ui-Nodes $Document $Text)
    if ($nodes.Count -ne 1) { throw "Expected one exact '$Text' target; observed $($nodes.Count)." }
    $bounds = [regex]::Match($nodes[0].GetAttribute('bounds'), '^\[(\d+),(\d+)\]\[(\d+),(\d+)\]$')
    if (-not $bounds.Success) { throw "No usable bounds for '$Text'." }
    $x = [int]( ([int]$bounds.Groups[1].Value + [int]$bounds.Groups[3].Value) / 2 )
    $y = [int]( ([int]$bounds.Groups[2].Value + [int]$bounds.Groups[4].Value) / 2 )
    [void](Get-MainFocus)
    [void](Invoke-Adb -Arguments @('shell','input','-d','0','tap',[string]$x,[string]$y))
    Start-Sleep -Milliseconds 500
}
function Assert-FocusedRow($Document, [string]$Label) {
    $focused = @($Document.SelectNodes('//node[@focused="true"]') | Where-Object {
        $_.GetAttribute('package') -eq $PackageName -and
        @($_.SelectNodes('.//node') | Where-Object { $_.GetAttribute('text') -ceq $Label }).Count -gt 0
    })
    if ($focused.Count -ne 1) { throw "D-pad focus is not on the expected '$Label' row." }
}
function Open-Generation {
    Say 'Opening the explicit Settings view and checking the output/resolution summary'
    Assert-Online
    [void](Invoke-Adb -Arguments @('shell','am','start','--display','0','-a','android.intent.action.VIEW',
        '-n',($PackageName + '/com.aure.totk.setup.SetupActivity'),'--ez','com.aure.totk.setup.SETTINGS','true'))
    Start-Sleep -Milliseconds 800
    [void](Get-MainFocus)
    [void](Save-Shot 'entry-main-screen') # Also verifies the observed 1920x1080 geometry before fixed-coordinate input.
    # Observed harmless heading position establishes input/accessibility focus
    # on the main screen, never on the second display's launcher/update dialog.
    [void](Invoke-Adb -Arguments @('shell','input','-d','0','tap','1100','220'))
    $home = $null
    for ($attempt = 0; $attempt -lt 6; $attempt++) {
        $doc = Read-Ui -AllowOtherPackage
        $summary = @($doc.SelectNodes('//node') | Where-Object {
            $_.GetAttribute('package') -eq $PackageName -and $_.GetAttribute('text') -match $script:SummaryPattern
        })
        if ((Has-Text $doc 'Graphics') -and $summary.Count -eq 1) { $home = $doc; break }
        if ((Has-Text $doc 'Frame output') -or (Has-Text $doc 'Generation quality')) {
            throw 'Settings intent retained a Graphics screen: return to Home and verify the 2x/960x540 summary before retrying.'
        }
        Say 'Waiting for the expected Home/Graphics summary...'
        Start-Sleep -Seconds 1
    }
    if ($null -eq $home) { throw 'Home summary does not confirm 30-to-60 and 960x540; no tuning changes made.' }
    [void](Save-Shot 'home-profile')
    Tap-Text $home 'Graphics'
    $performance = Read-Ui
    Assert-Text $performance 'Graphics'
    Assert-Text $performance 'Frame output'
    Assert-Text $performance 'Render resolution'
    [void](Save-Shot 'performance')
    Send-Key 103  # R1: Performance -> Generation
    $generation = Read-Ui
    Assert-Text $generation 'Generation quality'
    Assert-Text $generation 'Motion analysis scale'
    Assert-Text $generation 'Compute precision'
    Assert-Text $generation $script:OutputText
    $asset = if ($Engine -eq 'LSFG') { 'Lossless.dll' } else { 'MAKO-FG 1.24 model' }
    Assert-Text $generation $asset
    $ready = if ($Engine -eq 'LSFG') { 'DLL imported ' + [char]0x00B7 + ' shaders checked at game start' }
        else { 'MAKO 1.24 ' + [char]0x00B7 + ' SHA-256 verified' }
    Assert-Text $generation $ready
}
function Focus-GenerationRow([int]$Down, [string]$Label) {
    [void](Get-MainFocus)
    Send-Key 102; Send-Key 103  # Generation -> Performance -> Generation
    for ($i = 0; $i -lt $Down; $i++) { Send-Key 20 }
    $doc = Read-Ui
    Assert-Text $doc 'Graphics'
    Assert-Text $doc $script:OutputText
    Assert-FocusedRow $doc $Label
}
function Change-Choice([string]$Key, [string]$Target, [string[]]$Values, [int]$Row, [string]$Label) {
    $currentIndex = [Array]::IndexOf($Values, [string]$script:Current[$Key])
    $targetIndex = [Array]::IndexOf($Values, $Target)
    if ($currentIndex -lt 0 -or $targetIndex -lt 0) { throw 'Invalid explicit tuning state.' }
    $forward = ($targetIndex - $currentIndex + $Values.Count) % $Values.Count
    if ($forward -eq 0) { return }
    Say ('Changing {0}: {1} -> {2}' -f $Label,$script:Current[$Key],$Target)
    Focus-GenerationRow $Row $Label
    $right = $forward -le ($Values.Count / 2)
    $steps = if ($right) { $forward } else { $Values.Count - $forward }
    for ($i = 0; $i -lt $steps; $i++) { Send-Key $(if ($right) { 22 } else { 21 }) }
    $script:Current[$Key] = $Target
}
function Scoped-Log([int]$GameId) {
    $raw = Invoke-Adb -Arguments @('logcat','-d','-v','epoch','-b','main','-b','crash',
        ('--pid=' + $GameId),'-s','TotkFG:V','TotkSetup:V','AndroidRuntime:E','DEBUG:E','libc:F','*:S')
    return @($raw -split '\r?\n' | Where-Object { $_ -match '^\s*\d{9,}\.\d+\s+' })
}
function Assert-NoRefusal([string[]]$Lines) {
    $bad = @($Lines | Where-Object { $_ -match '\[framegen-neural\].*refused:|\[framegen-completion-failure\]|\[framegen-neural-budget\] invalid child receipt|FATAL EXCEPTION|Fatal signal|Abort message:' })
    if ($bad.Count -gt 0) { throw ('Engine refusal, invalid completion, or crash: ' + $bad[0]) }
}
function Wait-Game([int]$Seconds, [string]$Stage) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt $Seconds) {
        Say ('{0}: PID {1}, {2}s remaining' -f $Stage,$script:GameProcessId,
            [Math]::Ceiling($Seconds - $timer.Elapsed.TotalSeconds))
        $remaining = $Seconds - $timer.Elapsed.TotalSeconds
        Start-Sleep -Milliseconds ([int][Math]::Min(5000, [Math]::Max(1,$remaining * 1000)))
        Assert-GameAlive $script:GameProcessId
        $latest = @(Scoped-Log $script:GameProcessId)
        Save-Text (Join-Path $script:CaseDir 'last-pid.log') ($latest -join "`n")
        Assert-NoRefusal $latest
    }
}
function Start-NewGame([int]$PreviousId) {
    [void](Get-MainFocus)
    Send-Key 108 # Start; application chooses the safe restart protocol.
    if ($PreviousId -gt 0) {
        $restart = $null
        for ($attempt = 0; $attempt -lt 5; $attempt++) {
            $doc = Read-Ui
            if (Has-Text $doc 'Restart game') { $restart = $doc; break }
            if (Has-Text $doc 'Model files are required') { throw 'Missing-asset start gate appeared.' }
            Start-Sleep -Seconds 1
        }
        if ($null -eq $restart) { throw 'Expected Restart game choice was not shown; refusing to resume or guess.' }
        Assert-Text $restart 'Restart to apply settings?'
        Tap-Text $restart 'Restart game'
    }
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt 40) {
        $next = Get-GameProcessId
        if ($next -gt 0 -and $next -ne $PreviousId) { return $next }
        Say ('Waiting for a new game PID; previous={0}, observed={1}' -f $PreviousId,$next)
        Start-Sleep -Seconds 1
    }
    throw 'No new game PID within 40 seconds; safe restart did not complete.'
}
function Check-Startup([string[]]$Lines, $Case) {
    Assert-NoRefusal $Lines
    $ready = @($Lines | Where-Object { $_ -match '\[framegen-neural\].*model-ready' })
    if ($ready.Count -ne 1) { throw "Expected exactly one neural model-ready receipt, observed $($ready.Count)." }
    $perf = if ($Case.Quality -eq 'Performance') { 1 } else { 0 }
    $half = if ($Case.Precision -eq 'Auto') { 1 } else { 0 }
    $flow = ([double]$Case.Flow / 100).ToString('0.00',[Globalization.CultureInfo]::InvariantCulture)
    $pattern = '\[framegen-neural\] engine=' + $Engine + ' model-ready perf=' + $perf +
        ' flow=' + [regex]::Escape($flow) + ' prefer-fp16=' + $half + ' enabled-float16=[01]\b'
    if ($ready[0] -notmatch $pattern) { throw ('Startup tuple mismatch: ' + $ready[0]) }
    return $ready[0]
}

$tuples = @(
    @('Performance',25,'Auto'), @('Performance',25,'FP32'),
    @('Performance',50,'FP32'), @('Performance',50,'Auto'),
    @('Performance',75,'Auto'), @('Performance',75,'FP32'),
    @('Performance',100,'FP32'), @('Performance',100,'Auto'),
    @('Quality',100,'Auto'), @('Quality',100,'FP32'),
    @('Quality',75,'FP32'), @('Quality',75,'Auto'),
    @('Quality',50,'Auto'), @('Quality',50,'FP32'),
    @('Quality',25,'FP32'), @('Quality',25,'Auto')
)
$script:Current = @{ Quality=$InitialQuality; Flow=[string]$InitialFlow; Precision=$InitialPrecision }
Write-JsonLine $script:ReceiptPath ([ordered]@{ event='run-start'; utc=[DateTime]::UtcNow.ToString('o');
    engine=$Engine; serial=$Serial; package=$PackageName; startCase=$StartCase; endCase=$EndCase;
    expectedVersionCode=$ExpectedVersionCode;
    initialTuple=$script:Current.Clone(); expectedProfile='fixed2x'; expectedResolution='960x540';
    deviceMutation='actual setup UI only'; sceneVerification='existing save route; screenshots require human review' })
Say ('Evidence: ' + $script:RunDir)
try {
    Assert-Online
    $installedPackage = Invoke-Adb -Arguments @('shell','dumpsys','package',$PackageName)
    $versionLines = @($installedPackage -split '\r?\n' | Where-Object { $_ -match '^\s*versionCode=(\d+)\b' })
    if ($versionLines.Count -ne 1 -or $versionLines[0] -notmatch ('^\s*versionCode=' + $ExpectedVersionCode + '\b')) {
        throw ('Installed versionCode does not uniquely match {0}: {1}' -f $ExpectedVersionCode, ($versionLines -join '; '))
    }
    Save-Text (Join-Path $script:RunDir 'package-version.txt') ($versionLines[0].Trim())
    Write-JsonLine $script:ReceiptPath ([ordered]@{ event='version-verified'; utc=[DateTime]::UtcNow.ToString('o');
        package=$PackageName; versionCode=$ExpectedVersionCode; receipt=$versionLines[0].Trim() })
    Say ('Verified installed versionCode {0}; beginning the requested cases' -f $ExpectedVersionCode)
    for ($caseNumber = $StartCase; $caseNumber -le $EndCase; $caseNumber++) {
        $tuple = $tuples[$caseNumber - 1]
        $case = [pscustomobject]@{ Number=$caseNumber; Quality=$tuple[0]; Flow=[int]$tuple[1]; Precision=$tuple[2] }
        $script:ActiveCase = $case
        $script:CaseDir = Join-Path $script:RunDir ('case-{0:d2}' -f $caseNumber)
        [void][IO.Directory]::CreateDirectory($script:CaseDir)
        $script:GameProcessId = 0
        Say ('CASE {0:d2}/16 {1}: {2}, {3}%, {4}' -f $caseNumber,$Engine,$case.Quality,$case.Flow,$case.Precision)
        Write-JsonLine $script:ReceiptPath ([ordered]@{ event='case-start'; utc=[DateTime]::UtcNow.ToString('o'); case=$case })
        Assert-Online
        $previousId = Get-GameProcessId
        if ($previousId -gt 0 -and $script:Current.Quality -eq $case.Quality -and
            [int]$script:Current.Flow -eq $case.Flow -and $script:Current.Precision -eq $case.Precision) {
            throw 'Initial tuple equals this case while a game exists; close it through the app before running this case so a new PID can be required.'
        }
        Open-Generation
        Change-Choice 'Quality' $case.Quality @('Performance','Quality') 1 'Generation quality'
        Change-Choice 'Flow' ([string]$case.Flow) @('25','50','75','100') 2 'Motion analysis scale'
        Change-Choice 'Precision' $case.Precision @('Auto','FP32') 3 'Compute precision'
        $settingsUi = Read-Ui
        Assert-Text $settingsUi 'Generation quality'
        Assert-Text $settingsUi $script:OutputText
        $settingsShot = Save-Shot 'settings'
        Say 'Requesting the app safe-restart/start flow'
        $script:GameProcessId = Start-NewGame $previousId
        Say ('New game PID {0}; starting 15-second title wait' -f $script:GameProcessId)
        Wait-Game 15 'Title startup'
        $startup = @(Scoped-Log $script:GameProcessId)
        Save-Text (Join-Path $script:CaseDir 'startup.log') ($startup -join "`n")
        $startupReceipt = Check-Startup $startup $case
        Assert-Online
        $focus = Get-MainFocus
        if ($focus -match 'SetupActivity') { throw 'Setup is still foreground; refusing title-load inputs.' }
        $titleShot = Save-Shot 'title-before-load'
        for ($press = 1; $press -le 3; $press++) {
            Assert-Online
            Assert-GameAlive $script:GameProcessId
            $focus = Get-MainFocus
            if ($focus -match 'SetupActivity') { throw 'Unexpected setup UI during the title-load sequence.' }
            Say ('Load existing save: A {0}/3' -f $press)
            Send-Key 96 -LongPress
            if ($press -lt 3) { Start-Sleep -Milliseconds 1800 }
        }
        Wait-Game 18 'Loading/settling'
        $caveShot = Save-Shot 'cave-before-measurement'
        $before = @(Scoped-Log $script:GameProcessId)
        $measurementStart = [DateTime]::UtcNow.ToString('o')
        Wait-Game 12 'Measurement (no screenshots)'
        $after = @(Scoped-Log $script:GameProcessId)
        $measurementEnd = [DateTime]::UtcNow.ToString('o')
        Save-Text (Join-Path $script:CaseDir 'pid-full.log') ($after -join "`n")
        if ($after.Count -lt $before.Count) { throw 'Log history was lost during measurement.' }
        for ($i = 0; $i -lt $before.Count; $i++) {
            if ($after[$i] -cne $before[$i]) { throw 'PID log history changed or wrapped; cannot delimit a reliable measurement.' }
        }
        $measured = @($after | Select-Object -Skip $before.Count)
        Save-Text (Join-Path $script:CaseDir 'measurement.log') ($measured -join "`n")
        $diagnostics = @($after | Where-Object { $_ -match '\[framegen-(neural|output-status|display|expiry)|present-fence' })
        Save-Text (Join-Path $script:CaseDir 'diagnostics.log') ($diagnostics -join "`n")
        [void](Check-Startup $after $case)
        $contexts = @($after | Where-Object { $_ -match ('\[framegen-neural-context\] engine=' + $Engine + '\b') })
        if ($contexts.Count -eq 0) { throw 'No actual neural shader-context evidence.' }
        if ($case.Precision -eq 'FP32' -and @($contexts | Where-Object { $_ -match 'shader=FP16' }).Count -gt 0) {
            throw 'FP32 request produced an FP16 shader context.'
        }
        if (@($after | Where-Object { $_ -match '\[framegen-output-status\] requested=60Hz real-cap=30Hz\b' }).Count -eq 0) {
            throw 'Runtime output policy did not confirm fixed 2x (60 output / 30 real cap).'
        }
        $stats = @($measured | Where-Object { $_ -match '\[framegen-neural-stats\]' })
        $positiveTimed = @($stats | Where-Object {
            $sample = [regex]::Match($_, ' recorded=(\d+) timed=(\d+) timing-missing=(\d+) model-gpu-mean=([0-9.]+)ms')
            $sample.Success -and [long]$sample.Groups[2].Value -gt 0 -and [long]$sample.Groups[3].Value -eq 0 -and
                [double]::Parse($sample.Groups[4].Value,[Globalization.CultureInfo]::InvariantCulture) -gt 0
        })
        if ($positiveTimed.Count -eq 0) {
            throw 'No positive, fully timed neural work in the bounded measurement.'
        }
        if (@($after | Where-Object { $_ -match '\[framegen-neural-stats\].*timing-missing=[1-9]' }).Count -gt 0) {
            throw 'Missing native model timing was reported.'
        }
        $display = @($measured | Where-Object { $_ -match '\[framegen-display\]' })
        if (@($display | Where-Object { $_ -match 'completion-accepted=[1-9]\d*\b.*handed-off=[1-9]\d*\b' }).Count -eq 0) {
            throw 'No accepted generated handoff in the measurement; budget/deadline refusal or an unexpected scene needs review.'
        }
        $fences = @($measured | Where-Object { $_ -match 'window present-fence cadence, last 300 results:' })
        if (@($fences | Where-Object { $_ -match ' pairs=[1-9]\d*\b' }).Count -eq 0) {
            throw 'No framework present-fence report with valid pairs in the measurement.'
        }
        $budgets = @($measured | Where-Object { $_ -match '\[framegen-neural-budget\]' })
        Assert-GameAlive $script:GameProcessId
        Write-JsonLine $script:ReceiptPath ([ordered]@{
            event='case-runtime-verified'; utc=[DateTime]::UtcNow.ToString('o'); case=$case;
            previousPid=$previousId; gamePid=$script:GameProcessId; startupReceipt=$startupReceipt;
            contexts=$contexts; modelStats=$stats; budgets=$budgets; display=$display; presentFences=$fences;
            measurementStartUtc=$measurementStart; measurementEndUtc=$measurementEnd;
            reportWindows='Asynchronous rolling windows; these lines are not exact physical scanout or exact 12-second counters.';
            screenshots=@($settingsShot,$titleShot,$caveShot); sceneReview='required'; visualQuality='not automatically assessed'
        })
        Say ('CASE {0:d2} runtime verified; PID {1}; screenshots require scene/quality review' -f $caseNumber,$script:GameProcessId)
    }
    Write-JsonLine $script:ReceiptPath ([ordered]@{ event='run-complete'; utc=[DateTime]::UtcNow.ToString('o'); cases=($EndCase-$StartCase+1) })
    Say ('Requested cases completed. Evidence: ' + $script:RunDir)
} catch {
    $failure = $_.Exception.Message
    Write-JsonLine $script:ReceiptPath ([ordered]@{ event='aborted'; utc=[DateTime]::UtcNow.ToString('o');
        case=$script:ActiveCase; gamePid=$script:GameProcessId; adbFailed=$script:AdbFailed; reason=$failure;
        declaredCurrentTuple=$script:Current.Clone(); recovery='No further device commands attempted; inspect before resuming.' })
    Say ('ABORTED: ' + $failure)
    throw
}
