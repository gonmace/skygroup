"""Supervisión Gabinete (clave `gabinete-base`): informe semanal de supervisión, hecho en escritorio.

Supervisión Campo no mide avance (no tiene ítems, cantidades ni cronograma). Todo el avance, programado y real, nace
aquí: primero se HABILITA el proyecto con los valores del contrato que hacen falta para medir (no se carga el contrato),
sus ítems con cantidades y precios, el cronograma y los hitos. Eso es la línea base. Cada informe semanal registra la
cantidad ejecutada por ítem y se compara con la versión de la línea base vigente en su fecha de corte.
"""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Max, Q

from reg_base.estado import EstadoQuerySet
from reg_base.models import RegistroBase, RevisionesMixin

CLAVE = 'gabinete-base'
CERO = Decimal(0)
POSITIVO = [MinValueValidator(CERO)]


class ProyectoGabinete(models.Model):
    """Un servicio del proyecto habilitado para Supervisión Gabinete: su contrato y su línea base. Un proyecto con
    varios servicios (construcción, suministro, montaje…) tiene uno por servicio. Sin `habilitado_en` está a medio
    habilitar."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='+')
    proyecto = models.ForeignKey('proyectos.Proyecto', on_delete=models.CASCADE, related_name='gabinetes')
    servicio = models.OneToOneField('proyectos.ServicioProyecto', on_delete=models.CASCADE, related_name='gabinete',
                                    verbose_name='Servicio')
    presupuesto = models.DecimalField('Presupuesto del contrato', max_digits=16, decimal_places=2, validators=POSITIVO)
    fecha_inicio = models.DateField('Fecha de inicio (orden de proceder)')
    plazo_dias = models.PositiveIntegerField('Plazo (días calendario)', validators=[MinValueValidator(1)])
    moneda = models.CharField('Moneda', max_length=3, default='Bs')
    contratista = models.ForeignKey('empresas.Contratista', null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='+', verbose_name='Contratista')
    habilitado_en = models.DateTimeField('Habilitado el', null=True, blank=True, editable=False)
    habilitado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name='+', editable=False)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Proyecto de Supervisión Gabinete'
        verbose_name_plural = 'Proyectos de Supervisión Gabinete'
        ordering = ['proyecto__codigo', 'proyecto__nombre', 'servicio__orden', 'servicio_id']

    def __str__(self):
        return f'Gabinete · {self.proyecto} · {self.servicio}'

    @property
    def habilitado(self):
        return self.habilitado_en is not None

    @property
    def fecha_fin(self):
        """Fin contractual: el plazo cuenta el día de inicio."""
        return self.fecha_inicio + timedelta(days=self.plazo_dias - 1)

    def clean(self):
        super().clean()
        if self.proyecto_id and self.empresa_id and self.proyecto.empresa_id != self.empresa_id:
            raise ValidationError({'proyecto': 'El proyecto pertenece a otra empresa.'})
        if self.servicio_id and self.proyecto_id and self.servicio.proyecto_id != self.proyecto_id:
            raise ValidationError({'servicio': 'El servicio es de otro proyecto.'})
        if self.contratista_id and self.empresa_id and self.contratista.empresa_id != self.empresa_id:
            raise ValidationError({'contratista': 'El contratista pertenece a otra empresa.'})


class ItemContrato(models.Model):
    """Ítem de la planilla del contrato. Es la copia de TRABAJO: los informes miden contra la foto congelada en
    `LineaBase`, así que editar aquí no cambia nada hasta confirmar una versión nueva."""

    base = models.ForeignKey(ProyectoGabinete, on_delete=models.CASCADE, related_name='items')
    orden = models.PositiveIntegerField(default=0)
    agrupador = models.CharField('Capítulo o grupo', max_length=120, blank=True)
    codigo = models.CharField('Código', max_length=30, blank=True)
    descripcion = models.CharField('Descripción', max_length=300)
    unidad = models.CharField('Unidad', max_length=20)
    cantidad = models.DecimalField('Cantidad contratada', max_digits=16, decimal_places=4, validators=POSITIVO)
    precio_unitario = models.DecimalField('Precio unitario', max_digits=16, decimal_places=4, validators=POSITIVO)
    inicio = models.DateField('Inicio programado', null=True, blank=True)
    fin = models.DateField('Fin programado', null=True, blank=True)

    class Meta:
        verbose_name = 'Ítem del contrato'
        verbose_name_plural = 'Ítems del contrato'
        ordering = ['orden', 'pk']

    def __str__(self):
        return f'{self.codigo} {self.descripcion}'.strip()

    @property
    def monto(self):
        return (self.cantidad * self.precio_unitario).quantize(Decimal('0.01'))


class Hito(models.Model):
    """Un ítem o un grupo de ítems elegidos de la planilla. No tiene fechas ni estado propios: salen de sus ítems."""

    base = models.ForeignKey(ProyectoGabinete, on_delete=models.CASCADE, related_name='hitos')
    nombre = models.CharField('Nombre del hito', max_length=150)
    items = models.ManyToManyField(ItemContrato, related_name='hitos', verbose_name='Ítems')
    orden = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'Hito'
        verbose_name_plural = 'Hitos'
        ordering = ['orden', 'pk']

    def __str__(self):
        return self.nombre


class LineaBase(models.Model):
    """Versión congelada de la línea base (`datos`: presupuesto, plazo, ítems e hitos; ver `servicios.foto_base`).
    La 0 se crea al habilitar; las siguientes, al revisar la línea base por órdenes de cambio aprobadas."""

    base = models.ForeignKey(ProyectoGabinete, on_delete=models.CASCADE, related_name='versiones')
    version = models.PositiveIntegerField('Versión')
    vigente_desde = models.DateField('Vigente desde')
    motivo = models.CharField('Motivo', max_length=300, blank=True)
    datos = models.JSONField()
    creado = models.DateTimeField(auto_now_add=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name='+')

    class Meta:
        verbose_name = 'Versión de línea base'
        verbose_name_plural = 'Versiones de línea base'
        ordering = ['version']
        constraints = [models.UniqueConstraint(fields=['base', 'version'], name='gb_linea_base_version_unica')]

    def __str__(self):
        return f'{self.base} · versión {self.version}'


class OrdenCambio(models.Model):
    """Orden de cambio, trabajo adicional o ampliación de plazo. Sigue viva de un informe a otro."""

    class Tipo(models.TextChoices):
        CAMBIO = 'cambio', 'Orden de cambio'
        ADICIONAL = 'adicional', 'Trabajo adicional'
        PLAZO = 'plazo', 'Ampliación de plazo'

    class Estado(models.TextChoices):
        SOLICITADA = 'solicitada', 'Solicitada'
        REVISION = 'revision', 'En revisión'
        APROBADA = 'aprobada', 'Aprobada'
        RECHAZADA = 'rechazada', 'Rechazada'

    RESUELTOS = (Estado.APROBADA, Estado.RECHAZADA)

    base = models.ForeignKey(ProyectoGabinete, on_delete=models.CASCADE, related_name='cambios')
    numero = models.PositiveIntegerField('N°', default=0, editable=False)
    tipo = models.CharField('Tipo', max_length=10, choices=Tipo.choices, default=Tipo.CAMBIO)
    descripcion = models.TextField('Descripción')
    monto = models.DecimalField('Monto (+/−)', max_digits=16, decimal_places=2, default=CERO)
    dias = models.IntegerField('Días de plazo (+/−)', default=0)
    fecha_solicitud = models.DateField('Fecha de solicitud')
    estado = models.CharField('Estado', max_length=10, choices=Estado.choices, default=Estado.SOLICITADA)
    fecha_resolucion = models.DateField('Fecha de aprobación o rechazo', null=True, blank=True)
    # Versión de la línea base que ya recoge el cambio aprobado (vacía = falta revisar la línea base).
    linea_base = models.ForeignKey(LineaBase, null=True, blank=True, on_delete=models.SET_NULL, related_name='cambios',
                                   editable=False)

    class Meta:
        verbose_name = 'Cambio o reclamo'
        verbose_name_plural = 'Cambios y reclamos'
        ordering = ['numero']
        constraints = [models.UniqueConstraint(fields=['base', 'numero'], name='gb_cambio_numero_unico')]

    def __str__(self):
        return f'{self.codigo} · {self.get_tipo_display()}'

    @property
    def codigo(self):
        return f'OC-{self.numero:02d}'

    def estado_al(self, fecha):
        """Estado que tenía en `fecha`: una resolución posterior todavía no existía."""
        if self.estado in self.RESUELTOS and self.fecha_resolucion and self.fecha_resolucion > fecha:
            return self.Estado.REVISION
        return self.Estado(self.estado)

    def save(self, *args, **kwargs):
        if self._state.adding and not self.numero:
            self.numero = (OrdenCambio.objects.filter(base_id=self.base_id).aggregate(m=Max('numero'))['m'] or 0) + 1
        super().save(*args, **kwargs)


class PlanillaPago(models.Model):
    """Planilla (certificado) de pago. Su estado sale de las fechas, así un informe viejo la muestra como estaba."""

    base = models.ForeignKey(ProyectoGabinete, on_delete=models.CASCADE, related_name='planillas')
    numero = models.CharField('N° de planilla', max_length=30)
    monto = models.DecimalField('Monto', max_digits=16, decimal_places=2, validators=POSITIVO)
    presentada = models.DateField('Presentada')
    aprobada = models.DateField('Aprobada', null=True, blank=True)
    pagada = models.DateField('Pagada', null=True, blank=True)

    class Meta:
        verbose_name = 'Planilla de pago'
        verbose_name_plural = 'Planillas de pago'
        ordering = ['presentada', 'pk']

    def __str__(self):
        return f'Planilla {self.numero}'

    def estado_al(self, fecha):
        """('pagada' | 'aprobada' | 'presentada', texto) a la fecha."""
        if self.pagada and self.pagada <= fecha:
            return 'pagada', 'Pagada'
        if self.aprobada and self.aprobada <= fecha:
            return 'aprobada', 'Aprobada'
        return 'presentada', 'Presentada'


class RegGabineteBaseQuerySet(EstadoQuerySet, models.QuerySet):
    def vigentes(self):
        return self.filter(rev_vigente=True)


class RegGabineteBase(RegistroBase, RevisionesMixin):
    """Informe semanal de un proyecto habilitado. `concluido` significa EMITIDO: queda de solo lectura.
    `fecha` (de `RegistroBase`) es la fecha de corte del informe."""

    # Servicio del proyecto que mide el informe (cada servicio tiene su línea base y su numeración).
    servicio = models.ForeignKey('proyectos.ServicioProyecto', null=True, on_delete=models.SET_NULL,
                                 related_name='informes_gabinete', verbose_name='Servicio')
    numero = models.PositiveIntegerField('N° de informe', default=0, editable=False)
    periodo_desde = models.DateField('Período desde', editable=False)
    concluido = models.BooleanField('Emitido', default=False, db_index=True)
    emitido_en = models.DateTimeField('Emitido el', null=True, blank=True, editable=False)
    emitido_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='+', verbose_name='Emitido por', editable=False)

    ETAPAS_OPCIONALES = ()
    objects = RegGabineteBaseQuerySet.as_manager()

    class Meta:
        verbose_name = 'Informe de gabinete'
        verbose_name_plural = 'Informes de gabinete'
        ordering = ['-fecha', '-id']
        constraints = [
            models.UniqueConstraint(fields=['empresa', 'servicio', 'numero', 'rev_numero'],
                                    condition=Q(is_deleted=False), name='gb_informe_numero_rev_unico'),
            models.UniqueConstraint(fields=['empresa', 'servicio', 'fecha'],
                                    condition=Q(rev_vigente=True, is_deleted=False), name='gb_informe_corte_unico'),
            models.UniqueConstraint(fields=['serie', 'rev_numero'], name='gb_serie_rev_unica'),
            models.UniqueConstraint(fields=['serie'], condition=Q(rev_vigente=True, is_deleted=False),
                                    name='gb_una_vigente_por_serie'),
        ]

    def __str__(self):
        return f'Informe semanal {self.numero} · {self.proyecto or "—"} · {self.servicio} · {self.fecha:%d/%m/%Y}'

    @property
    def fecha_corte(self):
        return self.fecha

    def save(self, *args, **kwargs):
        if self._state.adding and not self.numero:
            ultimo = type(self).objects.filter(empresa_id=self.empresa_id, servicio_id=self.servicio_id,
                                               is_deleted=False).aggregate(m=Max('numero'))['m']
            self.numero = (ultimo or 0) + 1
        self.full_clean()
        super().save(*args, **kwargs)

    def preparar_revision(self, origen):
        self.concluido = False
        self.emitido_en = self.emitido_por = None

    @property
    def es_vigente(self):
        return self.rev_vigente

    def referencia_pdf(self):
        return f'informe {self.numero} · {self.rev_etiqueta}'
