#!/bin/bash
# Pone la versión nueva en cuanto se cierra la que hay. Uso: instalar.sh PROCESO DMG APP REABRIR
# Si algo falla, se queda la de antes.
proceso=$1 dmg=$2 app=$3 reabrir=$4
for _ in $(seq 240); do kill -0 "$proceso" 2>/dev/null || break; sleep 0.5; done
kill -0 "$proceso" 2>/dev/null && { echo "No se cierra"; exit 1; }

disco=$(mktemp -d); sitio=$(dirname "$app"); nueva="$sitio/.atomic-download-nueva.app" vieja="$sitio/.atomic-download-vieja.app"
rm -rf "${nueva:?}"
if hdiutil attach "$dmg" -nobrowse -readonly -quiet -mountpoint "$disco"; then
  if ditto "$disco/Atomic Download.app" "$nueva" && codesign --verify --deep --strict "$nueva"; then
    rm -rf "${vieja:?}"
    if mv "$app" "$vieja"; then
      if mv "$nueva" "$app"; then echo "Instalada"; else mv "$vieja" "$app"; fi
    fi
  fi
  hdiutil detach "$disco" -quiet || hdiutil detach "$disco" -force -quiet
fi
rm -rf "${nueva:?}" "${vieja:?}"
rmdir "$disco" 2>/dev/null
[ "$reabrir" = 1 ] && open "$app"
exit 0
