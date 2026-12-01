from django.apps import AppConfig


class RegGabineteBaseConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'reg_gabinete_base'
    verbose_name = 'Supervisión Gabinete'

    def ready(self):
        from panel.menu import registrar_item
        from reg_base.tipos import esta_habilitado, registrar_tipo

        from . import dashboard, widgets  # noqa: F401  (widgets: registra los widgets del informe)
        from .estandar import sembrar_estandar

        registrar_tipo(
            'gabinete-base', self.get_model('RegGabineteBase'), 'reg.gabinete_base.ver',
            'reg_gabinete_base:detalle', 'Supervisión Gabinete',
            descripcion='Informe semanal de supervisión (PMBOK): línea base, curva S y valor ganado, hitos, avance '
                        'financiero, cambios, calidad y conclusiones.',
            al_habilitar=sembrar_estandar, restaurar=lambda empresa: sembrar_estandar(empresa, restaurar=True),
            panel=dashboard.contexto_inicio, plantilla_panel='reg_gabinete_base/_panel.html', con_revisiones=True)

        def activo(request):
            return esta_habilitado(getattr(request, 'empresa', None), 'gabinete-base')

        registrar_item('reg', 'Supervisión Gabinete', 'reg_gabinete_base:lista', 'chart',
                       capacidad='reg.gabinete_base.ver', orden=17, condicion=activo, seccion='Supervisión')
        registrar_item('reg', 'Línea base', 'reg_gabinete_base:proyectos', 'calendar',
                       capacidad='reg.gabinete_base.linea_base', orden=18, condicion=activo, seccion='Supervisión')
