# Runs, on a real Windows PC, the programs that this project's own Build made for Windows (tests/windows_bundle/make_bundle.js puts them next
# to this file): the Windows C self-test (tests/win_c_test.c) and GCC's c-torture tests at -O2 and -O0. Needs nothing installed.
# Start it with run.cmd (double-click), or: powershell -NoProfile -ExecutionPolicy Bypass -File run.ps1 [-Only O2] [-Timeout 20]
# Writes results-<date>.txt next to this file: the system, the self-test output, and for c-torture the totals compared with the Wine baseline
# (tests/wasi/baseline_c_torture_windows-x86_64_O*.json), then one line per test. No user or computer name is written.
param([string[]]$Only = @('O2', 'O0'), [int]$Timeout = 20)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
Get-ChildItem -LiteralPath $here -Recurse -File | Unblock-File -ErrorAction SilentlyContinue   # (files from a downloaded zip carry the web mark)

$stamp = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
$logFile = Join-Path $here "results-$stamp.txt"
$log = New-Object System.Collections.Generic.List[string]
# (folder names hold the user name: they are written as <this folder>, <temp> and <profile>)
$hide = @(@(@($here, '<this folder>'), @([System.IO.Path]::GetTempPath().TrimEnd('\'), '<temp>'), @($env:USERPROFILE, '<profile>')) | Where-Object { $_[0] })
function Scrub([string]$s) { foreach ($h in $hide) { $s = $s.Replace($h[0], $h[1]) }; return $s }
function Say([string]$s) { $s = Scrub $s; Write-Host $s; $log.Add($s) }
function Save { [System.IO.File]::WriteAllLines($logFile, [string[]]@($log | ForEach-Object { Scrub $_ })) }

# one program, in a new empty folder, stdin closed; status pass, exit-N (exit-0xC0000005 for a crash), timeout or start-error
function Run-One([string]$exe, [string]$arguments, [int]$seconds) {
  $cwd = Join-Path ([System.IO.Path]::GetTempPath()) ('wct-' + [guid]::NewGuid().ToString('N').Substring(0, 12))
  New-Item -ItemType Directory -Path $cwd | Out-Null
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $exe; $psi.Arguments = $arguments; $psi.WorkingDirectory = $cwd
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  $psi.RedirectStandardInput = $true; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
  $r = @{status = ''; out = ''; err = ''}
  try { $p = [System.Diagnostics.Process]::Start($psi) }
  catch {
    $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }
    $r.status = 'start-error'; $r.err = $e.Message
    Remove-Item -LiteralPath $cwd -Recurse -Force -ErrorAction SilentlyContinue
    return $r
  }
  $p.StandardInput.Close()
  $to = $p.StandardOutput.ReadToEndAsync(); $te = $p.StandardError.ReadToEndAsync()
  if (-not $p.WaitForExit($seconds * 1000)) {
    try { $p.Kill() } catch { }
    $p.WaitForExit(5000) | Out-Null
    $r.status = 'timeout'
  } else {
    $p.WaitForExit()
    $code = $p.ExitCode
    if ($code -eq 0) { $r.status = 'pass' }
    elseif ($code -lt 0 -or $code -gt 0xFFFF) { $r.status = 'exit-0x' + ('{0:X8}' -f $code) }
    else { $r.status = "exit-$code" }
  }
  if ($to.Wait(5000)) { $r.out = $to.Result }   # (a child the program left running could hold the pipes open)
  if ($te.Wait(5000)) { $r.err = $te.Result }
  $p.Dispose()
  Remove-Item -LiteralPath $cwd -Recurse -Force -ErrorAction SilentlyContinue
  return $r
}

$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$arch = switch ([int]$cpu.Architecture) { 0 { 'x86' } 5 { 'ARM' } 9 { 'x64' } 12 { 'ARM64' } default { "architecture $($cpu.Architecture)" } }
Say "Windows test run, $(Get-Date -Format s)"
Say "$($os.Caption) $($os.Version) (build $($os.BuildNumber)), $arch, $($cpu.Name.Trim())"
Say "PowerShell $($PSVersionTable.PSVersion)"
if ($arch -eq 'ARM64') { Say 'The c-torture programs are x86-64: on this ARM64 PC they run under Windows x64 emulation.' }

# ---- the Windows C self-test ------------------------------------------------------------------------------------------------------------------
$selfTests = @(@{name = 'x64'; file = 'win_c_test-x64.exe'})
if ($arch -eq 'ARM64') { $selfTests = @(@{name = 'ARM64'; file = 'win_c_test-arm64.exe'}) + $selfTests }
foreach ($t in $selfTests) {
  $exe = Join-Path $here $t.file
  if (-not (Test-Path -LiteralPath $exe)) { continue }
  Say ''
  Say "== Windows C self-test, $($t.name) build ($($t.file))"
  $r = Run-One $exe '' 120
  foreach ($l in ($r.out -split "`r?`n")) { if ($l) { Say "  $l" } }
  foreach ($l in ($r.err -split "`r?`n")) { if ($l) { Say "  stderr: $l" } }
  Say "  result: $($r.status)"
  Save
}

# ---- c-torture ----------------------------------------------------------------------------------------------------------------------------------
$perTest = New-Object System.Collections.Generic.List[string]
foreach ($o in $Only) {
  $dir = Join-Path $here $o
  $manifest = Join-Path $dir 'manifest.tsv'
  if (-not (Test-Path -LiteralPath $manifest)) { continue }
  $rows = @(Get-Content -LiteralPath $manifest | Where-Object { $_ -and -not $_.StartsWith('#') } | ForEach-Object {
    $f = $_ -split "`t"; [pscustomobject]@{exe = $f[0]; test = $f[1]; wine = $f[2]} })
  Say ''
  Say "== GCC c-torture at -$o, $($rows.Count) programs (built by the playground for windows-x86_64; the tests that do not compile are left out)"
  Write-Host '  (this takes a few minutes; it prints a count every 100 programs)'
  $pass = 0
  $new = New-Object System.Collections.Generic.List[string]
  $both = New-Object System.Collections.Generic.List[string]
  $fixed = New-Object System.Collections.Generic.List[string]
  $perTest.Add(''); $perTest.Add("== per test, -$o")
  $i = 0
  foreach ($row in $rows) {
    $i++
    $r = Run-One (Join-Path $dir $row.exe) '' $Timeout
    if ($r.status -eq 'pass') {
      $pass++
      if ($row.wine -ne 'pass') { $fixed.Add("  $($row.test) (Wine: $($row.wine))") }
      $perTest.Add("PASS $($row.test)")
    } else {
      $detail = (($r.err + ' ' + $r.out) -replace '\s+', ' ').Trim()
      if ($detail.Length -gt 120) { $detail = $detail.Substring(0, 120) }
      $line = "$($row.test): $($r.status)"
      if ($detail) { $line += " ($detail)" }
      if ($row.wine -eq 'pass') { $new.Add("  $line"); $perTest.Add("FAIL NEW $line") }
      else { $both.Add("  $line  [Wine: $($row.wine)]"); $perTest.Add("FAIL (also under Wine) $line") }
    }
    if ($i % 100 -eq 0) { Write-Host "  $i/$($rows.Count)" }
  }
  Say "$pass pass, $($both.Count) fail as they did under Wine, $($new.Count) NEW failures (passed under Wine), $($fixed.Count) pass here that failed under Wine; of $($rows.Count)"
  if ($new.Count) { Say 'NEW failures:'; foreach ($l in $new) { Say $l } }
  if ($fixed.Count) { Say 'Pass here, failed under Wine:'; foreach ($l in $fixed) { Say $l } }
  if ($both.Count) { Say 'Fail here and under Wine:'; foreach ($l in $both) { Say $l } }
  Save
}
foreach ($l in $perTest) { $log.Add($l) }
Save
Write-Host ''
Write-Host "Done. The results are in $logFile"
