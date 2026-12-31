// Dibuja el icono y el fondo del .dmg con el estilo de la web. Uso: node mac/arte/generar.js (necesita playwright)
const { chromium } = require('playwright'), fs = require('fs'), path = require('path');
const raiz = path.join(__dirname, '..', '..'), b64 = f => fs.readFileSync(path.join(raiz, f)).toString('base64');
const logo = `<img src="data:image/svg+xml;base64,${b64('static/logo.svg')}">`;
const icono = `<style>*{margin:0;box-sizing:border-box}body{width:1024px;height:1024px}
div{position:absolute;left:100px;top:100px;width:824px;height:824px;border-radius:186px;background:#000;border:10px solid #ededed;overflow:hidden;display:grid;place-items:center}img{width:600px}</style><div>${logo}</div>`;
// Finder escribe los nombres en negro o en blanco según el modo del Mac: sobre negro, o se leen o no estorban
const fondo = `<style>
@font-face { font-family: JB; src: url(data:font/ttf;base64,${b64('static/fonts/JetBrainsMono.ttf')}); font-weight: 100 800; }
* { box-sizing: border-box; margin: 0; }
body { width: 720px; height: 460px; overflow: hidden; color: #ededed; font: 400 14px/1.7 JB; background: #000 url("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 120 120'><path d='M60 55v10M55 60h10' stroke='%23ededed' shape-rendering='crispEdges'/></svg>") 0 -60px / 120px 120px; }
body > * { position: absolute; background: #000; }
img { left: 56px; top: 24px; width: 44px; } .lema { left: 108px; top: 34px; padding: 0 10px; font-size: 13px; letter-spacing: .06em; }
h1 { left: 60px; top: 82px; height: 74px; padding: 0 14px; background: #ededed; color: #000; font: 700 58px/74px JB; letter-spacing: -.03em; }
p { left: 50px; top: 168px; padding: 0 10px; } svg { left: 290px; top: 262px; }
i { top: 222px; width: 140px; height: 160px; border: 1px solid #ededed; }</style>
${logo}<div class="lema">ATOMIC DOWNLOAD_</div><h1>ARRÁSTRALA</h1><p>Lleva el icono a la carpeta Aplicaciones, y ábrela desde ahí.</p>
<i style="left:120px"></i><i style="left:460px"></i><svg width="140" height="56" fill="none" stroke="#ededed" stroke-width="3"><path d="M0 28h134M112 6l22 22-22 22"/></svg>`;
(async () => {
  const nav = await chromium.launch();
  const foto = async (html, width, height, escala, nombre, omitBackground = false) => {
    const p = await nav.newPage({ viewport: { width, height }, deviceScaleFactor: escala });
    await p.setContent(html); await p.evaluate(() => document.fonts.ready);
    await p.screenshot({ path: path.join(__dirname, nombre), omitBackground });
  };
  await foto(icono, 1024, 1024, 1, 'icono.png', true);
  await foto(fondo, 720, 460, 1, 'fondo.png');
  await foto(fondo, 720, 460, 2, 'fondo@2x.png');
  await nav.close();
})();
