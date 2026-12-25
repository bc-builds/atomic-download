// Lo que se cuenta una vez tras actualizar. Las nuevas, arriba y con el número siguiente.
// «pc» y «movil»: lo que ha cambiado en cada uno; si falta, ahí no se enseña nada.
const NOVEDADES = [
  { n: 10, pc: ['Los MP3 de Spotify llevan la carátula del disco.'], movil: ['Los MP3 de Spotify llevan la carátula del disco.'] },
  { n: 9, pc: ['Spotify: pega una canción, un disco o una lista. Busca cada una en YouTube y la baja en MP3.'], movil: ['Spotify: pega o comparte una canción, un disco o una lista. Busca cada una en YouTube y la baja en MP3.'] },
  { n: 8, pc: ['Quitar los patrocinios de YouTube: se activa en Ajustes.'], movil: ['Quitar los patrocinios de YouTube: se activa en Ajustes.'] },
  { n: 7, pc: ['Listas: elige qué vídeos bajar, hasta 100.', 'En la búsqueda, marca varios y bájalos de golpe.'], movil: ['Listas: elige qué vídeos bajar, hasta 100.', 'En la búsqueda, marca varios y bájalos de golpe.'] },
  { n: 6, pc: ['Buscar en YouTube: escribe lo que quieras donde se pega el enlace.'], movil: ['Buscar en YouTube: escribe lo que quieras donde se pega el enlace.'] },
  { n: 5, pc: ['Si tienes Atomic Player, cada vídeo y cada MP3 tiene un botón para abrirlo ahí.'], movil: ['Si tienes Atomic Player, cada vídeo y cada MP3 tiene un botón para abrirlo ahí.'] },
  { n: 4, pc: ['Buscar actualización: en Ajustes, abajo del todo.'], movil: ['Buscar actualización: en Ajustes, abajo del todo.'] },
  { n: 3, pc: [
    'Solo un trozo: baja del 0:30 al 0:50 sin bajar el vídeo entero.',
    'Aviso de Windows al terminar, si estás en otra ventana.',
    'Copiar error: si algo falla, pega el detalle a quien te ayude.',
  ], movil: [
    'Solo un trozo: baja del 0:30 al 0:50 sin bajar el vídeo entero.',
    'Copiar error: si algo falla, pega el detalle a quien te ayude.',
  ] },
  { n: 2, pc: ['Si tienes Atomic Sub, cada vídeo tiene un botón para traducirlo con ella.'] },
  { n: 1, pc: [
    'GIF: en cada vídeo bajado, elige un trozo de hasta 15 segundos.',
    'Atajo a tu gusto: cambia Ctrl+Alt+D en Ajustes.',
    'Este mensaje: saldrá una vez cuando haya algo nuevo.',
  ] },
];
