from django.apps import AppConfig


class RegActividadesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'reg_actividades'
    verbose_name = 'Pasos de Registros'

    def ready(self):
        from reg_base.estado import registrar_fuente

        from . import widgets  # noqa: F401  (registra los tipos de widget)
        from .models import fuente_estado
        registrar_fuente(fuente_estado)
