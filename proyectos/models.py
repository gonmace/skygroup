from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class ProyectoQuerySet(models.QuerySet):
    def de_empresa(self, empresa):
        return self.filter(empresa=empresa)

    def activos(self):
        return self.filter(is_deleted=False)


class TipoProyecto(models.Model):
    """Tipos definidos por cada empresa (en reg: «Poste», «Torre»)."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='tipos_proyecto')
    nombre = models.CharField('Nombre', max_length=60)
    descripcion = models.CharField('Descripción', max_length=200, blank=True)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['empresa', 'orden', 'nombre']
        verbose_name = 'Tipo de estructura'
        verbose_name_plural = 'Tipos de estructura'
        constraints = [
            models.UniqueConstraint(Lower('nombre'), 'empresa', name='proyectos_tipo_nombre_unico'),
        ]

    def __str__(self):
        return self.nombre

    @property
    def color_idx(self):
        """0-5: tono estable de la insignia (clase `.badge-tipo-N` en styles.css), derivado de la pk."""
        return self.pk % 6


class Proyecto(models.Model):
    """Proyecto único por empresa, usado directamente por Reportes, Tareas y Jornadas.
    (En reg se llama «Sitio»: es solo el término configurable de la empresa.)"""

    class Estado(models.TextChoices):
        """Los estados por defecto: cómo marcha el proyecto (la etapa es la `fase`). Cada empresa puede definir su
        propia lista: ver `proyectos.estados`."""

        SIN_INICIAR = 'SIN_INICIAR', 'Sin iniciar'
        EN_CURSO = 'EN_CURSO', 'En curso'
        PARALIZADO = 'PARALIZADO', 'Paralizado'
        STAND_BY = 'STAND_BY', 'Postergado'
        CONCLUIDO = 'CONCLUIDO', 'Concluido'
        CANCELADO = 'CANCELADO', 'Cancelado'

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='proyectos')
    nombre = models.CharField('Nombre', max_length=160)
    codigo = models.CharField('Código', max_length=40, blank=True)
    codigo_operador = models.CharField('Código del operador', max_length=60, blank=True)
    tipo = models.ForeignKey(TipoProyecto, verbose_name='Tipo de estructura', null=True, blank=True, on_delete=models.PROTECT, related_name='proyectos')
    estado = models.CharField('Estado', max_length=12, default=Estado.SIN_INICIAR)   # clave; la lista es de cada empresa
    fase = models.CharField('Fase', max_length=12, blank=True)   # clave; opcional, la lista es de cada empresa
    # La pone `save()` cuando cambia el estado; vacía = anterior a este registro. Solo el superusuario la corrige.
    fecha_estado = models.DateField('Fecha del estado', null=True, blank=True)
    # Quién cambió el estado por última vez (Coordinador al editar el proyecto o supervisor desde Supervisión Campo).
    estado_por = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name='Estado cambiado por', null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='+')
    estado_motivo = models.TextField('Motivo del cambio de estado', blank=True)   # obligatorio para el supervisor
    region = models.CharField('Región', max_length=80, blank=True)
    comuna = models.CharField('Comuna', max_length=80, blank=True)
    ciudad = models.CharField('Ciudad/Sede/Localidad', max_length=80, blank=True)
    descripcion = models.TextField('Descripción', blank=True)
    # Datos de la cartera de inversión (planilla oficial de la empresa). Todos opcionales.
    gestion = models.PositiveSmallIntegerField('Gestión', null=True, blank=True)
    tipo_inversion = models.CharField('Tipo de inversión', max_length=20, blank=True)
    solicitante = models.CharField('Solicitante', max_length=60, blank=True)
    cuenta = models.CharField('Cuenta', max_length=60, blank=True)   # registro SAP u otro que identifique al proyecto
    presupuesto = models.DecimalField('Presupuesto', max_digits=16, decimal_places=2, null=True, blank=True)
    is_deleted = models.BooleanField(default=False, db_index=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)
    # Trazabilidad para los futuros importadores.
    legacy_source = models.CharField(max_length=20, blank=True, editable=False)
    legacy_id = models.PositiveIntegerField(null=True, blank=True, editable=False, db_index=True)

    objects = ProyectoQuerySet.as_manager()

    class Meta:
        ordering = ['empresa', 'nombre']
        verbose_name = 'Proyecto'
        verbose_name_plural = 'Proyectos'
        constraints = [
            # Único solo entre activos: permite recrear un código tras borrar (soft delete).
            models.UniqueConstraint(
                Lower('codigo'), 'empresa', condition=models.Q(is_deleted=False) & ~models.Q(codigo=''),
                name='proyectos_codigo_unico_activo',
            ),
        ]

    def __str__(self):
        return f'{self.codigo} · {self.nombre}' if self.codigo else self.nombre

    def save(self, *args, **kwargs):
        """Al crear el proyecto o cambiar su estado se anota la fecha de hoy, salvo que en el mismo guardado se haya
        indicado otra. Cubre todo lo que guarda con `save()`; un `QuerySet.update()` no pasa por aquí."""
        campos = kwargs.get('update_fields')
        if campos is None or 'estado' in campos:
            antes = (type(self).objects.filter(pk=self.pk).values_list('estado', 'fecha_estado').first()
                     if self.pk else None)
            if antes is None:
                self.fecha_estado = self.fecha_estado or timezone.localdate()
            elif antes[0] != self.estado:
                if self.fecha_estado == antes[1]:
                    self.fecha_estado = timezone.localdate()
                if campos is not None:
                    kwargs['update_fields'] = [*campos, 'fecha_estado']
        super().save(*args, **kwargs)

    def heredar_estado_en_servicios(self):
        """Proyectos manda: al cambiar ahí el Estado, los servicios pierden el suyo y vuelven a heredar el del proyecto."""
        self.servicios.exclude(estado='').update(estado='', fecha_estado=None, estado_por=None, estado_motivo='')

    @property
    def estado_info(self):
        """Nombre y colores del estado según la empresa. En listas, usar `select_related('empresa')`."""
        from .estados import info
        return info(self.empresa, self.estado)

    def get_estado_display(self):
        return self.estado_info['nombre']

    @property
    def fase_info(self):
        from .estados import FASES, info
        return info(self.empresa, self.fase, FASES) if self.fase else None

    @property
    def coordenada_principal(self):
        """(lat, lon) de la primera ubicación del proyecto, o (None, None)."""
        u = self.ubicaciones.first()
        return (u.lat, u.lon) if u else (None, None)

    def clean(self):
        if self.tipo_id and self.empresa_id and self.tipo.empresa_id != self.empresa_id:
            raise ValidationError({'tipo': 'El tipo pertenece a otra empresa.'})


class ProyectoUbicacion(models.Model):
    """Ubicaciones adicionales de un proyecto (referencia, ingeniería, construcción…)."""

    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='ubicaciones')
    etiqueta = models.CharField(max_length=60)
    lat = models.DecimalField(max_digits=9, decimal_places=6)
    lon = models.DecimalField(max_digits=9, decimal_places=6)

    class Meta:
        verbose_name = 'Ubicación de proyecto'
        verbose_name_plural = 'Ubicaciones de proyecto'
        constraints = [
            models.UniqueConstraint(fields=['proyecto', 'etiqueta'], name='proyectos_ubicacion_unica'),
        ]

    def __str__(self):
        return f'{self.proyecto.codigo or self.proyecto.nombre} · {self.etiqueta}'


class AsignacionQuerySet(models.QuerySet):
    def vigentes(self):
        """Las que rigen hoy: ya empezaron y no han terminado (`hasta` incluido)."""
        hoy = timezone.localdate()
        return self.filter(models.Q(hasta__isnull=True) | models.Q(hasta__gte=hoy), desde__lte=hoy)

    def de_usuario(self, user):
        """Las de una persona cuya membresía sigue activa."""
        return self.filter(membresia__user=user, membresia__activa=True)


class AsignacionProyecto(models.Model):
    """Quién participa en un proyecto. No es información del proyecto: cambia en el tiempo y da acceso (chat del
    proyecto, APU pendientes). Para quitar a alguien conservando el historial se le pone fecha en `hasta`.
    Para saber quién tiene acceso hoy usar siempre `AsignacionProyecto.objects.vigentes()`."""

    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='asignaciones')
    membresia = models.ForeignKey('cuentas.Membresia', verbose_name='Persona', on_delete=models.CASCADE,
                                  related_name='asignaciones')
    papel = models.CharField('Papel', max_length=60, blank=True)      # «Supervisor», «Responsable»…
    desde = models.DateField('Desde', default=timezone.localdate)
    hasta = models.DateField('Hasta', null=True, blank=True)          # vacío = sigue asignada

    objects = AsignacionQuerySet.as_manager()

    class Meta:
        ordering = ['proyecto', '-desde', 'pk']
        verbose_name = 'Asignación a proyecto'
        verbose_name_plural = 'Asignaciones a proyectos'
        constraints = [
            # Una sola asignación abierta por persona y proyecto; las terminadas quedan como historial.
            models.UniqueConstraint(fields=['proyecto', 'membresia'], condition=models.Q(hasta__isnull=True),
                                    name='proyectos_asignacion_abierta_unica'),
            models.CheckConstraint(condition=models.Q(hasta__isnull=True) | models.Q(hasta__gte=models.F('desde')),
                                   name='proyectos_asignacion_fechas'),
        ]

    def __str__(self):
        return f'{self.proyecto} · {self.membresia}' + (f' ({self.papel})' if self.papel else '')

    def clean(self):
        if self.proyecto_id and self.membresia_id and self.proyecto.empresa_id != self.membresia.empresa_id:
            raise ValidationError({'membresia': 'La persona pertenece a otra empresa.'})



class ServicioProyectoQuerySet(models.QuerySet):
    def activos(self):
        return self.filter(activo=True)


class ServicioProyecto(models.Model):
    """Un servicio del proyecto, con su propio contrato (contratista, monto, plazo y línea base en Supervisión
    Gabinete). Una obra civil suele tener uno solo; un proyecto industrial, varios (construcción, suministro e
    importación, montaje…). Supervisión Campo y Gabinete solo usan los habilitados en Reportes → Proyectos
    (`reg_base.ServicioReportes`); Construcción, si el proyecto no tiene ninguno, crea «Servicio 1»
    (`servicio_por_defecto`). Con un solo servicio no se muestra ni se pregunta."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='+')
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='servicios')
    nombre = models.CharField('Nombre', max_length=120)
    contratista = models.ForeignKey('empresas.Contratista', null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='+', verbose_name='Contratista')
    # Respaldo del servicio: con contrato o solo con orden de compra (OC). El número de OC nunca es obligatorio, pero
    # siempre debería registrarse (con o sin contrato).
    con_contrato = models.BooleanField('Con contrato', default=True,
                                       help_text='Apagado: el servicio se respalda solo con su orden de compra (OC).')
    numero_oc = models.CharField('N.º de OC', max_length=60, blank=True, help_text='Número de la orden de compra.')
    fecha_inicio = models.DateField('Fecha de inicio (orden de proceder)', null=True, blank=True)
    # Estado propio del servicio (En curso, Paralizado…): vacío = el del proyecto. La Fase es solo del proyecto.
    estado = models.CharField('Estado', max_length=12, blank=True)
    fecha_estado = models.DateField('Fecha del estado', null=True, blank=True)
    estado_por = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name='Estado cambiado por', null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='+')
    estado_motivo = models.TextField('Motivo del cambio de estado', blank=True)
    orden = models.PositiveSmallIntegerField(default=0)
    activo = models.BooleanField('Activo', default=True)
    creado = models.DateTimeField(auto_now_add=True)

    objects = ServicioProyectoQuerySet.as_manager()

    class Meta:
        ordering = ['proyecto', 'orden', 'pk']
        verbose_name = 'Servicio del proyecto'
        verbose_name_plural = 'Servicios del proyecto'
        constraints = [
            models.UniqueConstraint(Lower('nombre'), 'proyecto', name='proyectos_servicio_nombre_unico'),
        ]

    def __str__(self):
        return self.nombre

    @property
    def estado_efectivo(self):
        """Clave del estado del servicio: el suyo, o el del proyecto si no tiene propio."""
        return self.estado or self.proyecto.estado

    @property
    def estado_efectivo_info(self):
        from .estados import info
        return info(self.proyecto.empresa, self.estado_efectivo)

    @property
    def estado_origen(self):
        """(fecha, persona, motivo) del estado que rige: el del servicio o, heredado, el del proyecto."""
        o = self if self.estado else self.proyecto
        return o.fecha_estado, o.estado_por, o.estado_motivo

    def cambiar_estado(self, nuevo, usuario, motivo=''):
        """Fija el estado propio del servicio (queda quién, cuándo y por qué)."""
        self.estado, self.estado_por, self.estado_motivo = nuevo, usuario, motivo
        self.fecha_estado = timezone.localdate()
        self.save(update_fields=['estado', 'estado_por', 'estado_motivo', 'fecha_estado'])

    @property
    def respaldo(self):
        """«Contrato · OC 123», «Contrato · sin OC», «Solo orden de compra · OC 123» o «Sin contrato · sin OC»."""
        oc = f'OC {self.numero_oc}' if self.numero_oc else 'sin OC'
        return f'Contrato · {oc}' if self.con_contrato else f'Solo orden de compra · {oc}' if self.numero_oc else 'Sin contrato · sin OC'

    def clean(self):
        if self.proyecto_id and self.empresa_id and self.proyecto.empresa_id != self.empresa_id:
            raise ValidationError({'proyecto': 'El proyecto pertenece a otra empresa.'})
        if self.contratista_id and self.empresa_id and self.contratista.empresa_id != self.empresa_id:
            raise ValidationError({'contratista': 'El contratista pertenece a otra empresa.'})


    @staticmethod
    def nombre_libre(proyecto):
        """«Servicio N» con el primer N que el proyecto no usa."""
        usados = {n.lower() for n in proyecto.servicios.values_list('nombre', flat=True)}
        n = 1
        while f'servicio {n}' in usados:
            n += 1
        return f'Servicio {n}'

    @property
    def en_uso(self):
        """Tiene línea base de gabinete o reportes de campo: no se elimina, se desactiva."""
        from django.apps import apps
        for etiqueta, modelo in (('reg_gabinete_base', 'ProyectoGabinete'), ('reg_gabinete_base', 'RegGabineteBase'),
                                 ('reg_construccion', 'RegConstruccion'),
                                 ('reg_construccion_base', 'RegConstruccionBase')):
            try:
                M = apps.get_model(etiqueta, modelo)
            except LookupError:
                continue
            if M._base_manager.filter(servicio=self).exists():
                return True
        return False


def servicio_por_defecto(proyecto):
    """El servicio que se usa cuando no hay que preguntar: el único activo; sin ninguno, crea «Servicio 1».
    Con dos o más devuelve None (hay que elegir)."""
    activos = list(proyecto.servicios.activos()[:2])
    if len(activos) == 1:
        return activos[0]
    if activos:
        return None
    return ServicioProyecto.objects.create(empresa_id=proyecto.empresa_id, proyecto=proyecto,
                                           nombre=ServicioProyecto.nombre_libre(proyecto))
