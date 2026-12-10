from django.urls import path

from . import views

app_name = 'reg_ejecutivo'

BASE = 'reportes/ejecutivo/'

urlpatterns = [
    path(BASE, views.lista, name='lista'),
    path(BASE + 'nuevo/', views.crear, name='crear'),
    path(BASE + '<int:pk>/', views.editar, name='editar'),
    path(BASE + '<int:pk>/restablecer/', views.restablecer, name='restablecer'),
    path(BASE + '<int:pk>/eliminar/', views.eliminar, name='eliminar'),
    path(BASE + '<int:pk>/imagenes/subir/', views.foto_subir, name='foto_subir'),
    path(BASE + '<int:pk>/imagenes/<int:foto_id>/quitar/', views.foto_quitar, name='foto_quitar'),
    path(BASE + '<int:pk>/imagenes/<int:foto_id>/<str:tam>/', views.foto_ver, name='foto'),
    path(BASE + '<int:pk>/pdf/', views.pdf, name='pdf'),
    path(BASE + '<int:pk>/pptx/', views.pptx, name='pptx'),
]
