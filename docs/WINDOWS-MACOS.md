# On Windows and macOS

Studio, Runner and Animator are the same programs as on Linux, with the same pages. The other guides use Linux commands; this one says what is different.

| Your PC | File |
|---|---|
| Windows 10 or 11, 64-bit | `…-setup.exe` |
| Mac with Apple's own processor (M1 or newer), macOS 14 or newer | `…-mac-arm64.dmg` |
| Mac with an Intel processor, macOS 14 or newer | `…-mac-x64.dmg` |

## Windows

### Install

1. Open `OpenAvatar-Studio-1.3.1-setup.exe`. Windows says that it protected your PC, because the file carries no paid certificate. Press **More info**, then **Run anyway**.
2. The set-up asks for an administrator, because the program is installed for everybody who uses the PC. That way the account of a kiosk has it too.
3. Start **OpenAvatar Studio** from the Start menu.

To make sure that the file arrived whole, compare the two lines that this shows in PowerShell:

```powershell
(Get-FileHash .\OpenAvatar-Studio-1.3.1-setup.exe).Hash.ToLower()
Select-String "Studio-1.3.0-setup" .\SHA256SUMS
```

On many PCs, without a window, as administrator:

```powershell
.\OpenAvatar-Studio-1.3.1-setup.exe /S
```

### Commands

```powershell
& "C:\Program Files\OpenAvatar Studio\openavatar.cmd" doctor --speed
& "C:\Program Files\OpenAvatar Runner\openavatar-runner.cmd" --setup
& "C:\Program Files\OpenAvatar Animator\openavatar-animator.cmd" boards
```

A short name for the rest of the session:

```powershell
Set-Alias openavatar "C:\Program Files\OpenAvatar Studio\openavatar.cmd"
openavatar models list
```

### Network

When you open the Studio, a display or a figure to other devices, Windows asks whether it may. Allow **private networks**. If nobody can answer on a kiosk, say it once as administrator:

```powershell
New-NetFirewallRule -DisplayName "OpenAvatar Runner" -Direction Inbound -Action Allow -Profile Private,Domain -Program "C:\Program Files\OpenAvatar Runner\resources\engine\python\python.exe"
```

### A kiosk

Switch on **Start with this PC** in the Runner's set-up. So that nothing else comes before the display, as administrator:

```powershell
powercfg /change monitor-timeout-ac 0
powercfg /change standby-timeout-ac 0
reg add HKLM\SOFTWARE\Policies\Microsoft\Windows\EdgeUI /v AllowEdgeSwipe /t REG_DWORD /d 0 /f
```

The last line stops Windows from opening its own bars when somebody swipes in from the edge of a touch screen. In Windows' settings, switch notifications off and set the hours in which updates may restart the PC. The Runner cannot block the Windows key and Ctrl+Alt+Del, so leave no keyboard within reach of visitors.

### Files

| | |
|---|---|
| Models and projects, unless you choose other folders | `%LOCALAPPDATA%\OpenAvatar Studio` |
| Which folders you chose | `%APPDATA%\OpenAvatar Studio\storage.json` |

Only your account, the system and administrators can open the projects folder. Removing a program under Settings, Apps leaves both folders alone.

## macOS

### Install

1. Open the `.dmg` and drag the program into **Applications**.
2. Open it there. macOS says that it cannot check it, because the program carries no paid certificate from Apple.
3. Open System Settings, **Privacy & Security**, scroll down and press **Open Anyway**. You need to do this once for each version.

The same in Terminal:

```bash
xattr -dr com.apple.quarantine "/Applications/OpenAvatar Studio.app"
open -a "OpenAvatar Studio"
```

macOS asks for the microphone when a display first listens, and for the local network when you connect other devices. Allow both. If you said no by mistake, change it under Privacy & Security.

### Commands

```bash
sudo mkdir -p /usr/local/bin
sudo ln -sf "/Applications/OpenAvatar Studio.app/Contents/Resources/openavatar" /usr/local/bin/openavatar
sudo ln -sf "/Applications/OpenAvatar Runner.app/Contents/Resources/openavatar-runner" /usr/local/bin/openavatar-runner
sudo ln -sf "/Applications/OpenAvatar Animator.app/Contents/Resources/openavatar-animator" /usr/local/bin/openavatar-animator
openavatar doctor --speed
```

### Files

Models, projects and the choice of folders are in `~/Library/Application Support/OpenAvatar Studio`. They stay when you drag the program to the bin.

## What is different

| | Windows | macOS |
|---|---|---|
| Answers on the PC itself | NVIDIA and AMD cards, through Ollama | Apple's processors with 16 GB of memory or more; on Intel only small models, slowly |
| Cloned voices in English | yes | yes |
| Cloned voices in Hindi and Kannada | NVIDIA, AMD and Intel graphics with a current driver | Apple's processors |
| Scanned PDFs need Tesseract | [set-up program](https://github.com/UB-Mannheim/tesseract/wiki); choose Hindi, Kannada and Assamese in it | `brew install tesseract tesseract-lang` |
| Arduino boards | found by themselves; a Nano copy with the CH340 chip needs [its driver](https://www.wch-ic.com/downloads/CH341SER_EXE.html) on older PCs | found by themselves |
| Displays side by side as one picture | yes | switch off "Displays have separate Spaces" under Desktop & Dock |

Project files, models files, figures and shows can be carried between Linux, Windows and macOS in any direction. A models file from Linux holds Ollama for Linux; the program for the other system is left out there and has to be downloaded or put into place, see [Offline](OFFLINE.md).

## What has been tried

The programs are made on a Linux PC.

- **With every change**, GitHub runs the engine's own tests on a real Windows, a real Mac and Linux.
- **Windows, by hand:** the three set-up programs were installed and started, and a spoken conversation worked in all four languages, in Wine. That is an imitation of Windows, not Windows itself, and it could not show the windows, only what is in them.
- **When GitHub builds a release**, it installs and starts every package on a real Windows and on real Macs. What does not start there is left out of the release. Pictures of this stay with the build for a week.
- **Nobody has yet used it** with a microphone, a graphics card, a touch screen or motor boards on Windows or macOS. Please report what you find.
