from django.apps import AppConfig


class JorDiarioConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'jor_diario'
    verbose_name = 'Asistencia'

    def ready(self):
        from cuentas.capacidades import registrar
        from cuentas.roles import RolBase as R

        # Mapeo skylog → RACI: Empleado→Ejecutor/Especialista, Supervisor/PM→Coordinador, Ejecutivo y
        # Visita→(ya no existe). Los flags can_* de skylog pasan a ser capacidades (excepciones por persona).
        gestion = {R.COORDINADOR}
        registrar('jor', {
            # `admin_lectura`: el administrador de sistema sin cargo entra al módulo (Calendario, Reportes, Configuración…);
            # lo personal (Mi jornada, Ausencias) sigue cerrado para él y cada vista exige además sus propias capacidades.
            'jor.dashboard.view': ('Ver el resumen de jornadas de la empresa', {R.COORDINADOR, R.OBSERVADOR},
                                   {'empresa': True, 'admin_lectura': True}),
            # El Coordinador no lleva jornada propia: ni ficha, ni tiene reportes o ausencias suyas, ni ve el calendario.
            'jor.fichar': ('Iniciar y finalizar su propia jornada', {R.ESPECIALISTA, R.MIEMBRO}),
            'jor.calendario.ver': ('Ver el calendario', {R.ESPECIALISTA, R.MIEMBRO, R.OBSERVADOR},
                                   {'empresa': True, 'admin_lectura': True}),
            'jor.equipo.ver': ('Ver las jornadas y reportes del equipo', {R.OBSERVADOR}, {'empresa': True}),
            'jor.ausencias.solicitar': ('Solicitar ausencias propias', {R.ESPECIALISTA, R.MIEMBRO}),
            'jor.ausencias.gestionar': ('Registrar y aprobar ausencias del equipo', set(), {'empresa': True}),
            'jor.excepciones.gestionar': ('Aprobar o rechazar jornadas iniciadas fuera de la sede', set(), {'empresa': True}),
            'jor.calendario.manage': ('Gestionar notas del calendario (feriados, eventos)', set(), {'empresa': True}),
            'jor.perfiles.manage': ('Editar el perfil de jornadas de cada persona', gestion, {'empresa': True}),
            'jor.stats.view': ('Ver estadísticas globales', set(), {'admin': True}),
            # Reportes: ningún Rol los trae de partida, tampoco el Coordinador.
            'jor.reportes.ver': ('Ver el reporte de asistencia y exportarlo', set(), {'empresa': True}),
            'jor.certificado.generar': ('Generar el reporte de personal (xlsx)', set(), {'empresa': True}),
            # Configuración (General, Categorías y Etiquetas) es solo del superusuario: sin Rol ni ámbito empresa.
            'jor.etiquetas.manage': ('Gestionar las etiquetas de actividad (solo superusuario)', set()),
            'jor.config.manage': ('Configurar jornadas y categorías (solo superusuario)', set()),
        })

        from panel.menu import registrar_item

        def lleva(request):     # superusuarios y administradores sin cargo no llevan jornada propia
            from .servicios import lleva_jornada
            return lleva_jornada(request.user, request.empresa)

        # Trabajo diario (sin título de sección): lo mío y el calendario; el Resumen queda debajo para quien lo ve.
        registrar_item('jor', 'Mi jornada', 'jor_diario:inicio', 'clock', capacidad='jor.fichar', orden=10, exacto=True, condicion=lleva)
        registrar_item('jor', 'Mis reportes', 'jor_diario:historial', 'file-text', capacidad='jor.fichar', orden=20, condicion=lleva)
        registrar_item('jor', 'Mis ausencias', 'jor_diario:ausencias', 'calendar-off', capacidad='jor.fichar', orden=30, exacto=True, condicion=lleva)
        # Administradores y superusuario sin jornada propia ven igualmente las tres entradas: explican por qué no hay datos.
        def administra_sin_jornada(request):
            from cuentas.capacidades import administra
            from cuentas.capacidades import tiene_capacidad
            sin = not lleva(request) or not tiene_capacidad(request.user, 'jor.fichar', request.empresa)
            return sin and (request.user.is_superuser or administra(request.user, request.empresa.pk))

        for nombre, ruta, icono, orden in (('Mi jornada', 'jor_diario:sin_jornada', 'clock', 10),
                                           ('Mis reportes', 'jor_diario:sin_reportes', 'file-text', 20),
                                           ('Mis ausencias', 'jor_diario:sin_ausencias', 'calendar-off', 30)):
            registrar_item('jor', nombre, ruta, icono, orden=orden, solo_admin=True, exacto=True, condicion=administra_sin_jornada)
        # El calendario es del equipo (feriados y eventos de la empresa) pero es consulta personal: lo ve todo Rol salvo el Coordinador.
        registrar_item('jor', 'Calendario', 'jor_diario:calendario', 'calendar', capacidad=('jor.calendario.ver', 'jor.calendario.manage'), orden=35)
        # Quien no lleva jornada propia (administradores) abre el módulo en Resumen; el resto ve antes lo suyo.
        registrar_item('jor', 'Resumen', 'jor_diario:resumen', 'chart', capacidad='jor.dashboard.view', orden=5,
                       condicion=lambda request: not lleva(request))
        registrar_item('jor', 'Resumen', 'jor_diario:resumen', 'chart', capacidad='jor.dashboard.view', orden=38,
                       condicion=lleva)
        # Una sola entrada «Jornadas» con pestañas (Jornadas · Ausencias · Excepciones); cada pestaña exige su permiso
        # (`jor_diario.views.PESTANAS_PERSONAL`) y la entrada abre la primera que la persona puede ver. Las URLs de siempre se
        # conservan. «Equipo» en este módulo es el dispositivo de marcación, por eso las personas son el «personal».
        registrar_item('jor', 'Jornadas', 'jor_diario:personal', 'users',
                       capacidad=('jor.equipo.ver', 'jor.ausencias.gestionar', 'jor.excepciones.gestionar'), orden=40,
                       activo_en=('jor_diario:equipo', 'jor_diario:persona', 'jor_diario:mapa_equipo',
                                  'jor_diario:ausencias_equipo', 'jor_diario:excepciones'))
        # Una sola entrada «Reportes» con pestañas (Asistencia · Estadísticas · Certificado); cada pestaña exige su permiso
        # (`jor_reportes.views.pestanas_reportes`) y la entrada abre la primera que la persona puede ver.
        registrar_item('jor', 'Reportes', 'jor_reportes:inicio', 'user-check',
                       capacidad=('jor.reportes.ver', 'jor.stats.view', 'jor.certificado.generar'), orden=60, seccion='Reportes',
                       activo_en=('jor_reportes:asistencia', 'jor_reportes:estadisticas', 'jor_reportes:certificado'))
        # Categorías y Etiquetas son pestañas de Configuración (jor_empleados.views.pestanas_config).
        registrar_item('jor', 'Configuración', 'jor_empleados:config', 'settings',
                       capacidad=('jor.config.manage', 'jor.etiquetas.manage'), orden=90, seccion='Ajustes',
                       activo_en=('jor_actividades:categorias', 'jor_actividades:etiquetas'))
        # Gestión de quién participa y con qué Rol; «Permisos» es su pestaña hermana (entrada propia para quien gestiona
        # cargos sin ser administrador).
        from cuentas.participacion import sin_participantes
        registrar_item('jor', 'Roles-Asistencia', 'jor_diario:participantes', 'users', orden=70, solo_admin=True, seccion='Gestión',
                       activo_en=('panel:permisos_jor',))
        registrar_item('jor', 'Permisos', 'panel:permisos_jor', 'shield', capacidad='cuentas.roles.manage', orden=71,
                       seccion='Gestión', condicion=sin_participantes)
