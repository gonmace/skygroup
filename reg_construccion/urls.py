from django.urls import path

from . import views

app_name = 'reg_construccion'

urlpatterns = [
    path('reportes/construccion/', views.lista, name='lista'),
    path('reportes/construccion/activar/', views.activar, name='activar'),
    path('reportes/construccion/<int:pk>/', views.detalle, name='detalle'),
    path('reportes/construccion/<int:pk>/pdf/', views.pdf, name='pdf'),
    path('reportes/construccion/<int:pk>/datos/', views.datos, name='datos'),
    path('reportes/construccion/<int:pk>/nueva-visita/', views.nueva_visita, name='nueva_visita'),
    path('reportes/construccion/<int:pk>/concluir/', views.concluir, name='concluir'),
    path('reportes/construccion/<int:pk>/eliminar/', views.eliminar, name='eliminar'),
]
