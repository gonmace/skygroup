"""Evaluación de desempeño del personal por evaluadores externos (p. ej. el cliente).

Una **ronda** fija el período: se evalúa al personal activo de Asistencia (`servicios.perfiles_evaluables`) y el período `desde`–`hasta` es el de
las estadísticas que ve el evaluador. Cada **evaluador** es externo (sin cuenta): entra con el enlace personal que
recibe por correo (`token`). Una **asignación** es el par evaluador → evaluado y guarda sus **respuestas**.
Los **criterios** se copian a la ronda al crearla (`cuestionario.copiar_a`), así cada ronda queda congelada.
"""
import secrets
import unicodedata

from django.conf import settings
from django.db import models


def nuevo_token():
    return secrets.token_urlsafe(32)


def normalizar(texto):
    """Minúsculas y sin tildes, para comparar el cargo con `Criterio.aplica_a`."""
    return unicodedata.normalize('NFKD', (texto or '').lower()).encode('ascii', 'ignore').decode().strip()


ESCALA = (
    (1, 'Muy por debajo de lo esperado'),
    (2, 'Por debajo de lo esperado'),
    (3, 'Cumple lo esperado'),
    (4, 'Supera lo esperado'),
    (5, 'Sobresaliente'),
)
NA = 'N/A'


class Ronda(models.Model):
    class Estado(models.TextChoices):
        BORRADOR = 'borrador', 'Borrador'
        ABIERTA = 'abierta', 'Abierta'
        CERRADA = 'cerrada', 'Cerrada'

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='rondas_evaluacion')
    nombre = models.CharField('Nombre', max_length=120, help_text='Por ejemplo «Evaluación 2026 · 2.º semestre».')
    desde = models.DateField('Desde', help_text='Período de las estadísticas de actividad que ve el evaluador.')
    hasta = models.DateField('Hasta')
    vence = models.DateField('Plazo para responder', null=True, blank=True,
                             help_text='Opcional. Después de esta fecha los enlaces dejan de aceptar respuestas.')
    mensaje = models.TextField('Mensaje de la invitación', blank=True,
                               help_text='Opcional. Se agrega al correo de invitación.')
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.BORRADOR)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name='+')
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-desde', '-pk']
        verbose_name = 'ronda de evaluación'
        verbose_name_plural = 'rondas de evaluación'

    def __str__(self):
        return self.nombre

    @property
    def editable(self):
        """Los criterios solo se cambian mientras nadie respondió (borrador)."""
        return self.estado == self.Estado.BORRADOR

    def acepta_respuestas(self, hoy=None):
        from django.utils import timezone
        hoy = hoy or timezone.localdate()
        return self.estado == self.Estado.ABIERTA and (self.vence is None or hoy <= self.vence)


class Criterio(models.Model):
    class Tipo(models.TextChoices):
        ESCALA = 'escala', 'Escala 1 a 5'
        OPCION = 'opcion', 'Opción'
        TEXTO = 'texto', 'Texto'

    class Bloque(models.TextChoices):
        COMUN = 'comun', 'Competencias'
        CARGO = 'cargo', 'Propias del cargo'
        CIERRE = 'cierre', 'Cierre'

    ronda = models.ForeignKey(Ronda, on_delete=models.CASCADE, related_name='criterios')
    orden = models.PositiveSmallIntegerField(default=0)
    codigo = models.SlugField(max_length=40)
    texto = models.CharField(max_length=300)
    ayuda = models.CharField(max_length=300, blank=True)
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.ESCALA)
    bloque = models.CharField(max_length=10, choices=Bloque.choices, default=Bloque.COMUN)
    aplica_a = models.CharField('Solo para el cargo', max_length=120, blank=True,
                                help_text='Vacío = todos. Si no, el criterio solo se muestra a quien evalúa a una persona '
                                          'cuyo cargo contiene este texto (sin distinguir mayúsculas ni tildes).')
    opciones = models.JSONField(default=list, blank=True)
    requerido = models.BooleanField(default=True)
    admite_na = models.BooleanField(default=True)

    class Meta:
        ordering = ['orden', 'pk']
        constraints = [models.UniqueConstraint(fields=['ronda', 'codigo'], name='criterio_codigo_unico_por_ronda')]

    def __str__(self):
        return self.texto

    def aplica(self, cargo):
        return not self.aplica_a or normalizar(self.aplica_a) in normalizar(cargo)


class Evaluado(models.Model):
    ronda = models.ForeignKey(Ronda, on_delete=models.CASCADE, related_name='evaluados')
    perfil = models.ForeignKey('jor_empleados.Perfil', on_delete=models.CASCADE, related_name='evaluaciones')
    excluido = models.BooleanField(default=False, help_text='Quitado a mano de la ronda; «Actualizar» no lo vuelve a sumar.')

    class Meta:
        ordering = ['perfil__membresia__rol__nombre', 'perfil__membresia__user__first_name', 'perfil__membresia__user__last_name']
        constraints = [models.UniqueConstraint(fields=['ronda', 'perfil'], name='evaluado_unico_por_ronda')]

    def __str__(self):
        return self.perfil.nombre

    @property
    def nombre(self):
        return self.perfil.nombre

    @property
    def cargo(self):
        """Cargo de la empresa (decide qué criterios propios se le aplican)."""
        return self.perfil.membresia.rol.nombre

    @property
    def cargo_completo(self):
        return self.perfil.cargo_completo


class Evaluador(models.Model):
    ronda = models.ForeignKey(Ronda, on_delete=models.CASCADE, related_name='evaluadores')
    nombre = models.CharField('Nombre', max_length=150, blank=True, help_text='Iniciales: las escribe el evaluador antes de empezar.')
    email = models.EmailField('Correo')
    cargo = models.CharField('Cargo o área', max_length=120, blank=True)
    token = models.CharField(max_length=64, unique=True, default=nuevo_token, editable=False)
    activo = models.BooleanField(default=True, help_text='Desactivado, su enlace deja de funcionar.')
    evalua_a_todos = models.BooleanField(default=True, help_text='Recibe a todos los evaluados de la ronda, también a '
                                                                  'los que se sumen después.')
    invitado_en = models.DateTimeField(null=True, blank=True)
    recordado_en = models.DateTimeField(null=True, blank=True)
    ultimo_acceso = models.DateTimeField(null=True, blank=True)
    accesos = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['email']
        constraints = [models.UniqueConstraint(fields=['ronda', 'email'], name='evaluador_email_unico_por_ronda')]

    def __str__(self):
        return f'{self.nombre} <{self.email}>' if self.nombre else self.email

    @property
    def nombre_visible(self):
        """El nombre si lo dio; si no, su correo."""
        return self.nombre or self.email

    def regenerar_token(self):
        self.token = nuevo_token()


class Asignacion(models.Model):
    class Frecuencia(models.TextChoices):
        DIARIA = 'diaria', 'Diaria'
        SEMANAL = 'semanal', 'Semanal'
        ESPORADICA = 'esporadica', 'Esporádica'
        SIN_TRATO = 'sin_trato', 'No tengo trato'

    evaluador = models.ForeignKey(Evaluador, on_delete=models.CASCADE, related_name='asignaciones')
    evaluado = models.ForeignKey(Evaluado, on_delete=models.CASCADE, related_name='asignaciones')
    frecuencia = models.CharField(max_length=12, choices=Frecuencia.choices, blank=True)
    completada_en = models.DateTimeField(null=True, blank=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['evaluado__perfil__membresia__user__first_name', 'evaluado__perfil__membresia__user__last_name']
        constraints = [models.UniqueConstraint(fields=['evaluador', 'evaluado'], name='asignacion_unica')]

    def __str__(self):
        return f'{self.evaluador.nombre} → {self.evaluado.nombre}'

    @property
    def completada(self):
        return self.completada_en is not None

    @property
    def sin_trato(self):
        return self.frecuencia == self.Frecuencia.SIN_TRATO

    @property
    def calificada(self):
        """Completada con calificaciones: la única que cuenta en los resultados."""
        return self.completada and not self.sin_trato


class Respuesta(models.Model):
    """Escala: `valor_num` 1-5, o vacío con `valor_texto` = «N/A». Opción y texto: `valor_texto`. Una pregunta opcional
    sin contestar no tiene fila."""
    asignacion = models.ForeignKey(Asignacion, on_delete=models.CASCADE, related_name='respuestas')
    criterio = models.ForeignKey(Criterio, on_delete=models.CASCADE, related_name='respuestas')
    valor_num = models.PositiveSmallIntegerField(null=True, blank=True)
    valor_texto = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['asignacion', 'criterio'], name='respuesta_unica')]

    def __str__(self):
        return f'{self.criterio.codigo}: {self.valor_num if self.valor_num is not None else self.valor_texto}'
