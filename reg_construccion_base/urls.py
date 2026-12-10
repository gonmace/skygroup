from django.urls import path

from . import views

app_name = 'reg_construccion_base'

urlpatterns = [
    path('reportes/construccion-base/', views.lista, name='lista'),
    path('reportes/construccion-base/nueva/', views.nueva, name='nueva'),
    path('reportes/construccion-base/proyecto/<int:proyecto_pk>/reporte/', views.crear_reporte, name='crear_reporte'),
    path('reportes/construccion-base/proyecto/<int:proyecto_pk>/estado/', views.cambiar_estado, name='cambiar_estado'),
    path('reportes/construccion-base/proyecto/<int:proyecto_pk>/inicio/', views.fijar_inicio, name='fijar_inicio'),
    path('reportes/hallazgos/', views.hallazgos, name='hallazgos'),
    path('reportes/hallazgos/<int:pk>/', views.hallazgo_detalle, name='hallazgo_detalle'),
    path('reportes/hallazgos/<int:pk>/editar/', views.hallazgo_editar, name='hallazgo_editar'),
    path('reportes/hallazgos/<int:pk>/eliminar/', views.hallazgo_eliminar, name='hallazgo_eliminar'),
    path('reportes/construccion-base/<int:pk>/', views.detalle, name='detalle'),
    path('reportes/construccion-base/<int:pk>/datos/', views.datos, name='datos'),
    path('reportes/construccion-base/<int:pk>/emitir/', views.emitir, name='emitir'),
    path('reportes/construccion-base/<int:pk>/reabrir/', views.reabrir, name='reabrir'),
    path('reportes/construccion-base/<int:pk>/eliminar/', views.eliminar, name='eliminar'),
    path('reportes/construccion-base/<int:pk>/nueva-visita/', views.nueva_visita, name='nueva_visita'),
    path('reportes/construccion-base/<int:pk>/hallazgos/nuevo/', views.hallazgo_nuevo, name='hallazgo_nuevo'),
    path('reportes/construccion-base/<int:pk>/pdf/', views.pdf, name='pdf'),
]
