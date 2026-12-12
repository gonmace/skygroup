// Plataforma → Empresas → Campos de proyecto: cada interruptor o nombre se guarda solo al cambiarlo.
(function () {
  'use strict';
  var zona = document.getElementById('campos-proyecto');
  if (!zona) return;
  var token = zona.querySelector('input[name="csrfmiddlewaretoken"]');
  var csrf = token ? token.value : '';
  // De a uno: cada guardado reescribe toda la configuración de la empresa y dos a la vez podrían pisarse.
  var cola = Promise.resolve();

  function guardar(el) {
    var esUso = el.type === 'checkbox';
    var enviado = esUso ? el.checked : el.value;
    var datos = new FormData();
    datos.append('clave', el.getAttribute('data-campo'));
    datos.append(esUso ? 'usar' : 'nombre', esUso ? (enviado ? '1' : '') : enviado);
    cola = cola.then(function () {
      return fetch(window.location.href, { method: 'POST', body: datos, credentials: 'same-origin',
                                           headers: { 'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest' } })
        .then(function (r) {
          return r.json().then(function (d) {
            if (!d.ok) { fallar(el, enviado, d.message); return; }
            if (esUso) el.defaultChecked = enviado;
            else {
              el.defaultValue = d.nombre;
              if (el.value === enviado) el.value = d.nombre;
            }
            window.avisar(d.message, 'success');
          });
        })
        .catch(function () { fallar(el, enviado, 'No se pudo guardar el cambio. Revisa tu conexión y vuelve a intentarlo.'); });
    });
  }

  // Vuelve al último valor guardado, salvo que la persona ya lo haya cambiado otra vez.
  function fallar(el, enviado, mensaje) {
    if (el.type === 'checkbox') { if (el.checked === enviado) el.checked = el.defaultChecked; }
    else if (el.value === enviado) el.value = el.defaultValue;
    window.avisar(mensaje, 'error');
  }

  zona.addEventListener('change', function (e) {
    var el = e.target;
    if (!el.matches('[data-campo]')) return;
    if (el.type !== 'checkbox' || el.checked) { guardar(el); return; }
    window.confirmarUI('El campo dejará de mostrarse a todos en «' + zona.getAttribute('data-empresa') + '». Sus datos no se borran.',
                       { titulo: '¿Apagar el campo?', aceptar: 'Apagar' })
      .then(function (ok) { if (ok) guardar(el); else el.checked = true; });
  });
})();
