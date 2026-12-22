// Dibuja las pantallas del instalador con el estilo de la web. Uso: node windows/arte/generar.js (necesita playwright)
const { chromium } = require('playwright'), fs = require('fs'), path = require('path');
const raiz = path.join(__dirname, '..', '..'), b64 = f => fs.readFileSync(path.join(raiz, f)).toString('base64');
const css = `
@font-face { font-family: JB; src: url(data:font/ttf;base64,${b64('static/fonts/JetBrainsMono.ttf')}); font-weight: 100 800; }
* { box-sizing: border-box; margin: 0; }
body { width: 720px; height: 460px; overflow: hidden; color: #ededed; font: 400 14px/1.7 JB; background: #000 url("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 120 120'><path d='M60 55v10M55 60h10' stroke='%23ededed' shape-rendering='crispEdges'/></svg>") 0 -60px / 120px 120px; }
body > * { position: absolute; background: #000; }
.logo { left: 56px; top: 30px; width: 52px; height: 52px; }
.lema { left: 116px; top: 44px; padding: 0 10px; font-size: 13px; letter-spacing: .06em; }
h1 { left: 60px; top: 100px; height: 112px; padding-left: 14px; background: #ededed; color: #000; font: 700 92px/112px JB; letter-spacing: -.03em; white-space: nowrap; }
p { left: 50px; top: 228px; padding: 0 10px; }
.boton { top: 314px; height: 52px; border: 1px solid #ededed; font: 600 15px/50px JB; letter-spacing: .06em; text-align: center; }
.lleno { background: #ededed; color: #000; }
.marca { left: 284px; top: 314px; width: 280px; height: 52px; display: flex; align-items: center; gap: 12px; padding-left: 10px; }
.marca i { width: 22px; height: 22px; border: 1px solid #ededed; }
.si i { background: #ededed; box-shadow: inset 0 0 0 4px #000; }
.barra { left: 60px; top: 372px; width: 600px; height: 24px; border: 1px solid #ededed; }
small { left: 50px; top: 394px; font-size: 12px; padding: 0 10px; }`;
const cabeza = `<img class="logo" src="data:image/svg+xml;base64,${b64('static/logo.svg')}"><div class="lema">ATOMIC DOWNLOAD_</div>`;
const marca = si => `<div class="marca ${si ? 'si' : ''}"><i></i>Icono en el escritorio</div>`;
const instalar = '<div class="boton lleno" style="left:60px;width:200px">Instalar →</div>';
const pantallas = {
  inicio: `<h1 style="width:396px">INSTALA</h1><p>Baja vídeos de YouTube, TikTok, Instagram, X y muchas más.<br>Va todo incluido: no hace falta instalar nada aparte.</p>${instalar}${marca(true)}<small>Solo para tu usuario. No pide permisos de administrador.</small>`,
  instalando: `<h1 style="width:553px">INSTALANDO</h1><p>Copiando los archivos. Tarda un minuto o menos.</p><div class="barra"></div>`,
  listo: `<h1 style="width:291px">LISTO</h1><p>Lo tienes en el menú Inicio como Atomic Download.<br>Para tenerlo a mano, ábrelo y ánclalo a la barra de tareas.</p><div class="boton lleno" style="left:60px;width:200px">Abrir →</div><div class="boton" style="left:276px;width:140px">Cerrar</div>`,
  vacia: marca(false),
};
const recortes = { inicio: { 'b-instalar': [60, 314, 200, 52], 'marca-si': [284, 314, 280, 52] },
  listo: { 'b-abrir': [60, 314, 200, 52], 'b-cerrar': [276, 314, 140, 52] }, vacia: { 'marca-no': [284, 314, 280, 52] } };
(async () => {
  const nav = await chromium.launch();
  for (const escala of [100, 125, 150, 200]) {
    const p = await nav.newPage({ viewport: { width: 720, height: 460 }, deviceScaleFactor: escala / 100 });
    for (const [n, html] of Object.entries(pantallas)) {
      await p.setContent(`<style>${css}</style>${cabeza}${html}`);
      await p.evaluate(() => document.fonts.ready);
      if (n !== 'vacia') await p.screenshot({ path: path.join(__dirname, `${n}-${escala}.png`) });
      for (const [r, [x, y, width, height]] of Object.entries(recortes[n] ?? {}))
        await p.screenshot({ path: path.join(__dirname, `${r}-${escala}.png`), clip: { x, y, width, height } });
    }
  }
  await nav.close();
})();
