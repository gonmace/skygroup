from django.apps import AppConfig


class RegEjecutivoConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'reg_ejecutivo'
    verbose_name = 'Reporte ejecutivo'   # módulo Reportes (`reg`), ruta /reportes/ejecutivo/

    def ready(self):
        from cuentas.capacidades import registrar
        from cuentas.roles import RolBase as R
        from panel.menu import registrar_item
        from reg_base.tipos import esta_habilitado

        # Solo el Rol Coordinador (en Reportes) genera el reporte ejecutivo; no es un permiso de lectura.
        registrar('reg', {
            'reg.ejecutivo.generar': ('Generar el reporte ejecutivo (PDF y PowerPoint)', {R.COORDINADOR}),
        })
        # Va justo antes de «Imágenes» (orden 80), en la sección Gestión.
        registrar_item('reg', 'Reporte ejecutivo', 'reg_ejecutivo:lista', 'file-text', capacidad='reg.ejecutivo.generar',
                       orden=75, seccion='Gestión',
                       condicion=lambda request: esta_habilitado(getattr(request, 'empresa', None), 'gabinete-base'))
