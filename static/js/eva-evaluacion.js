// Formulario del evaluador externo (Evaluaciones): con «No tengo trato» se ocultan las calificaciones,
// que el servidor tampoco exige. Sin JS el formulario funciona igual (el servidor valida).
(function () {
  var form = document.querySelector('form[data-evaluacion]');
  if (!form) return;
  var bloque = form.querySelector('[data-calificacion]');
  var aviso = form.querySelector('[data-aviso-sin-trato]');
  function aplicar() {
    var elegido = form.querySelector('input[data-frecuencia]:checked');
    var sinTrato = !!elegido && elegido.value === 'sin_trato';
    if (bloque) bloque.hidden = sinTrato;
    if (aviso) aviso.hidden = !sinTrato;
  }
  form.addEventListener('change', function (e) {
    if (e.target.matches('input[data-frecuencia]')) aplicar();
  });
  aplicar();
  // Lleva la vista a la primera pregunta con error.
  var error = form.querySelector('.ring-error\\/60');
  if (error) error.scrollIntoView({ block: 'center' });
})();
