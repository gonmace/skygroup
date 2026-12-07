from django.apps import AppConfig


class EvaEvaluacionesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'eva_evaluaciones'
    verbose_name = 'Evaluaciones'

    def ready(self):
        from cuentas.capacidades import registrar
        from panel.menu import registrar_item

        # Módulo cerrado: ningún Rol trae estas capacidades. Las tienen el superusuario y los administradores de
        # sistema; a cualquier otra persona se le da el acceso con el interruptor de Evaluaciones → Acceso
        # (excepción por persona, ; ver ).
        registrar('eva', {
            'eva.gestionar': ('Gestionar evaluaciones de desempeño (rondas, evaluadores e invitaciones)', set(),
                              {'empresa': True, 'admin_lectura': True}),
            'eva.resultados': ('Ver los resultados de las evaluaciones y descargar el informe', set(),
                               {'empresa': True, 'admin_lectura': True}),
        })
        registrar_item('eva', 'Evaluaciones', 'eva_evaluaciones:rondas', 'list',
                       capacidad=('eva.gestionar', 'eva.resultados'), orden=10)
        registrar_item('eva', 'Acceso', 'eva_evaluaciones:acceso', 'key', orden=70, solo_admin=True, seccion='Gestión')
