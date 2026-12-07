// Evaluaciones · borrador local del evaluador externo.
// Mientras responde, cada ficha guarda sus respuestas en localStorage ('eva-borrador:<asignación>'): si se va sin
// guardar (o le faltan respuestas), al volver se recuperan, y en su lista esa persona queda «En curso».
// El borrador se borra cuando el servidor acepta la evaluación: al enviar se anota la asignación en sessionStorage y,
// en la página siguiente, si no es la misma ficha devuelta con errores, el envío se dio por bueno.
// Sin JS (o sin almacenamiento) todo funciona igual, solo que sin borrador.
(function () {
  var PREFIJO = 'eva-borrador:';
  var ENVIADO = 'eva-borrador-enviado';
  var local, sesion;
  try { local = window.localStorage; sesion = window.sessionStorage; local.getItem('x'); } catch (e) { return; }

  function leer(aid) {
    try { return JSON.parse(local.getItem(PREFIJO + aid) || 'null'); } catch (e) { return null; }
  }

  var form = document.querySelector('form[data-evaluacion][data-asignacion]');
  var hayErrores = !!(form && form.hasAttribute('data-hay-errores'));

  // 1. ¿Venimos de enviar una ficha? Si el servidor la aceptó (no estamos en esa ficha con errores), fuera el borrador.
  var enviado = sesion.getItem(ENVIADO);
  if (enviado) {
    sesion.removeItem(ENVIADO);
    if (!(hayErrores && form.getAttribute('data-asignacion') === enviado)) local.removeItem(PREFIJO + enviado);
  }

  // 2. Lista: marcar en color de pendiente a quien tiene respuestas sin guardar.
  document.querySelectorAll('[data-borrador]').forEach(function (tarjeta) {
    if (!leer(tarjeta.getAttribute('data-borrador'))) return;
    var badge = tarjeta.querySelector('[data-estado-borrador]');
    if (!badge) return;
    badge.hidden = false;
    var guardado = tarjeta.querySelector('[data-estado-guardado]');
    if (guardado) guardado.hidden = true;
    tarjeta.classList.remove('fila-estado-ok');
    tarjeta.classList.add('fila-estado', 'fila-estado-parcial', 'tarjeta-franja');
  });

  if (!form) return;
  var aid = form.getAttribute('data-asignacion');
  var clave = PREFIJO + aid;

  function recoger() {
    var valores = {};
    Array.prototype.forEach.call(form.elements, function (el) {
      if (!el.name || el.name === 'csrfmiddlewaretoken' || el.name === 'seguir') return;
      if (el.type === 'radio') { if (el.checked) valores[el.name] = el.value; }
      else if (el.tagName === 'TEXTAREA' || el.type === 'text') { if (el.value.trim()) valores[el.name] = el.value; }
    });
    return valores;
  }

  function guardar() {
    try { local.setItem(clave, JSON.stringify({ v: recoger(), t: Date.now() })); } catch (e) { /* almacenamiento lleno */ }
  }

  function aplicar(valores) {
    Array.prototype.forEach.call(form.elements, function (el) {
      if (!el.name || !(el.name in valores)) return;
      if (el.type === 'radio') el.checked = el.value === valores[el.name];
      else if (el.tagName === 'TEXTAREA' || el.type === 'text') el.value = valores[el.name];
    });
    // Que el resto del formulario (p. ej. ocultar calificaciones con «No tengo trato») se entere.
    var frecuencia = form.querySelector('input[data-frecuencia]:checked');
    if (frecuencia) frecuencia.dispatchEvent(new Event('change', { bubbles: true }));
  }

  // 3. Recuperar (salvo que el servidor acabe de devolver la ficha con errores: ya trae lo que escribió).
  var borrador = leer(aid);
  var aviso = form.querySelector('[data-aviso-borrador]');
  if (borrador && borrador.v && !hayErrores) {
    aplicar(borrador.v);
    if (aviso) aviso.hidden = false;
  }
  var descartar = form.querySelector('[data-descartar-borrador]');
  if (descartar) descartar.addEventListener('click', function () {
    local.removeItem(clave);
    window.location.reload();
  });

  // 4. Guardar a medida que responde; al enviar, anotar para limpiar si el servidor lo acepta.
  form.addEventListener('change', guardar);
  form.addEventListener('input', guardar);
  form.addEventListener('submit', function () {
    guardar();
    sesion.setItem(ENVIADO, aid);
  });
})();
