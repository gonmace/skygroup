from django.urls import path

from . import views, views_publicas

app_name = 'eva_evaluaciones'

R = 'evaluaciones/<int:pk>/'

urlpatterns = [
    # Administración (módulo Evaluaciones)
    path('evaluaciones/', views.rondas, name='rondas'),
    path('evaluaciones/nueva/', views.ronda_nueva, name='ronda_nueva'),
    path('evaluaciones/acceso/', views.acceso, name='acceso'),
    path('evaluaciones/acceso/<int:mid>/', views.acceso_persona, name='acceso_persona'),
    path(R, views.ronda, name='ronda'),
    path(R + 'editar/', views.ronda_editar, name='ronda_editar'),
    path(R + 'estado/', views.ronda_estado, name='ronda_estado'),
    path(R + 'eliminar/', views.ronda_eliminar, name='ronda_eliminar'),
    path(R + 'evaluadores/agregar/', views.evaluadores_agregar, name='evaluadores_agregar'),
    path(R + 'evaluadores/invitar/', views.invitar_todos, name='invitar_todos'),
    path(R + 'evaluadores/<int:eid>/accion/', views.evaluador_accion, name='evaluador_accion'),
    path(R + 'evaluadores/<int:eid>/asignaciones/', views.evaluador_asignaciones, name='evaluador_asignaciones'),
    path(R + 'evaluados/', views.evaluados, name='evaluados'),
    path(R + 'evaluados/actualizar/', views.sincronizar, name='sincronizar'),
    path(R + 'evaluados/<int:vid>/excluir/', views.evaluado_excluir, name='evaluado_excluir'),
    path(R + 'cuestionario/', views.cuestionario_ver, name='cuestionario'),
    path(R + 'cuestionario/<int:cid>/', views.criterio_editar, name='criterio_editar'),
    path(R + 'resultados/', views.resultados, name='resultados'),
    path(R + 'resultados/informe.pdf', views.resultados_pdf, name='resultados_pdf'),
    path(R + 'resultados/respuestas.xlsx', views.resultados_excel, name='resultados_excel'),
    # Evaluador externo (enlace personal, sin sesión)
    path('evaluacion/<str:token>/', views_publicas.publica, name='publica'),
    path('evaluacion/<str:token>/datos/', views_publicas.publica_datos, name='publica_datos'),
    path('evaluacion/<str:token>/<int:aid>/', views_publicas.publica_evaluar, name='publica_evaluar'),
]
