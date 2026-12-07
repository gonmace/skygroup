from django.urls import path

from . import views, views_base

app_name = 'reg_gabinete_base'

BASE = 'reportes/gabinete-base/'
PROYECTO = BASE + 'proyectos/<int:pk>/'

urlpatterns = [
    path(BASE, views.lista, name='lista'),
    path(BASE + 'nuevo/', views.nuevo, name='nuevo'),
    path(BASE + '<int:pk>/', views.detalle, name='detalle'),
    path(BASE + '<int:pk>/capitulo/<slug:nombre>/guardar/', views.guardar, name='guardar'),
    path(BASE + '<int:pk>/emitir/', views.emitir, name='emitir'),
    path(BASE + '<int:pk>/reabrir/', views.reabrir, name='reabrir'),
    path(BASE + '<int:pk>/eliminar/', views.eliminar, name='eliminar'),
    path(BASE + '<int:pk>/pdf/', views.pdf, name='pdf'),
    # Proyectos habilitados y línea base
    path(BASE + 'proyectos/', views_base.proyectos, name='proyectos'),
    path(BASE + 'proyectos/habilitar/', views_base.habilitar, name='habilitar'),
    path(BASE + 'proyectos/dia-de-corte/', views_base.dia_corte, name='dia_corte'),
    path(BASE + 'proyectos/planilla.xlsx', views_base.plantilla_excel, name='plantilla_excel'),
    path(PROYECTO + 'valores/', views_base.valores, name='valores'),
    path(PROYECTO + 'items/', views_base.items, name='items'),
    path(PROYECTO + 'items/importar/', views_base.importar, name='importar'),
    path(PROYECTO + 'items/apu/', views_base.importar_apu, name='importar_apu'),
    path(PROYECTO + 'cronograma/', views_base.cronograma, name='cronograma'),
    path(PROYECTO + 'cronograma/project/', views_base.importar_project, name='importar_project'),
    path(PROYECTO + 'hitos/', views_base.hitos, name='hitos'),
    path(PROYECTO + 'hitos/<int:hito_id>/eliminar/', views_base.hito_eliminar, name='hito_eliminar'),
    path(PROYECTO + 'linea-base/', views_base.linea_base, name='linea_base'),
    path(PROYECTO + 'linea-base/confirmar/', views_base.confirmar, name='confirmar'),
    path(PROYECTO + 'descartar/', views_base.deshabilitar, name='descartar'),
]
