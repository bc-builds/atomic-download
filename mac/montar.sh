#!/bin/bash
# Monta Atomic Download.app y su .dmg, para el procesador de este Mac. Uso: mac/montar.sh VERSION (sin obra/ ni salida/ de antes)
set -euo pipefail
version=$1
case $(uname -m) in arm64) cpu=aarch64 nombre=Apple-Silicon;; *) cpu=x86_64 nombre=Intel;; esac
mkdir obra salida
app="obra/Atomic Download.app"
dentro="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$dentro/app"

# un Python que funciona desde cualquier carpeta
gh release download -R astral-sh/python-build-standalone -p "cpython-3.13.*-$cpu-apple-darwin-install_only_stripped.tar.gz" -D obra
tar xzf obra/cpython-*.tar.gz -C "$dentro"
py="$dentro/python/bin/python3"
"$py" -I -m pip install -q --disable-pip-version-check --no-warn-script-location -r requirements.txt -r windows/requisitos.txt certifi
lib="$dentro/python/lib"

export MACOSX_DEPLOYMENT_TARGET=12.0
clang -O2 -Wall mac/arranque.c -I "$dentro/python/include/python3.13" -L "$lib" -lpython3.13 -o "$app/Contents/MacOS/Atomic Download"
de=$(otool -L "$app/Contents/MacOS/Atomic Download" | awk '/libpython/{print $1}')
install_name_tool -change "$de" @executable_path/../Resources/python/lib/libpython3.13.dylib "$app/Contents/MacOS/Atomic Download"

# lo que no se usa
for sobra in test idlelib tkinter turtledemo; do rm -rf "${lib:?}/python3.13/$sobra"; done
rm -rf "${dentro:?}/python/include" "${dentro:?}/python/share"

cp app.py portapapeles.py atomicsub.py atomicplayer.py windows/escritorio.py windows/novedad.py mac/mac.py mac/instalar.sh "$dentro/app"
cp -R static complementos "$dentro/app"
printf %s "$version" > "$dentro/app/version.txt"
sed "s/VERSION/$version/" mac/Info.plist > "$app/Contents/Info.plist"
mkdir obra/icono.iconset
for t in 16 32 128 256 512; do
  sips -z $t $t mac/arte/icono.png --out "obra/icono.iconset/icon_${t}x$t.png" >/dev/null
  sips -z $((t * 2)) $((t * 2)) mac/arte/icono.png --out "obra/icono.iconset/icon_${t}x$t@2x.png" >/dev/null
done
iconutil -c icns obra/icono.iconset -o "$dentro/icono.icns"

# compilado de antemano: dentro de una app firmada no se escribe
find "$dentro" -name '*.pyc' -delete
"$py" -I -m compileall -q --invalidation-mode unchecked-hash "$lib/python3.13" "$dentro/app" || true
# sin cuenta de Apple: firma local, la mínima para que arranque
codesign --force --deep -s - "$app"
codesign --verify --deep --strict "$app"

python3 -m venv obra/venv
obra/venv/bin/pip install -q dmgbuild
obra/venv/bin/dmgbuild -s mac/dmg.py -D app="$app" -D fondo=mac/arte/fondo.png "Atomic Download" "salida/Atomic-Download-$version-$nombre.dmg"
du -sh "$app" salida/*
