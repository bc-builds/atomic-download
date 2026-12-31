const $ = id => document.getElementById(id);
let local = false, atomicSub = false, atomicPlayer = !!window.Nativo?.conPlayer?.(), version = '', numero = '', video = null, temporizador;

// En la app de Android no hay servidor: se habla con Kotlin a través de «Nativo»
const nativo = window.Nativo, pendientes = new Map();
// En la versión instalada (Windows y Mac), la ventana da acceso a un par de cosas de Python (windows/escritorio.py)
const ventana = () => window.pywebview?.api;
const PEGAR = /^Mac/.test(navigator.platform) ? 'Cmd+V' : 'Ctrl+V';
let turno = 0;
function responder(n, r) { pendientes.get(n)?.(r); pendientes.delete(n); }

async function api(ruta, metodo = 'GET', cuerpo) {
  if (nativo) {
    const r = await new Promise(ok => {
      pendientes.set(++turno, ok);
      nativo.pedir(turno, ruta, metodo, cuerpo ? JSON.stringify(cuerpo) : null);
    });
    if (r.error) throw Object.assign(Error(r.error), { sesion: r.sesion, detalle: r.detalle });
    return r.datos;
  }
  let res;
  try {
    res = await fetch(ruta, { method: metodo, headers: cuerpo && { 'Content-Type': 'application/json' },
      body: cuerpo && JSON.stringify(cuerpo) });
  } catch { throw Error('La app no responde. ¿Sigue abierta en el ordenador?'); }
  const datos = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) throw Object.assign(Error(datos?.error || 'Algo ha fallado.'), { detalle: datos?.detalle });
  return datos;
}
// Lo que hace falta para saber por qué ha fallado, listo para pegar en un chat
async function copiarError(boton, d) {
  const texto = [`Atomic Download ${version}`, `Enlace: ${d.url}`,
    d.calidad && `Calidad: ${d.calidad}` + (d.trozo ? `, de ${reloj(d.trozo[0])} a ${reloj(d.trozo[1])}` : ''),
    `Error: ${d.error}`, d.detalle && `Detalle: ${d.detalle}`].filter(Boolean).join('\n');
  let bien = true;
  try { await navigator.clipboard.writeText(texto); } catch {   // en Android, a la antigua
    const caja = document.createElement('textarea');
    caja.value = texto;
    document.body.append(caja);
    caja.select();
    bien = document.execCommand('copy');
    caja.remove();
  }
  ultimoPegado = enlaces(texto).join(' ');   // que no se vuelva a pegar solo el enlace del error
  boton.textContent = bien ? 'Copiado' : 'No se ha podido copiar';
  setTimeout(() => { boton.textContent = 'Copiar error'; }, 2500);
}
// sesion: la web donde hay que entrar (solo Android). despues: qué hacer una vez dentro. informe: para «Copiar error»
function avisar(texto, sesion, despues, informe) {
  $('aviso').firstElementChild.textContent = texto || '';
  $('aviso').hidden = !texto;
  $('entrar').hidden = !sesion;
  $('entrar').textContent = `Entrar en ${sesion}`;
  $('entrar').onclick = () => entrar(sesion, despues);
  $('copiarError').hidden = !informe;
  $('copiarError').onclick = ev => copiarError(ev.currentTarget, informe);
}

// ---- cuentas (solo Android) ----
let alEntrar = null;
function entrar(sitio, despues) { alEntrar = despues; nativo.iniciarSesion(sitio); }
function sesionLista(hecho) {   // la llama Kotlin al cerrar la ventana de la web
  const seguir = alEntrar;
  alEntrar = null;
  pintarCuentas();
  if (hecho) seguir?.();
}
async function pintarCuentas() {
  const abiertas = await api('/api/sesiones');
  const sitios = [...new Set(['instagram.com', 'x.com', 'tiktok.com', 'facebook.com', ...abiertas])];
  $('cuentas').querySelector('div').replaceChildren(...sitios.map(sitio => {
    const fila = document.createElement('div'), b = document.createElement('button'), dentro = abiertas.includes(sitio);
    fila.className = 'cuenta';
    b.type = 'button';
    b.className = 'accion';
    b.textContent = dentro ? 'Cerrar sesión' : 'Entrar';
    b.setAttribute('aria-label', `${b.textContent}: ${sitio}`);
    b.onclick = async () => {
      if (!dentro) return entrar(sitio);
      try { await api('/api/sesiones/' + sitio, 'DELETE'); await pintarCuentas(); } catch (e) { avisar(e.message); }
    };
    fila.append(sitio, b);
    return fila;
  }));
}

function duracion(s) {
  if (s == null) return '';
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${x}` : `${m}:${x}`;
}

// "1:30", "90" o "1:02:03,5" en segundos; null si no es un tiempo
function segundos(texto) {
  const p = texto.trim().replace(',', '.').split(':');
  return p.length <= 3 && p.every(x => /^\d+(\.\d+)?$/.test(x)) ? p.reduce((s, x) => s * 60 + +x, 0) : null;
}
const reloj = s => duracion(Math.floor(s)) + (s % 1 ? ',' + String(Math.round(s % 1 * 100)).padStart(2, '0').replace(/0$/, '') : '');

$('buscar').addEventListener('submit', async ev => {
  ev.preventDefault();
  avisar(); $('ficha').hidden = true;
  const varios = enlaces($('url').value);
  if (!varios.length && !/^[\w-]+(\.[\w-]+)+(\/\S*)?$/.test($('url').value.trim())) return buscarVideos();
  $('resultados').hidden = true;
  if (varios.length > 1) {   // en tanda no se analiza uno a uno: se elige calidad y a bajar
    video = { varios, titulo: `${varios.length} enlaces`, autor: 'Todos con la misma calidad, o la más cercana que haya',
      cantidad: 1, calidades: [1080, 720, 480], navegador: $('navegador').value };
    return mostrar();
  }
  await analizar($('url').value);
});

const ocupado = si => { $('analizar').disabled = si; $('analizar').textContent = si ? 'Buscando…' : 'Buscar'; };

async function analizar(url) {
  const navegador = $('navegador').value;
  ocupado(true);
  const musica = /^(https?:\/\/)?([\w-]+\.)*spotify\./.test(enlaces(url)[0] ?? url.trim());
  if (musica) avisar('Buscando las canciones en YouTube. Con una lista larga tarda un poco.');
  try {
    video = { ...await api('/api/info', 'POST', { url, navegador }), navegador };
    if (musica) { avisar(); video.musica ??= {}; }
    const e = video.entradas, m = video.musica;
    if (e && m) ensenar([video.titulo, m.tope ? `las ${e.length} primeras, Spotify no enseña más` : `${e.length} canciones`,
      m.dudosas && `${m.dudosas} ${m.dudosas > 1 ? 'dudosas' : 'dudosa'} sin marcar`, m.faltan && `${m.faltan} sin encontrar`].filter(Boolean).join(' / '), e, navegador, true);
    else if (e) ensenar(`${video.titulo} / ${video.total > video.cantidad ? `los ${e.length} primeros de ${video.total}` : `${e.length} vídeos`}`, e, navegador, true);
    else mostrar();
  } catch (e) { avisar(e.message, e.sesion, () => analizar(url), { url, error: e.message, detalle: e.detalle }); }
  ocupado(false);
}

// ---- buscar en YouTube ----
const cuantas = n => new Intl.NumberFormat('es', { notation: 'compact' }).format(n);

async function buscarVideos() {
  const texto = $('url').value.trim();
  if (!texto) return;
  $('resultados').hidden = true;
  ocupado(true);
  try {
    const navegador = $('navegador').value, lista = await api('/api/buscar', 'POST', { texto, navegador });
    ensenar(lista.length ? `«${texto}» en YouTube` : `Nada en YouTube con «${texto}»`, lista, navegador, false);
  } catch (e) { avisar(e.message, e.sesion, buscarVideos, { url: `buscar «${texto}»`, error: e.message, detalle: e.detalle }); }
  ocupado(false);
}

// ---- vídeos para elegir: los de una búsqueda, o los de una lista (que salen ya marcados) ----
let elegir = { lista: [], navegador: '' };

function ensenar(titulo, lista, navegador, deLista) {
  elegir = { lista, navegador, deLista };
  $('encontrado').textContent = titulo;
  $('resultados').querySelector('ul').replaceChildren(...lista.map(v => {
    const li = document.createElement('li');
    li.innerHTML = '<label class="marca"><input type="checkbox"></label><button type="button" class="resultado">' +
      '<span class="trama"><img alt="" loading="lazy" referrerpolicy="no-referrer"></span><span><b></b><small></small></span></button>';
    const marca = li.querySelector('input'), b = li.querySelector('button'), img = li.querySelector('img');
    marca.checked = deLista && !v.duda;
    marca.setAttribute('aria-label', `Marcar ${v.titulo}`);
    if (v.miniatura) ponerFoto(img, v.miniatura, () => img.remove()); else img.remove();
    li.querySelector('b').textContent = v.titulo;
    li.querySelector('small').textContent = [v.duda ? `dudosa, sale «${v.duda}»` : v.autor, v.directo ? 'en directo' : duracion(v.duracion),
      v.visitas != null && `${cuantas(v.visitas)} visitas`].filter(Boolean).join(' / ');
    b.onclick = async () => {
      if (deLista) { marca.checked = !marca.checked; return contarMarcados(); }
      if ($('analizar').disabled) return;
      document.querySelector('.resultado.elegido')?.classList.remove('elegido');
      b.classList.add('elegido');
      avisar(); $('ficha').hidden = true;
      await analizar(v.url);
      ($('ficha').hidden ? $('aviso') : $('ficha')).scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    };
    return li;
  }));
  try { $('calidadTanda').value = localStorage.calidadTanda || '1080'; } catch { $('calidadTanda').value = '1080'; }
  if (deLista && video.musica) $('calidadTanda').value = 'audio';
  contarMarcados();
  $('resultados').hidden = false;
  $('resultados').querySelector('ul').scrollTop = 0;
}
const marcas = () => [...$('resultados').querySelectorAll('li input')];
function contarMarcados() {
  const n = marcas().filter(m => m.checked).length;
  $('tanda').hidden = !n && !elegir.deLista;
  $('todos').textContent = n === elegir.lista.length ? 'Quitar todos' : 'Marcar todos';
  $('bajarTanda').textContent = n ? `Descargar ${n} ↓` : 'Marca alguno';
  $('bajarTanda').disabled = !n;
}
$('resultados').addEventListener('change', ev => {
  if (ev.target === $('calidadTanda')) try { localStorage.calidadTanda = ev.target.value; } catch { /* da igual */ }
  contarMarcados();
});
$('todos').onclick = () => {
  const poner = marcas().some(m => !m.checked);
  marcas().forEach(m => { m.checked = poner; });
  contarMarcados();
};
$('tanda').addEventListener('submit', async ev => {
  ev.preventDefault();
  const videos = elegir.lista.filter((v, i) => marcas()[i].checked).map(({ url, titulo, miniatura }) => ({ url, titulo, miniatura }));
  avisar();
  $('bajarTanda').disabled = true;
  try {
    await api('/api/varios', 'POST', { videos, calidad: $('calidadTanda').value, navegador: elegir.navegador });
    marcas().forEach(m => { m.checked = false; });   // la lista se queda, por si quieres más
    await refrescar();
    $('descargas').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (e) { avisar(e.message); }
  contarMarcados();
});
$('cerrarResultados').onclick = () => { $('resultados').hidden = true; };
// pegar = buscar directamente. A mano, porque un campo de una línea juntaría los enlaces sin espacio
$('url').addEventListener('paste', ev => {
  const lista = enlaces(ev.clipboardData.getData('text'));
  if (!lista.length) return;
  ev.preventDefault();
  $('url').value = lista.join(' ');
  if (!$('analizar').disabled) $('buscar').requestSubmit();
});

// los enlaces de un texto, sin repetir (y sin la publicidad que TikTok Lite añade al copiar)
function enlaces(texto) {
  return [...new Set((texto ?? '').match(/https?:\/\/\S+/g))].filter(u => !/tiktok\.com\/tiktoklite/.test(u));
}

// Al entrar (o volver) se pega solo el enlace que tengas copiado. Cada enlace, una vez.
let ultimoPegado = null, ultimaVez = 0;
async function mirarPortapapeles() {
  let texto = null;
  try {
    if (nativo) texto = nativo.portapapeles();
    else if (ventana()?.portapapeles) texto = await ventana().portapapeles();
    else if (window.chrome?.webview) return;   // ventana propia aún sin preparar: avisará con pywebviewready
    else if (document.hasFocus()) texto = await navigator.clipboard.readText();
  } catch { return; }   // sin permiso, o el navegador no deja: se pega a mano
  const enlace = enlaces(texto).join(' ');
  if (!enlace || enlace === ultimoPegado) return;
  ultimoPegado = enlace;
  if (Date.now() - ultimaVez < 3000) return;   // acaba de llegar otro con «Compartir»
  $('url').value = enlace;
  avisar();
}
if (!nativo) for (const e of ['focus', 'pywebviewready']) addEventListener(e, mirarPortapapeles);

// enlace que llega con «Compartir» desde otra app de Android
function recibir(texto) {
  if (!texto) return;
  ultimaVez = Date.now();
  $('url').value = texto.match(/https?:\/\/\S+/)?.[0] ?? texto;
  scrollTo(0, 0);
  if (!$('analizar').disabled) $('buscar').requestSubmit();
}

function ponerFoto(img, src, fallo) {
  img.onerror = fallo;
  if (src) img.src = src; else img.removeAttribute('src');
}

// Cuánto ocupará cada opción. Elige formato con el mismo criterio que la descarga; null si la web no lo dice.
function peso(calidad) {
  const f = video.formatos ?? [];
  if (calidad === 'audio') return video.duracion ? video.duracion * 245000 / 8 : null;   // MP3 a la máxima calidad
  const mejor = (lista, ...criterios) => [...lista].sort((a, b) => {
    for (const c of criterios) { const d = c(b) - c(a); if (d) return d; }
    return 0;
  })[0];
  if (calidad === 'discord') return null;
  const res = calidad === 'max' ? video.calidades[0] : +calidad;
  const v = mejor(f.filter(x => x.video !== 'none' && x.res === res),
    x => x.fps ?? 0, x => /^(avc|h264)/.test(x.video ?? ''), x => x.tbr ?? 0);
  if (!v?.bytes) return null;
  if (v.audio !== 'none') return v.bytes;
  const a = mejor(f.filter(x => x.video === 'none' && x.audio !== 'none'),
    x => /^(mp4a|aac)/.test(x.audio ?? ''), x => x.tbr ?? 0);
  return v.bytes + (a?.bytes ?? 0);
}
const megas = b => b >= 1e9 ? `${(b / 1e9).toFixed(1).replace('.', ',')} GB` : `${Math.max(1, Math.round(b / 1e6))} MB`;

function mostrar() {
  ponerFoto($('ficha').querySelector('img'), video.miniatura, () => $('ficha').classList.add('sinfoto'));
  $('ficha').classList.toggle('sinfoto', !video.miniatura);
  $('titulo').textContent = video.titulo;
  $('datos').textContent = [video.autor, duracion(video.duracion),
    video.cantidad > 1 && `${video.cantidad} vídeos (se bajan todos)`].filter(Boolean).join(' / ');
  $('trozo').open = false;
  $('tDesde').value = $('tHasta').value = '';
  $('tHasta').placeholder = duracion(video.duracion) || '0:30';
  $('trozo').hidden = !!video.varios || video.cantidad > 1;
  pintarCalidades();
  $('descargar').textContent = video.varios ? `Descargar los ${video.varios.length} ↓` : 'Descargar ↓';
  $('ficha').hidden = false;
}

// null: entero. Un texto: lo que está mal
function leerTrozo() {
  const a = $('tDesde').value, b = $('tHasta').value;
  if ($('trozo').hidden || !$('trozo').open || !(a.trim() || b.trim())) return null;
  const desde = a.trim() ? segundos(a) : 0, hasta = b.trim() ? segundos(b) : video.duracion;
  if (desde == null || (hasta == null && b.trim())) return 'Escríbelo así: de 0:30 a 0:50.';
  if (hasta == null) return 'Escribe también hasta dónde.';
  if (video.duracion && (desde >= video.duracion || hasta > Math.ceil(video.duracion))) return `El vídeo dura ${duracion(video.duracion)}.`;
  if (hasta - desde < .5) return 'Tiene que acabar después de empezar.';
  return [desde, hasta];
}
$('trozo').addEventListener('input', () => { $('trozoError').hidden = true; pintarCalidades(); });
$('trozo').addEventListener('toggle', () => { if (video) pintarCalidades(); });

function pintarCalidades() {
  const trozo = leerTrozo(), corto = Array.isArray(trozo), dura = corto ? trozo[1] - trozo[0] : video.duracion;
  const elegida = $('calidades').dataset.de === video.titulo && document.querySelector('[name=calidad]:checked')?.value;
  $('calidades').dataset.de = video.titulo;
  const opciones = [['max', 'Máxima'], ...video.calidades.map(c => [String(c), c + 'p']), 
    ['discord', 'Para Discord (10 MB)'], ['audio', 'Solo audio (MP3)']]
    .filter(([v]) => v !== 'discord' || (video.cantidad === 1 && !(dura > 480)));   // más largo no cabe
  // por encima de 1080p no hay H.264: Discord y compañía no siempre lo reproducen
  const porDefecto = video.musica ? 'audio' : video.calidades[0] > 1080 || video.varios ? String(video.calidades.find(c => c <= 1080) ?? 'max') : 'max';
  $('calidades').replaceChildren(...opciones.map(([valor, texto]) => {
    const l = document.createElement('label'), r = document.createElement('input'), s = document.createElement('span');
    Object.assign(r, { type: 'radio', name: 'calidad', value: valor, checked: valor === (opciones.some(o => o[0] === elegida) ? elegida : porDefecto) });
    const b = peso(valor) * (corto && video.duracion ? dura / video.duracion : 1);
    s.textContent = b ? `${texto} ~${megas(b)}` : texto;
    l.append(r, s);
    return l;
  }));
}

$('bajar').addEventListener('submit', async ev => {
  ev.preventDefault();
  const calidad = new FormData(ev.target).get('calidad'), trozo = leerTrozo();
  $('trozoError').hidden = typeof trozo !== 'string';
  if (typeof trozo === 'string') { $('trozoError').textContent = trozo; return; }
  // se limpia ya, para poder buscar otro sin esperar
  $('ficha').hidden = true; $('url').value = ''; avisar();
  try {
    if (video.varios) {
      await api('/api/varios', 'POST', { urls: video.varios, calidad, navegador: video.navegador });
      return await refrescar();
    }
    const t = await api('/api/trabajos', 'POST', { url: video.url, titulo: video.titulo, miniatura: video.miniatura,
      navegador: video.navegador, lista: video.cantidad > 1, calidad, trozo });
    await refrescar();
    $('t' + t.id)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  } catch (e) { avisar(e.message); }
});

function textoEstado(t) {
  if (t.estado === 'bajando') {
    return [`Bajando ${t.fase}`, t.velocidad && (t.velocidad < 1e6 ? `${Math.ceil(t.velocidad / 1e3)} KB/s` : `${(t.velocidad / 1e6).toFixed(1)} MB/s`),
      t.restante != null && `quedan ${duracion(t.restante)}`].filter(Boolean).join(' / ');
  }
  if (t.estado === 'procesando' && t.fase === 'gif') return 'Haciendo el GIF…';
  if (t.estado === 'procesando' && t.fase === 'conversión') {
    return t.calidad === 'discord' ? 'Ajustando para que quepa en Discord' : 'Convirtiendo a MP4 para que se vea en todas partes';
  }
  return { 'en cola': 'En cola', esperando: 'Esperando al wifi', preparando: 'Preparando…', procesando: 'Montando archivo…',
    listo: 'Guardado / ' + ({ max: 'máxima', audio: 'MP3', gif: 'GIF', discord: 'para Discord' }[t.calidad] || t.calidad + 'p') + (t.trozo && t.calidad !== 'gif' ? ` / ${reloj(t.trozo[0])} a ${reloj(t.trozo[1])}` : '') + (t.patrocinio > 0 ? ` / sin ${reloj(Math.round(t.patrocinio))} de patrocinio` : t.patrocinio < 0 ? ' / no he podido mirar si lleva patrocinio' : '') + (t.copiado ? ` / copiado, pégalo con ${PEGAR}` : ''), cancelado: 'Cancelado', error: t.error }[t.estado];
}

function casilla(t) {
  const e = document.createElement('article');
  e.className = 'casilla';
  e.id = 't' + t.id;
  e.innerHTML = `<div class="trama" hidden><img alt="" referrerpolicy="no-referrer"></div><h3><span class="banda"></span></h3>
    <p class="pct" hidden></p><p class="estado"><span class="banda"></span></p><div class="acciones"></div><i class="avance"></i>`;
  return e;
}

function actualizar(e, t) {
  const activo = !['listo', 'error', 'cancelado'].includes(t.estado);
  e.querySelector('h3 span').textContent = t.titulo;
  if (e.foto !== t.miniatura) {   // en la descarga rápida, título y foto llegan después
    e.foto = t.miniatura;
    const trama = e.querySelector('.trama');
    trama.hidden = !t.miniatura;
    ponerFoto(trama.firstElementChild, t.miniatura, () => { trama.hidden = true; });
  }
  const convierte = t.estado === 'procesando' && t.fase === 'conversión';
  const pct = t.estado === 'bajando' || convierte ? t.porcentaje : null;
  e.querySelector('.pct').hidden = pct == null;
  e.querySelector('.pct').textContent = pct == null ? '' : Math.floor(pct) + '%';
  e.querySelector('.avance').style.width = (pct ?? 0) + '%';
  e.querySelector('.estado span').textContent = textoEstado(t);
  if (e.dataset.estado === t.estado) return;   // no rehacer botones si no hace falta
  e.dataset.estado = t.estado;
  const acciones = t.archivos.map((nombre, i) => {
    const a = document.createElement('a');
    a.href = `/api/trabajos/${t.id}/archivo/${i}` + (local ? '?ver=1' : '');
    if (local) a.target = '_blank';
    if (nativo) a.onclick = ev => { ev.preventDefault(); nativo.abrir(t.id, i); };
    else if (local) a.onclick = ev => {   // en la ventana propia, con el reproductor del sistema
      if (!ventana()) return;
      ev.preventDefault();
      api(`/api/trabajos/${t.id}/abrir/${i}`, 'POST', {}).catch(err => avisar(err.message));
    };
    a.className = 'accion';
    a.title = nombre;
    a.textContent = t.archivos.length > 1 ? `${i + 1}` : local || nativo ? 'Ver ▶' : 'Guardar aquí ↓';
    return a;
  });
  const boton = (texto, alPulsar) => {
    const r = document.createElement('button');
    Object.assign(r, { type: 'button', className: 'accion', textContent: texto, onclick: alPulsar });
    acciones.push(r);
  };
  if (nativo && t.estado === 'listo') boton('Compartir', () => nativo.compartir(t.id));
  if (t.estado === 'listo' && (nativo || local)) boton('Carpeta', async () => {
    if (nativo) return nativo.carpeta();
    try { await api(`/api/trabajos/${t.id}/carpeta`, 'POST', {}); } catch (err) { avisar(err.message); }
  });
  if (t.estado === 'listo' && !nativo && t.archivos.length === 1 && !['audio', 'gif'].includes(t.calidad)) boton('GIF', () => abrirGif(t));
  if (t.estado === 'listo' && (nativo || local)) {
    boton('Borrar', async () => {   // dos toques, que el archivo se va
      const b = acciones.find(x => x.dataset.borrar);
      if (!b.classList.contains('seguro')) {
        b.classList.add('seguro');
        b.textContent = '¿Seguro?';
        return setTimeout(() => { b.classList.remove('seguro'); b.textContent = 'Borrar'; }, 3000);
      }
      try { await api(`/api/trabajos/${t.id}/borrar`, 'POST', {}); await refrescar(); } catch (err) { avisar(err.message); }
    });
    acciones.at(-1).dataset.borrar = 1;
    acciones.at(-1).title = 'Borra el archivo';
  }
  if (atomicPlayer && t.estado === 'listo' && t.archivos.length === 1 && t.calidad !== 'gif') boton(t.calidad === 'audio' ? 'Oír en Player' : 'Ver en Player', async () => {
    if (nativo) return nativo.enPlayer(t.id, 0);
    try { await api(`/api/trabajos/${t.id}/player/0`, 'POST', {}); avisar(); } catch (err) { avisar(err.message); }
  });
  if (atomicSub && t.estado === 'listo' && !['audio', 'gif'].includes(t.calidad)) boton('Traducir con Atomic Sub', async ev => {
    const b = ev.currentTarget;
    b.disabled = true;   // tarda un poco en abrirse: que no se lo pasen dos veces
    setTimeout(() => { b.disabled = false; }, 4000);
    try { await api(`/api/trabajos/${t.id}/traducir`, 'POST', {}); avisar(); } catch (err) { avisar(err.message); }
  });
  if (t.estado === 'esperando') boton('Bajar ya', async () => {
    try { await api(`/api/trabajos/${t.id}/ya`, 'POST'); await refrescar(); } catch (err) { avisar(err.message); }
  });
  if (t.estado === 'error') {
    const otraVez = async () => {
      try {
        await api(`/api/trabajos/${t.id}/reintentar`, 'POST', { navegador: $('navegador').value });
        await refrescar();
      } catch (err) { avisar(err.message); }
    };
    if (t.sesion) boton('Entrar', () => entrar(t.sesion, otraVez));
    boton('Reintentar', otraVez);
    boton('Copiar error', ev => copiarError(ev.currentTarget, t));
  }
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'accion';
  b.textContent = activo ? 'Cancelar' : 'Quitar';
  if (t.estado === 'listo') b.title = 'Lo quita de aquí, pero el archivo se queda';
  b.onclick = async () => {
    try { await api('/api/trabajos/' + t.id, 'DELETE'); await refrescar(); } catch (err) { avisar(err.message); }
  };
  e.querySelector('.acciones').replaceChildren(...acciones, b);
}

async function mirarNovedad() {
  ponerNovedad(await api('/api/novedad').catch(() => null));
}
$('buscarNovedad').addEventListener('click', async ev => {
  const b = ev.currentTarget, dicho = $('ajusteVersion').firstElementChild;
  b.disabled = true; b.textContent = 'Buscando…';
  try {
    const n = await api('/api/novedad/buscar', 'POST', {});
    ponerNovedad(n);
    dicho.textContent = n ? `Hay versión nueva: ${n.version}` : `Tienes la última: ${numero}`;
    if (n) $('novedad').scrollIntoView({ block: 'center' });
  } catch (e) { dicho.textContent = e.message; }
  b.disabled = false; b.textContent = 'Buscar actualización';
});
function ponerNovedad(n) {
  if (!n) return;
  $('novedad').firstElementChild.textContent = `Hay versión nueva: ${n.version}` + (n.sola ? '. Se instala sola al cerrar' : '');
  $('novedad').lastElementChild.onclick = async ev => {
    if (nativo) return nativo.actualizar(n.url);
    const b = ev.currentTarget;
    b.disabled = true; b.textContent = 'Bajando…';
    try { await api('/api/novedad', 'POST', {}); b.textContent = 'Abriendo…'; }
    catch (e) { avisar(e.message); b.disabled = false; b.textContent = 'Actualizar'; }
  };
  $('novedad').hidden = false;
}

// ---- ajustes: compartir y wifi en Android, copiar en Windows ----
async function cargarAjustes() {
  const a = await api('/api/ajustes');
  $('rapida').value = a.rapida ?? '';
  $('soloWifi').checked = !!a.soloWifi;
  $('copiar').checked = !!a.copiar;
  $('sinPatrocinio').checked = !!a.sinPatrocinio;
  $('ajustesMovil').hidden = !nativo;
  $('ajusteCopiar').hidden = a.copiar == null;
  $('ajusteCopiar').querySelector('span').textContent = `Copiar el vídeo al terminar, para pegarlo con ${PEGAR}`;
  $('ajusteAtajo').hidden = a.atajo == null;
  $('atajo').checked = !!a.atajo;
  $('detalleAtajo').hidden = !a.atajo;
  $('calidadAtajo').value = a.calidadAtajo ?? '1080';
  $('teclas').textContent = a.teclas;
  $('textoAtajo').textContent = `${a.teclas} baja el enlace copiado, sin abrir la app`;
  $('ajustes').hidden = false;
  $('ajustes').open = !nativo;   // en el PC son pocos: a la vista
}
$('ajustes').addEventListener('change', async ev => {
  const e = ev.target;
  try {
    await api('/api/ajustes', 'POST', nativo ? { rapida: $('rapida').value, soloWifi: $('soloWifi').checked, sinPatrocinio: $('sinPatrocinio').checked }
      : { [e.id]: e.type === 'checkbox' ? e.checked : e.value });
    avisar();
  } catch (err) { avisar(err.message); }
  if (!nativo) cargarAjustes().catch(() => {});   // lo que haya quedado de verdad
});

function pintarCarpeta(ruta) {
  $('carpeta').firstElementChild.textContent = 'Se guarda en ' + ruta;
  $('cambiarCarpeta').hidden = nativo || !local;
  $('carpeta').hidden = false;
  $('cambiarCarpeta').onclick = async () => {
    try {
      const nueva = ventana()?.elegirCarpeta ? await ventana().elegirCarpeta(ruta) : prompt('¿En qué carpeta los guardo?', ruta);
      if (!nueva || nueva === ruta) return;
      await api('/api/ajustes', 'POST', { carpeta: nueva });
      avisar();
      pintarCarpeta((await api('/api/config')).carpeta);
    } catch (e) { avisar(e.message); }
  };
}

// ---- buscar en el muro ----
const llano = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();   // sin tildes ni mayúsculas
let ultimaLista = [];
function filtrar() {
  $('filtro').hidden = ultimaLista.length < 2;
  if ($('filtro').hidden) { $('busca').value = ''; document.querySelector('[name=tipo]').checked = true; }
  const palabras = llano($('busca').value).split(/\s+/).filter(Boolean);
  const tipo = document.querySelector('[name=tipo]:checked').value;
  let quedan = 0;
  for (const t of ultimaLista) {
    const titulo = llano(t.titulo), va = (tipo === 'todo' || (t.calidad === 'audio') === (tipo === 'audio'))
      && palabras.every(p => titulo.includes(p));
    $('t' + t.id).hidden = !va;
    quedan += va;
  }
  $('nada').hidden = quedan > 0 || $('filtro').hidden;
}
$('filtro').addEventListener('input', filtrar);

// Cambiar las teclas del atajo: se pulsa el botón y luego la combinación
$('teclas').onclick = () => { $('teclas').textContent = 'Pulsa las nuevas…'; $('teclas').dataset.espera = 1; };
$('teclas').onblur = () => {
  if ($('teclas').dataset.espera) { delete $('teclas').dataset.espera; cargarAjustes().catch(() => {}); }
};
$('teclas').onkeydown = async ev => {
  if (!$('teclas').dataset.espera || ev.key === 'Tab') return;
  ev.preventDefault();
  if (ev.key === 'Escape') return $('teclas').blur();
  const tecla = /^(?:Key([A-Z])|Digit(\d)|(F(?:[1-9]|1[0-2])))$/.exec(ev.code);
  if (!tecla) return;   // aún está con Ctrl, Alt o Mayús
  delete $('teclas').dataset.espera;
  const teclas = [ev.ctrlKey && 'Ctrl', ev.altKey && 'Alt', ev.shiftKey && 'Mayús', tecla[1] || tecla[2] || tecla[3]].filter(Boolean).join('+');
  try { await api('/api/ajustes', 'POST', { teclas }); avisar(); } catch (e) { avisar(e.message); }
  cargarAjustes().catch(() => {});
};

// ---- GIF de un trozo de un vídeo ya bajado (solo PC) ----
let paraGif = null;
const vistaGif = document.querySelector('#gif video');
function abrirGif(t) {
  paraGif = t;
  vistaGif.src = `/api/trabajos/${t.id}/archivo/0?ver=1`;
  $('desde').value = '0:00';
  $('gifError').hidden = true;
  $('gif').showModal();
}
$('gif').addEventListener('close', () => { vistaGif.removeAttribute('src'); vistaGif.load(); });   // que suelte el archivo
$('cerrarGif').onclick = () => $('gif').close();
$('aqui').onclick = () => {
  const s = Math.floor(vistaGif.currentTime * 10) / 10;
  $('desde').value = `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, '0')}`;
};
$('gif').querySelector('form').addEventListener('submit', async ev => {
  ev.preventDefault();
  const fallo = texto => { $('gifError').textContent = texto; $('gifError').hidden = false; };
  const desde = segundos($('desde').value);
  if (desde == null) return fallo('Escribe desde qué segundo, por ejemplo 1:30.');
  if (vistaGif.duration && desde >= vistaGif.duration) return fallo(`El vídeo dura ${duracion(vistaGif.duration)}.`);
  try {
    const t = await api(`/api/trabajos/${paraGif.id}/gif`, 'POST', { desde, dura: +new FormData(ev.target).get('dura') });
    $('gif').close();
    await refrescar();
    $('t' + t.id)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  } catch (e) { fallo(e.message); }
});

// ---- qué hay de nuevo: una vez tras actualizar ----
function contarNovedades(yaLaUsaba) {
  const ultima = NOVEDADES[0].n;
  let vista;
  try {
    vista = localStorage.novedades;
    if (vista == null && !yaLaUsaba) localStorage.novedades = ultima;   // recién instalada: para quien empieza todo es nuevo
  } catch { return; }
  if (vista == null) vista = yaLaUsaba ? ultima - 1 : ultima;
  const lineas = NOVEDADES.filter(x => x.n > vista).slice(0, 3).flatMap(x => x[nativo ? 'movil' : 'pc'] || []);
  if (!lineas.length || !(nativo || local)) return;
  $('nuevo').querySelector('ul').replaceChildren(...lineas.map(l => Object.assign(document.createElement('li'), { textContent: l })));
  $('nuevo').querySelector('button').onclick = () => { localStorage.novedades = ultima; $('nuevo').hidden = true; };
  $('nuevo').hidden = false;
}

// Si instalas o quitas Atomic Sub con esto abierto, el botón se entera al volver a la ventana
addEventListener('focus', async () => {
  if (nativo || !local) return;
  const c = await api('/api/config').catch(() => null);
  if (!c || (c.atomicSub === atomicSub && c.atomicPlayer === atomicPlayer)) return;
  ({ atomicSub, atomicPlayer } = c);
  document.querySelectorAll('.casilla').forEach(e => { delete e.dataset.estado; });   // rehacer los botones
  refrescar();
});

async function refrescar() {
  clearTimeout(temporizador);
  let lista;
  try { lista = await api('/api/trabajos'); }
  catch { temporizador = setTimeout(refrescar, 4000); return; }
  clearTimeout(temporizador);
  const caja = $('descargas'), ids = new Set(lista.map(t => 't' + t.id));
  [...caja.children].forEach(e => ids.has(e.id) || e.remove());
  for (const t of lista) {   // las nuevas, delante
    let e = $('t' + t.id);
    if (!e) caja.prepend(e = casilla(t));
    actualizar(e, t);
  }
  ultimaLista = lista;
  filtrar();
  const activos = lista.some(t => !['listo', 'error', 'cancelado'].includes(t.estado));
  temporizador = setTimeout(refrescar, activos ? 700 : 5000);
}

api('/api/config').then(c => {
  local = c.local;
  numero = /^[\d.]+/.exec(c.version)?.[0];   // sin instalar no hay nada que actualizar
  $('ajusteVersion').hidden = !numero || !(nativo || local);
  $('ajusteVersion').firstElementChild.textContent = `Versión ${numero}`;
  version = [c.version, c.motor && `yt-dlp ${c.motor}`].filter(Boolean).join(' / ');
  atomicSub = c.atomicSub;
  if (!nativo) atomicPlayer = c.atomicPlayer;
  $('sesion').hidden = !local;
  $('cuentas').hidden = !nativo;
  if (nativo) pintarCuentas();
  if (nativo || local) { mirarNovedad(); setInterval(mirarNovedad, 6 * 3600e3); }
  if (nativo || local) cargarAjustes().catch(e => avisar(e.message));
  pintarCarpeta(c.carpeta);
}).catch(e => avisar(e.message)).then(refrescar).then(() => contarNovedades(ultimaLista.length > 0));

// Encaja las casillas con las cruces del fondo
function encajar() {
  const caja = $('descargas'), c = parseFloat(getComputedStyle(caja).gridTemplateColumns) / 3;
  const fin = document.querySelector('.caja').getBoundingClientRect().bottom + scrollY;
  if (c) caja.style.marginTop = Math.ceil((fin + 40) / c) * c - fin + 'px';
}
new ResizeObserver(encajar).observe(document.querySelector('.caja'));
addEventListener('resize', encajar);

if (nativo) recibir(nativo.compartido());
mirarPortapapeles();

// En la versión instalada, cerrar la ventana cierra la app
if (!nativo) addEventListener('pagehide', () => navigator.sendBeacon('/api/adios'));
