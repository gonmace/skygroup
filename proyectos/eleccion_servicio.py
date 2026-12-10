"""Elegir el servicio del proyecto en los formularios de Reportes (línea base de Gabinete, nuevo reporte de campo,
Construcción).

Regla: con un solo servicio no se muestra ni se pregunta; solo con dos o más se pide cuál. Supervisión Campo y
Gabinete ofrecen solo los servicios habilitados en Reportes → Proyectos (`reg_base.habilitacion`); Construcción, sin
ninguno, crea «Servicio 1» al guardar (`servicio_por_defecto`). El JS `static/js/servicio-proyecto.js` filtra las opciones
según el proyecto elegido y esconde el campo cuando no hay que elegir.
"""
from django import forms
from django.urls import reverse

from .models import ServicioProyecto, servicio_por_defecto


class ServicioSelect(forms.Select):
    """Cada opción lleva `data-proyecto` para que el JS muestre solo las del proyecto elegido."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        instancia = getattr(value, 'instance', None)
        if instancia is not None:
            opcion['attrs']['data-proyecto'] = instancia.proyecto_id
        return opcion


def agregar_campo(form, empresa, libres=None, url_servicios=True, despues_de='proyecto'):
    """Agrega `servicio` al formulario. `libres`: queryset de servicios elegibles (por defecto, los activos de la
    empresa). Con `url_servicios` (True = Proyectos → Servicios, o el nombre de una URL con el id del proyecto), el JS
    ofrece «Agregar o renombrar servicios» a quien puede."""
    qs = libres if libres is not None else ServicioProyecto.objects.filter(empresa=empresa).activos()
    campo = forms.ModelChoiceField(label='Servicio', queryset=qs.select_related('proyecto').order_by('orden', 'pk'),
                                   required=False, widget=ServicioSelect, empty_label='Elige el servicio…')
    attrs = {'data-servicio-de': form.add_prefix(despues_de)}
    if url_servicios:
        nombre_url = url_servicios if isinstance(url_servicios, str) else 'proyectos:servicios'
        attrs['data-url-servicios'] = reverse(nombre_url, args=[0])
    campo.widget.attrs.update(attrs)
    form.fields['servicio'] = campo
    orden = list(form.fields)
    orden.remove('servicio')
    orden.insert(orden.index(despues_de) + 1 if despues_de in orden else 0, 'servicio')
    form.order_fields(orden)
    form._servicios_libres = qs


def resolver(form, proyecto_campo='proyecto'):
    """En `clean()`: deja en `cleaned_data['servicio']` el servicio elegido, el único posible, o None si el proyecto
    no tiene ninguno (se crea al guardar con `servicio_para`). Error si hay que elegir y no se eligió."""
    d = form.cleaned_data
    proyecto, servicio = d.get(proyecto_campo), d.get('servicio')
    if proyecto is None:
        return
    if servicio is not None:
        if servicio.proyecto_id != proyecto.pk:
            form.add_error('servicio', 'El servicio es de otro proyecto.')
        return
    libres = list(form._servicios_libres.filter(proyecto=proyecto)[:2])
    if len(libres) == 1:
        d['servicio'] = libres[0]
    elif libres:
        form.add_error('servicio', 'Este proyecto tiene varios servicios: elige uno.')
    elif proyecto.servicios.activos().exists():
        form.add_error(proyecto_campo, 'Este proyecto no tiene servicios disponibles.')


def servicio_para(proyecto, servicio):
    """El servicio resuelto o, si el proyecto no tenía ninguno, «Servicio 1» recién creado."""
    return servicio or servicio_por_defecto(proyecto)


def con_varios_servicios(empresa):
    """Ids de los proyectos con más de un servicio (activo o no): solo en ellos se muestra el nombre del servicio."""
    from django.db.models import Count
    return set(ServicioProyecto.objects.filter(empresa=empresa).values('proyecto_id')
               .annotate(n=Count('pk')).filter(n__gt=1).values_list('proyecto_id', flat=True))


def nombre_con_servicio(proyecto, servicio):
    """«Proyecto · Servicio» si el proyecto tiene varios servicios; si no, solo el proyecto."""
    nombre = proyecto.nombre if proyecto else '—'
    if proyecto and servicio and proyecto.servicios.count() > 1:
        return f'{nombre} · {servicio.nombre}'
    return nombre
