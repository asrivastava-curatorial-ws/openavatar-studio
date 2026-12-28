# Installs the set-up programs that this Windows PC has just made, as a person would, and tries them: commands, engines, and the whole programs with their windows.
# Used by .github/workflows/release.yml; pictures and logs end up in tried\.
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true # a command that fails ends this script
Set-Location (Join-Path $PSScriptRoot "..")
$T = Join-Path ($env:RUNNER_TEMP ?? $env:TEMP) "openavatar-try"
Remove-Item -Recurse -Force $T, tried -ErrorAction SilentlyContinue
New-Item -ItemType Directory $T, tried | Out-Null

"`n==> Install"
foreach ($f in Get-ChildItem release\OpenAvatar-*-setup.exe) {
  $p = Start-Process $f.FullName -ArgumentList "/S" -Wait -PassThru
  if ($p.ExitCode) { throw "$($f.Name) ended with code $($p.ExitCode)" }
  "$($f.Name) is installed"
}

"`n==> Commands"
$studio = "$env:ProgramFiles\OpenAvatar Studio\openavatar.cmd"
$runner = "$env:ProgramFiles\OpenAvatar Runner\openavatar-runner.cmd"
$animator = "$env:ProgramFiles\OpenAvatar Animator\openavatar-animator.cmd"
& $studio storage --models "$T\models" --projects "$T\projects"
& $studio models list
& $studio project new Hall
& $studio project save Hall "$T\hall.oav"
& $runner storage --models "$T\models" --projects "$T\runner"
& $runner open "$T\hall.oav"
& $animator storage --projects "$T\figures"
& $animator boards

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
function Picture($name) {
  try {
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; $i = [System.Drawing.Bitmap]::new($b.Width, $b.Height)
    [System.Drawing.Graphics]::FromImage($i).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size); $i.Save((Join-Path $PWD "tried\$name.png"))
  } catch { "no picture: $_" }
}
function Logs { Get-ChildItem $T -Recurse -Filter engine.log -ErrorAction SilentlyContinue | ForEach-Object { "--- $($_.FullName)"; Get-Content $_.FullName -Tail 40 } }
function Engine($name) { Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "*OpenAvatar $name*" } }

foreach ($a in @(@("Studio", 8765), @("Runner", 8775), @("Animator", 8785))) { # each must start, show its engine, stay, and leave nothing behind
  $name, $port = $a
  "`n==> OpenAvatar $name"
  $p = Start-Process "$env:ProgramFiles\OpenAvatar $name\OpenAvatar $name.exe" -PassThru
  $ok = $false
  foreach ($i in 1..90) { try { Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 3 | ConvertTo-Json -Compress; $ok = $true; break } catch { Start-Sleep 1 } }
  Start-Sleep 10; Picture $name
  if (-not $ok -or $p.HasExited) { Logs; throw "OpenAvatar $name did not start" }
  # a kiosk cannot be closed with the mouse, so there a crash is imitated
  if ($name -eq "Runner" -or -not $p.CloseMainWindow()) { "closed by force"; Stop-Process $p -Force }
  foreach ($i in 1..25) { if ($p.HasExited -and -not (Engine $name)) { break }; Start-Sleep 1 }
  if (Engine $name) { Logs; throw "The engine of OpenAvatar $name stayed behind" }
  if (-not $p.HasExited) { Logs; throw "OpenAvatar $name did not close" }
  "started and closed"
}
"`n==> All three work"
