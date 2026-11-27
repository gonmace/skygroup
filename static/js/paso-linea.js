// Pasos de un registro: cada recuadro de título se ajusta a su línea más larga. CSS no encoge una caja cuyo texto
// partió en varias líneas (deja un hueco a un lado), por eso se mide.
(function () {
  function ajustar() {
    document.querySelectorAll('.paso-titulo').forEach(function (caja) {
      var texto = caja.querySelector('[data-titulo]');
      caja.style.width = '';
      var lineas = Array.from(texto.getClientRects());
      if (lineas.length < 2) return;
      var ancho = Math.max.apply(null, lineas.map(function (l) { return l.width; }));
      var estilo = getComputedStyle(caja);
      caja.style.width = Math.ceil(ancho + parseFloat(estilo.paddingLeft) + parseFloat(estilo.paddingRight) + 1) + 'px';
    });
  }
  ajustar();
  if (document.fonts) document.fonts.ready.then(ajustar);
  window.addEventListener('resize', ajustar);
})();
