// Crear un contratista sin salir del formulario (templates/components/contratista_rapido.html,
// panel.views.contratista_rapido). A cada `select[data-contratistas]` de la página (también a los de <template>, para
// las filas que se agreguen después) le pone como última opción «＋ Nuevo contratista…»: al elegirla se abre la
// ventana; el contratista creado se agrega a todas las listas y queda elegido en la que lo pidió.
(function () {
  const TEXTO = '＋ Nuevo contratista…';

  function csrf() {
    const campo = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return campo ? campo.value : '';
  }

  function opcionNuevo(sel) {
    return sel.querySelector('option[data-nuevo-contratista]');
  }

  function prepararSelector(sel) {
    if (opcionNuevo(sel)) return;
    const op = document.createElement('option');
    op.value = '';
    op.textContent = TEXTO;
    op.setAttribute('data-nuevo-contratista', '');
    op.className = 'opcion-agregar';
    sel.appendChild(op);
  }

  function todosLosSelectores(fn) {
    document.querySelectorAll('select[data-contratistas]').forEach(fn);
    document.querySelectorAll('template').forEach(t => t.content.querySelectorAll('select[data-contratistas]').forEach(fn));
  }

  function agregarOpcion(sel, id, nombre) {
    if (sel.querySelector('option[value="' + id + '"]')) return;
    const op = document.createElement('option');
    op.value = id;
    op.textContent = nombre;
    // En orden alfabético, después de la opción vacía y antes de «＋ Nuevo contratista…».
    const siguiente = Array.from(sel.options).find(o => o.hasAttribute('data-nuevo-contratista') ||
      (o.value && o.textContent.localeCompare(nombre, 'es') > 0));
    sel.insertBefore(op, siguiente || null);
  }

  document.addEventListener('DOMContentLoaded', () => {
    const dialogo = document.getElementById('contratista-rapido');
    if (!dialogo) return;
    const form = dialogo.querySelector('form.modal-box');
    let destino = null;

    todosLosSelectores(sel => { prepararSelector(sel); sel.dataset.previo = sel.value; });

    document.addEventListener('change', e => {
      const sel = e.target;
      if (!sel.matches || !sel.matches('select[data-contratistas]')) return;
      const elegida = sel.selectedOptions[0];
      if (!elegida || !elegida.hasAttribute('data-nuevo-contratista')) {
        sel.dataset.previo = sel.value;
        return;
      }
      sel.value = sel.dataset.previo || '';   // si se cancela, queda lo que había
      destino = sel;
      form.reset();
      dialogo.showModal();
      form.elements.nombre.focus();
    });
    dialogo.querySelector('[data-cerrar]').addEventListener('click', () => dialogo.close());

    form.addEventListener('submit', async e => {
      e.preventDefault();
      if (!form.elements.nombre.value.trim()) {
        window.avisar('Escribe el nombre del contratista.', 'warning');
        form.elements.nombre.focus();
        return;
      }
      const boton = form.querySelector('[type="submit"]');
      boton.disabled = true;
      try {
        const r = await fetch(dialogo.dataset.url, {
          method: 'POST', body: new FormData(form),
          headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest' },
        });
        const datos = await r.json().catch(() => ({}));
        if (!r.ok || !datos.ok) {
          window.avisar(datos.message || 'No se pudo crear el contratista: no tienes permiso o se cortó la conexión.', 'error');
          return;
        }
        todosLosSelectores(s => agregarOpcion(s, datos.id, datos.nombre + ' (' + datos.codigo + ')'));
        if (destino) {
          destino.value = String(datos.id);
          destino.dispatchEvent(new Event('change', { bubbles: true }));
        }
        dialogo.close();
        window.avisar(datos.message, 'success');
      } catch (err) {
        window.avisar('No se pudo crear el contratista: se cortó la conexión. Vuelve a intentarlo.', 'error');
      } finally {
        boton.disabled = false;
      }
    });
  });
})();
