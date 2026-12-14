from django.urls import path, re_path

from . import views, views_participantes, views_proyectos

app_name = 'reg_base'

urlpatterns = [
    path('reportes/', views.inicio, name='inicio'),
    path('reportes/orden/', views.orden_resumen, name='orden_resumen'),
    path('reportes/participantes/', views_participantes.participantes, name='participantes'),
    path('reportes/participantes/administrador/<int:pk>/', views_participantes.administrador, name='participantes_administrador'),
    path('reportes/participantes/administradores/', views_participantes.administradores, name='participantes_administradores'),
    path('reportes/participantes/administradores/rol/', views_participantes.administradores_rol, name='participantes_administradores_rol'),
    path('reportes/participantes/cargo/<int:pk>/', views_participantes.cargo, name='participantes_cargo'),
    path('reportes/participantes/cargo/<int:pk>/rol/', views_participantes.cargo_rol, name='participantes_cargo_rol'),
    path('reportes/participantes/persona/<int:pk>/', views_participantes.persona, name='participantes_persona'),
    path('reportes/participantes/persona/<int:pk>/rol/', views_participantes.persona_rol, name='participantes_persona_rol'),
    path('reportes/participantes/cargo/<int:pk>/alcance/', views_participantes.cargo_alcance, name='participantes_cargo_alcance'),
    path('reportes/participantes/persona/<int:pk>/alcance/', views_participantes.persona_alcance, name='participantes_persona_alcance'),
    path('reportes/proyectos/', views_proyectos.proyectos, name='proyectos'),
    path('reportes/proyectos/habilitar/', views_proyectos.habilitar, name='proyecto_habilitar'),
    path('reportes/proyectos/<int:pk>/', views_proyectos.proyecto, name='proyecto'),
    path('reportes/proyectos/<int:pk>/quitar/', views_proyectos.quitar, name='proyecto_quitar'),
    path('reportes/proyectos/<int:pk>/pmo/', views_proyectos.proyecto_pmo, name='proyecto_pmo'),
    path('reportes/proyectos/<int:pk>/servicios/<int:sid>/', views_proyectos.servicio_editar, name='servicio_editar'),
    path('reportes/proyectos/<int:pk>/servicios/<int:sid>/alternar/', views_proyectos.servicio_alternar,
         name='servicio_alternar'),
    path('reportes/proyectos/<int:pk>/servicios/<int:sid>/eliminar/', views_proyectos.servicio_eliminar,
         name='servicio_eliminar'),
    path('reportes/proyectos/<int:pk>/servicios/<int:sid>/<str:tipo>/', views_proyectos.servicio_supervision,
         name='servicio_supervision'),
    path('reportes/config/', views.config, name='config'),
    path('reportes/config/tipos-de-reporte/', views.tipos_registro, name='tipos'),
    path('reportes/config/tipos-de-reporte/<slug:clave>/alternar/', views.tipo_alternar, name='tipo_alternar'),
    path('reportes/config/tipos-de-reporte/<slug:clave>/restaurar/', views.tipo_restaurar, name='tipo_restaurar'),
    path('reportes/<slug:clave>/<int:pk>/revisiones/nueva/', views.revision_nueva, name='revision_nueva'),
    path('reportes/<slug:clave>/<int:pk>/revisiones/vigente/', views.revision_vigente, name='revision_vigente'),
    # Rutas de antes del cambio de nombre (Registros → Reportes): 301 a la misma ruta bajo /reportes/.
    re_path(r'^registros/(?P<resto>.*)$', views.redirigir_registros, name='redirigir_registros'),
]
