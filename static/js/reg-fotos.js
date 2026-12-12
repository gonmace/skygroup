// Galería de fotos de un reporte (módulo Reportes). CSP-safe: sin inline. Sube al elegir (cámara o galería) y reordena
// arrastrando (SortableJS vendorizado) guardando el orden por fetch; el CSRF viene de <meta name="csrf-token">.

// «Capturar Imágenes» / «Elegir de la galería»: al elegir el archivo se envía el formulario. Solo viaja el input usado.
document.addEventListener('change', function (e) {
  var input = e.target;
  if (!input || !input.matches || !input.matches('input[data-fotos-auto]') || !input.files || !input.files.length) return;
  var form = input.form;
  if (!form) return;
  Array.prototype.forEach.call(form.querySelectorAll('input[data-fotos-auto]'), function (otro) {
    if (otro !== input) otro.value = '';
  });
  form.style.opacity = '.6';           // evita un segundo toque mientras sube
  form.style.pointerEvents = 'none';
  if (form.requestSubmit) form.requestSubmit(); else form.submit();
});

// Descripción de cada foto: se guarda sola al cambiar el campo (o con Enter), sin recargar la página.
(function () {
  'use strict';
  var aviso = null;
  function guardar(form) {
    var campo = form.elements.descripcion;
    if (campo.value === campo.defaultValue) return;
    var enviado = campo.value;
    fetch(form.action, {
      method: 'POST', body: new FormData(form), keepalive: true,       // termina aunque se cambie de pantalla
      headers: { 'X-Requested-With': 'XMLHttpRequest' }
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok && d.ok !== false && d.success !== false, d: d }; });
    }).then(function (res) {
      if (!res.ok) throw new Error(res.d.message || '');
      campo.defaultValue = enviado;
      if (!window.avisar) return;
      if (aviso) aviso.remove();
      aviso = window.avisar(res.d.message || 'Descripción guardada.', 'success');
    }).catch(function (e) {
      if (window.avisar) window.avisar((e && e.message) || 'No se pudo guardar la descripción. Vuelve a intentarlo.', 'error',
        { accion: { texto: 'Reintentar', alClick: function () { guardar(form); } } });
    });
  }
  document.addEventListener('change', function (e) {
    var form = e.target && e.target.closest && e.target.closest('form[data-foto-descripcion]');
    if (form) guardar(form);
  });
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (!form.matches || !form.matches('form[data-foto-descripcion]')) return;
    e.preventDefault();
    guardar(form);
    form.elements.descripcion.blur();                                   // en el celular, cierra el teclado
  });
})();

// Interruptor «aceptar imágenes sin fecha ni ubicación» (solo administradores): se recuerda mientras dure la pestaña,
// porque la página se recarga tras cada subida.
document.addEventListener('DOMContentLoaded', function () {
  var tg = document.querySelector('[data-sin-metadatos]');
  if (!tg) return;
  var clave = 'sin-metadatos:' + location.pathname;
  try { tg.checked = sessionStorage.getItem(clave) === '1'; } catch (e) {}
  tg.addEventListener('change', function () {
    try { sessionStorage.setItem(clave, tg.checked ? '1' : '0'); } catch (e) {}
  });
});

(function () {
  'use strict';
  var grid = document.querySelector('[data-fotos-grid]');
  if (!grid || grid.getAttribute('data-puede-escribir') !== '1') return;
  var meta = document.querySelector('meta[name="csrf-token"]');
  var csrf = meta ? meta.getAttribute('content') : '';

  function fichas() { return Array.prototype.slice.call(grid.querySelectorAll('[data-foto-id]')); }
  function orden() { return fichas().map(function (el) { return parseInt(el.getAttribute('data-foto-id'), 10); }); }

  // Números y flechas siguen al orden en pantalla.
  function renumerar() {
    var todas = fichas();
    todas.forEach(function (el, i) {
      var n = el.querySelector('[data-foto-numero]');
      if (n) { n.textContent = i + 1; n.setAttribute('aria-label', 'Posición ' + (i + 1)); }
      el.querySelectorAll('[data-foto-mover]').forEach(function (b) {
        var destino = i + parseInt(b.getAttribute('data-foto-mover'), 10);
        b.disabled = destino < 0 || destino >= todas.length;
      });
    });
  }

  // Los guardados van en fila: así el servidor termina con el último orden aunque se mueva varias veces seguidas.
  var cola = Promise.resolve(), aviso = null;
  function fallo() {
    if (window.avisar) window.avisar('No se pudo guardar el orden. Recarga la página para ver el que quedó.', 'error',
      { accion: { texto: 'Recargar', alClick: function () { window.location.reload(); } } });
    else window.location.reload();
  }
  function guardar(movida) {
    renumerar();
    var posicion = fichas().indexOf(movida) + 1, nuevo = orden();
    cola = cola.then(function () {
      return fetch(grid.getAttribute('data-orden-url'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest' },
        body: JSON.stringify({ order: nuevo })
      }).then(function (r) {
        if (!r.ok) { fallo(); return; }
        if (!window.avisar) return;
        if (aviso) aviso.remove();          // un solo aviso aunque se mueva varias veces
        aviso = window.avisar('La foto quedó en el lugar ' + posicion + '.', 'success', { titulo: 'Orden guardado' });
      }).catch(fallo);
    });
  }

  grid.addEventListener('click', function (e) {
    var boton = e.target.closest && e.target.closest('[data-foto-mover]');
    if (!boton || boton.disabled) return;
    var ficha = boton.closest('[data-foto-id]'), todas = fichas();
    var otra = todas[todas.indexOf(ficha) + parseInt(boton.getAttribute('data-foto-mover'), 10)];
    if (!otra) return;
    grid.insertBefore(ficha, boton.getAttribute('data-foto-mover') === '-1' ? otra : otra.nextSibling);
    guardar(ficha);
    (boton.disabled ? ficha.querySelector('[data-foto-mover]:not([disabled])') : boton).focus();
  });

  if (typeof Sortable === 'undefined') return;
  // Con el dedo, como en la galería del teléfono: se mantiene presionada la foto y se mueve. Deslizar sin esperar
  // desplaza la página y un toque la abre. Con ratón se arrastra al instante.
  var sostenida = false, soltada = 0;   // foto «levantada» con el dedo y momento en que se soltó
  var tactil = window.matchMedia('(pointer: coarse)').matches;
  if (tactil) {
    // Ya levantada, mover el dedo no desplaza la página.
    grid.addEventListener('touchmove', function (e) { if (sostenida && e.cancelable) e.preventDefault(); }, { passive: false });
    // Android: mantener presionado no debe abrir el menú de la imagen.
    grid.addEventListener('contextmenu', function (e) { if (e.target.closest('[data-foto-asa]')) e.preventDefault(); });
    // Levantar y soltar sin mover no cuenta como toque: no abre la foto.
    grid.addEventListener('click', function (e) {
      if (Date.now() - soltada < 350 && e.target.closest('[data-foto-asa]')) { e.preventDefault(); e.stopPropagation(); }
    }, true);
  }
  new Sortable(grid, {
    draggable: '[data-foto-id]',
    handle: '[data-foto-asa]',
    delay: 250,
    delayOnTouchOnly: true,
    touchStartThreshold: 8,             // el dedo puede temblar un poco durante la espera; más que eso es deslizar
    animation: 180,
    forceFallback: true,                // mismo arrastre en todos los navegadores (sin el «fantasma» nativo de la imagen)
    fallbackTolerance: 6,               // un clic sin mover sigue abriendo la foto
    ghostClass: 'foto-hueco',
    scroll: false,                      // el autoscroll es el compartido de shell.js (autoscrollArrastre)
    onStart: function (ev) { window.autoscrollArrastre.iniciar(grid, ev.item); },
    chosenClass: 'foto-elegida',
    onChoose: function () {             // en táctil llega al cumplirse la espera
      if (!tactil) return;
      sostenida = true;
      if (navigator.vibrate) navigator.vibrate(15);
    },
    onUnchoose: function () {
      if (sostenida) soltada = Date.now();
      sostenida = false;
    },
    onEnd: function (ev) { window.autoscrollArrastre.detener(); if (ev.oldIndex !== ev.newIndex) guardar(ev.item); }
  });
})();
