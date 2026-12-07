// Selector de servicio en los formularios de Reportes (proyectos/eleccion_servicio.py).
// Muestra solo los servicios del proyecto elegido; con 0 o 1 no se pregunta: el campo se esconde
// (con uno solo se elige ese; sin ninguno, el servidor crea «Servicio 1»).
(function () {
  function iniciar(sel) {
    const proyecto = document.getElementsByName(sel.dataset.servicioDe)[0];
    if (!proyecto) return;
    const celda = sel.closest('div');
    const opciones = Array.from(sel.options).filter(o => o.value);
    let enlace = null;
    if (sel.dataset.urlServicios) {
      enlace = document.createElement('a');
      enlace.className = 'link link-hover mt-1 inline-flex text-xs text-base-content/70';
      enlace.textContent = 'Agregar o renombrar servicios del proyecto';
      celda.parentElement.insertBefore(enlace, celda.nextSibling);
    }
    function actualizar() {
      const pid = proyecto.value;
      const propias = opciones.filter(o => o.dataset.proyecto === pid);
      opciones.forEach(o => { o.hidden = o.disabled = o.dataset.proyecto !== pid; });
      if (!propias.includes(sel.selectedOptions[0])) sel.value = propias.length === 1 ? propias[0].value : '';
      celda.hidden = propias.length < 2;
      if (enlace) {
        enlace.hidden = !pid;
        if (pid) {
          const volver = new URL(window.location.href);
          volver.searchParams.set(proyecto.name, pid);
          enlace.href = sel.dataset.urlServicios.replace('/0/', '/' + pid + '/') +
            '?next=' + encodeURIComponent(volver.pathname + volver.search);
        }
      }
    }
    proyecto.addEventListener('change', actualizar);
    actualizar();
  }
  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('select[data-servicio-de]').forEach(iniciar);
  });
})();
