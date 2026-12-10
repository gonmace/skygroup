// Actualizar línea base: el campo «¿Qué documento es?» solo se pide con «Otro documento».
(function () {
  'use strict';
  var otro = document.querySelector('[data-gb-otro]');
  if (!otro) return;
  var campo = otro.querySelector('input');
  var radios = document.querySelectorAll('input[name="documento_tipo"]');
  function actualizar() {
    var elegido = document.querySelector('input[name="documento_tipo"]:checked');
    var visible = !!elegido && elegido.value === 'otro';
    otro.hidden = !visible;
    if (campo) {
      campo.required = visible;
      if (visible) campo.focus({ preventScroll: true });
    }
  }
  radios.forEach(function (r) { r.addEventListener('change', actualizar); });
  if (campo) campo.required = !otro.hidden;
})();
