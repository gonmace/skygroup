from django.urls import path

from . import views, views_participantes

app_name = 'reg_base'

urlpatterns = [
    path('registros/', views.inicio, name='inicio'),
    path('registros/participantes/', views_participantes.participantes, name='participantes'),
    path('registros/participantes/cargo/<int:pk>/', views_participantes.cargo, name='participantes_cargo'),
    path('registros/participantes/cargo/<int:pk>/coordina/', views_participantes.cargo_coordina, name='participantes_cargo_coordina'),
    path('registros/participantes/persona/<int:pk>/', views_participantes.persona, name='participantes_persona'),
    path('registros/participantes/persona/<int:pk>/coordina/', views_participantes.persona_coordina, name='participantes_persona_coordina'),
    path('registros/config/', views.config, name='config'),
    path('registros/config/tipos-de-registro/', views.tipos_registro, name='tipos'),
    path('registros/config/tipos-de-registro/<slug:clave>/alternar/', views.tipo_alternar, name='tipo_alternar'),
    path('registros/config/tipos-de-registro/<slug:clave>/restaurar/', views.tipo_restaurar, name='tipo_restaurar'),
    path('registros/<slug:clave>/<int:pk>/revisiones/nueva/', views.revision_nueva, name='revision_nueva'),
    path('registros/<slug:clave>/<int:pk>/revisiones/vigente/', views.revision_vigente, name='revision_vigente'),
    path('registros/config/tipos/<int:pk>/eliminar/', views.tipo_eliminar, name='tipo_eliminar'),
]
