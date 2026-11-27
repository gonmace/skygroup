// Widget «Lista» de los pasos: filas (numeradas o no) con subir / bajar / quitar y «Agregar».
(function () {
  'use strict';

  function iniciar(caja) {
    var ol = caja.querySelector('[data-reg-lista-filas]');
    var agregar = caja.querySelector('[data-reg-lista-agregar]');
    if (!ol || !agregar) return;
    var plantilla = caja.querySelector('[data-reg-lista-plantilla]');
    var max = parseInt(caja.dataset.max, 10) || 200;

    function filas() { return ol.querySelectorAll('[data-reg-lista-fila]'); }
    // El campo crece con el texto (respaldo para navegadores sin `field-sizing: content`).
    var crece = window.CSS && CSS.supports('field-sizing', 'content');
    function ajustar(t) {
      if (crece || !t.offsetParent) return;
      t.style.height = 'auto';
      t.style.height = t.scrollHeight + 'px';
    }
    function ajustarTodos() { ol.querySelectorAll('textarea').forEach(ajustar); }
    function actualizar() {
      var todas = filas();
      todas.forEach(function (f, i) {
        var num = f.querySelector('[data-reg-lista-num]');
        if (num) num.textContent = i + 1;
        f.querySelector('[data-reg-lista-subir]').disabled = i === 0;
        f.querySelector('[data-reg-lista-bajar]').disabled = i === todas.length - 1;
      });
      agregar.disabled = todas.length >= max;
    }

    // La fila nueva sale de la plantilla limpia: clonar una existente copiaría el micrófono del dictado sin su función.
    function agregarDespues(fila) {
      if (filas().length >= max) return;
      var nueva = plantilla.content.firstElementChild.cloneNode(true);
      ol.insertBefore(nueva, fila ? fila.nextElementSibling : null);
      actualizar();
      // El dictado envuelve el campo al detectar la fila (mover el nodo le quita el foco): hacerlo antes de enfocar.
      if (window.dictadoMejorar) window.dictadoMejorar(nueva);
      nueva.querySelector('textarea').focus();
    }

    agregar.addEventListener('click', function () { agregarDespues(null); });

    ol.addEventListener('click', function (e) {
      var b = e.target.closest('button');
      if (!b) return;
      var fila = b.closest('[data-reg-lista-fila]');
      if (b.hasAttribute('data-reg-lista-quitar')) {
        if (filas().length > 1) fila.remove(); else { var t = fila.querySelector('textarea'); t.value = ''; ajustar(t); }
      } else if (b.hasAttribute('data-reg-lista-subir') && fila.previousElementSibling) {
        ol.insertBefore(fila, fila.previousElementSibling);
      } else if (b.hasAttribute('data-reg-lista-bajar') && fila.nextElementSibling) {
        ol.insertBefore(fila.nextElementSibling, fila);
      }
      actualizar();
    });

    // Cada fila es un elemento: Enter no hace salto de línea, abre la siguiente (salvo en la lista de textos).
    var multilinea = caja.hasAttribute('data-multilinea');
    ol.addEventListener('keydown', function (e) {
      if (!multilinea && e.key === 'Enter' && !e.isComposing && e.target.matches('textarea')) {
        e.preventDefault();
        agregarDespues(e.target.closest('[data-reg-lista-fila]'));
      }
    });
    ol.addEventListener('input', function (e) { ajustar(e.target); });
    window.addEventListener('resize', ajustarTodos);
    // Al entrar o salir de un campo cambian los botones (y con ellos el ancho del texto): recalcular el alto.
    ['focusin', 'focusout'].forEach(function (ev) {
      ol.addEventListener(ev, function () { requestAnimationFrame(ajustarTodos); });
    });
    actualizar();
    ajustarTodos();
  }

  function arrancar() { document.querySelectorAll('[data-reg-lista]').forEach(iniciar); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', arrancar);
  else arrancar();
})();
