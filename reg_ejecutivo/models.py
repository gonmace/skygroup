from django.conf import settings
from django.db import models


class ReporteEjecutivo(models.Model):
    """Reporte ejecutivo **del proyecto** (todos sus servicios con Supervisión Gabinete). Cada servicio aporta un reporte de
    Gabinete de respaldo (`fuentes`: {id del servicio: id del reporte}, por defecto el último emitido de cada uno). Casi todo
    sale solo de esos reportes (avance, curva S, hitos, riesgos, fotos…); aquí solo se guarda **lo que el Coordinador ajustó o
    completó** (`datos`: equipo, bloqueos, decisiones…). Una clave ausente en `datos` = se usa el valor automático, así que
    lo que cambie en Gabinete sigue llegando hasta que alguien lo corrija a mano."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='reportes_ejecutivos')
    proyecto = models.ForeignKey('proyectos.Proyecto', on_delete=models.CASCADE, related_name='reportes_ejecutivos')
    numero = models.PositiveIntegerField('N.º', help_text='Consecutivo dentro del proyecto.')
    fecha = models.DateField('Fecha de corte')
    fuentes = models.JSONField('Reporte de Gabinete de cada servicio', default=dict, blank=True)
    datos = models.JSONField(default=dict, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)
    # Se fija solo al pulsar «Guardar»: el PDF y el PowerPoint se descargan únicamente de un reporte ejecutivo guardado.
    guardado_en = models.DateTimeField('Guardado', null=True, blank=True)
    # Ids de los cambios y reclamos (`reg_gabinete_base.OrdenCambio`) cuyo detalle mostró este reporte al guardarlo: los
    # siguientes reportes del proyecto no los repiten por defecto.
    cambios_mostrados = models.JSONField('Solicitudes de cambio mostradas', default=list, blank=True)
    # Ids de las versiones de línea base (`reg_gabinete_base.LineaBase`, de la 1 en adelante) que explicó este reporte al guardarlo.
    bases_mostradas = models.JSONField('Versiones de línea base mostradas', default=list, blank=True)

    class Meta:
        verbose_name = 'Reporte ejecutivo'
        verbose_name_plural = 'Reportes ejecutivos'
        ordering = ['-fecha', '-numero']
        constraints = [models.UniqueConstraint(fields=['proyecto', 'numero'], name='reg_ejecutivo_numero_unico')]

    def __str__(self):
        return f'Reporte ejecutivo {self.numero} · {self.proyecto}'
