// Drag & drop del tablero de Tareas (portado de skydesk). Requiere vendor/sortable.min.js antes.
// CSP-safe: sin inline; token CSRF de <meta name="csrf-token">.
// Dos modos: 'ticket' (coordinador: mueve tickets y también los subtickets ajenos de
// los multiproducto) y 'subticket' (ejecutor mueve su subticket).
// Expone window.initKanban() para re-inicializar tras recargar el fragmento por AJAX.
(function () {
  'use strict';

  var meta = document.querySelector('meta[name="csrf-token"]');
  var csrftoken = meta ? meta.getAttribute('content') : '';
  var ALLOWED = { TODO: 1, IN_PROGRESS: 1, WAITING: 1, DONE: 1 };

  function post(url, body) {
    return fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrftoken,
        'X-Requested-With': 'XMLHttpRequest'
      },
      body: JSON.stringify(body)
    });
  }

  // Cards de subticket (multiproducto): llevan data-assignment-id (una sola) o
  // data-assignment-ids (fusionada del coordinador: el grupo entero).
  function isAssignmentCard(el) {
    return el.hasAttribute('data-assignment-id') || el.hasAttribute('data-assignment-ids');
  }

  // Al fallar, se recarga igual (para que el tablero muestre lo real), pero antes se guarda el aviso para mostrarlo
  // tras la recarga (el toast se perdería con ella).
  function recargarConAviso(texto) {
    try { sessionStorage.setItem('tablero-aviso', texto); } catch (e) {}
    window.location.reload();
  }
  document.addEventListener('DOMContentLoaded', function () {
    var t = null;
    try { t = sessionStorage.getItem('tablero-aviso'); sessionStorage.removeItem('tablero-aviso'); } catch (e) {}
    if (t && window.avisar) window.avisar(t, 'error');
  });

  function persistTicketOrder(board, column) {
    // Los subtickets de un ticket multiproducto (tablero del coordinador) no tienen
    // posición propia de ticket y su data-ticket-id es el del PADRE: si entraran al
    // order, ticket_move movería el ticket entero. Van por persistAssignment.
    var order = [];
    Array.prototype.forEach.call(column.querySelectorAll('.ticket-card:not(.is-readonly)'), function (el) {
      if (!isAssignmentCard(el)) order.push(parseInt(el.getAttribute('data-ticket-id'), 10));
    });
    post(board.getAttribute('data-move-url'), {
      status: column.getAttribute('data-status'), order: order
    }).catch(function () { recargarConAviso('No se pudo guardar el orden de los tickets. Se recarga el tablero para mostrar el estado real.'); });
  }

  // Cuerpo del POST de un subticket (o del grupo fusionado) hacia un estado.
  function bodyAsignacion(item, status) {
    var body = { status: status };
    var groupIds = item.getAttribute('data-assignment-ids');
    if (groupIds) {
      // Merged del coordinador: mueve todos los subtickets del grupo de una.
      body.assignments = groupIds.split(',').map(function (s) { return parseInt(s, 10); });
    } else {
      body.assignment = parseInt(item.getAttribute('data-assignment-id'), 10);
    }
    return body;
  }

  function persistAssignment(board, item, toColumn, bodyPrevio) {
    var body = bodyPrevio || bodyAsignacion(item, toColumn.getAttribute('data-status'));
    return post(board.getAttribute('data-assignment-move-url'), body).then(function (r) {
      if (!r.ok) { recargarConAviso('No se pudo mover el ticket (' + r.status + '). Se recarga el tablero para mostrar el estado real.'); return; }
      // El servidor puede fusionar/separar cards multiproducto (mismo ticket, mismo
      // estado) — SortableJS solo movió el nodo que arrastramos, así que hace falta
      // refrescar el fragmento para que la fusión/separación (y el fantasma) se vean.
      if (window.refreshBoard) window.refreshBoard();
    }).catch(function () { recargarConAviso('No se pudo mover el ticket: sin conexión. Se recarga el tablero para mostrar el estado real.'); });
  }

  function nombreColumna(col) {
    var h = col.previousElementSibling && col.previousElementSibling.querySelector('h2');
    return h ? h.textContent.trim() : col.getAttribute('data-status');
  }

  // Tras cambiar un ticket de columna se ofrece «Deshacer» en el toast: lo devuelve a su columna y posición. Cuenta con
  // el mismo endpoint de movimiento, así que se aplican las mismas reglas del servidor. Si el tablero se refrescó
  // mientras tanto y la tarjeta ya no existe, se avisa en vez de adivinar.
  function ofrecerDeshacer(board, evt, modo) {
    if (!window.avisar) return;
    var from = evt.from, to = evt.to, item = evt.item;
    var idx = evt.oldDraggableIndex != null ? evt.oldDraggableIndex : evt.oldIndex;
    var estadoAntes = from.getAttribute('data-status');
    var cuerpoAtras = modo === 'asignacion' ? bodyAsignacion(item, estadoAntes) : null;
    window.avisar('Movido a «' + nombreColumna(to) + '».', 'success', {
      titulo: 'Ticket movido',
      accion: { texto: 'Deshacer', alClick: function () {
        if (modo === 'asignacion') {
          persistAssignment(board, item, from, cuerpoAtras);
          return;
        }
        if (!item.isConnected || item.parentNode !== to || !from.isConnected) {
          window.avisar('El tablero cambió y la tarjeta ya no está donde la dejaste. Muévela a mano.', 'warning');
          return;
        }
        var tarjetas = from.querySelectorAll(':scope > .ticket-card');
        from.insertBefore(item, tarjetas[idx] || null);
        persistTicketOrder(board, from);
        persistTicketOrder(board, to);
      } }
    });
  }

  function init() {
    var board = document.querySelector('[data-kanban]');
    if (!board || typeof Sortable === 'undefined') return;
    if (board.getAttribute('data-can-move') !== '1') return;
    var mode = board.getAttribute('data-mode') || 'ticket';

    Array.prototype.forEach.call(board.querySelectorAll('.kanban-col'), function (col) {
      var existing = Sortable.get(col);
      if (existing) existing.destroy();
      new Sortable(col, {
        group: 'kanban',
        draggable: '.ticket-card',
        // fantasmas, suspendidos y subtickets de solo lectura (tablero del coordinador
        // sobre tickets con subproductos) no se arrastran.
        filter: '.is-ghost, .is-locked, .is-readonly',
        animation: 150,
        ghostClass: 'opacity-40',
        scroll: false,   // el autoscroll es el compartido de shell.js (autoscrollArrastre)
        onStart: function (evt) { window.autoscrollArrastre.iniciar(evt.from, evt.item); },
        delay: 150,
        delayOnTouchOnly: true,
        touchStartThreshold: 5,
        onMove: function (evt) {
          // Un subticket nunca puede caer en «Entrada» (ni en columnas ocultas):
          // aplica al tablero del ejecutor y a las cards de subticket que el
          // coordinador arrastra dentro del suyo.
          if (mode === 'subticket' || isAssignmentCard(evt.dragged)) {
            return !!ALLOWED[evt.to.getAttribute('data-status')];
          }
          return true;
        },
        onEnd: function (evt) {
          window.autoscrollArrastre.detener();
          var cambio = evt.from !== evt.to;
          if (mode === 'subticket' || isAssignmentCard(evt.item)) {
            if (cambio) ofrecerDeshacer(board, evt, 'asignacion');   // antes de persistir: aún lleva sus ids
            persistAssignment(board, evt.item, evt.to);
          } else {
            persistTicketOrder(board, evt.to);
            if (cambio) { persistTicketOrder(board, evt.from); ofrecerDeshacer(board, evt, 'ticket'); }
          }
        }
      });
    });
  }

  window.initKanban = init;
  init();
})();
