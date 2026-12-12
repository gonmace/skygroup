// Orden propio de los proyectos (Resumen, Proyectos, Supervisión Campo y Gabinete; el mismo en todas): se arrastra
// cada proyecto por su asa (SortableJS vendorizado; con el dedo, se mantiene presionada) o, con el teclado, con las
// flechas arriba y abajo sobre el asa. Se guarda al soltar, para la persona (POST JSON {ids}). Un proyecto puede tener
// varias filas (un servicio por fila): se mueven juntas. Delegado en `document` para sobrevivir a data-refrescar.
(function () {
  'use strict';
  var meta = document.querySelector('meta[name="csrf-token"]');
  var csrf = meta ? meta.getAttribute('content') : '';
  var cola = Promise.resolve();
  var tactil = window.matchMedia && window.matchMedia('(pointer: coarse)').matches;

  function zona() { return document.querySelector('[data-orden-resumen]'); }
  function listas(sec) { return Array.prototype.slice.call(sec.querySelectorAll('[data-orden-lista]')); }
  function pid(el) { return el.getAttribute('data-proyecto'); }
  function grupos(lista) {          // [{id, els}] en el orden en que aparecen
    var g = [], por = {};
    Array.prototype.forEach.call(lista.children, function (el) {
      var id = pid(el);
      if (id === null) return;
      if (!por[id]) { por[id] = { id: id, els: [] }; g.push(por[id]); }
      por[id].els.push(el);
    });
    return g;
  }
  function ids(lista) { return grupos(lista).map(function (x) { return parseInt(x.id, 10); }); }

  function guardar(sec, orden) {
    cola = cola.then(function () {
      return fetch(sec.getAttribute('data-url'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest' },
        body: JSON.stringify({ ids: orden })
      }).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (res) {
          if (res.ok && sec.getAttribute('data-quitar')) {   // estaba ordenada por una columna: pasa a tu orden propio
            if (window.avisar) sessionStorage.setItem('aviso-orden', '1');
            window.location.href = sec.getAttribute('data-quitar');
            return;
          }
          if (window.avisar) window.avisar(res.d.message || (res.ok ? 'Orden guardado.' : 'No se pudo guardar el orden.'),
            res.ok ? 'success' : 'error', { titulo: res.ok ? 'Orden guardado' : undefined });
        })
        .catch(function () { if (window.avisar) window.avisar('No se pudo guardar el orden. Revisa tu conexión.', 'error'); });
    });
  }

  // Deja juntas las filas de un proyecto y, si se soltó en medio de otro proyecto, lo pasa a su borde.
  function ordenar(lista, item, subio) {
    var id = pid(item);
    var prev = item.previousElementSibling, next = item.nextElementSibling;
    if (prev && next && pid(prev) === pid(next) && pid(prev) !== id) {
      var otro = grupos(lista).filter(function (x) { return x.id === pid(prev); })[0];
      if (subio) otro.els[0].before(item); else otro.els[otro.els.length - 1].after(item);
    }
    var mias = Array.prototype.filter.call(lista.children, function (el) { return pid(el) === id && el !== item; });
    var ancla = item;
    mias.forEach(function (el) { ancla.after(el); ancla = el; });
  }

  // La otra vista (tabla ↔ tarjetas) se pone en el mismo orden.
  function sincronizar(sec, origen) {
    var orden = grupos(origen).map(function (x) { return x.id; });
    listas(sec).forEach(function (lista) {
      if (lista === origen) return;
      var por = {};
      grupos(lista).forEach(function (x) { por[x.id] = x.els; });
      orden.forEach(function (id) { (por[id] || []).forEach(function (el) { lista.appendChild(el); }); });
    });
  }

  function terminado(sec, lista, item, subio) {
    ordenar(lista, item, subio);
    sincronizar(sec, lista);
    guardar(sec, ids(lista));
  }

  function preparar() {
    if (typeof Sortable === 'undefined') return;
    document.querySelectorAll('[data-orden-lista]').forEach(function (lista) {
      if (lista.__orden) return;
      var sec = lista.closest('[data-orden-resumen]');
      if (!sec || !lista.querySelector('[data-asa]')) return;
      lista.__orden = new Sortable(lista, {
        draggable: '[data-proyecto]',
        handle: '[data-asa]',
        delay: 250, delayOnTouchOnly: true, touchStartThreshold: 8,   // con el dedo: mantener presionada el asa
        animation: 150,
        ghostClass: 'orden-hueco',
        scroll: false,   // el autoscroll es propio (abajo): sigue aunque el cursor se quede quieto y llega al primero y al último
        onStart: function (ev) { window.autoscrollArrastre.iniciar(lista, ev.item, { extremos: '[data-proyecto]' }); },
        onEnd: function (ev) { window.autoscrollArrastre.detener(); if (ev.oldIndex !== ev.newIndex) terminado(sec, lista, ev.item, ev.newIndex < ev.oldIndex); }
      });
    });
  }
  document.addEventListener('DOMContentLoaded', function () {
    if (sessionStorage.getItem('aviso-orden') && window.avisar) {
      sessionStorage.removeItem('aviso-orden');
      window.avisar('Quedó tu orden de proyectos; se quitó el orden por columna.', 'success', { titulo: 'Orden guardado' });
    }
  });
  preparar();
  document.addEventListener('DOMContentLoaded', preparar);
  // Zonas que se vuelven a pintar (data-refrescar): se enlazan las listas nuevas.
  new MutationObserver(preparar).observe(document.documentElement, { childList: true, subtree: true });

  // Teclado: flechas arriba / abajo sobre el asa.
  document.addEventListener('keydown', function (e) {
    var asa = e.target.closest && e.target.closest('[data-asa]');
    if (!asa || (e.key !== 'ArrowUp' && e.key !== 'ArrowDown')) return;
    var item = asa.closest('[data-proyecto]'), lista = item && item.closest('[data-orden-lista]'), sec = zona();
    if (!lista || !sec) return;
    e.preventDefault();
    var dir = e.key === 'ArrowUp' ? -1 : 1, g = grupos(lista);
    var i = g.findIndex(function (x) { return x.id === pid(item); }), j = i + dir;
    if (j < 0 || j >= g.length) return;
    var ref = dir < 0 ? g[j].els[0] : g[j].els[g[j].els.length - 1];
    if (dir < 0) g[i].els.forEach(function (el) { ref.before(el); });
    else g[i].els.slice().reverse().forEach(function (el) { ref.after(el); });
    sincronizar(sec, lista);
    guardar(sec, ids(lista));
    asa.focus();
  });
})();
