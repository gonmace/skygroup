// Visor de fotos de Reportes: al tocar una miniatura (enlace a /reportes/fotos/<id>/imagen/) se abre en un modal
// que ocupa casi toda la pantalla, en vez de otra pestaña. Cierra con el botón de cerrar, clic fuera, Esc; ←/→ navegan entre las fotos.
// Zoom: botones + / −, rueda del ratón, doble clic (alterna 1× y 2,5×), pellizco en el celular; con zoom se arrastra para
// mover la imagen. Teclas: + − acercan o alejan, 0 vuelve a ajustar.
// CSP-safe: sin estilos ni scripts en línea; las medidas y la transformación se ponen por CSSOM (element.style).
(function () {
  'use strict';
  var RUTA = /\/reportes\/fotos\/\d+\/imagen\/$/;
  var MIN = 1, MAX = 6, PASO = 1.4, DOBLE = 2.5;
  var dlg, caja, img, indicador, enlaces = [], idx = 0;
  var escala = 1, x = 0, y = 0;
  var punteros = {}, arrastre = null, pellizco = null;

  function svg(trazo, cls) {   // icono estándar (trazo 1,8, sin relleno)
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" class="' + cls + '" aria-hidden="true">' + trazo + '</svg>';
  }

  function boton(v, etiqueta, icono, cls) {
    return '<button type="button" data-v="' + v + '" aria-label="' + etiqueta + '" title="' + etiqueta + '" class="btn btn-circle btn-sm ' + (cls || '') + '">' + icono + '</button>';
  }

  function crear() {
    dlg = document.createElement('dialog');
    dlg.className = 'm-auto max-h-none max-w-none overflow-visible bg-transparent p-0 backdrop:bg-black/80';
    dlg.setAttribute('aria-label', 'Imagen');
    dlg.innerHTML =
      '<div data-v="caja" class="relative flex items-center justify-center overflow-hidden rounded-lg">' +
      '<img alt="" class="rounded-lg object-contain shadow-2xl select-none" draggable="false">' +
      '<div class="absolute right-2 top-2 flex items-center gap-2">' +
      '<span data-v="indicador" class="badge badge-neutral tabular-nums" aria-live="polite"></span>' +
      boton('menos', 'Alejar (−)', svg('<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5M8 11h6"/>', 'size-4')) +
      boton('mas', 'Acercar (+)', svg('<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5M8 11h6M11 8v6"/>', 'size-4')) +
      boton('ajustar', 'Ajustar a la pantalla (0)', svg('<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>', 'size-4')) +
      boton('cerrar', 'Cerrar', svg('<path d="M6 6l12 12M18 6 6 18"/>', 'size-4')) +
      '</div>' +
      boton('ant', 'Anterior', svg('<path d="m15 5-7 7 7 7"/>', 'size-5'), 'btn-md absolute left-2 top-1/2 -translate-y-1/2') +
      boton('sig', 'Siguiente', svg('<path d="m9 5 7 7-7 7"/>', 'size-5'), 'btn-md absolute right-2 top-1/2 -translate-y-1/2') +
      '</div>';
    caja = dlg.firstChild;
    img = dlg.querySelector('img');
    indicador = dlg.querySelector('[data-v=indicador]');
    caja.style.width = '96vw';
    caja.style.height = '94vh';
    img.style.maxWidth = '100%';
    img.style.maxHeight = '100%';
    img.style.touchAction = 'none';
    img.style.transformOrigin = 'center center';

    dlg.addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('[data-v]');
      var v = b && b.getAttribute('data-v');
      if (v === 'ant') mover(-1);
      else if (v === 'sig') mover(1);
      else if (v === 'mas') zoom(escala * PASO);
      else if (v === 'menos') zoom(escala / PASO);
      else if (v === 'ajustar') ajustar();
      else if (v === 'cerrar' || e.target === dlg || e.target === caja) dlg.close();
    });
    dlg.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft') mover(-1);
      else if (e.key === 'ArrowRight') mover(1);
      else if (e.key === '+' || e.key === '=') zoom(escala * PASO);
      else if (e.key === '-') zoom(escala / PASO);
      else if (e.key === '0') ajustar();
    });
    dlg.addEventListener('close', function () { img.removeAttribute('src'); punteros = {}; arrastre = pellizco = null; });

    // Rueda: acerca o aleja.
    caja.addEventListener('wheel', function (e) {
      e.preventDefault();
      zoom(escala * (e.deltaY < 0 ? 1.15 : 1 / 1.15));
    }, { passive: false });
    // Doble clic: alterna entre ajustado y acercado.
    img.addEventListener('dblclick', function (e) {
      e.preventDefault();
      if (escala > 1.05) ajustar(); else zoom(DOBLE);
    });
    // Arrastrar (con zoom) y pellizcar (dos dedos).
    img.addEventListener('pointerdown', function (e) {
      img.setPointerCapture(e.pointerId);
      punteros[e.pointerId] = { x: e.clientX, y: e.clientY };
      var ids = Object.keys(punteros);
      if (ids.length === 2) {
        pellizco = { d: distancia(punteros[ids[0]], punteros[ids[1]]), escala: escala };
        arrastre = null;
      } else if (ids.length === 1 && escala > 1) {
        arrastre = { x: e.clientX - x, y: e.clientY - y };
        img.style.cursor = 'grabbing';
      }
    });
    img.addEventListener('pointermove', function (e) {
      if (!punteros[e.pointerId]) return;
      punteros[e.pointerId] = { x: e.clientX, y: e.clientY };
      var ids = Object.keys(punteros);
      if (pellizco && ids.length === 2) {
        zoom(pellizco.escala * distancia(punteros[ids[0]], punteros[ids[1]]) / pellizco.d);
      } else if (arrastre) {
        x = e.clientX - arrastre.x;
        y = e.clientY - arrastre.y;
        aplicar();
      }
    });
    function soltar(e) {
      delete punteros[e.pointerId];
      pellizco = null;
      if (!Object.keys(punteros).length) { arrastre = null; img.style.cursor = escala > 1 ? 'grab' : ''; }
    }
    img.addEventListener('pointerup', soltar);
    img.addEventListener('pointercancel', soltar);
    document.body.appendChild(dlg);
  }

  function distancia(a, b) { return Math.hypot(a.x - b.x, a.y - b.y) || 1; }

  // Mantiene la imagen dentro de lo visible: con zoom solo se puede mover lo que sobra del borde.
  function limitar() {
    var mx = Math.max(0, (img.clientWidth * escala - caja.clientWidth) / 2);
    var my = Math.max(0, (img.clientHeight * escala - caja.clientHeight) / 2);
    x = Math.min(mx, Math.max(-mx, x));
    y = Math.min(my, Math.max(-my, y));
  }

  function aplicar() {
    limitar();
    img.style.transform = 'translate(' + x + 'px,' + y + 'px) scale(' + escala + ')';
    img.style.cursor = escala > 1 ? 'grab' : '';
    indicador.textContent = Math.round(escala * 100) + ' %';
    indicador.hidden = escala <= 1.001;
  }

  function zoom(nueva) {
    escala = Math.min(MAX, Math.max(MIN, nueva));
    if (escala === MIN) { x = 0; y = 0; }
    aplicar();
  }

  function ajustar() { escala = 1; x = 0; y = 0; aplicar(); }

  function mostrar() {
    var a = enlaces[idx];
    var mini = a.querySelector('img');
    img.alt = mini ? mini.alt : '';
    img.src = a.href;
    ajustar();
    var multiple = enlaces.length > 1;
    dlg.querySelector('[data-v=ant]').hidden = !multiple;
    dlg.querySelector('[data-v=sig]').hidden = !multiple;
  }

  function mover(d) {
    idx = (idx + d + enlaces.length) % enlaces.length;
    mostrar();
  }

  document.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey) return;
    var a = e.target.closest && e.target.closest('a[href]');
    if (!a || !RUTA.test(a.pathname) || typeof HTMLDialogElement === 'undefined') return;
    e.preventDefault();
    if (!dlg) crear();
    // Navegación: las fotos de la misma página (sin repetir la misma imagen).
    var vistos = {};
    enlaces = Array.prototype.filter.call(document.querySelectorAll('a[href]'), function (x) {
      if (!RUTA.test(x.pathname) || vistos[x.pathname]) return false;
      vistos[x.pathname] = 1; return true;
    });
    idx = Math.max(0, enlaces.findIndex(function (x) { return x.pathname === a.pathname; }));
    if (!enlaces.length) enlaces = [a];
    mostrar();
    dlg.showModal();
  });
})();
