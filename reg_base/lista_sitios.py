"""Piezas comunes de las listas «sitios arriba, reportes del sitio elegido abajo» (Construcción y Supervisión Campo):
los datos de la obra en la tabla de sitios y la memoria de filtros para volver igual desde un reporte."""
from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import OuterRef, Subquery
from django.urls import reverse
from django.utils import timezone

from proyectos import estados

CAMPOS_SITIO = ('proyecto_id', 'proyecto__codigo', 'proyecto__nombre', 'proyecto__estado', 'proyecto__fase',
                'proyecto__fecha_estado', 'proyecto__estado_por__first_name', 'proyecto__estado_por__last_name',
                'proyecto__estado_motivo')


PLANTILLA = 'reg_base/lista_sitios.html'


@dataclass(frozen=True)
class ListaSitios:
    """Lo que cambia entre las pantallas que usan `reg_base/lista_sitios.html` (llega a la plantilla como `cfg`)."""

    titulo: str
    app: str                        # espacio de nombres de las URL: detalle, nueva_visita, pdf y eliminar
    ruta_activar: str               # nombre de la URL del botón de arriba
    texto_activar: str
    texto_ok: str = 'Concluido'     # cómo se llama el reporte cerrado («Emitido» en Supervisión Campo)
    persona: str = 'ITO'            # título de la columna del responsable
    texto_editar: str = 'Editar datos del reporte'
    avance: bool = False            # columnas de avance (sitios y reportes)
    hallazgos: bool = False         # columnas de hallazgos abiertos
    revision: bool = False          # columna de revisión
    fechas: bool = False            # filtro «Desde / Hasta»
    pdf_movil: bool = False         # botón de PDF en la tarjeta del celular
    boton_arriba: bool = True       # botón de arriba (`ruta_activar`); Supervisión Campo no lo usa: los proyectos
                                    # se habilitan en Reportes → Proyectos y el reporte se crea desde su sección
    texto_nuevo: str = 'Reporte'    # botón de la sección del proyecto elegido
    dias: bool = True               # columna «Días»
    dias_desde: str = 'la primera visita'   # desde qué cuentan (Supervisión Campo: la orden de proceder)
    param: str = 'proyecto'         # qué elige una fila de arriba: `proyecto` (Construcción) o `servicio` (Supervisión Campo,
                                    # una fila por servicio como en Gabinete)

    def __getattr__(self, nombre):
        if nombre.startswith('url_'):   # cfg.url_detalle → 'reg_construccion:detalle'
            return f'{self.app}:{nombre[4:]}'
        raise AttributeError(nombre)

    @property
    def columnas_sitios(self):
        return 6 + self.dias + self.avance + self.hallazgos   # asa, proyecto, fase, estado, reportes y acciones

    @property
    def columnas_reportes(self):
        return 5 + self.avance + self.hallazgos + self.revision   # visita, fecha, reporte, responsable y acciones


def primera_fecha(base):
    """Anotación: la primera visita del sitio dentro del alcance (la búsqueda no debe moverla)."""
    return Subquery(base.filter(proyecto_id=OuterRef('proyecto_id')).order_by('fecha', 'id').values('fecha')[:1])


def completar_sitios(sitios, empresa, inicios=None):
    """A cada fila (con `CAMPOS_SITIO`, `inicio` y `ultima`) le agrega fase, estado y días transcurridos desde la
    primera visita (o desde `inicios[proyecto_id]`, si se da: sin fecha ahí no hay días); en una obra concluida la
    cuenta se detiene en la última."""
    terminados = estados.claves_que_cuentan(empresa, estados.CONCLUIDO)
    hoy = timezone.localdate()
    for s in sitios:
        s['clave'] = s.get('servicio_id') or s['proyecto_id']   # lo que elige la fila: el servicio, o el proyecto
        fin = s['ultima'] if s['proyecto__estado'] in terminados else hoy
        if inicios is not None:
            s['inicio'] = inicios.get(s['clave'])
        # Un proyecto habilitado que aún no tiene reportes no tiene días que contar.
        s['dias'] = max((fin - s['inicio']).days, 0) if s['inicio'] and fin else None
        s['estado_obra_info'] = estados.info(empresa, s['proyecto__estado'])
        # «Desde el 03/12/2026 · Ana Pérez»: quién y cuándo cambió el estado (vacío en lo anterior a este dato).
        quien = ' '.join(filter(None, (s.get('proyecto__estado_por__first_name'), s.get('proyecto__estado_por__last_name'))))
        fecha = s.get('proyecto__fecha_estado')
        s['estado_detalle'] = ' · '.join(filter(None, (f'Desde el {fecha:%d/%m/%Y}' if fecha else '', quien,
                                                        s.get('proyecto__estado_motivo') or '')))
        fase = s['proyecto__fase']
        s['fase_obra_info'] = estados.info(empresa, fase, estados.FASES) if fase else None


def _clave(request, url_name):
    return f'{url_name}:{request.empresa.pk}'


def recordar_filtros(request, url_name, nombres):
    """Guarda cómo estaba la lista. Entrar sin filtros (por el menú) los borra."""
    filtros = {k: request.GET[k] for k in nombres if request.GET.get(k)}
    if request.session.get(_clave(request, url_name), {}) != filtros:
        request.session[_clave(request, url_name)] = filtros


def url_lista(request, url_name, proyecto_id=None, param='proyecto'):
    """La lista con los filtros recordados. Si eran de otro sitio que el del reporte (se llegó por otro camino),
    se muestra el sitio del reporte (`param`: `proyecto`, o `servicio` en las listas con una fila por servicio)."""
    filtros = request.session.get(_clave(request, url_name), {})
    if proyecto_id and filtros.get(param) not in (None, str(proyecto_id)):
        filtros = {param: proyecto_id}
    url = reverse(url_name)
    return f'{url}?{urlencode(filtros)}' if filtros else url


def ordenar_columnas(request, lista, claves):
    """Orden por encabezado en las listas de sitios/servicios. `claves` = {columna: función que da el valor de una fila}.
    `?ord=<columna>&dir=asc|desc` ordena (lo vacío siempre va al final); sin ellos queda el orden propio de la persona.
    Devuelve (lista, cabeceras) con `cabeceras[col] = {url, sentido}`: un clic ordena ascendente, otro descendente y el
    tercero quita el orden. `cabeceras['activo']` dice si hay un orden por columna (entonces no se reordena a mano)."""
    col, sentido = request.GET.get('ord', ''), request.GET.get('dir', '')
    if col not in claves or sentido not in ('asc', 'desc'):
        col, sentido = '', ''
    if col:
        def valor(x):
            v = claves[col](x)
            return v.lower() if isinstance(v, str) else v
        con = [x for x in lista if valor(x) not in (None, '')]
        sin = [x for x in lista if valor(x) in (None, '')]
        lista = sorted(con, key=valor, reverse=sentido == 'desc') + sin
    sin = request.GET.copy()
    for k in ('page',):
        sin.pop(k, None)
    sin['ord'], sin['dir'] = '', ''     # `ord` vacío (no ausente): el navegador no vuelve a aplicar el orden recordado
    cabeceras = {'activo': bool(col), 'quitar': '?' + sin.urlencode()}
    for c in claves:
        q = request.GET.copy()
        for k in ('ord', 'dir', 'page'):
            q.pop(k, None)
        propio = sentido if c == col else ''
        if propio == '':
            q['ord'], q['dir'] = c, 'asc'
        elif propio == 'asc':
            q['ord'], q['dir'] = c, 'desc'
        else:   # tercer clic: se quita el orden; `ord` vacío (no ausente) le dice al navegador que no vuelva a aplicar el guardado
            q['ord'], q['dir'] = '', ''
        cabeceras[c] = {'url': '?' + q.urlencode() if q else '?', 'sentido': propio}
    return lista, cabeceras
