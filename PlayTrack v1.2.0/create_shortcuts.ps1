param(
    [Parameter(Mandatory = $true)]
    [string]$InstallDir
)

$ErrorActionPreference = 'Stop'
$exePath = Join-Path $InstallDir 'PlayTrack.exe'
$uninstallerPath = Join-Path $InstallDir 'Uninstall_PlayTrack.bat'

if (-not (Test-Path -LiteralPath $exePath)) {
    throw "PlayTrack.exe bulunamadi: $InstallDir"
}

$wsh = New-Object -ComObject WScript.Shell
$programsDir = [Environment]::GetFolderPath('Programs')
$desktopDir = [Environment]::GetFolderPath('Desktop')

$startMenuShortcut = $wsh.CreateShortcut((Join-Path $programsDir 'PlayTrack.lnk'))
$startMenuShortcut.TargetPath = $exePath
$startMenuShortcut.WorkingDirectory = $InstallDir
$startMenuShortcut.Description = 'PlayTrack oyun kutuphanesi ve oynama suresi takibi'
$startMenuShortcut.Save()

$desktopShortcut = $wsh.CreateShortcut((Join-Path $desktopDir 'PlayTrack.lnk'))
$desktopShortcut.TargetPath = $exePath
$desktopShortcut.WorkingDirectory = $InstallDir
$desktopShortcut.Description = 'PlayTrack oyun kutuphanesi ve oynama suresi takibi'
$desktopShortcut.Save()

$uninstallShortcut = $wsh.CreateShortcut((Join-Path $programsDir 'PlayTrack Kaldir.lnk'))
$uninstallShortcut.TargetPath = $env:ComSpec
$uninstallShortcut.Arguments = '/c ""' + $uninstallerPath + '""'
$uninstallShortcut.WorkingDirectory = $InstallDir
$uninstallShortcut.Description = "PlayTrack'i kaldir"
$uninstallShortcut.Save()

$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\PlayTrack'
New-Item -Path $uninstallKey -Force | Out-Null
$uninstallCommand = $env:ComSpec + ' /c ""' + $uninstallerPath + '""'
New-ItemProperty -Path $uninstallKey -Name DisplayName -Value 'PlayTrack' -PropertyType String -Force | Out-Null
New-ItemProperty -Path $uninstallKey -Name DisplayVersion -Value '1.2.0' -PropertyType String -Force | Out-Null
New-ItemProperty -Path $uninstallKey -Name Publisher -Value 'PlayTrack' -PropertyType String -Force | Out-Null
New-ItemProperty -Path $uninstallKey -Name InstallLocation -Value $InstallDir -PropertyType String -Force | Out-Null
New-ItemProperty -Path $uninstallKey -Name DisplayIcon -Value $exePath -PropertyType String -Force | Out-Null
New-ItemProperty -Path $uninstallKey -Name UninstallString -Value $uninstallCommand -PropertyType String -Force | Out-Null
New-ItemProperty -Path $uninstallKey -Name NoModify -Value 1 -PropertyType DWord -Force | Out-Null
New-ItemProperty -Path $uninstallKey -Name NoRepair -Value 1 -PropertyType DWord -Force | Out-Null

Write-Host 'PlayTrack kuruldu: kisayollar ve kaldirma kaydi olusturuldu.'
