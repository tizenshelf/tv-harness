# windows.ps1: runs tvs on Windows 11, in a small Linux of its own (WSL 2, Ubuntu, named "tvs").
#   powershell -ExecutionPolicy Bypass -File windows.ps1            sets it up, starts a TV, and opens the view
#   powershell -ExecutionPolicy Bypass -File windows.ps1 -Remove    removes that Linux with its TVs
# Each run looks first and does only what is still missing: after a restart, or when it fails, run it again.
# It changes no Linux that you have already.
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1' # wsl.exe writes UTF-16 without it
$Name = 'tvs'
$Source = 'https://github.com/tizenshelf/tv-harness'
$Elsewhere = 'You can still see and control the TVs of another computer: ' + $Source + '/blob/main/emulators/README.md'

function Stop-Here([string]$Text) { throw $Text }
function Confirm-Step([string]$Text) { if ((Read-Host "$Text [y/N]") -notmatch '^(y|yes)$') { Stop-Here 'Nothing more was changed.' } }

function Test-Windows {
  if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64' -or $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64') { Stop-Here "Samsung's emulator needs an Intel or AMD processor, and this one is ARM. $Elsewhere" }
  $build = [Environment]::OSVersion.Version.Build
  if ($build -lt 22000) { Stop-Here "This is Windows 10 (build $build). Its Linux gets no virtualisation, which a TV needs: Windows 11 is the first that gives it. $Elsewhere" }
  $rules = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\WSL' -ErrorAction SilentlyContinue
  if ($rules -and $rules.AllowWSL -eq 0) { Stop-Here "A rule of your company forbids Linux in Windows (AllowWSL). Ask your administrator. $Elsewhere" }
  $on = (Get-CimInstance Win32_ComputerSystem).HypervisorPresent -or (Get-CimInstance Win32_Processor | Select-Object -First 1).VirtualizationFirmwareEnabled
  if (-not $on) { Stop-Here 'Virtualisation is off in the firmware. Turn it on (Intel VT-x, or AMD SVM), then run this again: https://support.microsoft.com/windows/c5578302-6e43-4b4b-a449-8ced115f58e1' }
  $config = Join-Path $env:USERPROFILE '.wslconfig'
  if ((Test-Path $config) -and (Get-Content $config -Raw) -match '(?im)^\s*nestedVirtualization\s*=\s*false') { Stop-Here "$config says nestedVirtualization=false. Remove that line, run: wsl --shutdown, then run this again." }
  $free = [math]::Floor((Get-PSDrive $env:SystemDrive.TrimEnd(':')).Free / 1GB)
  if ($free -lt 15) { Stop-Here "$free GB are free on $env:SystemDrive, and Linux with one TV needs 15 GB." }
}

# through cmd: PowerShell 5.1 takes each line on stderr for an error that ends the script, also when it is thrown away
function Test-Wsl { cmd.exe /c 'wsl.exe --version >nul 2>&1'; $LASTEXITCODE -eq 0 }
function Test-Linux { @(cmd.exe /c 'wsl.exe --list --quiet 2>nul' | ForEach-Object { "$_".Trim() }) -contains $Name }
function Invoke-Root([string]$Command) { wsl.exe -d $Name -u root --exec sh -c $Command; if ($LASTEXITCODE) { Stop-Here "This failed in Linux: $Command" } }

function Install-Wsl {
  Confirm-Step 'Windows needs its Linux part (WSL 2, from Microsoft). Install it? Windows asks for an administrator, and needs a restart.'
  $done = Start-Process wsl.exe '--install --no-distribution' -Verb RunAs -Wait -PassThru
  if ($done.ExitCode -ne 0) { Stop-Here "WSL was not installed (code $($done.ExitCode)). Help: https://learn.microsoft.com/windows/wsl/troubleshooting" }
  Stop-Here 'Restart Windows, then run this again. It goes on from here.'
}

function Install-Linux {
  Confirm-Step "Install a Linux for the TVs (Ubuntu, named `"$Name`")? It takes 8 to 10 GB with one TV."
  wsl.exe --install --distribution Ubuntu-24.04 --name $Name --version 2 --no-launch
  if ($LASTEXITCODE -or -not (Test-Linux)) { Stop-Here 'Linux was not installed. Update WSL (wsl --update), then run this again.' }
}

# The person in that Linux is root when it matters: Windows gives root there to its user anyway (wsl -u root).
function Set-Person {
  Invoke-Root "id $Name >/dev/null 2>&1 || useradd -m -s /bin/bash $Name; echo '$Name ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/$Name"
  Invoke-Root "grep -q default=$Name /etc/wsl.conf 2>/dev/null || printf '[boot]\nsystemd=true\n[user]\ndefault=$Name\n' > /etc/wsl.conf"
  wsl.exe --terminate $Name | Out-Null
}

function Test-Kvm { wsl.exe -d $Name -u root --exec test -e /dev/kvm; $LASTEXITCODE -eq 0 }
function Enable-Kvm {
  $config = Join-Path $env:USERPROFILE '.wslconfig'
  if (Test-Path $config) { Stop-Here "Linux got no virtualisation from Windows. Add nestedVirtualization=true below [wsl2] in $config, run: wsl --shutdown, then run this again. $Elsewhere" }
  Confirm-Step "Linux got no virtualisation from Windows. Ask for it in $config, and restart every Linux that runs in Windows now?"
  Set-Content $config "[wsl2]`nnestedVirtualization=true" -Encoding ascii
  wsl.exe --shutdown
  if (-not (Test-Kvm)) { Stop-Here "Windows still gives Linux no virtualisation. Is this Windows a virtual machine? Turn on nested virtualisation on its host. Else a rule of your company can forbid it (AllowNestedVirtualization). $Elsewhere" }
}

function Open-View {
  $said = wsl.exe -d $Name -u $Name --exec /home/$Name/tv-harness/emulators/tvs view --no-browser | Out-String
  if ($LASTEXITCODE -or $said -notmatch 'http://\S+') { Stop-Here "The view did not open. $said" }
  Start-Process $Matches[0]
  Write-Host "$said`nLeave this window open: the TVs stop when it closes. Next time, run the same command."
  # Windows stops a Linux that no window uses, and the TVs with it
  wsl.exe -d $Name -u $Name --exec sleep infinity
}

try {
  if ($Remove) {
    if (-not (Test-Wsl) -or -not (Test-Linux)) { Stop-Here 'There is nothing to remove.' }
    Confirm-Step "Remove the Linux `"$Name`" with its TVs?"
    wsl.exe --unregister $Name
    return
  }
  Test-Windows
  if (-not (Test-Wsl)) { Install-Wsl }
  if (-not (Test-Linux)) { Install-Linux }
  Set-Person
  if (-not (Test-Kvm)) { Enable-Kvm }
  Invoke-Root 'command -v git >/dev/null && command -v python3 >/dev/null || { apt-get update && apt-get install -y git python3; }'
  wsl.exe -d $Name -u $Name --cd '~' --exec sh -c "if [ -d tv-harness ]; then git -C tv-harness pull --ff-only; else git clone --depth 1 $Source; fi"
  if ($LASTEXITCODE) { Stop-Here "The tool did not come from $Source. Is there a network?" }
  wsl.exe -d $Name -u $Name --exec /home/$Name/tv-harness/emulators/tvs setup --yes
  if ($LASTEXITCODE) { Stop-Here 'The set-up ended early. Its last words are above. Run this again after the repair.' }
  Open-View
} catch {
  Write-Host $_.Exception.Message
  exit 1
}
