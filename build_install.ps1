# Сборка и установка Dota Overlay v3.11
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# Генерация иконки приложения (.ico во всех размерах)
python -c "from icons import make_app_icon; make_app_icon(256).save('icon.ico', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"

# Сборка в один быстрый портативный .exe (DotaOverlay.exe) по оптимизированному DotaOverlay.spec
python -m PyInstaller --noconfirm --clean DotaOverlay.spec
if ($LASTEXITCODE -ne 0) { throw "build failed" }

# Остановить старую запущенную копию
Get-Process YaMusicOverlay, DotaOverlay -ErrorAction SilentlyContinue | Stop-Process -Force
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -match 'overlay\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
while (Get-Process YaMusicOverlay, DotaOverlay -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 300 }

# Перенести конфиг со старой папки, если новый ещё не создан
$newCfgDir = "$env:APPDATA\DotaOverlay"
foreach ($prevName in @("YaMusicOverlay")) {
  $oldCfg = "$env:APPDATA\$prevName\config.json"
  if ((Test-Path $oldCfg) -and -not (Test-Path "$newCfgDir\config.json")) {
    New-Item -ItemType Directory -Force $newCfgDir | Out-Null
    Copy-Item $oldCfg "$newCfgDir\config.json" -Force
  }
}

# Удалить устаревшие ярлыки и ключи автозагрузки YaMusicOverlay
Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\YaMusic Overlay.lnk" -Force -ErrorAction SilentlyContinue
Remove-Item "$env:USERPROFILE\Desktop\YaMusic Overlay.lnk" -Force -ErrorAction SilentlyContinue
Remove-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "YaMusicOverlay" -ErrorAction SilentlyContinue
Remove-Item "$env:LOCALAPPDATA\Programs\YaMusicOverlay" -Recurse -Force -ErrorAction SilentlyContinue

# Установка в постоянную папку программ
$dest = Join-Path $env:LOCALAPPDATA "Programs\DotaOverlay"
New-Item -ItemType Directory -Force $dest | Out-Null
$copied = $false
for ($i = 0; $i -lt 30 -and -not $copied; $i++) {
  try { Copy-Item dist\DotaOverlay.exe $dest -Force -ErrorAction Stop; $copied = $true }
  catch { Start-Sleep -Milliseconds 500 }
}
if (-not $copied) { throw "DotaOverlay.exe is locked, could not install" }
Copy-Item icon.ico (Join-Path $dest "app_icon_v2.ico") -Force
$exe = Join-Path $dest "DotaOverlay.exe"
$ico = Join-Path $dest "app_icon_v2.ico"

# Обновление ярлыков (меню Пуск + рабочий стол)
$sh = New-Object -ComObject WScript.Shell
foreach ($lnk in @("$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Dota Overlay.lnk", "$env:USERPROFILE\Desktop\Dota Overlay.lnk")) {
  Remove-Item $lnk -Force -ErrorAction SilentlyContinue
  $s = $sh.CreateShortcut($lnk); $s.TargetPath = $exe; $s.WorkingDirectory = $dest; $s.IconLocation = "$ico,0"; $s.Save()
}

# Автозапуск
Set-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "DotaOverlay" -Value "`"$exe`" --autostart"

# Сбросить кэш иконок Windows Explorer
python -c "import ctypes; ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)"
ie4uinit.exe -show

explorer.exe $exe
"Installed: $exe"
