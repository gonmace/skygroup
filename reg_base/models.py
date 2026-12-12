"""Base común del módulo Reportes (código `reg`): modelo abstracto del reporte («registro» en el código)."""
import uuid
from datetime import date

from django.conf import settings
from django.contrib.contenttypes.fields import GenericRelation
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class TipoHabilitado(models.Model):
    """Un tipo de reporte (clave definida en código, ver `reg_base.tipos`) activo en una empresa."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='tipos_registro_activos')
    clave = models.SlugField('Tipo de reporte', max_length=50)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Tipo de reporte activo'
        verbose_name_plural = 'Tipos de reporte activos'
        constraints = [models.UniqueConstraint(fields=['empresa', 'clave'], name='reg_tipo_habilitado_unico')]

    def __str__(self):
        return f'{self.empresa} · {self.clave}'


class RevisionesMixin(models.Model):
    """Revisiones de un registro (opcional: lo añade a su modelo el tipo que las admita; ver `reg_base.revisiones`).

    Todas las revisiones de un mismo registro comparten `serie`. Cada una conserva SUS datos y fotos (se crean
    copiando la anterior) y un comentario de por qué se hizo; una sola es la VIGENTE: la que se muestra en las
    listas y la que cuenta para el proyecto."""

    serie = models.UUIDField('Serie de revisiones', default=uuid.uuid4, db_index=True, editable=False)
    rev_numero = models.PositiveSmallIntegerField('Revisión', default=0)
    rev_comentario = models.TextField('Comentario de la revisión', blank=True)
    rev_vigente = models.BooleanField('Revisión vigente', default=True, db_index=True)
    rev_origen = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
                                   verbose_name='Copiada de')

    class Meta:
        abstract = True

    @property
    def rev_etiqueta(self):
        return f'Rev. {self.rev_numero}'

    def revisiones(self):
        """Todas las revisiones del registro (no borradas), de la más antigua a la más nueva."""
        return type(self).objects.filter(empresa_id=self.empresa_id, serie=self.serie,
                                         is_deleted=False).order_by('rev_numero')

    def preparar_revision(self, origen):
        """Gancho: deja en `self` (copia aún sin guardar de `origen`) el estado propio del tipo para una revisión
        nueva (por ejemplo, volver a abierto). Por defecto la deja abierta."""
        if hasattr(self, 'concluido'):
            self.concluido = False

    def copiar_revision_extras(self, origen):
        """Gancho: copia lo que cuelga del registro y es propio del tipo (p. ej. sus hallazgos). `self` ya está guardado."""


class RegistroBase(models.Model):
    """Una visita/inspección de un proyecto, a cargo de un responsable. Base de TX/TSS y Construcción.

    Todo cuelga de la EMPRESA (`empresa`, denormalizada: sobrevive aunque el proyecto se borre y permite
    acotar cada consulta). Los borrados son lógicos."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='+')
    # SET_NULL: borrar un proyecto o usuario no debe eliminar en cascada datos de campo irrecuperables.
    proyecto = models.ForeignKey(
        'proyectos.Proyecto', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='%(app_label)s_%(class)s', verbose_name='Proyecto',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='%(app_label)s_%(class)s', verbose_name='Responsable',
    )
    fecha = models.DateField('Fecha del reporte', default=date.today)
    is_active = models.BooleanField('Activo', default=True)
    is_deleted = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    legacy_source = models.CharField(max_length=20, blank=True, editable=False)
    legacy_id = models.PositiveIntegerField(null=True, blank=True, editable=False, db_index=True)
    # Borrar físicamente un registro elimina sus fotos (y sus archivos, por la señal de Foto).
    fotos = GenericRelation('reg_fotos.Foto', related_query_name='registro_%(class)s')
    datos_pasos = GenericRelation('reg_actividades.DatoPaso', related_query_name='registro_%(class)s')

    class Meta:
        abstract = True
        ordering = ['-created_at']

    def clean(self):
        super().clean()
        if self.proyecto_id and self.empresa_id and self.proyecto.empresa_id != self.empresa_id:
            raise ValidationError({'proyecto': 'El proyecto pertenece a otra empresa.'})
        if self.user_id and self.empresa_id and self._asigna_responsable() and not self.puede_ser_responsable(
                self.user, self.empresa_id):
            raise ValidationError({'user': 'El responsable no pertenece a esta empresa.'})

    @staticmethod
    def puede_ser_responsable(user, empresa_id):
        return user.is_superuser or user.membresias.filter(empresa_id=empresa_id, activa=True).exists()

    def _asigna_responsable(self):
        """¿Se está poniendo o cambiando el responsable? Quien ya lo era sigue siéndolo aunque deje la empresa: su
        registro se puede concluir, formatear, eliminar o revisar."""
        origen = getattr(self, 'rev_origen_id', None) if self._state.adding else self.pk
        return not (origen and type(self)._base_manager.filter(pk=origen, user_id=self.user_id).exists())

    def soft_delete(self):
        self.is_deleted = True
        self.is_active = False
        self.updated_at = timezone.now()
        self.save(update_fields=['is_deleted', 'is_active', 'updated_at'])

    def restore(self):
        """Deshace `soft_delete`. Lanza ValidationError si ya existe otro reporte activo con la misma clave."""
        self.is_deleted = False
        self.is_active = True
        self.updated_at = timezone.now()
        self.save(update_fields=['is_deleted', 'is_active', 'updated_at'])

    @property
    def responsable_nombre(self):
        if not self.user:
            return '—'
        return self.user.get_full_name().strip() or self.user.email


class ServicioReportes(models.Model):
    """Un servicio del proyecto habilitado en Reportes, y qué supervisión se hace de él: Supervisión Campo
    (visitas) y/o Supervisión Gabinete (línea base y reporte semanal). Un proyecto está habilitado en Reportes si
    tiene al menos un servicio así (`reg_base.habilitacion`). Sin habilitar, las supervisiones no lo ofrecen."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='+')
    servicio = models.OneToOneField('proyectos.ServicioProyecto', on_delete=models.CASCADE, related_name='reportes')
    campo = models.BooleanField('Supervisión Campo', default=False)
    gabinete = models.BooleanField('Supervisión Gabinete', default=False)
    habilitado_en = models.DateTimeField(default=timezone.now)
    habilitado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name='+')
    # PMO responsable del servicio (una persona; sale en el Reporte ejecutivo). No es parte del equipo de supervisión: no
    # da acceso a los reportes ni ocupa un papel de `EquipoServicio`, así que puede ser también supervisor o especialista.
    pmo = models.ForeignKey('cuentas.Membresia', null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
                            verbose_name='PMO responsable')

    class Meta:
        verbose_name = 'Servicio habilitado en Reportes'
        verbose_name_plural = 'Servicios habilitados en Reportes'

    def __str__(self):
        return f'{self.servicio.proyecto} · {self.servicio}'


class EquipoServicio(models.Model):
    """Persona del equipo de supervisión de un servicio habilitado: supervisores (Rol Ejecutor en Reportes) y
    especialistas (Rol Especialista). Se fija en Reportes → Proyectos. Los supervisores son los responsables de los
    reportes del servicio y, con los especialistas, ven todos los reportes de ese servicio (`reg_base.alcance`)."""

    class Papel(models.TextChoices):
        SUPERVISOR = 'supervisor', 'Supervisor'
        ESPECIALISTA = 'especialista', 'Especialista'

    servicio = models.ForeignKey(ServicioReportes, on_delete=models.CASCADE, related_name='equipo')
    membresia = models.ForeignKey('cuentas.Membresia', on_delete=models.CASCADE, related_name='equipos_reportes',
                                  verbose_name='Persona')
    papel = models.CharField('Papel', max_length=20, choices=Papel.choices)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['servicio', 'papel', 'pk']
        verbose_name = 'Persona del equipo de un servicio'
        verbose_name_plural = 'Equipo de los servicios'
        constraints = [models.UniqueConstraint(fields=['servicio', 'membresia'], name='reg_equipo_persona_unica')]

    def __str__(self):
        return f'{self.servicio} · {self.membresia} ({self.get_papel_display()})'


class OrdenResumen(models.Model):
    """Orden de los proyectos en la tabla del Resumen de Reportes, propio de cada persona y empresa. `proyectos` es la
    lista de ids en el orden elegido; los proyectos que no figuran van después, en el orden de siempre."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='+')
    proyectos = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['usuario', 'empresa'], name='reg_orden_resumen_unico')]
