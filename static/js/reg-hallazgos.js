// Widget «Hallazgos» del paso: una fila por hallazgo, con «Agregar» y quitar (se aplica al guardar).
(function () {
  'use strict';

  function iniciar(caja) {
    var ol = caja.querySelector('[data-hallazgos-filas]');
    var plantilla = caja.querySelector('[data-hallazgos-plantilla]');
    var eliminados = caja.querySelector('[data-hallazgos-eliminados]');
    var sin = caja.querySelector('[data-hallazgos-sin]');
    var serie = 0;

    // «Sin hallazgos» solo tiene sentido con la lista vacía.
    function actualizar() {
      var hay = Array.prototype.some.call(ol.querySelectorAll('[data-hallazgo]'), function (f) {
        return f.dataset.id || f.querySelector('textarea').value.trim();
      });
      sin.classList.toggle('hidden', hay);
      if (hay) sin.querySelector('input').checked = false;
    }

    caja.querySelector('[data-hallazgos-agregar]').addEventListener('click', function () {
      var t = document.createElement('template');
      t.innerHTML = plantilla.innerHTML.replace(/__k__/g, 'n' + (serie++)).trim();
      var fila = t.content.firstElementChild;
      ol.appendChild(fila);
      if (window.dictadoMejorar) window.dictadoMejorar(fila);
      fila.querySelector('textarea').focus();
    });

    ol.addEventListener('click', async function (e) {
      var boton = e.target.closest('[data-hallazgo-quitar]');
      if (!boton) return;
      var fila = boton.closest('[data-hallazgo]');
      var id = fila.dataset.id;
      if (id || fila.querySelector('textarea').value.trim()) {
        var ok = await window.confirmarUI(id ? 'Se eliminará al guardar el paso.' : 'Se descartará lo que escribiste.',
          { titulo: '¿Eliminar ' + (fila.dataset.codigo || 'esta observación') + '?', aceptar: 'Eliminar', tipo: 'peligro' });
        if (!ok) return;
      }
      if (id) {
        var oculto = document.createElement('input');
        oculto.type = 'hidden';
        oculto.name = caja.dataset.prefijo + '__eliminar';
        oculto.value = id;
        eliminados.appendChild(oculto);
      }
      fila.remove();
      actualizar();
    });

    ol.addEventListener('input', actualizar);
    actualizar();
  }

  function arrancar() { document.querySelectorAll('[data-hallazgos]').forEach(iniciar); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', arrancar);
  else arrancar();
})();
