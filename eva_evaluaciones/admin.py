from django.contrib import admin

from .models import Asignacion, Criterio, Evaluado, Evaluador, Respuesta, Ronda


class CriterioInline(admin.TabularInline):
    model = Criterio
    extra = 0
    fields = ('orden', 'codigo', 'bloque', 'tipo', 'texto', 'aplica_a', 'requerido', 'admite_na')


@admin.register(Ronda)
class RondaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'empresa', 'desde', 'hasta', 'estado')
    list_filter = ('empresa', 'estado')
    inlines = [CriterioInline]


@admin.register(Evaluador)
class EvaluadorAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'email', 'ronda', 'activo', 'invitado_en', 'ultimo_acceso')
    list_filter = ('ronda__empresa', 'activo')
    search_fields = ('nombre', 'email')
    exclude = ('token',)


admin.site.register(Evaluado)
admin.site.register(Asignacion)
admin.site.register(Respuesta)
