// Reportes → Proyectos → Habilitar (reg_base/views_proyectos.py::habilitar).
// Una fila por servicio: nombre (el del contrato), contratista y qué supervisión se hace; el PMO es uno, del proyecto. Con «Más de un servicio»
// apagado hay una sola fila; encendido se agregan más. Los servicios que el proyecto ya tiene salen precargados.
(function () {
  function iniciar() {
    const form = document.getElementById('form-habilitar');
    const datos = JSON.parse(document.getElementById('datos-habilitar').textContent);
    const filas = document.getElementById('servicios-filas');
    const varios = document.getElementById('id_varios');
    const agregar = document.getElementById('agregar-servicio');
    const proyecto = form.elements.proyecto;
    const fase = form.elements.fase;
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
      // Escrito a mano: deja de seguir al nombre del proyecto.
      campo('nombre').addEventListener('input', e => { delete e.target.dataset.auto; });
      campo('contratista').value = valores.contratista || '';
      // Respaldo: con contrato (por defecto) o solo con orden de compra; el N.º de OC nunca es obligatorio.
      const contrato = campo('contrato'), oc = campo('oc');
      contrato.checked = 'con_contrato' in valores ? !!valores.con_contrato : true;
      oc.value = valores.numero_oc || '';
      datos.tipos.forEach(t => {
        // Por defecto, todas las supervisiones activas (Campo y Gabinete); si vienen valores, los de la fila.
        campo(t).checked = t in valores ? !!valores[t] : true;
      });
      fila.querySelector('[data-quitar]').addEventListener('click', () => { fila.remove(); actualizar(); });
      filas.appendChild(fila);
      return fila;
    }

    // Con un solo servicio, su nombre parte del del proyecto (editable). Solo se llena si está vacío o lo puso
    // esta misma función; no pisa lo escrito ni el de un servicio que ya existe.
    function nombreDelProyecto() {
      const opcion = proyecto.selectedOptions[0];
      const nombre = (opcion && opcion.dataset.nombre) || '';
      const campo = filas.querySelector('[data-fila] [data-campo="nombre"]');
      if (!campo) return;
      if (varios.checked) {   // con varios servicios cada uno lleva el nombre de su contrato: se quita el del proyecto
        if (campo.dataset.auto) { campo.value = ''; delete campo.dataset.auto; }
        return;
      }
      if (!campo.value.trim() || campo.dataset.auto) {
        campo.value = nombre;
        if (nombre) campo.dataset.auto = '1'; else delete campo.dataset.auto;
      }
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
      nombreDelProyecto();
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
      if (fase) fase.value = (proyecto.selectedOptions[0] && proyecto.selectedOptions[0].dataset.fase) || '';   // la que ya tiene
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
