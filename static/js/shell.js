// Confirmación como alerta tipo toast arriba a la derecha (igual que el sitio original).
// window.confirmarUI(msg, {titulo, aceptar, cancelar}) → Promise<boolean>.
// Spinner estándar: window.spinnerHTML(tam) → '<span class="loading loading-spinner loading-{tam}">' (tam: xs|sm|md|lg).
// window.btnOcupado(btn, si) pone/quita el spinner al inicio del botón y lo deshabilita; no toca su texto.
(function () {
  window.spinnerHTML = function (tam) {
    return '<span class="loading loading-spinner loading-' + (tam || 'sm') + '" aria-hidden="true"></span>';
  };
  window.btnOcupado = function (btn, si) {
    var s = btn.querySelector(':scope > [data-spinner]');
    if (si && !s) {
      s = document.createElement('span');
      s.setAttribute('data-spinner', '');
      s.className = 'loading loading-spinner loading-sm';
      s.setAttribute('aria-hidden', 'true');
      btn.insertBefore(s, btn.firstChild);
    } else if (!si && s) s.remove();
    btn.setAttribute('aria-busy', si ? 'true' : 'false');
    btn.disabled = !!si;
  };
})();

// Copiar al portapapeles: <button data-copiar="id-del-elemento"> copia su texto y se tiñe de verde un instante (CSP-safe).
document.addEventListener('click', function (e) {
  var b = e.target.closest && e.target.closest('[data-copiar]');
  var fuente = b && document.getElementById(b.getAttribute('data-copiar'));
  if (!fuente || !navigator.clipboard) return;
  navigator.clipboard.writeText(fuente.textContent.trim()).then(function () {
    // Si el botón trae [data-copiar-icono] y [data-copiar-hecho], el icono de copiar pasa a check verde 1,5 s.
    var ico = b.querySelector('[data-copiar-icono]'), hecho = b.querySelector('[data-copiar-hecho]');
    if (ico && hecho) { ico.classList.add('hidden'); hecho.classList.remove('hidden'); }
    else b.classList.add('text-success');
    setTimeout(function () {
      if (ico && hecho) { ico.classList.remove('hidden'); hecho.classList.add('hidden'); }
      else b.classList.remove('text-success');
    }, 1500);
  }, function () {
    if (window.avisar) window.avisar('El navegador no permitió copiar. Selecciona el texto y cópialo a mano.', 'error');
  });
});

(function () {
  // Aviso estándar (toast): ficha con icono + título + detalle + acción opcional + cierre con icono. Ver docs/estandar-interfaz.html.
  var TRAZOS = {
    ok: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    alerta: '<path d="M12 4 2.5 20h19z"/><path d="M12 10v4M12 17.5v.01"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.01"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    papelera: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>'
  };
  window.iconoSVG = function (nombre, cls) {
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" class="' +
      (cls || 'size-5') + '" aria-hidden="true">' + (TRAZOS[nombre] || TRAZOS.info) + '</svg>';
  };
  var TIPOS = {
    success: { icono: 'ok', ficha: 'ficha-ok', titulo: 'Listo' },
    error: { icono: 'alerta', ficha: 'ficha-error', titulo: 'No se pudo completar' },
    warning: { icono: 'alerta', ficha: 'ficha-aviso', titulo: 'Atención' },
    info: { icono: 'info', ficha: 'ficha-info', titulo: 'Información' }
  };
  function crear(tag, cls, texto) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (texto !== undefined) e.textContent = texto;
    return e;
  }
  // Construye (sin temporizador) un aviso. opciones: {titulo, accion: {texto, alClick}}.
  window.crearAviso = function (detalle, tipo, opciones) {
    opciones = opciones || {};
    var t = TIPOS[tipo] || TIPOS.info;
    tipo = TIPOS[tipo] ? tipo : 'info';
    var el = crear('div', 'aviso aviso-' + tipo);
    el.setAttribute('role', tipo === 'error' ? 'alert' : 'status');
    var ficha = crear('span', 'ficha ' + t.ficha); ficha.innerHTML = window.iconoSVG(t.icono);
    var cuerpo = crear('div', 'aviso__cuerpo');
    cuerpo.append(crear('span', 'aviso__titulo', opciones.titulo || t.titulo), crear('span', 'aviso__detalle', detalle));
    el.append(ficha, cuerpo);
    if (opciones.accion) {
      var acc = crear('button', 'btn btn-sm aviso__accion', opciones.accion.texto); acc.type = 'button';
      acc.className += tipo === 'error' ? ' btn-error' : tipo === 'warning' ? ' btn-warning' : tipo === 'info' ? ' btn-info' : ' btn-success';
      acc.addEventListener('click', function () { try { opciones.accion.alClick(); } finally { el.remove(); } });
      el.append(acc);
    }
    var x = crear('button', 'btn-icono'); x.type = 'button'; x.setAttribute('data-accion', 'cerrar-aviso'); x.setAttribute('aria-label', 'Cerrar aviso');
    x.innerHTML = window.iconoSVG('x', 'size-4'); el.append(x);
    return el;
  };

  window.confirmarUI = function (msg, op) {
    op = op || {};
    // Destructivas (eliminar, borrar, quitar) en rojo; el resto en advertencia. Se puede forzar con op.tipo.
    var peligro = (op.tipo || (/elimin|borrar|quitar|descartar|desvincular/i.test(msg) ? 'peligro' : '')) === 'peligro';
    var caja = document.getElementById('confirmaciones');
    if (!caja) {
      caja = document.createElement('div');
      caja.id = 'confirmaciones';
      caja.className = 'toast toast-top toast-end z-[9999]';
      document.body.appendChild(caja);
    }
    return new Promise(function (resolver) {
      var el = crear('div', 'aviso aviso-confirmar ' + (peligro ? 'aviso-error' : 'aviso-warning'));
      el.setAttribute('role', 'alertdialog'); el.setAttribute('aria-modal', 'true');
      var previo = document.activeElement;   // para devolverle el foco al cerrar
      var fila = crear('div', 'aviso__fila');
      var ficha = crear('span', 'ficha ' + (peligro ? 'ficha-error' : 'ficha-aviso')); ficha.innerHTML = window.iconoSVG(peligro ? 'papelera' : 'alerta');
      var cuerpo = crear('div', 'aviso__cuerpo');
      var tit = crear('span', 'aviso__titulo', op.titulo || (peligro ? 'Eliminar' : 'Confirmar')), det = crear('span', 'aviso__detalle', msg);
      var uid = 'conf-' + Date.now().toString(36) + Math.floor(Math.random() * 1e4);
      tit.id = uid + '-t'; det.id = uid + '-d';
      el.setAttribute('aria-labelledby', tit.id); el.setAttribute('aria-describedby', det.id);
      cuerpo.append(tit, det);
      fila.append(ficha, cuerpo);
      var botones = crear('div', 'aviso__botones');
      var no = crear('button', 'btn btn-sm btn-ghost', op.cancelar || 'Cancelar'); no.type = 'button';
      var si = crear('button', 'btn btn-sm ' + (peligro ? 'btn-error' : 'btn-warning'), op.aceptar || (peligro ? 'Eliminar' : 'Confirmar')); si.type = 'button';
      botones.append(no, si); el.append(fila, botones);
      function fin(ok) {
        document.removeEventListener('keydown', tecla); el.remove();
        if (previo && previo.isConnected && previo.focus) previo.focus();
        resolver(ok);
      }
      function tecla(e) { if (e.key === 'Escape') fin(false); }
      si.addEventListener('click', function () { fin(true); });
      no.addEventListener('click', function () { fin(false); });
      document.addEventListener('keydown', tecla);
      caja.appendChild(el);
      (peligro ? no : si).focus();   // en lo destructivo, Enter cancela: hay que elegir «Eliminar» a propósito
    });
  };
})();

// Comportamiento del shell (sin inline scripts: el CSP solo permite 'self').
document.addEventListener('DOMContentLoaded', function () {
  var html = document.documentElement;
  var sidebar = document.getElementById('sidebar');
  var velo = document.getElementById('sidebar-velo');

  function abrir(abierto) {
    if (!sidebar) return;
    sidebar.classList.toggle('-translate-x-full', !abierto);
    if (velo) velo.classList.toggle('hidden', !abierto);
  }

  // Menú lateral contraído (escritorio): solo iconos. Se recuerda en este navegador.
  var menuManual = false, contraerMenu = null;
  document.querySelectorAll('[data-accion="colapsar-menu"]').forEach(function (b) {
    function pintar() {
      var c = html.classList.contains('sidebar-colapsado');
      b.setAttribute('aria-pressed', c ? 'true' : 'false');
      b.setAttribute('aria-label', c ? 'Expandir el menú lateral' : 'Contraer el menú lateral');
      b.title = c ? 'Expandir el menú lateral' : 'Contraer el menú lateral';
    }
    pintar();
    b.addEventListener('click', function () {
      var c = html.classList.toggle('sidebar-colapsado');
      try { localStorage.setItem('menu-colapsado', c ? '1' : '0'); } catch (e) {}
      menuManual = true;   // la persona decidió: ya no se contrae solo en esta pantalla
      pintar();
    });
    contraerMenu = function () { html.classList.add('sidebar-colapsado'); pintar(); };   // sin guardar: solo esta pantalla
  });

  // Pantallas con una tabla ancha (`[data-menu-auto]`, p. ej. Usuarios): si no entra a lo ancho con el menú abierto, el menú se
  // contrae solo para darle sitio. No se recuerda (otra pantalla vuelve a lo que la persona eligió) y, si ella lo vuelve a
  // abrir a mano, no se vuelve a contraer.
  function menuAuto() {
    if (menuManual || html.classList.contains('sidebar-colapsado') || !contraerMenu) return;
    if (!window.matchMedia('(min-width: 768px)').matches) return;   // en el móvil el menú ya es un panel aparte
    var ancho = Array.prototype.some.call(document.querySelectorAll('[data-menu-auto]'), function (z) {
      return z.clientWidth > 0 && z.scrollWidth > z.clientWidth + 1;
    });
    if (ancho) contraerMenu();
  }
  menuAuto();
  window.addEventListener('load', menuAuto);
  window.addEventListener('resize', menuAuto);

  document.querySelectorAll('[data-accion="menu"]').forEach(function (b) {
    b.addEventListener('click', function () { abrir(sidebar.classList.contains('-translate-x-full')); });
  });
  if (velo) velo.addEventListener('click', function () { abrir(false); });
  // En el móvil el menú se cierra al tocar una entrada (al volver con «atrás» no debe quedar abierto encima).
  if (sidebar) sidebar.addEventListener('click', function (e) {
    if (e.target.closest && e.target.closest('a[href]') && window.matchMedia('(max-width: 767px)').matches) abrir(false);
  });

  // Buscador de pantallas (Ctrl/⌘ K, o el botón «Buscar» de la cabecera). Lista las mismas entradas del menú que la
  // persona ya puede ver (las manda el servidor en #paleta-datos), de todos los módulos: nada que no pueda abrir.
  (function () {
    var dlg = document.getElementById('paleta'), datos = document.getElementById('paleta-datos');
    if (!dlg || !datos || !dlg.showModal) return;
    var items = [];
    try { items = JSON.parse(datos.textContent) || []; } catch (e) { return; }
    var q = document.getElementById('paleta-q'), lista = document.getElementById('paleta-lista'), vacio = document.getElementById('paleta-vacio');
    var visibles = [], activo = 0;
    function crear(tag, cls, texto) {
      var e = document.createElement(tag); if (cls) e.className = cls; if (texto !== undefined) e.textContent = texto; return e;
    }
    function norm(t) { return String(t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }
    var indice = items.map(function (i) { return norm(i.nombre + ' ' + i.app + ' ' + i.seccion); });
    function marcar(n) {
      activo = Math.max(0, Math.min(n, visibles.length - 1));
      Array.prototype.forEach.call(lista.children, function (li, k) {
        var on = k === activo;
        li.setAttribute('aria-selected', on ? 'true' : 'false');
        li.classList.toggle('bg-base-content/10', on);
        if (on) { q.setAttribute('aria-activedescendant', li.id); li.scrollIntoView({ block: 'nearest' }); }
      });
    }
    function pintar() {
      var terminos = norm(q.value).split(/\s+/).filter(Boolean);
      visibles = items.filter(function (_, k) { return terminos.every(function (t) { return indice[k].indexOf(t) !== -1; }); }).slice(0, 50);
      lista.textContent = '';
      visibles.forEach(function (it, k) {
        var li = crear('li', 'rounded-xl', undefined); li.id = 'paleta-op-' + k; li.setAttribute('role', 'option');
        var a = crear('a', 'flex items-center justify-between gap-3 rounded-xl px-3 py-2 text-sm'); a.href = it.url;
        var izq = crear('span', 'min-w-0 truncate font-medium', it.nombre);
        var der = crear('span', 'badge badge-ghost badge-sm shrink-0', it.seccion ? it.app + ' · ' + it.seccion : it.app);
        a.append(izq, der); li.append(a); lista.append(li);
        li.addEventListener('mousemove', function () { if (activo !== k) marcar(k); });
      });
      vacio.classList.toggle('hidden', visibles.length > 0);
      marcar(0);
    }
    function abrirPaleta() { q.value = ''; pintar(); if (!dlg.open) dlg.showModal(); q.focus(); }
    q.addEventListener('input', pintar);
    q.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); marcar(activo + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); marcar(activo - 1); }
      else if (e.key === 'Enter' && visibles[activo]) { e.preventDefault(); window.location.href = visibles[activo].url; }
    });
    document.addEventListener('keydown', function (e) {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === 'k' || e.key === 'K')) {
        e.preventDefault();
        if (dlg.open) dlg.close(); else abrirPaleta();
      }
    });
    document.addEventListener('click', function (e) {
      if (e.target.closest && e.target.closest('[data-accion="paleta"]')) abrirPaleta();
    });
  })();

  function marcarTema() {
    var oscuro = html.getAttribute('data-theme') === 'dark';
    document.querySelectorAll('[data-accion="tema"]').forEach(function (b) {
      b.setAttribute('aria-pressed', oscuro ? 'true' : 'false');
    });
  }
  document.querySelectorAll('[data-accion="tema"]').forEach(function (b) {
    b.addEventListener('click', function () {
      var nuevo = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      html.setAttribute('data-theme', nuevo);
      try { localStorage.setItem('tema', nuevo); } catch (e) {}
      marcarTema();
    });
  });
  marcarTema();

  // Menús <details class="dropdown">: se cierran con Esc (devolviendo el foco al botón) y al
  // hacer clic fuera; abrir uno cierra los demás.
  var menus = function () { return document.querySelectorAll('details.dropdown[open]'); };
  document.addEventListener('click', function (e) {
    menus().forEach(function (d) { if (!d.contains(e.target)) d.removeAttribute('open'); });
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    menus().forEach(function (d) {
      d.removeAttribute('open');
      var s = d.querySelector('summary'); if (s) s.focus();
    });
    if (sidebar && !sidebar.classList.contains('-translate-x-full') && window.matchMedia('(max-width: 767px)').matches) abrir(false);
  });

  // Mensajes (toasts): se cierran solos a los 6 s (los de error, a los 12 s). El puntero o el foco encima los detienen
  // (y la barra de tiempo con ellos) y al salir siguen donde iban; siempre se pueden cerrar a mano.
  function armarAviso(el) {
    var ms = el.getAttribute('role') === 'alert' ? 12000 : 6000, resto = ms, t0 = 0, t = null;
    el.style.setProperty('--ms', ms + 'ms'); el.setAttribute('data-ms', ms);
    function seguir() { t0 = Date.now(); clearTimeout(t); t = setTimeout(function () { el.remove(); }, resto); el.classList.remove('en-pausa'); }
    function parar() { if (t === null) return; clearTimeout(t); t = null; resto = Math.max(500, resto - (Date.now() - t0)); el.classList.add('en-pausa'); }
    el.addEventListener('mouseenter', parar); el.addEventListener('mouseleave', seguir);
    el.addEventListener('focusin', parar); el.addEventListener('focusout', seguir);
    seguir();
  }
  document.querySelectorAll('[data-autocerrar]').forEach(armarAviso);

  // Aviso creado por código (acciones AJAX): mismo aspecto que los mensajes que pinta el servidor.
  // tipo: «success», «error», «warning» o «info» (la etiqueta del mensaje de Django).
  // opciones: {fijo: true} (progreso: lo cierra quien lo creó), {titulo}, {accion: {texto, alClick}}.
  window.avisar = function (texto, tipo, opciones) {
    var region = document.querySelector('.toast[aria-label="Avisos"]');
    if (!region) {
      region = document.createElement('div');
      region.className = 'toast toast-top toast-end z-50';
      region.setAttribute('role', 'region'); region.setAttribute('aria-label', 'Avisos');
      document.body.appendChild(region);
    }
    var el = window.crearAviso(texto, tipo, opciones);
    region.appendChild(el);
    if (opciones && opciones.fijo) el.classList.add('aviso-fijo'); else armarAviso(el);   // «fijo»: progreso, lo cierra quien lo creó
    return el;
  };
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-accion="cerrar-aviso"]');
    if (b) b.closest('.aviso, .alert').remove();
  });

  // Al abrir una pantalla con una fila elegida (tr[aria-current]) dentro de una tabla con scroll propio, se lleva esa fila
  // a la vista: la página se recarga al elegir y el scroll de la tabla volvería arriba, dejando la elegida fuera de pantalla.
  function verFilaElegida() {
    var fila = document.querySelector('tr[aria-current="true"]');
    var caja = fila && fila.closest('.overflow-y-auto');
    if (!caja) return;
    var f = fila.getBoundingClientRect(), c = caja.getBoundingClientRect();
    if (f.top < c.top || f.bottom > c.bottom) caja.scrollTop += (f.top - c.top) - (c.height - f.height) / 2;
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', verFilaElegida); else verFilaElegida();

  // Autoscroll al arrastrar (regla de interfaz: TODO lo que se arrastra para ordenar lo usa; ver CLAUDE.md). Mientras dura el arrastre,
  // si el cursor está cerca del borde de la caja con scroll que tiene debajo (o de la ventana) esta se desplaza sola, más rápido
  // cuanto más cerca del borde, aunque el cursor se quede quieto. Uso: `autoscrollArrastre.iniciar(lista, item, {extremos})` al empezar
  // (Sortable `onStart` o `dragstart`) y `autoscrollArrastre.detener()` al terminar. `extremos` = selector de las filas de la lista: con la
  // tabla ya en el tope y el cursor por encima de la primera fila (el encabezado fijo no es fila) el elemento pasa a ser el primero; igual abajo.
  window.autoscrollArrastre = (function () {
    var ZONA = 80, VMAX = 18, x = 0, y = 0, raf = 0, cfg = null;
    function mover(e) {
      var p = e.touches && e.touches[0] ? e.touches[0] : e;
      if (p.clientY || p.clientX) { x = p.clientX; y = p.clientY; }
    }
    function velocidad(d) { return Math.round(VMAX * Math.min(1, Math.max(0.15, (ZONA - d) / ZONA))); }
    function desplazable(el) {
      for (; el && el !== document.body && el !== document.documentElement; el = el.parentElement) {
        if (/(auto|scroll)/.test(getComputedStyle(el).overflowY) && el.scrollHeight > el.clientHeight + 1) return el;
      }
      return null;
    }
    function paso() {
      if (!cfg) return;
      var propia = desplazable(cfg.lista), rp = propia && propia.getBoundingClientRect();
      var caja = propia && y > rp.top - 40 && y < rp.bottom + 40 ? propia : desplazable(document.elementFromPoint(x, y));
      var hecho = false;
      if (caja) {
        var r = caja.getBoundingClientRect(), alto = Math.min(r.bottom, window.innerHeight), tope = Math.max(r.top, 0);
        if (y < tope + ZONA && caja.scrollTop > 0) { caja.scrollTop -= velocidad(Math.max(0, y - tope)); hecho = true; }
        else if (y > alto - ZONA && caja.scrollTop + caja.clientHeight < caja.scrollHeight - 1) { caja.scrollTop += velocidad(Math.max(0, alto - y)); hecho = true; }
        if (cfg.extremos && caja === propia) {
          var filas = Array.prototype.filter.call(cfg.lista.children, function (f) { return f.matches(cfg.extremos); });
          var primera = filas[0], ultima = filas[filas.length - 1];
          if (primera && ultima) {
            if (caja.scrollTop <= 0 && y < primera.getBoundingClientRect().top && cfg.item !== primera) cfg.lista.insertBefore(cfg.item, primera);
            else if (caja.scrollTop + caja.clientHeight >= caja.scrollHeight - 1 && y > ultima.getBoundingClientRect().bottom && cfg.item !== ultima) cfg.lista.appendChild(cfg.item);
          }
        }
      }
      if (!hecho) {   // sin caja con scroll que atender: la propia ventana
        if (y < ZONA) window.scrollBy(0, -velocidad(y));
        else if (y > window.innerHeight - ZONA) window.scrollBy(0, velocidad(window.innerHeight - y));
      }
      raf = requestAnimationFrame(paso);
    }
    return {
      iniciar: function (lista, item, opciones) {
        cfg = { lista: lista, item: item, extremos: opciones && opciones.extremos };
        ['dragover', 'drag', 'pointermove', 'touchmove'].forEach(function (t) { document.addEventListener(t, mover, true); });
        cancelAnimationFrame(raf); raf = requestAnimationFrame(paso);
      },
      detener: function () {
        cfg = null; cancelAnimationFrame(raf);
        ['dragover', 'drag', 'pointermove', 'touchmove'].forEach(function (t) { document.removeEventListener(t, mover, true); });
      }
    };
  })();

  // Filas enlazadas: <tr data-href="…"> abre su destino al hacer click en cualquier parte de la fila
  // (los enlaces, botones y campos de dentro conservan su propio comportamiento).
  document.addEventListener('click', function (e) {
    var fila = e.target.closest && e.target.closest('tr[data-href]');
    if (!fila || e.target.closest('a, button, input, select, textarea, label, summary')) return;
    if (window.getSelection && String(window.getSelection())) return;   // no robar la selección de texto
    var destino = fila.getAttribute('data-href');
    if (e.ctrlKey || e.metaKey) window.open(destino, '_blank', 'noopener');
    else if (!navegarSuave(destino)) window.location.href = destino;
  });

  // Elegir una fila que solo cambia la consulta de la misma pantalla (p. ej. el servicio elegido) no recarga la página:
  // se vuelven a pedir las zonas [data-refrescar] y se conserva el scroll de la tabla, así nada parpadea ni desaparece.
  // Devuelve false si no aplica (otra pantalla o sin zonas): quien llama navega de la forma normal.
  function navegarSuave(destino) {
    var url = new URL(destino, window.location.href);
    if (url.origin !== window.location.origin || url.pathname !== window.location.pathname) return false;
    var zonas = document.querySelectorAll('[data-refrescar]');
    if (!zonas.length || !window.fetch || !window.DOMParser) return false;
    var desplazamientos = Array.prototype.map.call(zonas, function (z) {
      return Array.prototype.map.call(z.querySelectorAll('.overflow-y-auto'), function (c) { return c.scrollTop; });
    });
    fetch(url.pathname + url.search, { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(function (r) { if (!r.ok) throw new Error('navegar'); return r.text(); })
      .then(function (html) {
        var nuevo = new DOMParser().parseFromString(html, 'text/html');
        zonas.forEach(function (z, i) {
          var otra = nuevo.querySelector('[data-refrescar="' + z.getAttribute('data-refrescar') + '"]');
          if (!otra) return;
          z.innerHTML = otra.innerHTML;
          Array.prototype.forEach.call(z.querySelectorAll('.overflow-y-auto'), function (c, j) { c.scrollTop = desplazamientos[i][j] || 0; });
        });
        history.pushState({ suave: 1 }, '', url.pathname + url.search + url.hash);
        navegoSuave = true;
        verFilaElegida();
        var ancla = url.hash && document.querySelector(url.hash);
        if (ancla) ancla.scrollIntoView({ block: 'nearest' });
      })
      .catch(function () { window.location.href = destino; });
    return true;
  }
  var navegoSuave = false;
  window.addEventListener('popstate', function () { if (navegoSuave) window.location.reload(); });


  // Formularios AJAX: <form data-ajax> se envía con fetch y la página NO se recarga (se conserva el desplazamiento).
  // El servidor responde JSON {ok, mensajes:[{texto,tipo}]}; después se vuelven a pedir las zonas marcadas con
  // [data-refrescar="<id>"] y se sustituye su contenido, restaurando su scroll. Si algo falla, se avisa y se
  // refresca igual, para que los campos vuelvan al valor real.
  function enviarForm(form) {
    if (form.hasAttribute('data-ajax') && form.requestSubmit) form.requestSubmit(); else form.submit();
  }

  // Tras refrescar, una fila recién creada (.fila-parpadeo) se lleva a la vista si no está en pantalla.
  function verFilaNueva() {
    var fila = Array.prototype.filter.call(document.querySelectorAll('.fila-parpadeo'), function (el) { return el.getClientRects().length; })[0];
    if (!fila) return;
    var r = fila.getBoundingClientRect();
    if (r.top < 0 || r.bottom > window.innerHeight) fila.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  function refrescarZonas() {
    var zonas = document.querySelectorAll('[data-refrescar]');
    if (!zonas.length) return Promise.resolve();
    return fetch(window.location.href, { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(function (r) { if (!r.ok) throw new Error('refresco'); return r.text(); })
      .then(function (html) {
        var nuevo = new DOMParser().parseFromString(html, 'text/html');
        zonas.forEach(function (z) {
          var otra = nuevo.querySelector('[data-refrescar="' + z.getAttribute('data-refrescar') + '"]');
          if (!otra) return;
          var arriba = z.scrollTop, izquierda = z.scrollLeft;
          z.innerHTML = otra.innerHTML;
          z.scrollTop = arriba; z.scrollLeft = izquierda;
        });
      });
  }

  // Fase y estado de un proyecto: al cambiar la fase se elige el estado en marcha («En curso»), y se puede cambiar
  // después. Si la fase vuelve a la que estaba guardada, vuelve también su estado.
  document.addEventListener('change', function (e) {
    var fase = e.target;
    if (!fase || !fase.matches || !fase.matches('select[data-fase-estado]') || !fase.form) return;
    var estado = fase.form.elements[fase.getAttribute('data-fase-estado')];
    if (!estado) return;
    var guardada = function (sel) {
      return Array.prototype.filter.call(sel.options, function (o) { return o.defaultSelected; })[0] || sel.options[0];
    };
    var valor = '';
    if (fase.value === guardada(fase).value) valor = guardada(estado).value;
    else if (fase.value) valor = fase.getAttribute('data-fase-en-marcha');
    if (valor && estado.value !== valor) {
      estado.value = valor;
      estado.dispatchEvent(new Event('change', { bubbles: true }));
    }
  });

  // Fecha del estado (superusuario): al cambiar el estado se muestra la de hoy, que se puede corregir; si el estado
  // vuelve al guardado, vuelve su fecha.
  document.addEventListener('change', function (e) {
    var estado = e.target;
    if (!estado || !estado.matches || !estado.matches('select[data-fecha-estado]') || !estado.form) return;
    var fecha = estado.form.elements[estado.getAttribute('data-fecha-estado')];
    if (!fecha) return;
    var guardado = Array.prototype.filter.call(estado.options, function (o) { return o.defaultSelected; })[0] || estado.options[0];
    fecha.value = estado.value === guardado.value ? fecha.defaultValue : estado.getAttribute('data-hoy');
  });

  // Campo obligatorio según otro (formulario dinámico): muestra su asterisco cuando se cumple. Valida el servidor.
  document.addEventListener('change', function (e) {
    var campo = e.target;
    if (!campo || !campo.name || !campo.form) return;
    var form = campo.form;
    Array.prototype.forEach.call(form.querySelectorAll('[data-obligatorio-si]'), function (marca) {
      var condiciones = JSON.parse(marca.getAttribute('data-obligatorio-si'));   // [[nombre, valor], …]: basta una
      marca.hidden = !condiciones.some(function (c) {
        var otro = form.elements[c[0]];                                          // select, o grupo de botones
        return !!otro && otro.value === c[1];
      });
    });
  });

  // Botón que solo se habilita si el formulario cambió: <form data-guardar-si-cambia> … <button data-si-cambia disabled>.
  // Si se vuelve al valor original, se deshabilita otra vez.
  function revisarCambios(form) {
    var cambio = Array.prototype.some.call(form.elements, function (el) {
      if (el.type === 'checkbox' || el.type === 'radio') return el.checked !== el.defaultChecked;
      if (el.tagName === 'SELECT') return Array.prototype.some.call(el.options, function (o) { return o.selected !== o.defaultSelected; });
      return el.type !== 'hidden' && 'defaultValue' in el && el.value !== el.defaultValue;
    });
    form.querySelectorAll('[data-si-cambia]').forEach(function (b) { b.disabled = !cambio; });
  }
  ['input', 'change'].forEach(function (ev) {
    document.addEventListener(ev, function (e) {
      var form = e.target && e.target.closest && e.target.closest('form[data-guardar-si-cambia]');
      if (form) revisarCambios(form);
    });
  });

  // Selectores que envían su formulario al cambiar: <select data-autoenviar-select>.
  document.addEventListener('change', function (e) {
    var sel = e.target;
    if (sel && sel.matches && sel.matches('select[data-autoenviar-select], input[data-autoenviar-select]') && sel.form) {
      // Una opción con data-confirmar pide confirmación; si se cancela, el select vuelve a su valor original.
      var op = sel.selectedOptions && sel.selectedOptions[0];
      if (op && op.dataset.confirmar) {
        window.confirmarUI(op.dataset.confirmar).then(function (ok) {
          if (ok) { enviarForm(sel.form); return; }
          for (var i = 0; i < sel.options.length; i++) sel.options[i].selected = sel.options[i].defaultSelected;
        });
        return;
      }
      enviarForm(sel.form);
    }
  });

  // Interruptores que envían su formulario: <input type="checkbox" data-autoenviar="¿Seguro?">. Se confirma y,
  // si la persona cancela, el interruptor vuelve a su posición.
  document.addEventListener('change', function (e) {
    var cb = e.target;
    if (!cb || !cb.matches || !cb.matches('input[data-autoenviar]')) return;
    var msg = cb.getAttribute('data-autoenviar');
    var form = cb.form;
    var op = { titulo: cb.getAttribute('data-confirmar-titulo'), aceptar: cb.getAttribute('data-confirmar-aceptar') };
    Promise.resolve(msg ? window.confirmarUI(msg, op) : true).then(function (ok) {
      if (!ok) { cb.checked = !cb.checked; return; }
      if (!form.hasAttribute('data-ajax')) cb.disabled = true;
      enviarForm(form);
    });
  });

  // Interruptores que se aplican al guardar el formulario pero se confirman al cambiarlos:
  // <input type="checkbox" data-confirmar-activar="…" data-confirmar-desactivar="…">. Al cancelar vuelven atrás.
  document.addEventListener('change', function (e) {
    var cb = e.target;
    if (!cb || !cb.matches || !cb.matches('input[type="checkbox"]')) return;
    var msg = cb.getAttribute(cb.checked ? 'data-confirmar-activar' : 'data-confirmar-desactivar');
    if (!msg) return;
    window.confirmarUI(msg).then(function (ok) { if (!ok) cb.checked = !cb.checked; });
  });

  // Confirmaciones declarativas: <form data-confirmar="¿Seguro?">. Por delegación, así también
  // valen para formularios insertados por AJAX (mensajes del chat, fragmentos del tablero).
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (!f || !f.matches || f.dataset.confirmado) return;
    var boton = e.submitter;
    // El mensaje puede ir en el botón que envía (`<button data-confirmar="…">`) o en el formulario.
    var origen = boton && boton.hasAttribute && boton.hasAttribute('data-confirmar') ? boton
      : (f.matches('form[data-confirmar]') ? f : null);
    if (!origen) return;
    e.preventDefault();
    window.confirmarUI(origen.getAttribute('data-confirmar'), {
      titulo: origen.getAttribute('data-confirmar-titulo') || undefined,
      aceptar: origen.getAttribute('data-confirmar-aceptar') || undefined,
      tipo: origen.getAttribute('data-confirmar-tipo') || undefined,
    }).then(function (ok) {
      if (!ok) return;
      f.dataset.confirmado = '1';
      if (f.requestSubmit) f.requestSubmit(boton || undefined); else f.submit();
      delete f.dataset.confirmado;
    });
  });

  // (El envío AJAX va DESPUÉS de las confirmaciones: así una confirmación cancelada no envía nada.)
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (e.defaultPrevented || !form || !form.matches || !form.matches('form[data-ajax]')) return;
    e.preventDefault();
    if (form.dataset.enviando) return;
    form.dataset.enviando = '1';
    var datos = e.submitter ? new FormData(form, e.submitter) : new FormData(form);   // con el botón que envió (name/value)   // ANTES de deshabilitar: un campo deshabilitado no se envía (ni el token CSRF)
    var controles = form.querySelectorAll('select, input, button');
    controles.forEach(function (c) { c.disabled = true; });
    fetch(form.action, {
      method: 'POST', body: datos, credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' },
    })
      .then(function (r) {
        return r.json().catch(function () { return null; }).then(function (d) {
          if (!r.ok && !(d && (d.mensajes || []).length)) throw new Error('Error ' + r.status);
          return d || {};
        });
      })
      .then(function (d) {
        (d.mensajes || []).forEach(function (m) { window.avisar(m.texto, m.tipo); });
        // El servidor puede indicar la pantalla que mostrará el resultado (p. ej. los reportes del servicio recién usado).
        if (d.ok && d.url) {   // conserva el resto de la consulta (orden, búsqueda) y cambia solo lo que indica el servidor
          var destino = new URL(d.url, window.location.href), actual = new URL(window.location.href);
          actual.searchParams.forEach(function (v, k) { if (!destino.searchParams.has(k) && k !== 'estado' && k !== 'desde' && k !== 'hasta' && k !== 'page') destino.searchParams.set(k, v); });
          if (destino.search !== actual.search) history.pushState(null, '', destino.pathname + destino.search + '#reportes');
        }
        if (!d.ok && !(d.mensajes || []).length) window.avisar('No se pudo guardar el cambio.', 'error');
      })
      .catch(function () { window.avisar('No se pudo guardar el cambio. Revisa tu conexión.', 'error'); })
      .then(function () { return refrescarZonas(); })
      .then(function () { verFilaNueva(); })
      .catch(function () { /* sin refresco: la persona puede recargar a mano */ })
      .then(function () {
        delete form.dataset.enviando;
        controles.forEach(function (c) { if (c.isConnected) c.disabled = false; });
      });
  });

  // Envío único: todo formulario POST normal (sin data-ajax ni target propio) pone el spinner en su botón y no se puede
  // enviar dos veces. Se desactiva con data-sin-ocupado. Va DESPUÉS de las confirmaciones y del envío AJAX: si alguien
  // canceló el envío (e.defaultPrevented) no hacemos nada. El botón se deshabilita en el turno siguiente, porque
  // deshabilitarlo antes quitaría su name/value de los datos enviados. Si la respuesta es una descarga (la página no
  // cambia), el botón se libera solo a los 10 s.
  function liberar(f, b) {
    delete f.dataset.ocupado;
    if (b && b.isConnected) window.btnOcupado(b, false);
  }
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (!f || !f.matches || !f.matches('form') || (f.method || '').toLowerCase() !== 'post') return;
    if (f.hasAttribute('data-ajax') || f.hasAttribute('data-sin-ocupado')) return;
    var b = e.submitter || f.querySelector('button[type="submit"], button:not([type]), input[type="submit"]');
    if ((f.target && f.target !== '_self') || (b && b.formTarget && b.formTarget !== '_self')) return;
    if (f.dataset.ocupado) { e.preventDefault(); return; }       // segundo envío mientras el primero sigue en curso
    if (e.defaultPrevented) return;
    f.dataset.ocupado = '1';
    var visible = b && b.tagName === 'BUTTON' ? b : null;        // <input type=submit> no admite spinner: solo se bloquea el reenvío
    setTimeout(function () { if (visible) window.btnOcupado(visible, true); }, 0);
    setTimeout(function () { liberar(f, visible); }, 10000);
  });
  window.addEventListener('pageshow', function (e) {               // volver con «atrás» no deja botones girando
    if (!e.persisted) return;
    document.querySelectorAll('form[data-ocupado]').forEach(function (f) {
      delete f.dataset.ocupado;
      f.querySelectorAll('[data-spinner]').forEach(function (s) { var bt = s.parentElement; s.remove(); bt.disabled = false; bt.setAttribute('aria-busy', 'false'); });
    });
  });

  // Edición en modal: <button data-editar-registro data-action="…" data-user="…" data-alternativa="…"> rellena y abre
  // el <dialog id="editar-registro"> compartido de la lista. [data-cerrar-dialogo] lo cierra.
  document.addEventListener('click', function (e) {
    var cerrar = e.target.closest && e.target.closest('[data-cerrar-dialogo]');
    if (cerrar) { var d = cerrar.closest('dialog'); if (d) d.close(); return; }
    var b = e.target.closest && e.target.closest('[data-editar-registro]');
    if (!b) return;
    var dlg = document.getElementById('editar-registro');
    if (!dlg) return;
    var form = dlg.querySelector('form[method="post"]');
    form.action = b.getAttribute('data-action');
    var u = form.querySelector('[name="user"]'), a = form.querySelector('[name="alternativa"]');
    if (u) u.value = b.getAttribute('data-user') || '';
    if (a) a.value = b.getAttribute('data-alternativa') || '';
    dlg.showModal();
  });

  // Abrir un <dialog> sin handlers en línea (los bloquea el CSP): <button data-abrir-modal="id-del-dialog">.
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-abrir-modal]');
    var d = b && document.getElementById(b.getAttribute('data-abrir-modal'));
    if (d && d.showModal && !d.open) d.showModal();
  });

  // <select data-motivo-si-cambia="id">: si se elige otra opción que la inicial, muestra el bloque `id` y su
  // textarea pasa a ser obligatorio; si se vuelve a la inicial, se esconde y no se envía.
  document.addEventListener('change', function (e) {
    var sel = e.target.closest && e.target.closest('select[data-motivo-si-cambia]');
    var caja = sel && document.getElementById(sel.getAttribute('data-motivo-si-cambia'));
    if (!caja) return;
    var inicial = Array.prototype.find.call(sel.options, function (o) { return o.defaultSelected; });
    var cambia = !inicial || sel.value !== inicial.value;
    var txt = caja.querySelector('textarea');
    caja.hidden = !cambia;
    if (txt) { txt.disabled = !cambia; txt.required = cambia; if (cambia) txt.focus(); }
  });

  // Un <dialog data-abrir-al-cargar> se abre al cargar la página (p. ej. un formulario en ventana que volvió con errores).
  document.querySelectorAll('dialog[data-abrir-al-cargar]').forEach(function (d) { if (d.showModal && !d.open) d.showModal(); });

  // Botones con confirmación propia: <button data-confirmar-click="¿Seguro?">.
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-confirmar-click]');
    if (!b || b.dataset.confirmado) return;
    e.preventDefault();
    window.confirmarUI(b.getAttribute('data-confirmar-click')).then(function (ok) {
      if (!ok) return;
      b.dataset.confirmado = '1';
      b.click();
      delete b.dataset.confirmado;
    });
  });
});

// Búsqueda en vivo: <input data-autobuscar="3"> envía su formulario al escribir (con pausa) cuando hay al menos N
// letras, o al vaciarlo. Tras recargar la página devuelve el foco al campo, con el cursor al final.
(function () {
  var CLAVE = 'autobuscar-foco', temporizador;
  function campo(e) { return e.target && e.target.matches && e.target.matches('input[data-autobuscar]') ? e.target : null; }
  document.addEventListener('input', function (e) {
    var c = campo(e);
    if (!c || !c.form) return;
    var minimo = parseInt(c.getAttribute('data-autobuscar'), 10) || 3;
    var largo = c.value.trim().length;
    clearTimeout(temporizador);
    if (largo !== 0 && largo < minimo) return;
    if (largo === 0 && !c.defaultValue) return;   // ya estaba vacío: nada que actualizar
    temporizador = setTimeout(function () {
      try { sessionStorage.setItem(CLAVE, c.name); } catch (_) { /* sin almacenamiento: solo se pierde el foco */ }
      c.form.submit();
    }, 400);
  });
  document.addEventListener('DOMContentLoaded', function () {
    var nombre;
    try { nombre = sessionStorage.getItem(CLAVE); sessionStorage.removeItem(CLAVE); } catch (_) { return; }
    var c = nombre && document.querySelector('input[data-autobuscar][name="' + nombre + '"]');
    if (!c) return;
    c.focus();
    c.setSelectionRange(c.value.length, c.value.length);
  });

  // Botón «Imprimir / PDF»: <button data-imprimir>. (Sin onclick inline: lo bloquea la CSP.)
  document.addEventListener('click', function (e) {
    if (e.target.closest && e.target.closest('[data-imprimir]')) window.print();
  });
})();

// Tabla larga (`.tabla-larga`): cuando su encabezado llega arriba y se queda fijo, la tarjeta recibe `data-fijo` y el
// encabezado proyecta una sombra más fuerte (CSS) para que se note que está por encima de las filas.
(function () {
  function iniciar() {
    if (!('IntersectionObserver' in window)) return;
    var obs = new IntersectionObserver(function (entradas) {
      entradas.forEach(function (en) {
        var tarjeta = en.target.parentElement;
        if (!tarjeta) return;
        // El centinela queda por encima del borde visible del contenedor de scroll → el encabezado está fijo.
        // (El borde visible es el del contenedor de scroll, no el de la ventana: basta con que haya salido por arriba.)
        var arriba = !en.isIntersecting && en.boundingClientRect.top < window.innerHeight / 2;
        tarjeta.toggleAttribute('data-fijo', arriba);
      });
    });
    document.querySelectorAll('.table-card.tabla-larga').forEach(function (tarjeta) {
      var tabla = tarjeta.querySelector('table');
      if (!tabla || tarjeta.querySelector(':scope > .fijo-centinela')) return;
      var c = document.createElement('div');
      c.className = 'fijo-centinela';
      c.setAttribute('aria-hidden', 'true');
      tarjeta.insertBefore(c, tarjeta.firstChild);
      obs.observe(c);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', iniciar); else iniciar();
})();
