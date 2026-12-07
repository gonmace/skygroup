from django.apps import AppConfig


class RegBaseConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'reg_base'
    verbose_name = 'Reportes'   # código `reg`, rutas /reportes/

    def ready(self):
        from cuentas.capacidades import registrar
        from cuentas.roles import RolBase as R
        from panel.menu import registrar_item

        from .tipos import esta_habilitado

        def activo(clave):
            return lambda request: esta_habilitado(getattr(request, 'empresa', None), clave)

        # Mapeo reg → RACI: ADMINISTRADOR global → Coordinador; ADMINISTRADOR de contratista → Coordinador
        # acotado (membresía con contratista); ITO/Buscador → Ejecutor; Visita → Observador.
        lector = set(R)
        registrar('reg', {
            'reg.txtss.ver': ('Ver los reportes TX/TSS', lector, {'admin_lectura': True}),
            'reg.construccion.ver': ('Ver los reportes de Construcción', lector, {'admin_lectura': True}),
            'reg.construccion_base.ver': ('Ver los reportes de Supervisión Campo', lector, {'admin_lectura': True}),
            'reg.gabinete_base.ver': ('Ver los informes de Supervisión Gabinete', lector, {'admin_lectura': True}),
            'reg.gabinete_base.linea_base': ('Habilitar proyectos, editar la línea base y aprobar cambios (Supervisión Gabinete)',
                                             {R.COORDINADOR}),
            # Alcance de datos: qué reportes ve cada rol (si no tiene ninguno, solo los propios).
            'reg.alcance.todo': ('Ver los reportes de toda la empresa', {R.COORDINADOR, R.OBSERVADOR}, {'empresa': True}),
            'reg.alcance.contratista': ('Ver los reportes de su contratista', {R.COORDINADOR}),
            'reg.cargar_datos': ('Cargar datos (visitas, pasos, fotos, mapas, fecha)', {R.COORDINADOR, R.MIEMBRO}),
            'reg.activar': ('Activar reportes y sitios de obra', {R.COORDINADOR}),
            'reg.cambiar_responsable': ('Cambiar el responsable de un reporte', {R.COORDINADOR}),
            'reg.concluir': ('Concluir reportes', {R.COORDINADOR, R.MIEMBRO}),
            'reg.reabrir': ('Reabrir reportes concluidos', {R.COORDINADOR}),
            'reg.config.manage': ('Configurar el módulo Reportes (solo superusuario)', set()),
        })
        registrar_item('reg', 'Resumen', 'reg_base:inicio', 'chart', orden=5, exacto=True)
        # TX/TSS es una sola entrada: los tipos de proyecto son pestañas de su pantalla (`?tipo=`).
        registrar_item('reg', 'TX/TSS', 'reg_txtss:lista', 'clipboard', capacidad='reg.txtss.ver', orden=10,
                       condicion=activo('txtss'))
        registrar_item('reg', 'Construcción', 'reg_construccion:lista', 'building',
                       capacidad='reg.construccion.ver', orden=12, condicion=activo('construccion'))
        registrar_item('reg', 'Roles-Reportes', 'reg_base:participantes', 'users', orden=80, solo_admin=True, seccion='Gestión',
                       activo_en=('panel:permisos_reg',))    # «Permisos» es su pestaña hermana
        from cuentas.participacion import sin_participantes
        registrar_item('reg', 'Permisos', 'panel:permisos_reg', 'shield', capacidad='cuentas.roles.manage', orden=81,
                       seccion='Gestión', condicion=sin_participantes)
        # Una sola entrada con pestañas (Tipos de reporte · Pasos · Plantillas · Tipos de proyecto, que enlaza a Proyectos); todas bajo /reportes/config/.
        registrar_item('reg', 'Configuración', 'reg_base:tipos', 'settings', capacidad='reg.config.manage', orden=90,
                       solo_superusuario=True, activo_en=('reg_base:config', 'reg_actividades:pasos_config', 'reg_actividades:plantillas'))
