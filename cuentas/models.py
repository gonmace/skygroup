from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.cache import cache
from django.db import models
from django.db.models.functions import Lower

from empresas.models import Modulo

from .roles import AMBITOS, RolBase, jerarquia_de, rol_cargo, rol_en


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _crear(self, email, password, **extra):
        if not email:
            raise ValueError('El correo es obligatorio.')
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault('is_staff', False)
        extra.setdefault('is_superuser', False)
        return self._crear(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault('is_staff', True)
        extra.setdefault('is_superuser', True)
        if not extra['is_staff'] or not extra['is_superuser']:
            raise ValueError('El superusuario debe tener is_staff=True e is_superuser=True.')
        return self._crear(email, password, **extra)


class User(AbstractUser):
    """Usuario único de la plataforma. Se identifica por correo (sin username).

    El rol NO vive aquí: es por empresa (ver `Membresia`). `is_superuser` es el
    administrador global de la plataforma.
    """

    username = None
    email = models.EmailField('Correo', unique=True)
    telefono = models.CharField('Teléfono', max_length=30, blank=True)
    # Borrado lógico: la cuenta no entra ni aparece en las listas, pero conserva todo su historial y el superusuario la restaura.
    is_deleted = models.BooleanField('Eliminado', default=False, db_index=True)
    eliminado_en = models.DateTimeField('Eliminado el', null=True, blank=True)
    # Trazabilidad para los futuros importadores (reg / skydesk / skylog).
    legacy_source = models.CharField(max_length=20, blank=True, editable=False)
    legacy_id = models.PositiveIntegerField(null=True, blank=True, editable=False, db_index=True)
    # Administrador de sistema: se define en Plataforma (no es un cargo RACI). Gestiona estas empresas aunque no
    # sea miembro. El superusuario (`is_superuser`) abarca todas.
    empresas_administradas = models.ManyToManyField(
        'empresas.Empresa', blank=True, related_name='administradores', verbose_name='Administra')

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        verbose_name = 'Usuario'
        verbose_name_plural = 'Usuarios'
        constraints = [
            models.UniqueConstraint(Lower('email'), name='cuentas_user_email_ci_unique'),
        ]

    def __str__(self):
        return self.get_full_name() or self.email

    @property
    def iniciales(self):
        """Inicial del nombre y del apellido («Ana María Pérez Soto» → «AP»). Si falta alguno usa el que haya;
        sin nombre ni apellido, la primera letra del correo."""
        partes = [(p.split() or [''])[0][:1] for p in (self.first_name, self.last_name)]
        return (''.join(partes) or (self.email or '?')[:1]).upper()

    def save(self, *args, **kwargs):
        self.email = (self.email or '').strip().lower()
        super().save(*args, **kwargs)


class CargosVisibles(models.Manager):
    """Cargos de la empresa sin el interno de los administradores (`oculto`). También vale para `empresa.roles`;
    `membresia.rol` usa el gestor base y sí lo alcanza."""

    def get_queryset(self):
        return super().get_queryset().filter(oculto=False)


class RolEmpresa(models.Model):
    """Cargo: nombre definido por el administrador de la empresa («ITO», «Supervisor»…),
    sin nivel propio: el Rol (RACI) del cargo se fija por ámbito en `roles_modulo` (ver cuentas.roles)."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='roles')
    nombre = models.CharField('Nombre', max_length=60)
    rol_base = models.CharField('Rol de respaldo', max_length=20, choices=RolBase.choices,
                                help_text='Solo respaldo: el Rol de cada ámbito vive en `roles_modulo`.')
    descripcion = models.CharField('Descripción', max_length=200, blank=True)
    orden = models.PositiveSmallIntegerField(default=0)
    activo = models.BooleanField(default=True)
    # Cargo interno «Administrador»: guarda el Rol por módulo de un administrador sin cargo. No se lista ni se elige.
    oculto = models.BooleanField(default=False, editable=False)
    # Si el cargo tiene su canal de grupo en el chat (Mensajería → Permisos). Apagarlo lo oculta; sus mensajes se conservan.
    grupo_chat = models.BooleanField('Grupo en el chat', default=True)
    modulos_excluidos = models.JSONField(
        'Módulos sin participación', default=list, blank=True,
        help_text='Códigos de módulo en los que este cargo no participa (ver cuentas.participacion).')
    roles_modulo = models.JSONField(
        'Rol por ámbito', default=dict, blank=True,
        help_text='{ámbito: Rol RACI} del cargo (general, reg, tar, jor, apu); sin la clave vale `rol_base`.')

    objects = CargosVisibles()
    todos = models.Manager()

    class Meta:
        ordering = ['empresa', 'orden', 'nombre']
        verbose_name = 'Cargo'
        verbose_name_plural = 'Cargos'
        constraints = [
            models.UniqueConstraint(Lower('nombre'), 'empresa', name='cuentas_rolempresa_nombre_unico'),
        ]

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        if not self.roles_modulo:   # cargo nuevo (o importado): su Rol de respaldo vale en todos los ámbitos
            self.roles_modulo = {a: str(self.rol_base) for a in AMBITOS}
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = {*kwargs['update_fields'], 'roles_modulo'}
        super().save(*args, **kwargs)

    def rol_en(self, ambito):
        """Rol (RolBase) de este cargo en el ámbito (módulo o «general»)."""
        return rol_cargo(self, ambito)

    def clase_en(self, ambito):
        """Color del Rol del cargo en el ámbito (`badge-rol-N`); solo se usa dentro de un módulo."""
        return f'badge-rol-{jerarquia_de(rol_cargo(self, ambito))}'

    @property
    def tono(self):
        """0-3: intensidad del avatar (clase `tono-N`). Distingue los cargos de la empresa entre sí: se reparte por
        orden entre todos sus cargos (el cargo ya no lleva un color de nivel)."""
        clave = f'rol_tonos:{self.empresa_id}'
        orden = cache.get(clave)
        if orden is None:
            orden = list(RolEmpresa.objects.filter(empresa_id=self.empresa_id)
                         .order_by('orden', 'nombre', 'pk').values_list('pk', flat=True))
            cache.set(clave, orden, 300)
        try:
            return orden.index(self.pk) % 4
        except ValueError:
            return 0


class Membresia(models.Model):
    """Pertenencia de un usuario a una empresa, con un rol de esa empresa."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='membresias')
    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='membresias')
    rol = models.ForeignKey(RolEmpresa, on_delete=models.PROTECT, related_name='membresias')
    contratista = models.ForeignKey(
        'empresas.Contratista', null=True, blank=True, on_delete=models.PROTECT, related_name='membresias',
        verbose_name='Contratista', help_text='Vacío = personal de la propia empresa (sin contratista).',
    )
    sede = models.ForeignKey(
        'empresas.Sede', null=True, blank=True, on_delete=models.PROTECT, related_name='membresias',
        verbose_name='Sede', help_text='Opcional: la sede de la empresa a la que pertenece.',
    )
    activa = models.BooleanField(default=True)
    creada = models.DateTimeField(auto_now_add=True)
    # Excepción a `RolEmpresa.roles_modulo`: {ámbito: Rol RACI}; sin la clave, sigue a su cargo.
    roles_modulo = models.JSONField('Rol por ámbito', default=dict, blank=True)

    class Meta:
        verbose_name = 'Membresía'
        verbose_name_plural = 'Membresías'
        constraints = [
            models.UniqueConstraint(fields=['user', 'empresa'], name='cuentas_membresia_unica'),
        ]

    def __str__(self):
        return f'{self.user} @ {self.empresa} · {self.rol.nombre}'

    # Presentación: un superusuario que además es miembro se muestra como «Administrador» (rosa) en las listas y
    # avatares, no con el cargo que se le asignó; su papel real («Superusuario») va en la cabecera.
    @property
    def cargo_visible(self):
        if self.user.is_superuser:
            return 'Administrador' if self.es_admin_aqui else 'Superusuario'
        return self.rol.nombre      # el cargo interno de un administrador sin cargo se llama «Administrador»

    @property
    def es_admin_aqui(self):
        """¿Además administra esta empresa? (usa el prefetch de `empresas_administradas` si lo hay)."""
        return any(e.pk == self.empresa_id for e in self.user.empresas_administradas.all())

    @property
    def clase_color(self):
        if self.user.is_superuser:
            return 'badge-plat-admin' if self.es_admin_aqui else 'badge-plat-super'
        return 'badge-plat-admin' if self.rol.oculto else 'badge-cargo'

    @property
    def cargo_adicional(self):
        """Cargo propio de un superusuario miembro: se muestra en Usuarios junto a su insignia de plataforma."""
        return self.rol.nombre if self.user.is_superuser else ''

    @property
    def clase_cargo_adicional(self):
        return 'badge-cargo'

    def clase_en(self, ambito):
        """Color del Rol de la persona en el ámbito (`badge-rol-N`); solo dentro de un módulo."""
        return f'badge-rol-{jerarquia_de(rol_en(self, ambito))}'

    @property
    def clase_avatar(self):
        if self.user.is_superuser or self.rol.oculto:
            return f'{self.clase_color} tono-1'
        return f'badge-cargo tono-{self.rol.tono}'

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.rol_id and self.empresa_id and self.rol.empresa_id != self.empresa_id:
            raise ValidationError({'rol': 'El rol pertenece a otra empresa.'})
        if self.contratista_id and self.empresa_id and self.contratista.empresa_id != self.empresa_id:
            raise ValidationError({'contratista': 'El contratista pertenece a otra empresa.'})
        if self.sede_id and self.empresa_id and self.sede.empresa_id != self.empresa_id:
            raise ValidationError({'sede': 'La sede pertenece a otra empresa.'})


class DominioPermitido(models.Model):
    """Dominio de correo cuyas personas pueden darse de alta solas en la empresa (acceso automático),
    con el cargo indicado. Nunca puede ser Coordinador ni un dominio público (gmail.com…)."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='dominios_permitidos')
    dominio = models.CharField('Dominio', max_length=100, help_text='Sin @, por ejemplo: tekon.com')
    rol = models.ForeignKey(RolEmpresa, on_delete=models.PROTECT, related_name='+', verbose_name='Cargo asignado')
    activo = models.BooleanField(default=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Dominio permitido'
        verbose_name_plural = 'Dominios permitidos'
        ordering = ['dominio']
        constraints = [
            models.UniqueConstraint(Lower('dominio'), 'empresa', name='cuentas_dominio_unico'),
        ]

    def __str__(self):
        return f'@{self.dominio}'

    def clean(self):
        from django.core.exceptions import ValidationError
        from .registro import DOMINIOS_PUBLICOS, normalizar_dominio
        self.dominio = normalizar_dominio(self.dominio)
        errores = {}
        if not self.dominio or '.' not in self.dominio or ' ' in self.dominio or '@' in self.dominio:
            errores['dominio'] = 'Indica un dominio válido, por ejemplo tekon.com.'
        elif self.dominio in DOMINIOS_PUBLICOS:
            errores['dominio'] = 'Es un dominio de correo público: cualquiera podría registrarse.'
        if self.rol_id and self.empresa_id:
            if self.rol.empresa_id != self.empresa_id:
                errores['rol'] = 'El cargo pertenece a otra empresa.'
            elif any(rol_cargo(self.rol, a) == str(RolBase.COORDINADOR) for a in AMBITOS):
                errores['rol'] = 'El alta automática no puede asignar un cargo de Coordinador.'
        if errores:
            raise ValidationError(errores)


class CorreoBloqueado(models.Model):
    """Correo que no puede darse de alta solo en la empresa, aunque su dominio esté permitido."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='correos_bloqueados')
    email = models.EmailField('Correo')
    motivo = models.CharField('Motivo', max_length=200, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Correo bloqueado'
        verbose_name_plural = 'Correos bloqueados'
        ordering = ['email']
        constraints = [
            models.UniqueConstraint(Lower('email'), 'empresa', name='cuentas_correo_bloqueado_unico'),
        ]

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        self.email = (self.email or '').strip().lower()
        super().save(*args, **kwargs)


class AccesoModulo(models.Model):
    """Ajuste por módulo de una membresía: deshabilitarlo o usar otro rol solo ahí."""

    membresia = models.ForeignKey(Membresia, on_delete=models.CASCADE, related_name='accesos')
    modulo = models.CharField(max_length=3, choices=Modulo.choices)
    habilitado = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Acceso por módulo'
        verbose_name_plural = 'Accesos por módulo'
        constraints = [
            models.UniqueConstraint(fields=['membresia', 'modulo'], name='cuentas_acceso_modulo_unico'),
        ]


class AdminPermiso(models.Model):
    """Diferencia respecto a lo que un administrador de sistema recibe por defecto (gestión de la empresa y lecturas
    marcadas) para una capacidad en esa empresa. Solo la define el superusuario."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='permisos_admin')
    capacidad = models.CharField(max_length=80)
    habilitado = models.BooleanField()

    class Meta:
        verbose_name = 'Permiso de administrador'
        verbose_name_plural = 'Permisos de administrador'
        constraints = [
            models.UniqueConstraint(fields=['empresa', 'capacidad'], name='cuentas_adminpermiso_unico'),
        ]


class RolPermiso(models.Model):
    """Diferencia respecto al default del rol base para una capacidad en un rol de empresa."""

    rol_empresa = models.ForeignKey(RolEmpresa, on_delete=models.CASCADE, related_name='permisos')
    capacidad = models.CharField(max_length=80)
    habilitado = models.BooleanField()

    class Meta:
        verbose_name = 'Permiso de rol'
        verbose_name_plural = 'Permisos de rol'
        constraints = [
            models.UniqueConstraint(fields=['rol_empresa', 'capacidad'], name='cuentas_rolpermiso_unico'),
        ]


class UsuarioPermiso(models.Model):
    """Excepción por persona (prevalece sobre el rol)."""

    membresia = models.ForeignKey(Membresia, on_delete=models.CASCADE, related_name='excepciones')
    capacidad = models.CharField(max_length=80)
    habilitado = models.BooleanField()

    class Meta:
        verbose_name = 'Permiso de usuario'
        verbose_name_plural = 'Permisos de usuario'
        constraints = [
            models.UniqueConstraint(fields=['membresia', 'capacidad'], name='cuentas_usuariopermiso_unico'),
        ]


class NextcloudConfig(models.Model):
    """Inicio de sesión con Nextcloud (OAuth2) de UNA empresa: cada empresa usa su propio servidor y su propio
    cliente OAuth. Se configura en Panel → Empresa → Nextcloud."""

    empresa = models.OneToOneField('empresas.Empresa', on_delete=models.CASCADE, related_name='nextcloud')
    activo = models.BooleanField('Activo', default=False)
    servidor_url = models.URLField('URL de Nextcloud', blank=True, help_text='Ej. https://sky.redlinegs.com')
    client_id = models.CharField('Client ID', max_length=200, blank=True)
    client_secret = models.CharField('Client secret', max_length=200, blank=True)
    texto_boton = models.CharField('Texto del botón', max_length=60, default='Entrar con Nextcloud')
    crear_cuentas = models.BooleanField(
        'Crear cuentas al primer ingreso', default=False,
        help_text='APAGADO por defecto: solo entran con Nextcloud las cuentas que un administrador ya dio de alta '
                  '(se vinculan solas al primer ingreso). Si lo activas, quien tenga un correo de un dominio permitido '
                  '(Alta por dominio) se crea sola.')
    grupo_admin = models.CharField(
        'Grupo de Nextcloud administrador', max_length=100, blank=True, default='',
        help_text='Quien pertenezca a este grupo de Nextcloud entra como Coordinador (administrador) de la empresa. '
                  'Vacío (por defecto) = todos reciben el cargo del dominio.')

    class Meta:
        verbose_name = 'configuración de Nextcloud'
        verbose_name_plural = 'configuraciones de Nextcloud'

    def __str__(self):
        return f'Nextcloud · {self.empresa}'

    def save(self, *args, **kwargs):
        self.servidor_url = self.servidor_url.rstrip('/')
        super().save(*args, **kwargs)
        from empresas.embebido import invalidar
        invalidar(self.empresa_id)     # el Nextcloud de la empresa también autoriza el iframe

    @classmethod
    def de(cls, empresa):
        """Configuración guardada de la empresa o una vacía (sin guardar)."""
        if empresa is None:
            return None
        return cls.objects.filter(empresa=empresa).first() or cls(empresa=empresa)

    @property
    def completo(self):
        return bool(self.servidor_url and self.client_id and self.client_secret)

    @property
    def disponible(self):
        return bool(self.activo and self.completo)


class NextcloudVinculo(models.Model):
    """Usuario de Nextcloud de una empresa enlazado a una cuenta de la plataforma. Es por empresa porque cada una
    tiene su propio servidor: el mismo `uid` en dos servidores son personas distintas."""

    empresa = models.ForeignKey('empresas.Empresa', on_delete=models.CASCADE, related_name='nextcloud_vinculos')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='nextcloud_vinculos')
    uid = models.CharField('Usuario Nextcloud', max_length=150)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'vínculo de Nextcloud'
        verbose_name_plural = 'vínculos de Nextcloud'
        constraints = [
            models.UniqueConstraint(fields=['empresa', 'uid'], name='cuentas_ncvinculo_uid_unico'),
            models.UniqueConstraint(fields=['empresa', 'user'], name='cuentas_ncvinculo_user_unico'),
        ]

    def __str__(self):
        return f'{self.uid} → {self.user} ({self.empresa})'


class CorreoConfig(models.Model):
    """Servidor SMTP de la plataforma (UNA sola configuración, para todas las empresas). La edita el superusuario en
    Plataforma → Correo. Apagada, el correo sale como lo define el servidor (variables EMAIL_* del .env, o la consola)."""

    class Seguridad(models.TextChoices):
        STARTTLS = 'starttls', 'STARTTLS (puerto 587, lo más común)'
        SSL = 'ssl', 'SSL/TLS directo (puerto 465)'
        NINGUNA = 'ninguna', 'Sin cifrado (puerto 25 o 1025; solo redes de confianza)'

    activo = models.BooleanField('Enviar correos por este servidor', default=False)
    host = models.CharField('Servidor SMTP', max_length=255, blank=True, help_text='Ej. smtp.gmail.com')
    puerto = models.PositiveIntegerField('Puerto', default=587)
    seguridad = models.CharField('Cifrado', max_length=10, choices=Seguridad.choices, default=Seguridad.STARTTLS)
    usuario = models.CharField('Usuario', max_length=255, blank=True)
    password = models.CharField(
        'Contraseña', max_length=255, blank=True,
        help_text='Se guarda en la base de datos. Usa una contraseña de aplicación o de un usuario SMTP dedicado.')
    remitente = models.EmailField(
        'Correo del remitente', blank=True,
        help_text='Desde dónde salen los correos (si la empresa no define uno propio en su Marca). Muchos proveedores '
                  'solo aceptan remitentes de su dominio.')
    remitente_nombre = models.CharField('Nombre del remitente', max_length=100, blank=True)
    copia_rrhh_cierre_auto = models.EmailField(
        'Copia a RR. HH. por cierres automáticos de jornada', blank=True, default='rrhh@redlinegs.com',
        help_text='Recibe copia del correo que se manda a quien deja la jornada sin cerrar 3 o más veces en el mes. '
                  'Vacío = el correo sale sin copia.')
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'configuración de correo (SMTP)'
        verbose_name_plural = 'configuración de correo (SMTP)'

    def __str__(self):
        return 'Configuración de correo (SMTP)'

    @property
    def completa(self):
        return bool(self.host and self.puerto and self.remitente)

    def save(self, *args, **kwargs):
        self.pk = 1      # singleton
        self.host = self.host.strip()
        super().save(*args, **kwargs)
        from .correo_backend import invalidar_config
        invalidar_config()

    def delete(self, *args, **kwargs):
        resultado = super().delete(*args, **kwargs)
        from .correo_backend import invalidar_config
        invalidar_config()
        return resultado

    @classmethod
    def de(cls):
        """La configuración guardada o una vacía (sin guardar)."""
        return cls.objects.first() or cls()


class CredencialesEmpresa(models.Model):
    """Credenciales de servicios externos PROPIAS de cada empresa (nunca se comparten). Las edita el superusuario en la
    empresa → Credenciales. Hoy: la clave de Google Maps (Static Maps API) de los widgets de mapa y la API de n8n con la
    que se mide el consumo de IA de APU. Una credencial nueva = un campo nuevo aquí + su formulario en
    `panel.forms.CredencialesForm`. Se guardan en la base de datos; vacías, se usa lo del .env (respaldo del servidor)."""

    empresa = models.OneToOneField('empresas.Empresa', on_delete=models.CASCADE, related_name='credenciales')
    google_maps_api_key = models.CharField(
        'Clave de Google Maps (Static Maps API)', max_length=255, blank=True,
        help_text='Se guarda en la base de datos. Debe tener habilitada la «Maps Static API» en Google Cloud.')
    n8n_api_url = models.CharField(
        'URL de n8n (para medir el consumo de IA)', max_length=255, blank=True,
        help_text='Base de la instancia de n8n, sin /api/v1. Ej.: https://n8n.tuempresa.com')
    n8n_api_key = models.CharField(
        'API key de n8n', max_length=1024, blank=True,
        help_text='Se crea en n8n → Settings → n8n API. Con ella se leen los tokens de cada ejecución de APU.')
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'credenciales de la empresa'
        verbose_name_plural = 'credenciales de las empresas'

    def __str__(self):
        return f'Credenciales de {self.empresa}'

    def save(self, *args, **kwargs):
        self.google_maps_api_key = self.google_maps_api_key.strip()
        self.n8n_api_url = self.n8n_api_url.strip().rstrip('/')
        self.n8n_api_key = self.n8n_api_key.strip()
        super().save(*args, **kwargs)

    @classmethod
    def de(cls, empresa):
        """Las credenciales guardadas de la empresa o unas vacías (sin guardar)."""
        return cls.objects.filter(empresa=empresa).first() or cls(empresa=empresa)

    @classmethod
    def clave_google_maps(cls, empresa=None):
        """Clave de Google Maps de la empresa; si no tiene, GOOGLE_MAPS_API_KEY del .env (respaldo del servidor)."""
        from django.conf import settings
        guardada = cls.objects.filter(empresa=empresa).values_list('google_maps_api_key', flat=True).first() if empresa is not None else ''
        return guardada or getattr(settings, 'GOOGLE_MAPS_API_KEY', '') or ''

    @classmethod
    def n8n_api(cls, empresa=None):
        """(url, api_key) de la API de n8n de la empresa; lo que falte sale de N8N_API_URL / N8N_API_KEY del .env."""
        from django.conf import settings
        c = cls.objects.filter(empresa=empresa).first() if empresa is not None else None
        c = c or cls()
        return ((c.n8n_api_url or getattr(settings, 'N8N_API_URL', '') or '').rstrip('/'),
                c.n8n_api_key or getattr(settings, 'N8N_API_KEY', '') or '')
