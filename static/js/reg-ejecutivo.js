// Reporte ejecutivo: el selector se envía al cambiar un desplegable (el servicio y el reporte dependen del proyecto, así que
// al cambiar el proyecto se vacían los hijos). En «Completar», PDF y PowerPoint solo valen con lo guardado: al editar algo sin
// guardar se bloquean otra vez y el aviso lo dice.
(function () {
  // Registro fotográfico: las fotos de Gabinete vienen marcadas; se pueden quitar/poner y subir imágenes propias (AJAX).
  var raiz = document.querySelector('[data-re-fotos]');
  function csrf() { var i = document.querySelector('[data-re-form] input[name=csrfmiddlewaretoken]'); return i ? i.value : ''; }
  function mostrar(msg, tipo) { if (window.avisar) window.avisar(msg, tipo || 'info', { titulo: 'Registro fotográfico' }); }
  function pintarMarca(tarjeta, casilla) {
    var on = casilla.checked, marca = tarjeta.querySelector('[data-marca]');
    tarjeta.classList.toggle('opacity-50', !on);
    marca.className = 'absolute left-2 top-2 flex size-6 items-center justify-center rounded-full border text-sm font-bold shadow ' +
      (on ? 'border-success bg-success text-white' : 'border-base-content/30 bg-base-100 text-transparent');
  }
  function orden() {   // numera las tarjetas y deja el orden actual en el campo oculto
    if (!raiz) return;
    var ids = [];
    raiz.querySelectorAll('[data-re-foto]').forEach(function (t, i) { t.querySelector('[data-nro]').textContent = i + 1; ids.push(t.getAttribute('data-re-foto')); });
    raiz.querySelector('[data-re-orden]').value = ids.join(',');
  }
  function cambioOrden() {
    orden();
    var fo = document.querySelector('[data-re-form]'); if (fo) fo.dispatchEvent(new Event('input', { bubbles: true }));
  }
  function cuenta() {
    if (!raiz) return;
    orden();
    var todas = raiz.querySelectorAll('[data-re-foto] input[type=checkbox]'), on = raiz.querySelectorAll('[data-re-foto] input[type=checkbox]:checked');
    raiz.querySelector('[data-re-fotos-cuenta]').textContent = on.length + ' de ' + todas.length + ' en el documento';
    raiz.querySelector('[data-re-fotos-vacio]').classList.toggle('hidden', todas.length > 0);
  }
  function tarjeta(f) {
    var t = document.createElement('div');
    t.className = 'relative overflow-hidden rounded-xl border border-base-content/15 bg-base-100 transition';
    t.setAttribute('data-re-foto', f.id); t.draggable = true;
    var marco = document.createElement('label');
    marco.className = 'relative block cursor-pointer';
    var cb = document.createElement('input');
    cb.type = 'checkbox'; cb.name = 'foto_incluida'; cb.value = f.id; cb.checked = !!f.incluida; cb.className = 'sr-only';
    cb.setAttribute('aria-label', 'Incluir esta foto en el documento');
    var img = document.createElement('img');
    img.src = f.miniatura; img.alt = f.leyenda || 'Foto'; img.loading = 'lazy'; img.className = 'aspect-[4/3] w-full object-cover';
    var marca = document.createElement('span');
    marca.setAttribute('data-marca', ''); marca.textContent = '\u2713';
    var nro = document.createElement('span');
    nro.setAttribute('data-nro', ''); nro.className = 'absolute bottom-2 left-2 rounded-full bg-base-100/90 px-2 text-xs font-bold shadow';
    marco.appendChild(cb); marco.appendChild(img); marco.appendChild(marca); marco.appendChild(nro); t.appendChild(marco);
    [['atras', '\u2190', 'Mover antes', 'right-2'], ['adelante', '\u2192', 'Mover después', 'right-2']].forEach(function (d, k) {
      var m = document.createElement('button');
      m.type = 'button'; m.setAttribute('data-re-mover', d[0]); m.title = d[2]; m.setAttribute('aria-label', d[2]);
      m.className = 'absolute bottom-2 flex size-6 items-center justify-center rounded-full bg-base-100/90 text-sm shadow ' + (k ? 'right-2' : 'right-9');
      m.textContent = d[1]; t.appendChild(m);
    });
    var pie = document.createElement('div');
    pie.className = 'p-2 text-xs';
    if (f.propia) {
      var inp = document.createElement('input');
      inp.type = 'text'; inp.name = 'pie_' + f.id; inp.value = f.leyenda || ''; inp.maxLength = 128; inp.placeholder = 'Leyenda de la imagen';
      inp.className = 'input input-sm w-full'; inp.setAttribute('aria-label', 'Leyenda');
      pie.appendChild(inp);
      var x = document.createElement('button');
      x.type = 'button'; x.setAttribute('data-re-foto-quitar', f.id); x.title = 'Eliminar esta imagen'; x.setAttribute('aria-label', 'Eliminar esta imagen');
      x.className = 'absolute right-2 top-2 flex size-6 items-center justify-center rounded-full bg-base-100 text-error shadow';
      x.textContent = '\u00d7'; t.appendChild(x);
    } else {
      pie.className += ' text-base-content/70';
      pie.textContent = [f.servicio, f.leyenda].filter(Boolean).join(' · ') || 'Foto de Gabinete';
    }
    t.appendChild(pie);
    pintarMarca(t, cb);
    return t;
  }
  if (raiz) {
    var lista = raiz.querySelector('[data-re-fotos-lista]');
    JSON.parse(document.getElementById('re-galeria').textContent).forEach(function (f) { lista.appendChild(tarjeta(f)); });
    cuenta();
    var arrastrada = null;
    lista.addEventListener('dragstart', function (e) {
      var t = e.target.closest && e.target.closest('[data-re-foto]');
      if (!t) return;
      arrastrada = t; t.classList.add('opacity-40');
      window.autoscrollArrastre.iniciar(lista, t);
      e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', t.getAttribute('data-re-foto'));
    });
    lista.addEventListener('dragover', function (e) {
      if (!arrastrada) return;
      e.preventDefault();
      var sobre = e.target.closest && e.target.closest('[data-re-foto]');
      if (!sobre || sobre === arrastrada) return;
      var r = sobre.getBoundingClientRect(), antes = e.clientX < r.left + r.width / 2;
      lista.insertBefore(arrastrada, antes ? sobre : sobre.nextSibling);
    });
    lista.addEventListener('drop', function (e) { if (arrastrada) e.preventDefault(); });
    lista.addEventListener('dragend', function () { window.autoscrollArrastre.detener(); if (!arrastrada) return; arrastrada.classList.remove('opacity-40'); arrastrada = null; cambioOrden(); });
    raiz.addEventListener('click', function (e) {
      var m = e.target.closest && e.target.closest('[data-re-mover]');
      if (!m) return;
      var t = m.closest('[data-re-foto]');
      if (m.getAttribute('data-re-mover') === 'atras' && t.previousElementSibling) lista.insertBefore(t, t.previousElementSibling);
      else if (m.getAttribute('data-re-mover') === 'adelante' && t.nextElementSibling) lista.insertBefore(t.nextElementSibling, t);
      else return;
      cambioOrden(); m.focus();
    });
    raiz.addEventListener('change', function (e) {
      var cb = e.target.closest && e.target.closest('[data-re-foto] input[type=checkbox]');
      if (cb) { pintarMarca(cb.closest('[data-re-foto]'), cb); cuenta(); }
    });
    raiz.addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('[data-re-foto-quitar]');
      if (!b) return;
      var id = b.getAttribute('data-re-foto-quitar');
      var ok = window.confirmarUI ? window.confirmarUI('¿Eliminar esta imagen del reporte ejecutivo?', { titulo: 'Eliminar imagen', aceptar: 'Eliminar', tipo: 'peligro' }) : Promise.resolve(true);
      ok.then(function (si) {
        if (!si) return;
        var d = new FormData(); d.append('csrfmiddlewaretoken', csrf());
        fetch(raiz.getAttribute('data-url-quitar').replace(/\/0\/quitar\/$/, '/' + id + '/quitar/'), { method: 'POST', body: d, headers: { 'X-Requested-With': 'XMLHttpRequest' } })
          .then(function (r) { return r.json(); })
          .then(function (j) {
            if (j.ok) { var t = b.closest('[data-re-foto]'); t.remove(); cuenta(); mostrar(j.message, 'success'); var fq = document.querySelector('[data-re-form]'); if (fq) fq.dispatchEvent(new Event('input', { bubbles: true })); }
            else mostrar(j.message, 'error');
          }).catch(function () { mostrar('No se pudo eliminar la imagen.', 'error'); });
      });
    });
    raiz.querySelector('[data-re-fotos-subir]').addEventListener('change', function (e) {
      var entrada = e.target;
      if (!entrada.files.length) return;
      var d = new FormData(); d.append('csrfmiddlewaretoken', csrf());
      Array.prototype.forEach.call(entrada.files, function (a) { d.append('imagenes', a); });
      var espera = window.avisar ? window.avisar('Subiendo imágenes…', 'info', { fijo: true, titulo: 'Registro fotográfico' }) : null;
      fetch(raiz.getAttribute('data-url-subir'), { method: 'POST', body: d, headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        .then(function (r) { return r.json(); })
        .then(function (j) {
          if (espera) espera.remove();
          if (j.ok) { j.fotos.forEach(function (f) { raiz.querySelector('[data-re-fotos-lista]').appendChild(tarjeta(f)); }); cuenta(); mostrar(j.message, 'success');
            var form = document.querySelector('[data-re-form]'); if (form) form.dispatchEvent(new Event('input', { bubbles: true })); }
          else mostrar(j.message, 'error');
        }).catch(function () { if (espera) espera.remove(); mostrar('No se pudo subir las imágenes.', 'error'); })
        .then(function () { entrada.value = ''; });
    });
  }
  // Un nombre sugerido (especialista) se pone en su campo con un clic; el campo sigue admitiendo cualquier texto.
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-re-poner]');
    if (!b) return;
    var campo = document.getElementById(b.getAttribute('data-re-destino'));
    if (!campo) return;
    campo.value = b.getAttribute('data-re-poner');
    campo.dispatchEvent(new Event('input', { bubbles: true }));
    campo.focus();
  });
  // Patrocinadores: varios, como fichas con una «x» para quitarlos; el campo oculto guarda los nombres separados por coma.
  function nombres(c) { return c.querySelector('input[type=hidden]').value.split(',').map(function (n) { return n.trim(); }).filter(Boolean); }
  function pintar(c, lista) {
    c.querySelector('input[type=hidden]').value = lista.join(', ');
    var cont = c.querySelector('[data-re-elegidos]');
    cont.textContent = '';
    lista.forEach(function (n) {
      var f = document.createElement('span');
      f.className = 'badge badge-info badge-soft gap-1 pr-1';
      f.appendChild(document.createTextNode(n));
      var x = document.createElement('button');
      x.type = 'button'; x.className = 'btn btn-ghost btn-circle btn-xs size-5 min-h-0'; x.setAttribute('data-re-quitar', n);
      x.title = 'Quitar a ' + n; x.setAttribute('aria-label', 'Quitar a ' + n); x.textContent = '\u00d7';
      f.appendChild(x); cont.appendChild(f);
    });
    c.querySelectorAll('[data-re-agregar]').forEach(function (b) { b.hidden = lista.indexOf(b.getAttribute('data-re-agregar')) >= 0; });
  }
  function cambiar(c, fn) {
    var l = nombres(c); fn(l); pintar(c, l);
    c.querySelector('input[type=hidden]').dispatchEvent(new Event('input', { bubbles: true }));
  }
  document.querySelectorAll('[data-re-chips]').forEach(function (c) { pintar(c, nombres(c)); });
  document.addEventListener('click', function (e) {
    var t = e.target.closest && e.target.closest('[data-re-agregar],[data-re-quitar]');
    var c = t && t.closest('[data-re-chips]');
    if (!c) return;
    if (t.hasAttribute('data-re-quitar')) { var q = t.getAttribute('data-re-quitar'); cambiar(c, function (l) { l.splice(l.indexOf(q), 1); }); }
    else { var a = t.getAttribute('data-re-agregar'); cambiar(c, function (l) { if (l.indexOf(a) < 0) l.push(a); }); }
  });
  function agregarEscrito(inp) {
    var c = inp.closest('[data-re-chips]'), v = inp.value.replace(/,/g, ' ').trim();
    if (c && v) { cambiar(c, function (l) { if (l.indexOf(v) < 0) l.push(v); }); }
    inp.value = '';
  }
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && e.target.matches && e.target.matches('[data-re-nuevo]')) { e.preventDefault(); agregarEscrito(e.target); }
  });
  document.addEventListener('focusout', function (e) { if (e.target.matches && e.target.matches('[data-re-nuevo]')) agregarEscrito(e.target); });
  document.addEventListener('change', function (e) {
    var sel = e.target.closest && e.target.closest('select[data-autoenviar]');
    if (!sel || !sel.form) return;
    var f = sel.form;
    if (sel.name === 'proyecto') { ['servicio', 'informe'].forEach(function (n) { if (f.elements[n]) f.elements[n].disabled = true; }); }
    else if (sel.name === 'servicio' && f.elements.informe) { f.elements.informe.disabled = true; }
    f.submit();
  });
  // Bloqueo de las descargas mientras haya cambios sin guardar (y clics inertes en un enlace deshabilitado).
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('[data-re-descarga][aria-disabled="true"]');
    if (a) e.preventDefault();
  });
  function marcarCambios() {
    document.querySelectorAll('[data-re-descarga]').forEach(function (a) {
      a.classList.add('btn-disabled'); a.setAttribute('aria-disabled', 'true'); a.tabIndex = -1;
      var sobre = a.closest('[data-re-envoltorio]');
      if (sobre) sobre.title = 'Guarda los cambios para habilitar la descarga en ' + a.textContent.trim();
    });
    var estado = document.querySelector('[data-re-estado]');
    if (estado) {
      estado.className = 'badge badge-sm badge-warning badge-soft ml-1';
      estado.textContent = 'Cambios sin guardar: guarda para habilitar el PDF y el PowerPoint';
    }
  }
  document.addEventListener('input', function (e) { if (e.target.closest && e.target.closest('[data-re-form]')) marcarCambios(); });
  document.addEventListener('change', function (e) { if (e.target.closest && e.target.closest('[data-re-form]')) marcarCambios(); });
})();
