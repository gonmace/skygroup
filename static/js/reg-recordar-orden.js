// Recuerda en este navegador el orden por columna de una lista (`?ord=<columna>&dir=asc|desc`), por pantalla y empresa
// (la ruta incluye la empresa). Entrar sin `ord` aplica el último orden elegido; un `ord` vacío («quitar el orden», tercer clic
// en la cabecera) lo borra. El orden manual (arrastrar proyectos) se guarda aparte, en el servidor.
(function () {
  var clave = 'orden-columna:' + location.pathname;
  var p = new URLSearchParams(location.search);
  try {
    if (p.has('ord')) {
      if (p.get('ord') && p.get('dir')) localStorage.setItem(clave, JSON.stringify([p.get('ord'), p.get('dir')]));
      else localStorage.removeItem(clave);
      return;
    }
    var g = JSON.parse(localStorage.getItem(clave) || 'null');
    if (g && g[0] && (g[1] === 'asc' || g[1] === 'desc')) {
      p.set('ord', g[0]); p.set('dir', g[1]);
      location.replace(location.pathname + '?' + p.toString() + location.hash);
    }
  } catch (e) { /* sin almacenamiento: queda el orden de siempre */ }
})();
