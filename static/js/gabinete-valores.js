// Valores del contrato (Supervisión Gabinete): muestra el fin contractual mientras se escriben inicio y plazo.
// El plazo cuenta el día de inicio (ProyectoGabinete.fecha_fin). Sin inline: CSP.
(function () {
  'use strict';
  const salida = document.querySelector('[data-fin-contractual]');
  if (!salida) return;
  const form = salida.closest('form');
  const inicio = form.querySelector('input[name$="fecha_inicio"]');
  const plazo = form.querySelector('input[name$="plazo_dias"]');
  function actualizar() {
    const dias = parseInt(plazo && plazo.value, 10);
    if (!inicio || !inicio.value || !(dias >= 1)) { salida.textContent = '—'; return; }
    const [a, m, d] = inicio.value.split('-').map(Number);
    const fin = new Date(a, m - 1, d + dias - 1);
    salida.textContent = fin.toLocaleDateString('es', { day: '2-digit', month: '2-digit', year: 'numeric' });
  }
  [inicio, plazo].forEach(c => c && c.addEventListener('input', actualizar));
  actualizar();

  // Orden de proceder ya fijada: se puede corregir, pero con reserva (confirmación al guardar).
  const original = inicio && inicio.dataset.original;
  if (original) {
    form.addEventListener('submit', async function (e) {
      if (!inicio.value || inicio.value === original || form.dataset.inicioConfirmado) return;
      e.preventDefault(); e.stopImmediatePropagation();
      const f = v => v.split('-').reverse().join('/');
      const ok = await window.confirmarUI('La orden de proceder pasará de ' + f(original) + ' a ' + f(inicio.value) +
        '. Cambia también el inicio del servicio en Supervisión Campo y en esta línea base. ¿Guardar el cambio?',
        { titulo: 'Cambiar la orden de proceder', aceptar: 'Cambiar', tipo: 'peligro' });
      if (ok) { form.dataset.inicioConfirmado = '1'; form.requestSubmit(e.submitter || undefined); }
    }, true);
  }
})();
