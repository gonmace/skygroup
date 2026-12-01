"""Plantilla de pasos ESTÁNDAR de «Supervisión Gabinete». Cada paso es un CAPÍTULO del informe semanal. Se copia a
cada empresa como pasos editables (mismo mecanismo que Supervisión Campo)."""
from django.db import transaction

CLAVE = 'gabinete-base'
NOMBRE_PLANTILLA = 'Supervisión Gabinete (estándar)'
PASOS = [
    ('gb_periodo', 'Período y resumen ejecutivo', 'Estado general del proyecto y lo esencial de la semana.', [
        ('form_dinamico_widget', {'label': 'Resumen ejecutivo', 'campos': (
            'estado_general | select | Estado general | En plazo,Con atraso,Crítico | * | '
            'Juicio del supervisor. Los indicadores de arriba sirven de referencia.\n'
            'resumen | textarea | Resumen ejecutivo | Lo que gerencia debe saber esta semana | *')}),
    ]),
    ('gb_avance_fisico', 'Avance físico', 'Cantidad ejecutada en la semana por ítem del contrato.', [
        ('avance_items_widget', {'label': 'Avance por ítem'}),
    ]),
    ('gb_plazo_hitos', 'Plazo e hitos', 'Plazo consumido, hitos y fin proyectado.', [
        ('hitos_widget', {'label': 'Plazo e hitos', 'opcional': True}),
        ('comentario_widget', {'label': 'Análisis del plazo'}),
    ]),
    ('gb_financiero', 'Avance financiero', 'Valor ganado y planillas de pago.', [
        ('planillas_widget', {'label': 'Valor ganado y planillas de pago', 'opcional': True}),
    ]),
    ('gb_cambios', 'Cambios y reclamos', 'Órdenes de cambio, trabajos adicionales y ampliaciones de plazo.', [
        ('cambios_widget', {'label': 'Cambios y reclamos', 'opcional': True}),
    ]),
    ('gb_calidad', 'Calidad', 'Hallazgos de campo del período, ensayos y no conformidades.', [
        ('resumen_hallazgos_widget', {'label': 'Hallazgos de campo', 'opcional': True}),
        ('lista_texto_widget', {'label': 'Ensayos y no conformidades', 'numerada': True, 'opcional': True,
                                'max_items': 50, 'placeholder': 'Ensayo y resultado, o no conformidad'}),
    ]),
    ('gb_recursos', 'Recursos', 'Personal y equipo vistos en las visitas de campo del período.', [
        ('recursos_semana_widget', {'label': 'Recursos vistos en campo', 'opcional': True}),
        ('comentario_widget', {'label': 'Comentario sobre los recursos', 'opcional': True}),
    ]),
    ('gb_conclusiones', 'Conclusiones y próxima semana', 'Conclusiones, recomendaciones y lo previsto.', [
        ('form_dinamico_widget', {'label': 'Conclusiones', 'campos': (
            'conclusiones | textarea | Conclusiones | | *\n'
            'recomendaciones | textarea | Recomendaciones | Qué debe hacerse, quién y para cuándo | *\n'
            'proxima_semana | textarea | Actividades previstas para la próxima semana | | *')}),
    ]),
    ('gb_anexos', 'Anexos y firma', 'Fotos de campo elegidas y firma del supervisor.', [
        ('fotos_campo_widget', {'label': 'Fotos de campo para el anexo', 'opcional': True}),
        ('firma_widget', {'label': 'Firma del supervisor', 'opcional': True}),
    ]),
]


@transaction.atomic
def sembrar_estandar(empresa, restaurar=False):
    """Crea (idempotente) los pasos `gb_*` y la plantilla estándar. Con `restaurar=True` los devuelve al estándar sin
    borrar los pasos propios de la empresa ni los datos capturados."""
    from reg_actividades.models import Paso, PasoAsignado, PasoWidget, Plantilla
    pasos, nuevos = {}, 0
    for nombre, titulo, descripcion, widgets in PASOS:
        paso, creado = Paso.objects.get_or_create(empresa=empresa, nombre=nombre,
                                                  defaults={'titulo': titulo, 'descripcion': descripcion})
        nuevos += creado
        pasos[nombre] = paso
        if creado or restaurar:
            if not creado:
                paso.titulo, paso.descripcion = titulo, descripcion
                paso.save()
                paso.widgets.all().delete()
            for orden, (slug, config) in enumerate(widgets, start=1):
                PasoWidget.objects.create(paso=paso, widget_slug=slug, orden=orden, config=config)
    plantilla = Plantilla.objects.filter(empresa=empresa, tipo_registro=CLAVE, tipo_proyecto__isnull=True,
                                         activa=True).first()
    creada = plantilla is None
    if creada:
        plantilla = Plantilla.objects.create(
            empresa=empresa, nombre=NOMBRE_PLANTILLA, tipo_registro=CLAVE,
            descripcion='Informe semanal de supervisión (PMBOK). Plantilla estándar: ajústala a tu empresa.')
    if creada or restaurar:
        if restaurar:
            PasoAsignado.objects.filter(plantilla=plantilla, paso__nombre__startswith='gb_').exclude(
                paso__nombre__in=[n for n, *_ in PASOS]).delete()
        asignados = set(PasoAsignado.objects.filter(plantilla=plantilla).values_list('paso_id', flat=True))
        siguiente = (PasoAsignado.objects.filter(plantilla=plantilla).order_by('-orden')
                     .values_list('orden', flat=True).first() or 0)
        for nombre, *_ in PASOS:
            if pasos[nombre].pk not in asignados:
                siguiente += 1
                PasoAsignado.objects.create(plantilla=plantilla, paso=pasos[nombre], orden=siguiente)
        if restaurar:
            for orden, (nombre, *_) in enumerate(PASOS, start=1):
                PasoAsignado.objects.filter(plantilla=plantilla, paso=pasos[nombre]).update(orden=orden)
    return nuevos, creada
