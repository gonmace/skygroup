"""Piezas comunes de las listas «sitios arriba, reportes del sitio elegido abajo» (Construcción y Supervisión Campo):
los datos de la obra en la tabla de sitios y la memoria de filtros para volver igual desde un reporte."""
from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import OuterRef, Subquery
from django.urls import reverse
from django.utils import timezone

from proyectos import estados

CAMPOS_SITIO = ('proyecto_id', 'proyecto__codigo', 'proyecto__nombre', 'proyecto__estado', 'proyecto__fase')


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

    def __getattr__(self, nombre):
        if nombre.startswith('url_'):   # cfg.url_detalle → 'reg_construccion:detalle'
            return f'{self.app}:{nombre[4:]}'
        raise AttributeError(nombre)

    @property
    def columnas_sitios(self):
        return 6 + self.avance + self.hallazgos

    @property
    def columnas_reportes(self):
        return 4 + self.avance + self.hallazgos + self.revision   # visita, reporte, responsable y acciones


def primera_fecha(base):
    """Anotación: la primera visita del sitio dentro del alcance (la búsqueda no debe moverla)."""
    return Subquery(base.filter(proyecto_id=OuterRef('proyecto_id')).order_by('fecha', 'id').values('fecha')[:1])


def completar_sitios(sitios, empresa):
    """A cada fila (con `CAMPOS_SITIO`, `inicio` y `ultima`) le agrega fase, estado y días transcurridos desde la
    primera visita; en una obra concluida la cuenta se detiene en la última."""
    terminados = estados.claves_que_cuentan(empresa, estados.CONCLUIDO)
    hoy = timezone.localdate()
    for s in sitios:
        fin = s['ultima'] if s['proyecto__estado'] in terminados else hoy
        s['dias'] = max((fin - s['inicio']).days, 0)
        s['estado_obra_info'] = estados.info(empresa, s['proyecto__estado'])
        fase = s['proyecto__fase']
        s['fase_obra_info'] = estados.info(empresa, fase, estados.FASES) if fase else None


def _clave(request, url_name):
    return f'{url_name}:{request.empresa.pk}'


def recordar_filtros(request, url_name, nombres):
    """Guarda cómo estaba la lista. Entrar sin filtros (por el menú) los borra."""
    filtros = {k: request.GET[k] for k in nombres if request.GET.get(k)}
    if request.session.get(_clave(request, url_name), {}) != filtros:
        request.session[_clave(request, url_name)] = filtros


def url_lista(request, url_name, proyecto_id=None):
    """La lista con los filtros recordados. Si eran de otro sitio que el del reporte (se llegó por otro camino),
    se muestra el sitio del reporte."""
    filtros = request.session.get(_clave(request, url_name), {})
    if proyecto_id and filtros.get('proyecto') not in (None, str(proyecto_id)):
        filtros = {'proyecto': proyecto_id}
    url = reverse(url_name)
    return f'{url}?{urlencode(filtros)}' if filtros else url
