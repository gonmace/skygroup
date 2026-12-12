/* Vista previa del reporte de Supervisión Gabinete: reparte el contenido en hojas A4 con su cabecera y su pie, para que
   se parezca al PDF. Es una aproximación (el PDF lo corta WeasyPrint): sirve para revisar el contenido y el orden.
   Si algo falla, queda la hoja única. */
(function () {
  'use strict';
  var cab = document.getElementById('page-header');
  var pie = document.getElementById('page-footer');
  var marca = document.querySelector('.marca-agua');
  if (!cab) return;

  function paginar() {
    var fuente = Array.prototype.filter.call(document.body.children, function (e) {
      return e.id !== 'page-header' && e.id !== 'page-footer' && !e.classList.contains('marca-agua') &&
        e.tagName !== 'SCRIPT' && e.tagName !== 'LINK' && e.tagName !== 'STYLE';
    });
    var contenedorHojas = document.createElement('div');
    contenedorHojas.id = 'hojas';
    var pag = null;
    var colgados = [];          // títulos recién puestos: viajan con lo que sigue
    var hojas = [];

    function nuevaHoja() {
      var h = document.createElement('div');
      h.className = 'hoja';
      if (marca) h.appendChild(marca.cloneNode(true));
      var c = cab.cloneNode(true);
      c.classList.add('hoja-cab');
      h.appendChild(c);
      var cuerpo = document.createElement('div');
      cuerpo.className = 'hoja-cuerpo';
      h.appendChild(cuerpo);
      var p = pie ? pie.cloneNode(true) : document.createElement('div');
      p.classList.add('hoja-pie');
      var num = document.createElement('span');
      num.className = 'hoja-num';
      p.appendChild(num);
      h.appendChild(p);
      contenedorHojas.appendChild(h);
      pag = { el: h, cuerpo: cuerpo, num: num };
      hojas.push(pag);
    }

    // Alto disponible para el cuerpo de la hoja: se calcula (hoja − cabecera − pie), sin depender del flex del CSS.
    function limite() {
      var h = pag.el, cs = getComputedStyle(h);
      var usado = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
      Array.prototype.forEach.call(h.children, function (c) {
        if (c === pag.cuerpo || getComputedStyle(c).position === 'absolute') return;
        var e = getComputedStyle(c);
        usado += c.offsetHeight + parseFloat(e.marginTop) + parseFloat(e.marginBottom);
      });
      return h.clientHeight - usado;
    }

    function desborda() { return pag.cuerpo.offsetHeight > limite() + 1; }

    function vacio(el) {
      if (el.tagName === 'TABLE') return !el.querySelector('tbody > tr, :scope > tr');
      return !el.firstElementChild;
    }

    function limpiar(desde) {   // quita los envoltorios que quedaron sin contenido
      var p = desde;
      while (p && p !== pag.cuerpo && vacio(p)) { var arriba = p.parentNode; p.remove(); p = arriba; }
    }

    function contenedor(cadena) {
      var padre = pag.cuerpo, i = 0;
      for (; i < cadena.length; i++) {
        var ult = padre.lastElementChild;
        if (ult && ult._o === cadena[i]) padre = ult; else break;
      }
      for (; i < cadena.length; i++) {
        var s = cadena[i].cloneNode(false);
        s._o = cadena[i];
        padre.appendChild(s);
        padre = s;
      }
      return padre;
    }

    function hayContenido() { return pag.cuerpo.firstElementChild !== null; }

    function poner(cadena, crear) {
      var nodo = crear(contenedor(cadena));
      if (!desborda()) return nodo;
      var padre = nodo.parentNode;
      nodo.remove();
      limpiar(padre);
      var sueltos = colgados.slice();
      sueltos.forEach(function (c) { var p = c.nodo.parentNode; c.nodo.remove(); limpiar(p); });
      if (hayContenido() || sueltos.length) {
        nuevaHoja();
        sueltos.forEach(function (c) { contenedor(c.cadena).appendChild(c.nodo); });
      }
      return crear(contenedor(cadena));
    }

    function unidad(el, cadena) {
      if (el.matches('.tabla-avance, .tabla-hallazgos, .fotos-tabla')) {
        var thead = el.tHead;
        // Solo las filas propias de la tabla (`tBodies` → `rows`): con `querySelectorAll` entraban también las de las
        // tablas anidadas (ítems de una solicitud de cambio) y salían de su cuadro, bajo las columnas de la de fuera.
        var filas = [];
        Array.prototype.forEach.call(el.tBodies, function (cuerpo) { filas.push.apply(filas, cuerpo.rows); });
        var tbodies = filas.map(function (f) { return f.parentNode; });   // antes de mover nada
        filas.forEach(function (fila, k) {
          poner(cadena, function (padre) {
            var t = padre.lastElementChild;
            if (!(t && t._o === el)) {
              t = el.cloneNode(false);
              t._o = el;
              if (thead) t.appendChild(thead.cloneNode(true));
              t.appendChild(tbodies[k].cloneNode(false));
              padre.appendChild(t);
            }
            t.tBodies[t.tBodies.length - 1].appendChild(fila);
            return fila;
          });
        });
        colgados = [];
        return;
      }
      var titulo = el.matches('h2, h3, .nota, .anexo-titulo');
      poner(cadena, function (padre) { padre.appendChild(el); return el; });
      if (titulo) colgados.push({ nodo: el, cadena: cadena }); else colgados = [];
    }

    function recorrer(el, cadena) {
      if (el.tagName === 'ARTICLE' || el.classList.contains('anexo')) {
        if (el.classList.contains('anexo') && hayContenido()) { colgados = []; nuevaHoja(); }
        var hijos = Array.prototype.slice.call(el.children);
        hijos.forEach(function (h) { recorrer(h, cadena.concat([el])); });
      } else {
        unidad(el, cadena);
      }
    }

    document.body.appendChild(contenedorHojas);   // en el documento desde el principio: si no, nada tiene medidas
    document.documentElement.classList.add('paginado');
    nuevaHoja();
    fuente.forEach(function (e) { recorrer(e, []); });
    hojas.forEach(function (h, i) { h.num.textContent = 'Página ' + (i + 1) + ' de ' + hojas.length; });

    fuente.forEach(function (e) { if (e.parentNode === document.body) e.remove(); });   // los ya movidos a una hoja se quedan
    [cab, pie, marca].forEach(function (e) { if (e) e.remove(); });
  }

  window.addEventListener('load', function () {
    try { paginar(); } catch (e) { if (window.console) console.error('Vista previa sin saltos de página:', e); }
  });
})();
