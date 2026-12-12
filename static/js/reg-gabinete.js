// Supervisión Gabinete (escritorio): filas editables, cálculo en vivo, filtros por grupo y aviso de cambios sin guardar.
(function () {
  'use strict';

  var serie = 0;

  function numero(texto) {
    var t = String(texto || '').replace(/\s/g, '');
    if (t.indexOf(',') >= 0) t = t.replace(/\./g, '').replace(',', '.');
    var n = Number(t);
    return isFinite(n) ? n : 0;
  }

  // Monto escrito con separador de miles («1.234,56»): los puntos son de miles, nunca decimales.
  function numeroMonto(texto) {
    var n = Number(String(texto || '').replace(/\s/g, '').replace(/\./g, '').replace(',', '.'));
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
    var guardar = caja.querySelector('[data-fila-guardar]');   // solo con algo que guardar: una fila o una quitada
    function activarGuardar() {
      if (guardar) guardar.disabled = !lista.querySelector('[data-fila]') && !(eliminados && eliminados.children.length);
    }
    activarGuardar();
    if (agregar && plantilla) {
      agregar.addEventListener('click', function () {
        var t = document.createElement('template');
        t.innerHTML = plantilla.innerHTML.replace(/__k__/g, 'n' + (serie++)).trim();
        var fila = t.content.querySelector('[data-fila]');
        // Un ítem nuevo parte con el grupo del anterior; al tocar el campo se pueden elegir todos los grupos (ver más abajo).
        var previa = lista.querySelector('[data-fila]:last-child [name^="agrupador_"]');
        if (previa) { var nuevo = fila.querySelector('[name^="agrupador_"]'); if (nuevo) nuevo.value = previa.value; }
        lista.appendChild(fila);
        activarGuardar();
        fila.querySelectorAll('[data-gb-resolucion-si]').forEach(fechaResolucion);
        if (window.dictadoMejorar) window.dictadoMejorar(fila);
        var primero = fila.querySelector('input:not([type="hidden"]), select, textarea');
        if (primero) primero.focus();
      });
    }
    // El grupo de una fila NUEVA: con el valor puesto, la lista del navegador solo muestra los grupos que lo contienen (o sea,
    // el del anterior). Al entrar se vacía para ofrecer todos; si no se elige ni se escribe nada, vuelve el valor de antes.
    caja.addEventListener('focusin', function (e) {
      var g = e.target.closest('[name^="agrupador_"]');
      if (!g || g.closest('[data-fila]').dataset.id) return;
      g.dataset.previo = g.value;
      g.value = '';
    });
    caja.addEventListener('focusout', function (e) {
      var g = e.target.closest('[name^="agrupador_"]');
      if (!g || g.dataset.previo === undefined) return;
      if (!g.value.trim()) g.value = g.dataset.previo;
      delete g.dataset.previo;
    });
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
      activarGuardar();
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
    var pct = contratado ? total / contratado * 100 : 0;
    fila.querySelector('[data-gb-pct]').textContent = formato(pct, 1, true);
    var barra = fila.querySelector('.gb-barra');
    if (barra) { barra.dataset.real = pct; pintarBarra(barra); }
    fila.classList.toggle('gb-con-avance', entrada.value.trim() !== '' && semana !== 0);
    var completar = fila.querySelector('[data-gb-completar]');
    if (completar) completar.hidden = contratado - Number(fila.dataset.anterior) <= 0;
    var justificacion = fila.querySelector('[data-gb-justificacion]');
    if (justificacion) justificacion.classList.toggle('hidden', !justificacion.value && !(semana < 0 || (semana && total > contratado + 1e-9)));
  }

  function tope(n) { n = Number(n); return isFinite(n) ? Math.max(0, Math.min(100, n)) : 0; }

  // Barra real / programado: el ancho se pone desde aquí (el CSP no admite style="" en el HTML).
  function pintarBarra(barra) {
    var real = barra.querySelector('.gb-barra-real');
    var prog = barra.querySelector('.gb-barra-prog');
    if (real) real.style.width = tope(barra.dataset.real) + '%';
    if (prog && barra.dataset.prog !== '') prog.style.left = tope(barra.dataset.prog) + '%';
  }

  // Cuántos ítems llevan avance esta semana; con alguno, «No hubo avance» no tiene sentido y se apaga.
  function resumenAvance(caja) {
    var n = 0;
    caja.querySelectorAll('[data-gb-semana]').forEach(function (e) { if (e.value.trim() !== '' && numero(e.value) !== 0) n++; });
    var cifra = caja.querySelector('[data-gb-contador-n]');
    if (cifra) cifra.textContent = n;
    var sin = caja.querySelector('[data-gb-sin-avance]');
    if (sin) {
      if (n) sin.checked = false;
      sin.disabled = n > 0;
      sin.closest('label').title = n ? 'Hay ítems con avance este período' : '';
    }
  }

  // Buscar por texto y filtrar por grupo a la vez; las cabeceras de grupo sin filas visibles se ocultan.
  function filtrarAvance(caja) {
    var buscar = caja.querySelector('[data-gb-buscar]');
    var filtro = caja.querySelector('[data-gb-filtrar]');
    var texto = buscar ? buscar.value.trim().toLowerCase() : '';
    var grupo = filtro ? filtro.value : '';
    var visibles = {}, total = 0;
    caja.querySelectorAll('[data-gb-avance]').forEach(function (f) {
      var ver = (!grupo || f.dataset.gbGrupo === grupo) && (!texto || f.dataset.gbTexto.toLowerCase().indexOf(texto) >= 0);
      f.classList.toggle('hidden', !ver);
      if (ver) { visibles[f.dataset.gbGrupo] = true; total++; }
    });
    caja.querySelectorAll('[data-gb-cabeza-grupo]').forEach(function (c) { c.classList.toggle('hidden', !visibles[c.dataset.gbCabezaGrupo]); });
    var vacio = caja.querySelector('[data-gb-sin-resultados]');
    if (vacio) vacio.hidden = total > 0;
  }

  document.querySelectorAll('[data-gb-avance-caja]').forEach(function (caja) {
    caja.querySelectorAll('.gb-barra').forEach(pintarBarra);
    caja.querySelectorAll('[data-gb-avance]').forEach(function (f) {
      var e = f.querySelector('[data-gb-semana]');
      if (e) f.classList.toggle('gb-con-avance', e.value.trim() !== '' && numero(e.value) !== 0);
    });
    resumenAvance(caja);
    var buscar = caja.querySelector('[data-gb-buscar]');
    if (buscar) {
      buscar.addEventListener('input', function (e) { e.stopPropagation(); filtrarAvance(caja); });
      buscar.addEventListener('keydown', function (e) { if (e.key === 'Enter') e.preventDefault(); });
    }
    // Enter en una cantidad pasa a la del ítem visible siguiente (no envía el formulario).
    caja.addEventListener('keydown', function (e) {
      if (e.key !== 'Enter' || !e.target.matches('[data-gb-semana]')) return;
      e.preventDefault();
      var todas = Array.prototype.filter.call(caja.querySelectorAll('[data-gb-semana]'), function (x) { return x.offsetParent !== null; });
      var sig = todas[todas.indexOf(e.target) + (e.shiftKey ? -1 : 1)];
      if (sig) { sig.focus(); sig.select(); }
    });
    // «Completar el saldo»: la cantidad del período es lo que falta para llegar a lo contratado.
    caja.addEventListener('click', function (e) {
      var boton = e.target.closest('[data-gb-completar]');
      if (!boton) return;
      var fila = boton.closest('[data-gb-avance]');
      var falta = Number(fila.dataset.contratado) - Number(fila.dataset.anterior);
      if (!(falta > 0)) return;
      var entrada = fila.querySelector('[data-gb-semana]');
      entrada.value = String(Number(falta.toFixed(4)));
      entrada.dispatchEvent(new Event('input', { bubbles: true }));
      entrada.focus();
    });
  });

  document.addEventListener('input', function (e) {
    var fila = e.target.closest('[data-gb-avance]');
    if (fila) { avanceDeFila(fila); resumenAvance(fila.closest('[data-gb-avance-caja]')); }
    var item = e.target.closest('[data-fila]');
    if (item) montoDeItem(item);
  });

  document.addEventListener('change', function (e) {
    var filtro = e.target.closest('[data-gb-filtrar]');
    if (filtro) {
      var caja = filtro.closest('[data-gb-avance-caja]');
      if (caja) filtrarAvance(caja);
      else document.querySelectorAll('[data-gb-grupo]').forEach(function (f) {
        f.classList.toggle('hidden', !!filtro.value && f.dataset.gbGrupo !== filtro.value);
      });
    }
    // Cambios: la fecha de aprobación o rechazo solo se pide cuando el estado es uno de esos dos.
    var estado = e.target.closest('[data-gb-resolucion-si]');
    if (estado) fechaResolucion(estado);
    var todo = e.target.closest('[data-gb-marcar-grupo]');
    if (todo) {
      todo.closest('[data-gb-hito-grupo]').querySelectorAll('input[name="item"]').forEach(function (c) { c.checked = todo.checked; });
    }
  });

  // Hitos: el panel del nuevo hito muestra en vivo cuántos ítems, su monto (y % del total) y la fecha (el fin más
  // tardío). Sin nada marcado no se puede agregar; el nombre se sugiere si es un ítem o un solo grupo.
  var formHito = document.querySelector('[data-gb-hito-form]');
  if (formHito) {
    var dinero = function (n) {   // 1.234.567,89 (el «es» del navegador no agrupa los de 4 cifras)
      var partes = n.toFixed(2).split('.');
      return partes[0].replace(/\B(?=(\d{3})+(?!\d))/g, '.') + ',' + partes[1];
    };
    var salidaFecha = formHito.querySelector('[data-gb-hito-fecha]');
    var nombreHito = formHito.querySelector('[data-gb-hito-nombre]');
    var fechaPropia = formHito.querySelector('[data-gb-hito-fecha-propia]');
    var resumenHito = function () {
      var marcados = Array.prototype.filter.call(formHito.querySelectorAll('input[name="item"]'), function (c) { return c.checked; });
      var monto = 0, fin = '', sinFecha = 0, grupos = {};
      marcados.forEach(function (c) {
        monto += parseFloat(c.dataset.monto || '0');
        if (c.dataset.fin) { if (c.dataset.fin > fin) fin = c.dataset.fin; } else { sinFecha++; }
        grupos[c.dataset.grupo] = true;
      });
      var total = parseFloat(salidaFecha.dataset.total || '0');
      formHito.querySelector('[data-gb-hito-n]').textContent = marcados.length;
      formHito.querySelector('[data-gb-hito-monto]').textContent = dinero(monto);
      formHito.querySelector('[data-gb-hito-pct]').textContent = total && marcados.length ? '(' + (monto / total * 100).toFixed(1).replace('.', ',') + ' %)' : '';
      var texto = '—';
      if (fin) {
        var p = fin.split('-'); texto = p[2] + '/' + p[1] + '/' + p[0];
        if (fin > salidaFecha.dataset.finContrato) texto += ' · pasa del plazo';
        if (sinFecha) texto += ' · ' + sinFecha + ' sin fechas';
      } else if (marcados.length) { texto = 'Sin cronograma'; }
      if (fechaPropia && fechaPropia.value) {   // la fecha propia manda sobre la de los ítems
        var q = fechaPropia.value.split('-'); texto = q[2] + '/' + q[1] + '/' + q[0];
        if (fechaPropia.value > salidaFecha.dataset.finContrato) texto += ' · pasa del plazo';
      }
      var editando = !!formHito.querySelector('input[name="editar"]');
      var deItems = 0;   // al agregar: un hito por ítem marcado; un grupo completo, uno solo
      formHito.querySelectorAll('[data-gb-hito-grupo]').forEach(function (g) {
        var cajas = g.querySelectorAll('input[name="item"]'), n = g.querySelectorAll('input[name="item"]:checked').length;
        deItems += n && n === cajas.length && cajas[0].dataset.grupo ? 1 : n;
      });
      salidaFecha.textContent = editando ? texto : deItems;
      var unGrupo = Object.keys(grupos);
      nombreHito.placeholder = !editando ? 'p. ej. Aprobación de planos' : marcados.length === 1 ? marcados[0].dataset.nombre
        : (unGrupo.length === 1 && unGrupo[0] ? unGrupo[0] : 'p. ej. Fundaciones terminadas');
      // Lo que falte lo pide el navegador junto al campo, sin perder lo marcado. Al editar, el nombre solo puede quedar
      // vacío con un único ítem o un solo grupo; al agregar, nombre y fecha van juntos (son un hito aparte).
      var listo;
      if (editando) {
        nombreHito.required = !(marcados.length === 1 || (unGrupo.length === 1 && unGrupo[0]));
        listo = marcados.length || fechaPropia.value;
      } else {
        var conNombre = !!nombreHito.value.trim(), conFecha = !!fechaPropia.value;
        nombreHito.required = conFecha;
        fechaPropia.required = conNombre;
        var total_hitos = deItems + (conNombre || conFecha ? 1 : 0);
        formHito.querySelector('[data-gb-hito-texto]').textContent = total_hitos > 1 ? 'Agregar ' + total_hitos + ' hitos' : 'Agregar hito';
        listo = total_hitos;
      }
      formHito.querySelector('[data-gb-hito-agregar]').disabled = !listo;
      formHito.querySelectorAll('[data-gb-hito-grupo]').forEach(function (g) {   // casilla del grupo: todo, nada o parcial
        var cajas = g.querySelectorAll('input[name="item"]'), n = 0;
        cajas.forEach(function (c) { if (c.checked) n++; });
        var todo = g.querySelector('[data-gb-marcar-grupo]');
        todo.checked = n === cajas.length; todo.indeterminate = n > 0 && n < cajas.length;
      });
    };
    // Después del manejador que marca el grupo entero (va en document, burbujea después).
    formHito.addEventListener('change', function () { setTimeout(resumenHito, 0); });
    formHito.addEventListener('input', function () { setTimeout(resumenHito, 0); });
    resumenHito();
  }

  // Estado general: si la persona elige uno distinto del que indica el análisis, aparece el campo para justificarlo.
  document.addEventListener('change', function (e) {
    var grupo = e.target.closest && e.target.closest('[data-gb-estado]');
    if (!grupo) return;
    var motivo = document.querySelector('[data-gb-estado-motivo]');
    if (motivo) motivo.hidden = e.target.value === grupo.dataset.sugerido;
  });

  // Hitos: «Con ítems de la planilla» / «Con fecha propia» cambia sin recargar. Los dos formularios ya están en la
  // página: se muestra uno y se oculta el otro (lo marcado no se pierde); la URL queda con ?tipo= por si se recarga.
  document.addEventListener('click', function (e) {
    var enlace = e.target.closest('[data-gb-tipos] [data-gb-tipo]');
    if (!enlace || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    var tipo = enlace.dataset.gbTipo;
    enlace.parentNode.querySelectorAll('[data-gb-tipo]').forEach(function (a) {
      if (a === enlace) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    document.querySelectorAll('[data-gb-tipo-panel]').forEach(function (p) { p.hidden = p.dataset.gbTipoPanel !== tipo; });
    var url = new URL(location.href); url.searchParams.set('tipo', tipo);
    history.replaceState(null, '', url);
    var primero = document.querySelector('[data-gb-tipo-panel="' + tipo + '"] input:not([type=hidden]):not([type=checkbox])');
    if (primero && tipo === 'contrato') primero.focus();
  });

  // Hitos: eliminar sin recargar. Confirma (rojo), borra por AJAX, quita la fila y repinta desde la página las zonas
  // que dependen de los hitos (resumen, tabla, «Un hito por grupo» y el color de la pestaña del paso).
  document.addEventListener('submit', function (e) {
    var form = e.target.closest('form[data-gb-hito-eliminar]');
    if (!form) return;
    e.preventDefault();
    window.confirmarUI(form.dataset.gbHitoEliminar, { titulo: 'Eliminar hito', aceptar: 'Eliminar', tipo: 'peligro' }).then(function (si) {
      if (!si) return;
      var boton = form.querySelector('button'); boton.disabled = true;
      fetch(form.action, { method: 'POST', body: new FormData(form), credentials: 'same-origin',
                           headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok && d.ok, d: d }; }); })
        .then(function (res) {
          if (!res.ok) { boton.disabled = false; window.avisar(res.d.message || 'No se pudo eliminar el hito. Vuelve a intentarlo.', 'error'); return; }
          var fila = form.closest('tr'); if (fila) fila.remove();
          window.avisar(res.d.message, 'success');
          return fetch(window.location.href, { credentials: 'same-origin' }).then(function (r) { return r.text(); }).then(function (html) {
            var nueva = new DOMParser().parseFromString(html, 'text/html');
            document.querySelectorAll('[data-gb-zona]').forEach(function (zona) {
              var reemplazo = nueva.querySelector('[data-gb-zona="' + zona.dataset.gbZona + '"]');
              if (reemplazo) zona.replaceWith(reemplazo);
            });
          });
        })
        .catch(function () { form.querySelector('button').disabled = false; window.avisar('No se pudo eliminar el hito: revisa la conexión.', 'error'); });
    });
  });

  // Cronograma: las fechas de la cabecera del grupo se copian a todos sus ítems.
  document.addEventListener('click', function (e) {
    var boton = e.target.closest('[data-gb-grupo-aplicar]');
    if (!boton) return;
    var cabeza = boton.closest('[data-gb-cabeza]');
    var inicio = cabeza.querySelector('[data-gb-grupo-inicio]').value;
    var fin = cabeza.querySelector('[data-gb-grupo-fin]').value;
    if (!inicio && !fin) { window.avisar('Elige el inicio o el fin del grupo y vuelve a aplicar.', 'info'); return; }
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

  // Cronograma: las fechas de la fila del servicio se copian a todos los ítems.
  document.addEventListener('click', function (e) {
    var boton = e.target.closest('[data-gb-servicio-aplicar]');
    if (!boton) return;
    var cabeza = boton.closest('[data-gb-cabeza-servicio]');
    var inicio = cabeza.querySelector('[data-gb-servicio-inicio]').value;
    var fin = cabeza.querySelector('[data-gb-servicio-fin]').value;
    if (!inicio && !fin) { window.avisar('Elige el inicio o el fin del servicio y vuelve a aplicar.', 'info'); return; }
    var n = 0;
    document.querySelectorAll('[data-gb-grupo]').forEach(function (f) {
      if (inicio) f.querySelector('[data-gb-inicio]').value = inicio;
      if (fin) f.querySelector('[data-gb-fin]').value = fin;
      n++;
    });
    boton.closest('form').dispatchEvent(new Event('input', { bubbles: true }));
    window.avisar('Fechas copiadas a ' + n + ' ítem(s). Falta guardar el cronograma.', 'info');
  });

  // Aviso del navegador al salir con cambios sin guardar (cambiar de capítulo es cambiar de página).
  // Mientras haya cambios sin guardar, la barra de acciones lo dice.
  var sucio = false;
  document.querySelectorAll('form[data-gb-aviso-cambios]').forEach(function (form) {
    var marca = form.querySelector('[data-gb-sin-guardar]');
    function ensuciar(e) {
      if (e.target.matches && (e.target.matches('[data-gb-filtrar], [data-gb-buscar], [data-gb-anexo-subir], [data-autoenviar], [data-gb-excel-avance]') || e.target.closest('[data-gb-cierre]'))) return;   // buscar no es editar; subir ya guarda
      sucio = true;
      if (marca) marca.hidden = false;
    }
    form.addEventListener('input', ensuciar);
    form.addEventListener('change', ensuciar);
    form.addEventListener('submit', function () { sucio = false; });
  });

  // Con cambios sin guardar, ir a otra pestaña o enviar otro formulario de la página (Importar, Copiar de APU) pregunta
  // con la confirmación propia, no con el diálogo del navegador, y dice qué se pierde.
  function descartar() {
    return window.confirmarUI('Los cambios que escribiste en esta página no se guardaron y se perderán.', {
      titulo: '¿Salir sin guardar?', aceptar: 'Descartar cambios', tipo: 'peligro',
    }).then(function (ok) { if (ok) sucio = false; return ok; });
  }
  document.addEventListener('click', function (e) {
    if (!sucio || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    var a = e.target.closest && e.target.closest('a[href]');
    if (!a || (a.target && a.target !== '_self') || a.hasAttribute('download')) return;
    var url = new URL(a.href, location.href);
    if (url.origin !== location.origin || (url.pathname === location.pathname && url.hash)) return;
    if (/\/reportes\/fotos\/\d+\/imagen\/$/.test(url.pathname)) return;   // miniatura de un anexo: abre el visor (modal), no sale de la página
    e.preventDefault();
    descartar().then(function (ok) { if (ok) location.href = a.href; });
  }, true);
  // Un interruptor que envía su formulario (Emitir) usa `form.submit()`, que no dispara `submit`: se pregunta antes.
  document.addEventListener('change', function (e) {
    var cb = e.target;
    if (!sucio || !cb.matches || !cb.matches('input[data-autoenviar]')) return;
    e.stopImmediatePropagation();
    descartar().then(function (ok) {
      if (ok) cb.dispatchEvent(new Event('change', { bubbles: true })); else cb.checked = !cb.checked;
    });
  }, true);
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (!sucio || !f.matches || f.matches('form[data-gb-aviso-cambios]') || (f.method || '').toLowerCase() !== 'post') return;
    e.preventDefault();
    e.stopImmediatePropagation();
    var boton = e.submitter;
    descartar().then(function (ok) { if (ok) { if (f.requestSubmit) f.requestSubmit(boton || undefined); else f.submit(); } });
  }, true);

  // Cambios: la fecha de aprobación o rechazo solo se pide cuando el estado elegido es uno de esos dos.
  function fechaResolucion(grupo) {
    var fila = grupo.closest('[data-fila]'), caja = fila && fila.querySelector('[data-gb-resolucion]');
    var marcado = grupo.querySelector('input:checked');
    if (caja) caja.hidden = !marcado || ['aprobada', 'rechazada'].indexOf(marcado.value) < 0;
    // Comentario: solo cuando el estado difiere del guardado (un cambio nuevo no lo necesita).
    var motivo = fila && fila.querySelector('[data-gb-motivo]');
    if (motivo) motivo.hidden = !marcado || marcado.value === grupo.dataset.gbEstadoInicial;
  }
  document.querySelectorAll('[data-gb-resolucion-si]').forEach(fechaResolucion);
  window.addEventListener('beforeunload', function (e) {
    if (sucio) { e.preventDefault(); e.returnValue = ''; }
  });

  document.querySelectorAll('[data-filas]').forEach(filas);
})();

// Anexos: «Agregar imágenes» sube al elegir (sin recargar: lo marcado en el formulario no se pierde) y «quitar» elimina la
// imagen propia al instante. Las fotos de campo solo se marcan o desmarcan con el formulario.
(function () {
  'use strict';
  function aviso(texto, tipo) { if (window.avisar) window.avisar(texto, tipo); }
  function csrf(el) {
    var f = el.closest('form'), c = f && f.querySelector('input[name="csrfmiddlewaretoken"]');
    return c ? c.value : '';
  }
  function json(r) { return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok && d.ok !== false, d: d }; }); }

  // Tras subir o quitar una imagen (ya guardado en el servidor) cambian el estado del capítulo y si se puede emitir: se
  // vuelven a pedir solo esas partes, sin recargar (no se pierde lo marcado o escrito sin guardar).
  function refrescarEstado() {
    fetch(location.href, { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.text() : Promise.reject(); })
      .then(function (html) {
        var nueva = new DOMParser().parseFromString(html, 'text/html');
        document.querySelectorAll('[data-gb-parte]').forEach(function (parte) {
          var otra = nueva.querySelector('[data-gb-parte="' + parte.dataset.gbParte + '"]');
          if (otra) parte.innerHTML = otra.innerHTML;
        });
      })
      .catch(function () { aviso('La imagen se guardó, pero no se pudo actualizar el estado: recarga la página.', 'warning'); });
  }

  document.addEventListener('change', function (e) {
    var entrada = e.target.closest && e.target.closest('input[data-gb-anexo-subir]');
    if (!entrada || !entrada.files.length) return;
    var caja = entrada.closest('[data-gb-anexo]'), lista = caja.querySelector('[data-gb-anexo-lista]');
    var plantilla = caja.querySelector('[data-gb-anexo-plantilla]');
    var datos = new FormData();
    Array.prototype.forEach.call(entrada.files, function (f) { datos.append('imagenes', f); });
    datos.append('csrfmiddlewaretoken', csrf(entrada));
    var espera = window.avisar ? window.avisar('Subiendo imágenes…', 'info', { fijo: true, titulo: 'Anexos' }) : null;
    caja.classList.add('opacity-60', 'pointer-events-none');
    fetch(entrada.dataset.url, { method: 'POST', body: datos, headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(json).then(function (res) {
        if (!res.ok) throw new Error(res.d.message || 'No se pudieron subir las imágenes.');
        (res.d.fotos || []).forEach(function (f) {
          lista.insertAdjacentHTML('beforeend', plantilla.innerHTML.replace(/__id__/g, f.id)
            .replace(/__miniatura__/g, f.miniatura).replace(/__imagen__/g, f.imagen));
        });
        aviso(res.d.message, 'success');
        refrescarEstado();
      }).catch(function (err) { aviso(err.message || 'No se pudieron subir las imágenes.', 'error'); })
      .then(function () {
        if (espera) espera.remove();
        entrada.value = '';
        caja.classList.remove('opacity-60', 'pointer-events-none');
      });
  });

  document.addEventListener('click', async function (e) {
    var boton = e.target.closest && e.target.closest('[data-gb-anexo-quitar]');
    if (!boton) return;
    var item = boton.closest('[data-gb-anexo-id]'), caja = boton.closest('[data-gb-anexo]');
    var ok = await window.confirmarUI('La imagen se elimina del anexo y del sistema.', { titulo: '¿Quitar esta imagen?', aceptar: 'Quitar', tipo: 'peligro' });
    if (!ok) return;
    var datos = new FormData();
    datos.append('csrfmiddlewaretoken', csrf(boton));
    fetch(caja.dataset.urlQuitar.replace('/0/quitar/', '/' + item.dataset.gbAnexoId + '/quitar/'),
          { method: 'POST', body: datos, headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(json).then(function (res) {
        if (!res.ok) throw new Error(res.d.message || 'No se pudo quitar la imagen.');
        item.remove();
        aviso(res.d.message, 'success');
        refrescarEstado();
      }).catch(function (err) { aviso(err.message || 'No se pudo quitar la imagen.', 'error'); });
  });
  // Cambios y reclamos: tabla opcional de ítems afectados (filas, autocompletar desde la línea base y totales).
  function montoDeFilaCambio(fila) {
    var valor = numero(fila.querySelector('[data-sub-cant]').value) * numeroMonto(fila.querySelector('[data-sub-pu]').value);
    fila.querySelector('[data-sub-monto]').textContent = formato(valor, 2, true);
    return valor;
  }

  function totalDeCambio(caja) {
    var total = 0;
    caja.querySelectorAll('[data-sub-fila]').forEach(function (f) { total += montoDeFilaCambio(f); });
    var celda = caja.querySelector('[data-sub-total]');
    if (celda) { celda.textContent = formato(total, 2, true); celda.dataset.valor = total; }
  }

  document.querySelectorAll('[data-sub]').forEach(totalDeCambio);

  document.addEventListener('click', function (e) {
    var agregar = e.target.closest && e.target.closest('[data-sub-agregar]');
    var quitar = e.target.closest && e.target.closest('[data-sub-quitar]');
    if (agregar) {
      var caja = agregar.closest('[data-sub]');
      var t = document.createElement('template');
      t.innerHTML = caja.querySelector('[data-sub-plantilla]').innerHTML.trim();
      var fila = t.content.querySelector('[data-sub-fila]');
      caja.querySelector('[data-sub-lista]').appendChild(fila);
      var primero = fila.querySelector('select, input');
      if (primero) primero.focus();
    } else if (quitar) {
      var cajaQ = quitar.closest('[data-sub]'), form = quitar.closest('form');
      quitar.closest('[data-sub-fila]').remove();
      totalDeCambio(cajaQ);
      if (form) form.dispatchEvent(new Event('input', { bubbles: true }));
    }
  });

  document.addEventListener('change', function (e) {
    var existente = e.target.closest && e.target.closest('[data-sub-existente]');
    var fila = e.target.closest && e.target.closest('[data-sub-fila]');
    if (!fila) return;
    if (existente) {
      var op = existente.selectedOptions[0], nueva = fila.querySelector('[data-sub-nueva]');
      var d = op && op.value ? op.dataset : { cod: '', desc: '', und: '', pu: '' };
      fila.querySelector('[data-sub-cod]').value = d.cod || '';
      fila.querySelector('[data-sub-desc]').value = d.desc || '';
      fila.querySelector('[data-sub-und]').value = d.und || '';
      fila.querySelector('[data-sub-pu]').value = d.pu ? formato(Number(d.pu) || 0, 2, true) : '';
      nueva.hidden = !!(op && op.value);
    }
    totalDeCambio(fila.closest('[data-sub]'));
  });

  document.addEventListener('input', function (e) {
    var fila = e.target.closest && e.target.closest('[data-sub-fila]');
    if (fila) totalDeCambio(fila.closest('[data-sub]'));
  });
  // Impacto en el plazo: los días solo se piden si la casilla está marcada.
  document.addEventListener('change', function (e) {
    if (!e.target.matches || !e.target.matches('[data-impacto-plazo]')) return;
    var caja = e.target.closest('[data-fila]').querySelector('[data-dias-caja]');
    caja.hidden = !e.target.checked;
    if (e.target.checked) caja.querySelector('input').focus();
  });
  // Calidad: cerrar una observación de campo con argumento e imágenes (o reabrirla). El toast se guarda para después de recargar.
  function avisarTrasRecargar(texto, tipo) {
    try { sessionStorage.setItem('gb-aviso', JSON.stringify({ texto: texto, tipo: tipo })); } catch (e) {}
    location.reload();
  }
  document.addEventListener('DOMContentLoaded', function () {
    try {
      var guardado = JSON.parse(sessionStorage.getItem('gb-aviso') || 'null');
      if (guardado) { sessionStorage.removeItem('gb-aviso'); aviso(guardado.texto, guardado.tipo); }
    } catch (e) {}
  });

  document.addEventListener('change', function (e) {
    var interruptor = e.target.closest && e.target.closest('[data-gb-cierre-sin-imagenes]');
    if (!interruptor) return;
    var caja = interruptor.closest('[data-gb-cierre-imagenes-caja]');
    caja.querySelector('[data-gb-cierre-imagenes]').hidden = interruptor.checked;
    caja.querySelector('[data-gb-cierre-sin-aviso]').hidden = !interruptor.checked;
  });

  // Calidad: un solo panel por observación con dos modos (Comentar / Cerrar).
  document.addEventListener('change', function (e) {
    var modo = e.target.closest && e.target.closest('[data-gb-obs-modo]');
    if (!modo) return;
    var panel = modo.closest('[data-gb-obs-panel]');
    panel.querySelectorAll('[data-gb-obs-seccion]').forEach(function (sec) { sec.hidden = sec.dataset.gbObsSeccion !== modo.value; });
    var texto = panel.querySelector('[data-gb-obs-seccion="' + modo.value + '"] textarea');
    if (texto) texto.focus();
  });

  // Calidad: comentar una observación sin cerrarla (la deja atendida en este reporte).
  document.addEventListener('click', async function (e) {
    var t = e.target.closest && e.target.closest('[data-gb-obs-abrir], [data-gb-obs-cancelar], [data-gb-coment-enviar], [data-gb-coment-quitar]');
    if (!t) return;
    if (t.matches('[data-gb-obs-abrir]')) {
      var fila = t.closest('tr').nextElementSibling;
      while (fila && !fila.matches('[data-gb-obs-panel]')) fila = fila.nextElementSibling;
      if (fila) { fila.hidden = !fila.hidden; if (!fila.hidden) { var visible = fila.querySelector('[data-gb-obs-seccion]:not([hidden]) textarea'); if (visible) visible.focus(); } }
    } else if (t.matches('[data-gb-obs-cancelar]')) {
      t.closest('[data-gb-obs-panel]').hidden = true;
    } else if (t.matches('[data-gb-coment-enviar]')) {
      var caja = t.closest('[data-gb-coment]');
      var texto = caja.querySelector('[data-gb-coment-texto]').value.trim();
      if (texto.length < 10) { aviso('Escribe el comentario (mínimo 10 caracteres): cómo va la observación, qué se hizo o qué falta.', 'warning'); return; }
      var datos = new FormData();
      datos.append('texto', texto);
      datos.append('csrfmiddlewaretoken', csrf(t));
      t.disabled = true;
      fetch(caja.dataset.url, { method: 'POST', body: datos, headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        .then(json).then(function (res) {
          if (!res.ok) throw new Error(res.d.message || 'No se pudo guardar el comentario.');
          avisarTrasRecargar(res.d.message, 'success');
        }).catch(function (err) { t.disabled = false; aviso(err.message || 'No se pudo guardar el comentario.', 'error'); });
    } else if (t.matches('[data-gb-coment-quitar]')) {
      var ok = await window.confirmarUI('Se quita el comentario de ' + t.dataset.codigo + ' en este reporte.', { titulo: '¿Quitar el comentario?', aceptar: 'Quitar', tipo: 'peligro' });
      if (!ok) return;
      var d2 = new FormData();
      d2.append('csrfmiddlewaretoken', csrf(t));
      fetch(t.dataset.url, { method: 'POST', body: d2, headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        .then(json).then(function (res) {
          if (!res.ok) throw new Error(res.d.message || 'No se pudo quitar el comentario.');
          avisarTrasRecargar(res.d.message, 'success');
        }).catch(function (err) { aviso(err.message || 'No se pudo quitar el comentario.', 'error'); });
    }
  });

  document.addEventListener('click', async function (e) {
    var enviar = e.target.closest && e.target.closest('[data-gb-cierre-enviar]');
    var reabrir = e.target.closest && e.target.closest('[data-gb-reabrir]');
    if (enviar) {
      var caja = enviar.closest('[data-gb-cierre]');
      var texto = caja.querySelector('[data-gb-cierre-argumento]').value.trim();
      var archivos = caja.querySelector('[data-gb-cierre-imagenes]').files;
      if (texto.length < 20) { aviso('Escribe el argumento del cierre (mínimo 20 caracteres): qué se verificó y por qué se cierra.', 'warning'); return; }
      var sinImagenes = caja.querySelector('[data-gb-cierre-sin-imagenes]').checked;
      // Al editar un cierre cuentan también las imágenes que ya tiene y no se marcan para quitar.
      var editar = caja.hasAttribute('data-gb-cierre-editar');
      var quitar = Array.prototype.map.call(caja.querySelectorAll('[data-gb-cierre-quitar]:checked'), function (c) { return c.value; });
      var quedan = caja.querySelectorAll('[data-gb-cierre-quitar]').length - quitar.length;
      if (!archivos.length && !quedan && !sinImagenes) { aviso('Adjunta al menos una imagen que respalde el cierre, o activa «Sin imágenes».', 'warning'); return; }
      var ok = editar
        ? (!(quitar.length || (sinImagenes && quedan)) || await window.confirmarUI('Las imágenes quitadas del cierre de ' + caja.dataset.codigo + ' se eliminan del sistema.', { titulo: '¿Guardar los cambios?', aceptar: 'Guardar', tipo: 'peligro' }))
        : await window.confirmarUI('Se cierra ' + caja.dataset.codigo + (sinImagenes ? ' solo con este argumento, sin imágenes.' : ' con este argumento y estas imágenes.'), { titulo: '¿Cerrar la observación?', aceptar: 'Cerrar' });
      if (!ok) return;
      var datos = new FormData();
      datos.append('argumento', texto);
      quitar.forEach(function (id) { datos.append('quitar', id); });
      if (sinImagenes) datos.append('sin_imagenes', '1');
      else Array.prototype.forEach.call(archivos, function (f) { datos.append('imagenes', f); });
      datos.append('csrfmiddlewaretoken', csrf(enviar));
      var espera = window.avisar ? window.avisar(editar ? 'Guardando el cierre…' : 'Cerrando la observación…', 'info', { fijo: true, titulo: 'Calidad' }) : null;
      enviar.disabled = true;
      fetch(caja.dataset.url, { method: 'POST', body: datos, headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        .then(json).then(function (res) {
          if (!res.ok) throw new Error(res.d.message || 'No se pudo cerrar la observación.');
          avisarTrasRecargar(res.d.message, 'success');
        }).catch(function (err) {
          if (espera) espera.remove();
          enviar.disabled = false;
          aviso(err.message || 'No se pudo cerrar la observación.', 'error');
        });
    } else if (reabrir) {
      var seguro = await window.confirmarUI(reabrir.dataset.codigo + ' vuelve a quedar abierta y se borran su argumento e imágenes de cierre.', { titulo: '¿Eliminar el cierre?', aceptar: 'Eliminar', tipo: 'peligro' });
      if (!seguro) return;
      var d2 = new FormData();
      d2.append('csrfmiddlewaretoken', csrf(reabrir));
      fetch(reabrir.dataset.url, { method: 'POST', body: d2, headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        .then(json).then(function (res) {
          if (!res.ok) throw new Error(res.d.message || 'No se pudo eliminar el cierre.');
          avisarTrasRecargar(res.d.message, 'success');
        }).catch(function (err) { aviso(err.message || 'No se pudo eliminar el cierre.', 'error'); });
    }
  });
})();

// Avance físico desde Excel: el servidor empareja por código y devuelve las cantidades; aquí solo se rellenan las
// casillas (no se guarda nada: la persona revisa y guarda el capítulo).
(function () {
  'use strict';
  function aviso(texto, tipo) { if (window.avisar) window.avisar(texto, tipo); }
  document.addEventListener('change', function (e) {
    var entrada = e.target.closest && e.target.closest('input[data-gb-excel-avance]');
    if (!entrada || !entrada.files.length) return;
    var caja = entrada.closest('[data-gb-avance-caja]'), form = entrada.closest('form');
    var datos = new FormData();
    datos.append('archivo', entrada.files[0]);
    datos.append('csrfmiddlewaretoken', form.querySelector('input[name="csrfmiddlewaretoken"]').value);
    fetch(entrada.getAttribute('data-gb-excel-avance'), { method: 'POST', body: datos, credentials: 'same-origin',
                                                           headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(function (r) {
        return r.json().then(function (d) { return { ok: r.ok && d.ok, d: d }; },
                             function () { return { ok: false, d: { message: 'El servidor no pudo leer el Excel (error ' + r.status + ').' } }; });
      }, function () { return { ok: false, d: { message: 'No se pudo enviar el archivo. Revisa tu conexión.' } }; })
      .then(function (res) {
        if (!res.ok) { aviso(res.d.message || 'No se pudo cargar el Excel.', 'error'); return; }
        var sin = caja.querySelector('[data-gb-sin-avance]');
        if (sin) sin.checked = false;
        var puestos = 0;
        Object.keys(res.d.valores).forEach(function (id) {
          var casilla = caja.querySelector('input[name$="__q_' + id + '"]');
          if (!casilla) return;
          casilla.value = res.d.valores[id];
          casilla.dispatchEvent(new Event('input', { bubbles: true }));
          puestos++;
        });
        if (puestos) aviso(puestos + ' ítem(s) cargados desde el Excel. Revísalos y guarda el capítulo.', 'success');
        var faltan = Object.keys(res.d.valores).length - puestos;
        if (faltan) aviso(faltan + ' ítem(s) del Excel no tienen casilla en esta pantalla: recarga la página.', 'warning');
        (res.d.avisos || []).forEach(function (t) { aviso(t, 'warning'); });
      })
      .then(function () { entrada.value = ''; });
  });
})();
