// Supervisión Gabinete (escritorio): filas editables, cálculo en vivo, filtros por capítulo y aviso de cambios sin guardar.
(function () {
  'use strict';

  var serie = 0;

  function numero(texto) {
    var t = String(texto || '').replace(/\s/g, '');
    if (t.indexOf(',') >= 0) t = t.replace(/\./g, '').replace(',', '.');
    var n = Number(t);
    return isFinite(n) ? n : 0;
  }

  function formato(n, decimales, fijos) {
    return n.toLocaleString('es-BO', { minimumFractionDigits: fijos ? decimales : 0, maximumFractionDigits: decimales });
  }

  // Filas que se agregan y se quitan (ítems, planillas, cambios). Quitar una guardada se aplica al guardar.
  function filas(caja) {
    var lista = caja.querySelector('[data-filas-lista]');
    var plantilla = caja.querySelector('[data-filas-plantilla]');
    var eliminados = caja.querySelector('[data-filas-eliminados]');
    var agregar = caja.querySelector('[data-fila-agregar]');
    if (agregar && plantilla) {
      agregar.addEventListener('click', function () {
        var t = document.createElement('template');
        t.innerHTML = plantilla.innerHTML.replace(/__k__/g, 'n' + (serie++)).trim();
        var fila = t.content.querySelector('[data-fila]');
        // Un ítem nuevo parte con el capítulo del anterior.
        var previa = lista.querySelector('[data-fila]:last-child [name^="agrupador_"]');
        if (previa) { var nuevo = fila.querySelector('[name^="agrupador_"]'); if (nuevo) nuevo.value = previa.value; }
        lista.appendChild(fila);
        if (window.dictadoMejorar) window.dictadoMejorar(fila);
        var primero = fila.querySelector('input:not([type="hidden"]), select, textarea');
        if (primero) primero.focus();
      });
    }
    caja.addEventListener('click', async function (e) {
      var boton = e.target.closest('[data-fila-quitar]');
      if (!boton) return;
      var fila = boton.closest('[data-fila]');
      var id = fila.dataset.id;
      if (id) {
        var ok = await window.confirmarUI('Se eliminará al guardar.', { titulo: '¿Eliminar esta fila?', aceptar: 'Eliminar', tipo: 'peligro' });
        if (!ok) return;
        var oculto = document.createElement('input');
        oculto.type = 'hidden';
        oculto.name = eliminados.dataset.prefijo;
        oculto.value = id;
        eliminados.appendChild(oculto);
      }
      var form = fila.closest('form');
      fila.remove();
      if (form) form.dispatchEvent(new Event('input', { bubbles: true }));
    });
  }

  function montoDeItem(fila) {
    var celda = fila.querySelector('[data-gb-monto]');
    if (!celda) return;
    celda.textContent = formato(numero(fila.querySelector('[data-gb-cantidad]').value) * numero(fila.querySelector('[data-gb-precio]').value), 2, true);
  }

  function avanceDeFila(fila) {
    var entrada = fila.querySelector('[data-gb-semana]');
    if (!entrada) return;
    var semana = numero(entrada.value);
    var contratado = Number(fila.dataset.contratado);
    var total = Number(fila.dataset.anterior) + semana;
    fila.querySelector('[data-gb-acumulado]').textContent = formato(total, 4);
    fila.querySelector('[data-gb-saldo]').textContent = formato(contratado - total, 4);
    fila.querySelector('[data-gb-pct]').textContent = formato(contratado ? total / contratado * 100 : 0, 1, true);
    var justificacion = fila.querySelector('[data-gb-justificacion]');
    if (justificacion) justificacion.classList.toggle('hidden', !justificacion.value && !(semana < 0 || (semana && total > contratado + 1e-9)));
  }

  document.addEventListener('input', function (e) {
    var fila = e.target.closest('[data-gb-avance]');
    if (fila) avanceDeFila(fila);
    var item = e.target.closest('[data-fila]');
    if (item) montoDeItem(item);
  });

  document.addEventListener('change', function (e) {
    var filtro = e.target.closest('[data-gb-filtrar]');
    if (filtro) {
      document.querySelectorAll('[data-gb-grupo]').forEach(function (f) {
        f.classList.toggle('hidden', !!filtro.value && f.dataset.gbGrupo !== filtro.value);
      });
    }
    var todo = e.target.closest('[data-gb-marcar-grupo]');
    if (todo) {
      todo.closest('[data-gb-hito-grupo]').querySelectorAll('input[name="item"]').forEach(function (c) { c.checked = todo.checked; });
    }
  });

  // Cronograma: las fechas de la cabecera del capítulo se copian a todos sus ítems.
  document.addEventListener('click', function (e) {
    var boton = e.target.closest('[data-gb-grupo-aplicar]');
    if (!boton) return;
    var cabeza = boton.closest('[data-gb-cabeza]');
    var inicio = cabeza.querySelector('[data-gb-grupo-inicio]').value;
    var fin = cabeza.querySelector('[data-gb-grupo-fin]').value;
    if (!inicio && !fin) { window.avisar('Elige el inicio o el fin del capítulo y vuelve a aplicar.', 'info'); return; }
    var n = 0;
    document.querySelectorAll('[data-gb-grupo]').forEach(function (f) {
      if (f.dataset.gbGrupo !== cabeza.dataset.gbCabeza) return;
      if (inicio) f.querySelector('[data-gb-inicio]').value = inicio;
      if (fin) f.querySelector('[data-gb-fin]').value = fin;
      n++;
    });
    boton.closest('form').dispatchEvent(new Event('input', { bubbles: true }));
    window.avisar('Fechas copiadas a ' + n + ' ítem(s). Falta guardar el cronograma.', 'info');
  });

  // Aviso del navegador al salir con cambios sin guardar (cambiar de capítulo es cambiar de página).
  var sucio = false;
  document.querySelectorAll('form[data-gb-aviso-cambios]').forEach(function (form) {
    form.addEventListener('input', function () { sucio = true; });
    form.addEventListener('change', function () { sucio = true; });
    form.addEventListener('submit', function () { sucio = false; });
  });
  window.addEventListener('beforeunload', function (e) {
    if (sucio) { e.preventDefault(); e.returnValue = ''; }
  });

  document.querySelectorAll('[data-filas]').forEach(filas);
})();
