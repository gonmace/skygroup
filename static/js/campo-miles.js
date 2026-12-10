// Separador de miles al escribir en los campos de monto ([data-miles], panel/widgets.py::MontoWidget):
// punto de miles y coma decimal («1.234.567,89»). Sin inline: CSP.
(function () {
  'use strict';
  function formatear(texto) {
    var limpio = texto.replace(/[^\d,]/g, '');
    var coma = limpio.indexOf(',');
    var entero = coma < 0 ? limpio : limpio.slice(0, coma);
    var dec = coma < 0 ? null : limpio.slice(coma + 1).replace(/,/g, '').slice(0, 2);
    entero = entero.replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    return dec === null ? entero : (entero || '0') + ',' + dec;
  }
  function significativos(texto) { return texto.replace(/[^\d,]/g, '').length; }
  // Delegado en el documento: también vale para campos que se agregan después (filas nuevas).
  document.addEventListener('input', function (e) {
    var campo = e.target;
    if (!campo.matches || !campo.matches('input[data-miles]')) return;
    {
      var antes = significativos(campo.value.slice(0, campo.selectionStart || 0));
      var nuevo = formatear(campo.value);
      if (nuevo === campo.value) return;
      campo.value = nuevo;
      var pos = 0, cuenta = 0;               // el cursor queda tras el mismo dígito
      while (pos < nuevo.length && cuenta < antes) { if (/[\d,]/.test(nuevo[pos])) cuenta++; pos++; }
      campo.setSelectionRange(pos, pos);
    }
  });
})();
