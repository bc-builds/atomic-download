<img src="logo/logo.svg" width="120" alt="Logo de Atomic Download">

# Atomic Download

App personal para bajar vídeos pegando el enlace. Funciona en tu ordenador, sin cuentas ni anuncios,
con [yt-dlp](https://github.com/yt-dlp/yt-dlp) por debajo (YouTube, TikTok, Instagram, X, Twitch, Vimeo y muchas más).

Hay dos versiones con la misma interfaz: la de **ordenador** (Python) y la de **Android** (APK en `android/`).

Al entrar se pega solo el enlace que tengas copiado (en el ordenador, el navegador pide permiso la primera vez;
Firefox y Safari no lo permiten y hay que pegarlo a mano).

Se pueden pegar varios enlaces a la vez (hasta 100) y bajan todos con la misma calidad. Los MP3 llevan título,
artista y carátula.

Los vídeos quedan en MP4 con H.264 y AAC, para que Discord, WhatsApp y demás los enseñen con reproductor; si la web los da
en otro formato se convierten solos (`complementos/`). Por encima de 1080p se deja el códec original.

En el ordenador, **GIF** saca un trozo de hasta 15 segundos de un vídeo ya bajado, de menos de 10 MB.

En Windows, si está instalada [Atomic Sub](https://github.com/bc-builds/atomic-sub), cada vídeo tiene un botón para pasárselo y traducirlo.

Si en vez de un enlace escribes palabras, busca en YouTube y eliges de la lista. Si pegas una lista de reproducción, marcas qué vídeos quieres (hasta 100).

Con un enlace de Spotify (canción, disco o lista pública, hasta 100) mira qué canciones son, busca cada una en YouTube y las baja
de ahí con su título, su artista y la carátula del disco. El sonido no sale de Spotify. Las que no están claras salen sin marcar.

«Solo un trozo» baja nada más que el rato que elijas, del 0:30 al 0:50 por ejemplo. Si la web no deja leerlo a trozos, baja todo y lo recorta.

«Quitar los patrocinios» (en Ajustes) corta de los vídeos de YouTube los ratos de publicidad que la gente ha marcado en
[SponsorBlock](https://sponsor.ajay.app/) (datos con licencia CC BY-NC-SA 4.0). Si el vídeo no hace falta convertirlo, puede quedar algún segundo.

«Para Discord» ajusta además el vídeo para que pese menos de 10 MB, el límite de las cuentas gratis (hasta 8 minutos).

En Windows, lo que acaba de bajar se queda copiado: en Discord basta con Ctrl+V. Se quita en Ajustes.

## Ordenador

**Windows:** descarga `Atomic-Download-Instalador-….exe` de la última versión «para Windows» en
[Releases](https://github.com/bc-builds/atomic-download/releases) y ábrelo. Lo lleva todo dentro. Lo compila y lo prueba
GitHub (`.github/workflows/windows.yml`); las pantallas salen de `windows/arte/generar.js`.

**Mac (macOS 12 o más nuevo):** descarga el `.dmg` de las [Releases](https://github.com/bc-builds/atomic-download/releases) que
empiezan por `mac-v`: `Apple-Silicon` si tiene chip M1 o más nuevo, `Intel` si es de los de antes. Ábrelo y arrastra la app a Aplicaciones.
No está firmada por Apple, así que la primera vez no la deja abrir: Ajustes del Sistema, Privacidad y seguridad, **Abrir igualmente**.
Lo compila y lo prueba GitHub (`.github/workflows/mac.yml`). No tiene atajo de teclado ni segundo plano.

**A mano (Windows, Mac o Linux):**

Necesitas Python 3.10 o más nuevo. La primera vez tarda un poco porque instala lo que falta (ffmpeg incluido).

- **Windows:** doble clic en `iniciar.bat`
- **Mac / Linux:** `./iniciar.sh`

Se abre en http://localhost:8765 y los vídeos van a `Descargas/Atomic Download`
(se cambia con la variable de entorno `ATOMIC_DOWNLOAD_CARPETA`).

El historial se guarda en `.atomic-download`, en tu carpeta de usuario.

En la versión instalada, **Ajustes** permite además:
- **Ctrl+Alt+D** (u otras teclas) baja el enlace copiado sin abrir la app. Con el atajo activado se queda junto al reloj y arranca con Windows.
- **Cambiar carpeta** elige dónde se guardan los vídeos.

Las versiones nuevas se bajan e instalan solas al cerrar la app, o cuando está escondida junto al reloj y sin descargas.
Solo funciona si el repositorio es público: en privado GitHub no deja verlas.

**Desde el móvil:** arranca con `--wifi` y abre en el móvil la dirección que sale en la terminal.
Úsalo solo en una wifi de confianza: cualquiera en la misma red puede entrar.

## Android

App nativa: baja los vídeos en el propio móvil, sin ordenador. Android 10 o más nuevo.

- En cualquier app: **Compartir → Atomic Download** y baja directo, sin salir de donde estás. En «Ajustes» eliges
  la calidad (de serie, 1080p) o que pregunte cada vez.
- Avisa al terminar; tocando el aviso se abre el vídeo. Se puede compartir desde el aviso o desde su casilla.
- «Bajar solo con wifi» pausa las descargas si te quedas sin wifi y las sigue al volver.
- Se guardan en `Descargas/Atomic Download`. Las descargas siguen aunque cambies de app.
- yt-dlp se actualiza solo una vez al día, al abrir la app.
- Si un vídeo pide iniciar sesión, la app te abre la web para entrar en tu cuenta. La sesión se queda en el móvil
  y se cierra desde «Mis cuentas». Con YouTube no se puede: Google no permite entrar desde dentro de otras apps.

Para compilarla (JDK 17 o más nuevo y SDK de Android):

    cd android && ./gradlew assembleRelease

Los APK salen en `android/app/build/outputs/apk/release/` (`arm64-v8a` es el de casi todos los móviles).

### APK automático

Con cada cambio en `main`, GitHub Actions compila y publica una versión en **Releases** (`.github/workflows/android.yml`).
Necesita un secreto llamado `FIRMA`: el zip con `firma.properties` y el `.jks`, en base64. Sin él compila, pero no publica.
La app avisa de las versiones nuevas solo si el repositorio es público.

### Firma

Para firmar siempre con la misma clave, y poder actualizar sin desinstalar, crea `android/firma.properties`
con `archivo`, `alias` y `clave`. No subas nunca ese archivo ni el `.jks`.

## Si algo no baja

- Reinicia la app: al arrancar se actualiza, y las webs cambian a menudo.
- Si la web pide iniciar sesión, abre «¿Pide iniciar sesión?» y elige el navegador donde tienes tu cuenta.
- Lo que lleva DRM (Netflix, Disney+, Prime Video, Spotify…) no se puede bajar.

## Créditos

[yt-dlp](https://github.com/yt-dlp/yt-dlp), [youtubedl-android](https://github.com/yausername/youtubedl-android) (GPL-3.0),
FFmpeg y la fuente JetBrains Mono (OFL).

Baja solo lo que tengas derecho a guardar.

## Licencia

[GPL-3.0](LICENSE): puedes usarla, cambiarla y compartirla. Si repartes una versión tuya, comparte también su código con esta misma licencia.
Lo hecho por otros conserva la suya.
