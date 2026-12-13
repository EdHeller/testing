#!/bin/bash
# Opens the retro tile files in the real YY-CHR (classic 2012-04-07 English build, a 32-bit Windows program) under Wine and Xvfb and
# takes screenshots, then compares them. Needs: wine32 (apt install wine32:i386 after dpkg --add-architecture i386), xvfb, xdotool,
# ImageMagick, Pillow. YY-CHR itself is not included: it is fetched from archive.org (item thc-yy-chr).
# usage: run_yychr_check.sh <dir with pattern.chr pattern.2bpp pattern.4bpp pattern.md4 (made by LibreSprite from pattern4/16.png)>
# The mouse coordinates are those of the Graphic format drop-down and its entries in this YY-CHR window at 1280x900.
set -euo pipefail
FILES=$(realpath "$1"); W=$(mktemp -d); cd "$W"
curl -sL -o yychr.7z https://archive.org/download/thc-yy-chr/yy-chr20120407_en.7z
python3 -c "import py7zr,sys; py7zr.SevenZipFile('yychr.7z').extractall('x')"
cp "$FILES"/pattern.* x/; cd x
export WINEPREFIX=$W/prefix WINEDEBUG=-all DISPLAY=:99
Xvfb :99 -screen 0 1280x900x24 >/dev/null 2>&1 & sleep 2
shot() {  # file, y of the format entry (0 = leave the format YY-CHR chose from the extension), output name
  (timeout 200 wine yychr.exe "$1" >/dev/null 2>&1 &); sleep 15
  if [ "$2" != 0 ]; then xdotool mousemove 85 409 click 1; sleep 1; xdotool mousemove 60 "$2" click 1; sleep 2; fi
  import -window root "$3"; pkill -f yychr.exe; sleep 1
}
shot pattern.chr  0   nes.png      # opens as "2BPP NES" by itself
shot pattern.2bpp 456 gb.png       # 2BPP GB
shot pattern.4bpp 526 snes.png     # 4BPP SNES/PCE CG
shot pattern.md4  568 md.png       # 4BPP MSX/MD/WSC
shot pattern.md4  526 control.png  # the Mega Drive file in the wrong (SNES) format: must look different
python3 - <<'PY'
from PIL import Image, ImageChops
crop = lambda f: Image.open(f).convert('RGB').crop((12, 82, 268, 338))
same = lambda a, b: ImageChops.difference(crop(a), crop(b)).getbbox() is None
print('NES == GB view:', same('nes.png', 'gb.png'))
print('SNES == Mega Drive view:', same('snes.png', 'md.png'))
print('control differs:', not same('control.png', 'md.png'))
PY
echo "screenshots in $W/x"
