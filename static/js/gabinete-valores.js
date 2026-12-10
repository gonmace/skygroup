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
})();
