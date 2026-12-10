// Reportes → Proyectos → Habilitar (reg_base/views_proyectos.py::habilitar).
// Una fila por servicio: nombre (el del contrato), contratista y qué supervisión se hace. Con «Más de un servicio»
// apagado hay una sola fila; encendido se agregan más. Los servicios que el proyecto ya tiene salen precargados.
(function () {
  function iniciar() {
    const form = document.getElementById('form-habilitar');
    const datos = JSON.parse(document.getElementById('datos-habilitar').textContent);
    const filas = document.getElementById('servicios-filas');
    const varios = document.getElementById('id_varios');
    const agregar = document.getElementById('agregar-servicio');
    const proyecto = form.elements.proyecto;
    let siguiente = 0;

    function nuevaFila(valores) {
      const k = String(siguiente++);
      const caja = document.createElement('div');
      // Se lee cada vez: «Nuevo contratista» agrega opciones a la plantilla.
      caja.innerHTML = document.getElementById('plantilla-servicio').innerHTML.split('__K__').join(k).trim();
      const fila = caja.firstElementChild;
      const campo = nombre => fila.querySelector('[data-campo="' + nombre + '"]');
      campo('id').value = valores.id || '';
      campo('nombre').value = valores.nombre || '';
      campo('contratista').value = valores.contratista || '';
      // Equipo: supervisores y especialistas marcados (ids de membresías).
      fila.querySelectorAll('[data-equipo]').forEach(cb => {
        cb.checked = (valores[cb.dataset.equipo] || []).includes(cb.value);
      });
      const pmo = fila.querySelector('[data-equipo-pmo]');
      if (pmo) pmo.value = valores.pmo || '';
      datos.tipos.forEach((t, i) => {
        const cb = campo(t);
        // Por defecto, la primera supervisión activa (o la única); si vienen valores, los de la fila.
        cb.checked = t in valores ? !!valores[t] : (datos.tipos.length === 1 || i === 0);
      });
      fila.querySelector('[data-quitar]').addEventListener('click', () => { fila.remove(); actualizar(); });
      filas.appendChild(fila);
      return fila;
    }

    function actualizar() {
      const lista = filas.querySelectorAll('[data-fila]');
      if (!lista.length) nuevaFila({});
      // Apagado: solo cuenta la primera fila (el servidor ignora las demás); se esconden.
      filas.querySelectorAll('[data-fila]').forEach((f, i) => {
        f.hidden = !varios.checked && i > 0;
        f.querySelectorAll('input, select').forEach(el => { el.disabled = f.hidden; });
        f.querySelector('[data-quitar]').hidden = !varios.checked || filas.querySelectorAll('[data-fila]').length < 2;
      });
      agregar.hidden = !varios.checked;
    }

    function cargar(lista) {
      filas.innerHTML = '';
      (lista.length ? lista : [{}]).forEach(nuevaFila);
      varios.checked = varios.checked || lista.length > 1;
      actualizar();
    }

    proyecto.addEventListener('change', () => {
      const ir = proyecto.selectedOptions[0] && proyecto.selectedOptions[0].dataset.ir;
      if (ir) {   // «＋ Agregar proyecto…»: al formulario de Proyectos, que vuelve aquí con él elegido.
        proyecto.value = '';
        window.location.href = ir;
        return;
      }
      varios.checked = false;
      cargar(datos.existentes[proyecto.value] || []);
    });
    varios.addEventListener('change', actualizar);
    agregar.addEventListener('click', () => {
      const fila = nuevaFila({});
      actualizar();
      fila.querySelector('[data-campo="nombre"]').focus();
    });

    // Tras un error, se vuelve a lo enviado; si no, a los servicios que ya tiene el proyecto elegido.
    varios.checked = !!datos.varios;
    cargar(datos.previas.length ? datos.previas : (datos.existentes[proyecto.value] || []));
  }
  document.addEventListener('DOMContentLoaded', iniciar);
})();
