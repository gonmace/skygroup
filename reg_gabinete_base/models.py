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
    # Umbrales de control del cronograma (PMBOK: plan de gestión del cronograma del servicio). Relativos, para cualquier proyecto.
    spi_tolerado = models.DecimalField('SPI tolerado', max_digits=4, decimal_places=2, default='0.90',
                                       help_text='Desde este SPI no se reporta atraso (0,90 = ±10 %).')
    spi_critico = models.DecimalField('SPI crítico', max_digits=4, decimal_places=2, default='0.80',
                                      help_text='Por debajo, y con atraso fuera de tolerancia, el estado es «Crítico».')
    atraso_tolerado_pct = models.DecimalField('Atraso tolerado (% del plazo)', max_digits=4, decimal_places=1, default='3.0',
                                              help_text='Un atraso de hasta este % del plazo del contrato se considera en plazo.')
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
    """Momento clave de la obra. Dos tipos:
    - **De ítems**: uno o varios ítems de la planilla; su fecha y su avance salen de ellos (`fecha` vacía).
    - **Con fecha propia**: sin ítems (aprobación de planos, entrega de otro contratista, un permiso…), con `fecha`.
    `cumplido` es la fecha real en que se cumplió; la marca el supervisor en el reporte semanal y,
    como en las planillas de pago, cada reporte lo ve cumplido solo si esa fecha no pasa de su corte."""

    base = models.ForeignKey(ProyectoGabinete, on_delete=models.CASCADE, related_name='hitos')
    nombre = models.CharField('Nombre del hito', max_length=150)
    items = models.ManyToManyField(ItemContrato, related_name='hitos', verbose_name='Ítems', blank=True)
    fecha = models.DateField('Fecha programada', null=True, blank=True)
    cumplido = models.DateField('Cumplido el', null=True, blank=True)
    orden = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'Hito'
        verbose_name_plural = 'Hitos'
        ordering = ['orden', 'pk']

    def __str__(self):
        return self.nombre


class LineaBase(models.Model):
    """Versión congelada de la línea base (`datos`: presupuesto, plazo, ítems e hitos; ver `servicios.foto_base`).
    La 0 se crea al habilitar; las siguientes salen de una `ActualizacionBase` aprobada por el Coordinador."""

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
    """Solicitud de cambio o reclamo: una necesidad **identificada** para que se conozca (cantidades, actividades nuevas,
    suspensión) con su impacto en precio y plazo. No modifica el contrato ni la línea base: la actividad puede ejecutarse
    antes de la orden de cambio, que es otro proceso. Sigue viva de un informe a otro."""

    class Tipo(models.TextChoices):
        CANTIDADES = 'cantidades', 'Modificar cantidades'
        NUEVAS = 'nuevas', 'Agregar actividades'
        SUSPENSION = 'suspension', 'Suspender la obra'
        # Impactos (dos casillas aparte en el formulario; se guardan junto con los tipos).
        PRESUPUESTO = 'presupuesto', 'Impacto en el precio'
        PLAZO = 'plazo', 'Impacto en el plazo'

    IMPACTOS = ('presupuesto', 'plazo')
    AYUDAS = {'cantidades': 'Más o menos de lo contratado, o dejar de hacer algo', 'nuevas': 'Trabajo que no está en el contrato',
              'suspension': 'La obra se detiene por un tiempo',
              'presupuesto': 'Sube o baja el monto del contrato', 'plazo': 'Cambia la fecha de fin'}

    class Accion(models.TextChoices):
        CANTIDAD = 'cantidad', 'Modificar cantidad (+/−)'
        NUEVA = 'nueva', 'Agregar actividad'
        SUPRIMIR = 'suprimir', 'Quitar actividad'

    class Estado(models.TextChoices):
        # Seguimiento de la solicitud (no aprueba nada: el cambio formal del contrato es otro proceso).
        SOLICITADA = 'solicitada', 'Identificada'
        APROBADA = 'aprobada', 'Resuelta'
        RECHAZADA = 'rechazada', 'Descartada'

    RESUELTOS = (Estado.APROBADA, Estado.RECHAZADA)

    base = models.ForeignKey(ProyectoGabinete, on_delete=models.CASCADE, related_name='cambios')
    numero = models.PositiveIntegerField('N°', default=0, editable=False)
    tipos = models.JSONField('Tipo de solicitud', default=list, blank=True)
    descripcion = models.TextField('Necesidad identificada')
    # Tabla opcional de ítems afectados (informativa): [{accion, item, codigo, descripcion, unidad, cantidad, precio_unitario}].
    items = models.JSONField('Ítems afectados', default=list, blank=True)
    monto = models.DecimalField('Monto (+/−)', max_digits=16, decimal_places=2, default=CERO)
    dias = models.IntegerField('Días de plazo (+/−)', default=0)
    fecha_solicitud = models.DateField('Fecha de identificación')
    estado = models.CharField('Estado', max_length=10, choices=Estado.choices, default=Estado.SOLICITADA)
    fecha_resolucion = models.DateField('Fecha de cierre', null=True, blank=True)
    # Cada cambio de estado con su comentario: [{fecha 'dd/mm/aaaa', de, a, comentario, por, reporte (N°)}].
    historial = models.JSONField('Seguimiento', default=list, blank=True)

    class Meta:
        verbose_name = 'Solicitud de cambio'
        verbose_name_plural = 'Solicitudes de cambio'
        ordering = ['numero']
        constraints = [models.UniqueConstraint(fields=['base', 'numero'], name='gb_cambio_numero_unico')]

    def __str__(self):
        return f'{self.codigo} · {self.tipos_texto}'

    @property
    def codigo(self):
        return f'CR-{self.numero:02d}'

    @property
    def tipos_etiquetas(self):
        etiquetas = dict(self.Tipo.choices)
        return [etiquetas[t] for t in self.Tipo.values if t in (self.tipos or []) and t in etiquetas]

    @property
    def que_cambia(self):
        """Solo los tipos de cambio (sin las casillas de impacto en precio y plazo)."""
        etiquetas = dict(self.Tipo.choices)
        return [etiquetas[t] for t in self.Tipo.values if t in (self.tipos or []) and t not in self.IMPACTOS]

    @property
    def tipos_texto(self):
        return ' · '.join(self.tipos_etiquetas) or 'Sin tipo'

    @staticmethod
    def impacto_item(accion, cantidad, precio):
        """Monto de una fila de ítems: nueva = +cantidad×P.U.; cantidad = variación (±)×P.U.; suprimir = −cantidad contratada×P.U."""
        c, p = Decimal(str(cantidad or 0)), Decimal(str(precio or 0))
        valor = abs(c) * p if accion == 'suprimir' else c * p
        return (-valor if accion == 'suprimir' else valor).quantize(Decimal('0.01'))

    @property
    def items_filas(self):
        return [{**f, 'monto': self.impacto_item(f.get('accion'), f.get('cantidad'), f.get('precio_unitario')),
                 'con_precio': Decimal(str(f.get('precio_unitario') or 0)) > 0,
                 'accion_texto': dict(self.Accion.choices).get(f.get('accion'), '')} for f in (self.items or [])]

    @property
    def con_precios(self):
        """True si algún ítem afectado trae precio unitario (sin precios no hay monto ni total que mostrar)."""
        return any(Decimal(str(f.get('precio_unitario') or 0)) > 0 for f in (self.items or []))

    @property
    def items_total(self):
        return sum((f['monto'] for f in self.items_filas), CERO)

    def estado_al(self, fecha):
        """Estado que tenía en `fecha`: una resolución posterior todavía no existía."""
        if self.estado in self.RESUELTOS and self.fecha_resolucion and self.fecha_resolucion > fecha:
            return self.Estado.SOLICITADA   # todavía no estaba resuelto
        return self.Estado(self.estado)

    def save(self, *args, **kwargs):
        if self._state.adding and not self.numero:
            self.numero = (OrdenCambio.objects.filter(base_id=self.base_id).aggregate(m=Max('numero'))['m'] or 0) + 1
        super().save(*args, **kwargs)


class ActualizacionBase(models.Model):
    """Trámite para actualizar la línea base de un servicio ya vigente (PMBOK: control integrado de cambios). La base solo
    cambia con un cambio **aprobado**: el supervisor del servicio la prepara sobre las tablas de trabajo y la envía; el
    Coordinador la aprueba (nace una `LineaBase` nueva) o la devuelve. Cada una guarda el documento que la respalda
    (contrato modificatorio, orden de cambio, orden de trabajo…) y las solicitudes de cambio que atiende, que al aprobarla
    quedan Resueltos. Solo hay una abierta por servicio."""

    class Estado(models.TextChoices):
        PREPARACION = 'preparacion', 'En preparación'
        ENVIADA = 'enviada', 'Por aprobar'
        APROBADA = 'aprobada', 'Aprobada'
        DESCARTADA = 'descartada', 'Descartada'

    ABIERTAS = (Estado.PREPARACION, Estado.ENVIADA)

    class Documento(models.TextChoices):
        CONTRATO = 'contrato', 'Contrato modificatorio'
        ORDEN_CAMBIO = 'orden_cambio', 'Orden de cambio'
        ORDEN_TRABAJO = 'orden_trabajo', 'Orden de trabajo'
        OTRO = 'otro', 'Otro documento'

    base = models.ForeignKey(ProyectoGabinete, on_delete=models.CASCADE, related_name='actualizaciones')
    estado = models.CharField('Estado', max_length=12, choices=Estado.choices, default=Estado.PREPARACION)
    documento_tipo = models.CharField('Documento de respaldo', max_length=14, choices=Documento.choices)
    documento_otro = models.CharField('Nombre del documento', max_length=100, blank=True,
                                      help_text='Solo si el documento es «Otro documento».')
    documento_numero = models.CharField('N° del documento', max_length=60, blank=True)
    documento_fecha = models.DateField('Fecha del documento')
    motivo = models.CharField('Motivo', max_length=300)
    vigente_desde = models.DateField('Rige desde')
    cambios = models.ManyToManyField(OrdenCambio, blank=True, related_name='actualizaciones', verbose_name='Solicitudes de cambio que atiende')
    preparada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    creada = models.DateTimeField(auto_now_add=True)
    enviada_en = models.DateTimeField(null=True, blank=True)
    revisada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    revisada_en = models.DateTimeField(null=True, blank=True)
    # Cada devolución del Coordinador: [{fecha 'dd/mm/aaaa', por, comentario}].
    devoluciones = models.JSONField(default=list, blank=True)
    version = models.OneToOneField(LineaBase, null=True, blank=True, on_delete=models.SET_NULL, related_name='actualizacion')

    class Meta:
        verbose_name = 'Actualización de la línea base'
        verbose_name_plural = 'Actualizaciones de la línea base'
        ordering = ['-creada', '-pk']
        constraints = [models.UniqueConstraint(fields=['base'], condition=Q(estado__in=['preparacion', 'enviada']),
                                               name='gb_actualizacion_abierta_unica')]

    def __str__(self):
        return f'{self.base} · {self.documento}'

    @property
    def documento(self):
        """«Contrato modificatorio N° 2 del 05/12/2026» (sin «N° …» si no se indicó el número)."""
        numero = f' N° {self.documento_numero}' if self.documento_numero else ''
        nombre = self.documento_otro if self.documento_tipo == self.Documento.OTRO and self.documento_otro else self.get_documento_tipo_display()
        return f'{nombre}{numero} del {self.documento_fecha:%d/%m/%Y}'

    @property
    def abierta(self):
        return self.estado in self.ABIERTAS


class ComentarioObservacion(models.Model):
    """Comentario del supervisor sobre una observación de campo que sigue abierta, hecho en el capítulo Calidad de un
    reporte (uno por observación y reporte). No cierra ni modifica la observación: la complementa; con el comentario, la
    observación pendiente cuenta como atendida en ese reporte."""

    hallazgo = models.ForeignKey('reg_construccion_base.Hallazgo', on_delete=models.CASCADE, related_name='comentarios_gabinete')
    informe = models.ForeignKey('RegGabineteBase', on_delete=models.CASCADE, related_name='comentarios_observaciones')
    texto = models.TextField('Comentario')
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Comentario de observación'
        verbose_name_plural = 'Comentarios de observaciones'
        constraints = [models.UniqueConstraint(fields=['hallazgo', 'informe'], name='gb_comentario_obs_unico')]

    def __str__(self):
        return f'Comentario de {self.hallazgo.codigo}'


class CierreObservacion(models.Model):
    """Observación de Supervisión Campo cerrada desde el capítulo Calidad de un reporte de Gabinete, con su argumento y sus
    imágenes (fotos del reporte, etapa `gb_cierre-<observación>`). Cierra de verdad la observación (fecha = corte); se puede
    reabrir mientras el reporte donde se cerró no esté emitido."""

    hallazgo = models.OneToOneField('reg_construccion_base.Hallazgo', on_delete=models.CASCADE, related_name='cierre_gabinete')
    informe = models.ForeignKey('RegGabineteBase', on_delete=models.CASCADE, related_name='cierres')
    argumento = models.TextField('Argumento del cierre')
    # Estado que tenía la observación antes de cerrarla (para reabrirla).
    estado_previo = models.CharField(max_length=10, editable=False)
    cerrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Cierre de observación'
        verbose_name_plural = 'Cierres de observaciones'

    def __str__(self):
        return f'Cierre de {self.hallazgo.codigo}'

    @property
    def etapa_fotos(self):
        return f'gb_cierre-{self.hallazgo_id}'

    def fotos(self):
        from django.contrib.contenttypes.models import ContentType
        from reg_fotos.models import Foto
        return Foto.objects.filter(content_type=ContentType.objects.get_for_model(RegGabineteBase),
                                   object_id=self.informe_id, etapa=self.etapa_fotos).order_by('orden', 'id')


class PlanillaPago(models.Model):
    """Planilla (certificado) de pago o anticipo. Su estado sale de las fechas, así un informe viejo la muestra como estaba.
    Un anticipo (adelanto) se paga pero no es avance de obra: no cuenta como certificado ni baja el saldo del presupuesto."""

    class Tipo(models.TextChoices):
        AVANCE = 'avance', 'Planilla de avance'
        ANTICIPO = 'anticipo', 'Anticipo'

    base = models.ForeignKey(ProyectoGabinete, on_delete=models.CASCADE, related_name='planillas')
    tipo = models.CharField('Tipo', max_length=10, choices=Tipo.choices, default=Tipo.AVANCE)
    numero = models.CharField('N° de planilla', max_length=30, blank=True)
    monto = models.DecimalField('Monto', max_digits=16, decimal_places=2, validators=POSITIVO)
    presentada = models.DateField('Presentada')
    aprobada = models.DateField('Aprobada', null=True, blank=True)
    pagada = models.DateField('Pagada', null=True, blank=True)

    class Meta:
        verbose_name = 'Planilla de pago'
        verbose_name_plural = 'Planillas de pago'
        ordering = ['presentada', 'pk']

    def __str__(self):
        return f'{"Anticipo" if self.es_anticipo else "Planilla"} {self.numero}'

    @property
    def es_anticipo(self):
        return self.tipo == self.Tipo.ANTICIPO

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
