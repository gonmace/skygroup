"""Pantallas del evaluador externo: sin sesión, con el enlace personal (`/<empresa>/evaluacion/<token>/`).

El token solo abre las asignaciones de ese evaluador. `EmpresaMiddleware` deja pasar estas rutas también a quien
tiene sesión en otra empresa (`empresas.tenancy.RUTAS_PUBLICAS`).
"""
from functools import wraps

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import servicios
from .forms import DatosEvaluadorForm
from .models import ESCALA, Asignacion, Criterio, Evaluador, Ronda


def _publica(vista):
    @never_cache
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        respuesta = vista(request, *args, **kwargs)
        respuesta['X-Robots-Tag'] = 'noindex, nofollow'
        respuesta['Referrer-Policy'] = 'same-origin'     # el token va en la URL: que no viaje a otros sitios (no-referrer haría
        #   que el navegador mande «Origin: null» al enviar el formulario y Django lo rechace por CSRF)
        return respuesta
    return envoltura


def _evaluador(request, token):
    if getattr(request, 'empresa', None) is None:
        raise Http404
    ev = (Evaluador.objects.select_related('ronda__empresa')
          .filter(token=token, activo=True, ronda__empresa=request.empresa).first())
    if ev is None or ev.ronda.estado == Ronda.Estado.BORRADOR:
        raise Http404
    return ev


def _lista(ev):
    asignaciones = list(servicios.asignaciones_visibles(ev))
    hechas = sum(1 for a in asignaciones if a.completada)
    return asignaciones, {'total': len(asignaciones), 'hechas': hechas,
                          'pct': round(100 * hechas / len(asignaciones)) if asignaciones else 0}


@_publica
def publica(request, token):
    ev = _evaluador(request, token)
    servicios.registrar_acceso(ev)
    asignaciones, avance = _lista(ev)
    return render(request, 'eva_evaluaciones/publica.html', {
        'ev': ev, 'ronda': ev.ronda, 'asignaciones': asignaciones, 'avance': avance,
        'abierta': ev.ronda.acepta_respuestas(),
        'datos': DatosEvaluadorForm(initial={'nombre': ev.nombre, 'cargo': ev.cargo})})


@_publica
@require_POST
def publica_datos(request, token):
    """El evaluador escribe (o corrige) sus iniciales, obligatorias para empezar, y su cargo, opcional."""
    ev = _evaluador(request, token)
    form = DatosEvaluadorForm(request.POST)
    if form.is_valid():
        primera_vez = not ev.nombre
        ev.nombre = form.cleaned_data['nombre']
        ev.cargo = form.cleaned_data['cargo'].strip()
        ev.save(update_fields=['nombre', 'cargo'])
        messages.success(request, 'Listo, ya puede empezar a evaluar.' if primera_vez else 'Se guardaron sus datos.')
    else:
        for errores in form.errors.values():
            for e in errores:
                messages.error(request, e)
    return redirect('eva_evaluaciones:publica', token)


@_publica
def publica_evaluar(request, token, aid):
    ev = _evaluador(request, token)
    asignacion = get_object_or_404(servicios.asignaciones_visibles(ev), pk=aid)
    ronda = ev.ronda
    if not ronda.acepta_respuestas():
        messages.info(request, 'La evaluación ya no acepta respuestas.')
        return redirect('eva_evaluaciones:publica', token)
    if not ev.nombre:                                   # las iniciales son obligatorias antes de empezar
        messages.warning(request, 'Antes de empezar, escriba sus iniciales.')
        return redirect('eva_evaluaciones:publica', token)
    criterios = servicios.criterios_para(ronda, asignacion.evaluado)
    errores = {}
    if request.method == 'POST':
        valores = servicios.leer_formulario(request.POST, criterios)
        errores = servicios.validar(valores, criterios)
        if not errores:
            servicios.guardar(asignacion, valores, criterios)
            messages.success(request, f'Se guardó la evaluación de {asignacion.evaluado.nombre}.')
            asignaciones, _ = _lista(ev)
            siguiente = next((a for a in asignaciones if not a.completada), None)
            if siguiente and request.POST.get('seguir') == '1':
                return redirect('eva_evaluaciones:publica_evaluar', token, siguiente.pk)
            return redirect('eva_evaluaciones:publica', token)
    else:
        valores = servicios.valores_actuales(asignacion)
    asignaciones, avance = _lista(ev)
    idx = next(i for i, a in enumerate(asignaciones) if a.pk == asignacion.pk)
    bloques = []
    for bloque, nombre in Criterio.Bloque.choices:
        items = [{'c': c, 'valor': valores.get(c.codigo, ''), 'error': errores.get(c.codigo)}
                 for c in criterios if c.bloque == bloque]
        if items:
            titulo = f'Propias del cargo · {asignacion.evaluado.cargo}' if bloque == Criterio.Bloque.CARGO else nombre
            bloques.append({'clave': bloque, 'nombre': titulo, 'items': items})
    return render(request, 'eva_evaluaciones/publica_evaluar.html', {
        'ev': ev, 'ronda': ronda, 'a': asignacion, 'evaluado': asignacion.evaluado, 'bloques': bloques,
        'frecuencia': valores.get('frecuencia', ''), 'error_frecuencia': errores.get('frecuencia'),
        'frecuencias': Asignacion.Frecuencia.choices, 'escala': ESCALA, 'hay_errores': bool(errores),
        'stats': servicios.estadisticas_persona(ronda, asignacion.evaluado),
        'avance': avance, 'posicion': idx + 1,
        'anterior': asignaciones[idx - 1] if idx > 0 else None,
        'siguiente': asignaciones[idx + 1] if idx + 1 < len(asignaciones) else None,
        'quedan': sum(1 for a in asignaciones if not a.completada and a.pk != asignacion.pk),
    }, status=400 if errores else 200)
