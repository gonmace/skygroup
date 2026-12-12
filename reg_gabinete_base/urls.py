from django.urls import path

from . import views, views_base

app_name = 'reg_gabinete_base'

BASE = 'reportes/gabinete-base/'
PROYECTO = BASE + 'proyectos/<int:pk>/'

urlpatterns = [
    path(BASE, views.lista, name='lista'),
    path(BASE + 'nuevo/', views.nuevo, name='nuevo'),
    path(BASE + 'crear/', views.crear, name='crear'),
    path(BASE + '<int:pk>/', views.detalle, name='detalle'),
    path(BASE + '<int:pk>/capitulo/<slug:nombre>/guardar/', views.guardar, name='guardar'),
    path(BASE + '<int:pk>/avance/excel/', views.avance_excel, name='avance_excel'),
    path(BASE + '<int:pk>/avance/planilla.xlsx', views.avance_planilla, name='avance_planilla'),
    path(BASE + '<int:pk>/anexo/subir/', views.anexo_subir, name='anexo_subir'),
    path(BASE + '<int:pk>/anexo/<int:foto_id>/quitar/', views.anexo_quitar, name='anexo_quitar'),
    path(BASE + '<int:pk>/observaciones/<int:hallazgo_id>/cerrar/', views.observacion_cerrar, name='observacion_cerrar'),
    path(BASE + '<int:pk>/observaciones/<int:hallazgo_id>/cierre/editar/', views.observacion_cierre_editar, name='observacion_cierre_editar'),
    path(BASE + '<int:pk>/observaciones/<int:hallazgo_id>/comentar/', views.observacion_comentar, name='observacion_comentar'),
    path(BASE + '<int:pk>/observaciones/<int:hallazgo_id>/comentario-quitar/', views.observacion_comentario_quitar, name='observacion_comentario_quitar'),
    path(BASE + '<int:pk>/observaciones/<int:hallazgo_id>/reabrir/', views.observacion_reabrir, name='observacion_reabrir'),
    path(BASE + '<int:pk>/emitir/', views.emitir, name='emitir'),
    path(BASE + '<int:pk>/reabrir/', views.reabrir, name='reabrir'),
    path(BASE + '<int:pk>/eliminar/', views.eliminar, name='eliminar'),
    path(BASE + '<int:pk>/pdf/', views.pdf, name='pdf'),
    path(BASE + '<int:pk>/vista/', views.vista, name='vista'),
    path(BASE + '<int:pk>/vista.css', views.vista_css, name='vista_css'),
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
    path(PROYECTO + 'cronograma/excel/', views_base.importar_cronograma_excel, name='importar_cronograma_excel'),
    path(PROYECTO + 'cronograma/planilla.xlsx', views_base.plantilla_cronograma, name='plantilla_cronograma'),
    path(PROYECTO + 'hitos/', views_base.hitos, name='hitos'),
    path(PROYECTO + 'hitos/<int:hito_id>/eliminar/', views_base.hito_eliminar, name='hito_eliminar'),
    path(PROYECTO + 'linea-base/', views_base.linea_base, name='linea_base'),
    path(PROYECTO + 'linea-base/continuar/', views_base.continuar, name='continuar'),
    path(PROYECTO + 'linea-base/confirmar/', views_base.confirmar, name='confirmar'),
    path(PROYECTO + 'actualizar/', views_base.actualizar, name='actualizar'),
    path(PROYECTO + 'actualizar/enviar/', views_base.actualizar_enviar, name='actualizar_enviar'),
    path(PROYECTO + 'actualizar/aprobar/', views_base.actualizar_aprobar, name='actualizar_aprobar'),
    path(PROYECTO + 'actualizar/devolver/', views_base.actualizar_devolver, name='actualizar_devolver'),
    path(PROYECTO + 'descartar/', views_base.deshabilitar, name='descartar'),
    path(PROYECTO + 'actualizar/descartar/', views_base.actualizar_descartar, name='actualizar_descartar'),
]
