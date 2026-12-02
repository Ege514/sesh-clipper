$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$PyInstaller = Join-Path $PSScriptRoot ".venv\Scripts\pyinstaller.exe"
if (-not (Test-Path $PyInstaller)) {
    throw "PyInstaller bulunamadi: $PyInstaller"
}

$IconPath = Join-Path $PSScriptRoot "sesh.ico"
$VenvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $VenvPy -c "
from PIL import Image, ImageDraw
img = Image.new('RGBA', (256, 256), (8, 8, 8, 255))
d = ImageDraw.Draw(img)
d.rectangle([8, 8, 247, 247], outline=(57, 255, 20, 255), width=14)
d.rectangle([56, 56, 192, 88], fill=(57, 255, 20, 255))
d.rectangle([56, 56, 88, 136], fill=(57, 255, 20, 255))
d.rectangle([56, 112, 192, 144], fill=(57, 255, 20, 255))
d.rectangle([160, 112, 192, 196], fill=(57, 255, 20, 255))
d.rectangle([56, 168, 192, 200], fill=(57, 255, 20, 255))
d.rectangle([184, 32, 224, 72], fill=(255, 42, 42, 255))
img.save(r'$IconPath', format='ICO', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])
"

& $PyInstaller `
    --onefile `
    --noconsole `
    --name SeshClipper `
    --icon "$IconPath" `
    --clean `
    --noconfirm `
    --collect-data customtkinter `
    --collect-binaries imageio_ffmpeg `
    --collect-data imageio_ffmpeg `
    --collect-all vosk `
    --collect-all edge_tts `
    --hidden-import websockets `
    --hidden-import pystray._win32 `
    --hidden-import pyaudiowpatch `
    --hidden-import PIL._tkinter_finder `
    --add-data "models\vosk-model-small-tr-0.3;models\vosk-model-small-tr-0.3" `
    main.py

if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$OutExe = Join-Path $PSScriptRoot "dist\SeshClipper.exe"
if (Test-Path $OutExe) {
    $SizeMb = [Math]::Round((Get-Item $OutExe).Length / 1MB, 2)
    Write-Host "BUILD BASARILI: $OutExe ($SizeMb MB)" -ForegroundColor Green
} else {
    throw "dist\SeshClipper.exe olusturulamadi!"
}
