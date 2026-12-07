from django.urls import path

from . import views

app_name = 'reg_txtss'

urlpatterns = [
    path('reportes/txtss/', views.lista, name='lista'),
    path('reportes/txtss/activar/', views.activar, name='activar'),
    path('reportes/txtss/<int:pk>/', views.detalle, name='detalle'),
    path('reportes/txtss/<int:pk>/pdf/', views.pdf, name='pdf'),
    path('reportes/txtss/<int:pk>/concluir/', views.concluir, name='concluir'),
    path('reportes/txtss/<int:pk>/copiar/', views.copiar, name='copiar'),
    path('reportes/txtss/<int:pk>/fecha/', views.cambiar_fecha, name='fecha'),
    path('reportes/txtss/<int:pk>/responsable/', views.cambiar_responsable, name='responsable'),
    path('reportes/txtss/<int:pk>/eliminar/', views.eliminar, name='eliminar'),
    path('reportes/txtss/<int:pk>/restaurar/', views.restaurar, name='restaurar'),
    path('reportes/txtss/<int:pk>/formatear/', views.formatear, name='formatear'),
]
