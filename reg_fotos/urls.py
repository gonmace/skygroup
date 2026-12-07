from django.urls import path

from . import imagenes, views

app_name = 'reg_fotos'

urlpatterns = [
    # «Imágenes»: administración de todas las fotos de la empresa (superusuario y administradores).
    path('reportes/imagenes/', imagenes.lista, name='imagenes'),
    path('reportes/imagenes/descargar/', imagenes.descargar, name='imagenes_descargar'),
    path('reportes/imagenes/comprimir/', imagenes.comprimir, name='imagenes_comprimir'),
    path('reportes/imagenes/eliminar/', imagenes.eliminar, name='imagenes_eliminar'),
    path('reportes/imagenes/<int:foto_id>/archivo/', imagenes.archivo, name='imagenes_archivo'),
    path('reportes/imagenes/<int:foto_id>/miniatura/', imagenes.miniatura, name='imagenes_miniatura'),
    path('reportes/fotos/<int:foto_id>/imagen/', views.imagen, name='imagen'),
    path('reportes/fotos/<int:foto_id>/miniatura/', views.miniatura, name='miniatura'),
    path('reportes/<slug:clave>/<int:pk>/fotos/<slug:etapa>/', views.galeria, name='galeria'),
    path('reportes/<slug:clave>/<int:pk>/fotos/<slug:etapa>/subir/', views.subir, name='subir'),
    path('reportes/<slug:clave>/<int:pk>/fotos/<slug:etapa>/orden/', views.orden, name='orden'),
    path('reportes/<slug:clave>/<int:pk>/fotos/<slug:etapa>/<int:foto_id>/descripcion/', views.descripcion, name='descripcion'),
    path('reportes/<slug:clave>/<int:pk>/fotos/<slug:etapa>/<int:foto_id>/eliminar/', views.eliminar, name='eliminar'),
]
