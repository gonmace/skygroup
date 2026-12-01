"""Widgets del informe semanal de Supervisión Gabinete.

Los de solo lectura (`guarda_datos = False`) consolidan lo que ya está en el sistema. Planillas y cambios escriben en
sus propios modelos porque siguen vivos de un informe a otro. El avance se guarda en el paso (cantidad de la semana por
ítem) y el acumulado se calcula sumando los informes anteriores."""
from datetime import date
from decimal import Decimal, InvalidOperation

from cuentas.capacidades import tiene_capacidad
from reg_actividades.widgets import registrar
from reg_actividades.widgets.base import WidgetBase

from . import calculo, grafico, servicios
from .models import OrdenCambio, PlanillaPago

PLANTILLAS = 'reg_gabinete_base/widgets/'


def cache(ctx, clave, calcular):
    """Memoria por registro: la pantalla arma todos los capítulos y varios piden la misma medición."""
    memo = ctx.registro.__dict__.setdefault('_gb_memo', {})
    if clave not in memo:
        memo[clave] = calcular()
    return memo[clave]


def medicion(ctx):
    return cache(ctx, 'medicion', lambda: servicios.medicion(ctx.registro))


def olvidar(ctx):
    ctx.registro.__dict__.pop('_gb_memo', None)


def _decimal(texto):
    """Decimal finito a partir de lo escrito (admite coma decimal); None si no es un número."""
    try:
        valor = Decimal(str(texto).strip().replace(',', '.'))
    except InvalidOperation:
        return None
    return valor if valor.is_finite() and abs(valor) < Decimal('1e11') else None


def _fecha(texto):
    try:
        return date.fromisoformat(texto) if texto else None
    except ValueError:
        return None


def _lista(post, nombre):
    return post.getlist(nombre) if hasattr(post, 'getlist') else list(post.get(nombre) or [])


@registrar
class AvanceItemsWidget(WidgetBase):
    """Cantidad ejecutada EN LA SEMANA por ítem de la línea base.

    POST: `__q_<id>` (cantidad), `__j_<id>` (justificación) y `__sin_avance`."""
    slug = 'avance_items_widget'
    nombre = 'Avance físico por ítem'
    plantilla = PLANTILLAS + 'avance.html'
    icono = 'chart'

    def leer(self, post, files, config, ctx=None):
        med = medicion(ctx)
        if med is None:
            return {}, ['El proyecto no está habilitado para Supervisión Gabinete.']
        items, justificaciones, errores = {}, {}, []
        for f in servicios.filas_avance(med, semana={}):
            crudo = (post.get(self.nombre_campo(f'q_{f["id"]}')) or '').strip()
            justificacion = (post.get(self.nombre_campo(f'j_{f["id"]}')) or '').strip()[:500]
            nombre = f['codigo'] or f['descripcion'][:40]
            if justificacion:
                justificaciones[str(f['id'])] = justificacion
            if not crudo:
                continue
            valor = _decimal(crudo)
            if valor is None:
                items[str(f['id'])] = crudo
                errores.append(f'{nombre}: «{crudo[:20]}» no es un número.')
                continue
            if not valor:
                continue
            items[str(f['id'])] = str(valor)
            total = f['anterior'] + valor
            if total < 0:
                errores.append(f'{nombre}: la corrección deja el acumulado en negativo.')
            elif (valor < 0 or total > f['cantidad']) and not justificacion:
                motivo = 'es una corrección en negativo' if valor < 0 else 'supera la cantidad contratada'
                errores.append(f'{nombre}: {motivo}; escribe la justificación.')
        datos = {}
        if items:
            datos['items'] = items
        if justificaciones:
            datos['justificaciones'] = justificaciones
        if self.nombre_campo('sin_avance') in post and not items:
            datos['sin_avance'] = True
        return datos, errores

    def persistir(self, datos, config, ctx):
        olvidar(ctx)

    def nivel(self, datos, config, ctx):
        datos = datos or {}
        return 3 if datos.get('items') or datos.get('sin_avance') else 1

    def contexto(self, datos, config, ctx):
        med = medicion(ctx)
        base = {'etiqueta': config.get('label', self.nombre), 'prefijo': self.slug, 'med': med}
        if med is None:
            return base
        datos = datos or {}
        escritos = {int(k): v for k, v in (datos.get('items') or {}).items()}
        semana = {k: v for k, texto in escritos.items() if (v := _decimal(texto)) is not None}
        filas = servicios.filas_avance(med, semana=semana)
        justificaciones = datos.get('justificaciones') or {}
        for f in filas:
            f['entrada'] = escritos.get(f['id'], '')
            if f['semana'] is not None:   # texto con punto decimal y sin ceros sobrantes para el <input>
                f['entrada'] = format(f['semana'].normalize(), 'f')
            f['justificacion'] = justificaciones.get(str(f['id']), '')
        grupos = list(dict.fromkeys(f['agrupador'] for f in filas if f['agrupador']))
        return {**base, 'filas': filas, 'grupos': grupos, 'sin_avance': bool(datos.get('sin_avance')),
                'curva_svg': grafico.svg_curva(med['curva'], corte=ctx.registro.fecha), 'ind': med['ind'],
                'visitas': cache(ctx, 'visitas', lambda: servicios.fotos_de_campo(ctx.registro))}


class SoloLectura(WidgetBase):
    guarda_datos = False

    def nivel(self, datos, config, ctx):
        return 3


@registrar
class HitosWidget(SoloLectura):
    slug = 'hitos_widget'
    nombre = 'Plazo e hitos'
    plantilla = PLANTILLAS + 'hitos.html'
    icono = 'calendar'

    def contexto(self, datos, config, ctx):
        return {'etiqueta': config.get('label', self.nombre), 'med': medicion(ctx)}


@registrar
class ResumenHallazgosWidget(SoloLectura):
    slug = 'resumen_hallazgos_widget'
    nombre = 'Hallazgos de campo'
    plantilla = PLANTILLAS + 'hallazgos.html'
    icono = 'alert-triangle'

    def contexto(self, datos, config, ctx):
        return {'etiqueta': config.get('label', self.nombre),
                'resumen': cache(ctx, 'hallazgos', lambda: servicios.hallazgos_del_periodo(ctx.registro))}


@registrar
class RecursosSemanaWidget(SoloLectura):
    slug = 'recursos_semana_widget'
    nombre = 'Recursos vistos en campo'
    plantilla = PLANTILLAS + 'recursos.html'
    icono = 'hardhat'

    def contexto(self, datos, config, ctx):
        return {'etiqueta': config.get('label', self.nombre),
                'visitas': cache(ctx, 'visitas', lambda: servicios.fotos_de_campo(ctx.registro))}


@registrar
class FotosCampoWidget(WidgetBase):
    """Elige, entre las fotos de las visitas de campo del período, las que van al informe. POST: `__foto` (ids)."""
    slug = 'fotos_campo_widget'
    nombre = 'Fotos de campo para el anexo'
    plantilla = PLANTILLAS + 'fotos_campo.html'
    icono = 'camera'
    MAXIMO = 40

    def _visitas(self, ctx):
        return cache(ctx, 'visitas', lambda: servicios.fotos_de_campo(ctx.registro))

    def leer(self, post, files, config, ctx=None):
        validas = {str(f.pk) for v in self._visitas(ctx) for f in v['fotos']}
        elegidas = [int(x) for x in _lista(post, self.nombre_campo('foto')) if x in validas]
        errores = [f'Elige como máximo {self.MAXIMO} fotos.'] if len(elegidas) > self.MAXIMO else []
        return ({'fotos': elegidas} if elegidas else {}), errores

    def nivel(self, datos, config, ctx):
        return 3 if (datos or {}).get('fotos') else 1

    def contexto(self, datos, config, ctx):
        elegidas = set((datos or {}).get('fotos') or [])
        visitas = [v for v in self._visitas(ctx) if v['fotos']]
        return {'etiqueta': config.get('label', self.nombre), 'campo': self.nombre_campo('foto'), 'visitas': visitas,
                'elegidas': elegidas, 'maximo': self.MAXIMO}


class FilasWidget(WidgetBase):
    """Lista de filas respaldadas por un modelo que sigue vivo entre informes.

    POST: `__fila` (una clave por fila editable) y, por clave, `__id_<k>` y los campos; borrar es explícito
    (`__eliminar` = id). En `DatoPaso` no queda nada: todo va a la tabla propia."""

    def _crudas(self, post):
        for k in _lista(post, self.nombre_campo('fila')):
            valor = lambda campo, k=k: str(post.get(self.nombre_campo(f'{campo}_{k}')) or '').strip()   # noqa: E731
            yield {'id': valor('id'), **{c: valor(c) for c in self.CAMPOS}}

    def persistir(self, datos, config, ctx):
        filas, eliminar = datos.pop('filas', []), datos.pop('eliminar', [])
        existentes = {o.pk: o for o in self.objetos(ctx)}
        for pk in eliminar:
            existentes[pk].delete()
        for f in filas:
            pk, valores = f.pop('id'), self.valores(f)
            if pk is None:
                self.modelo.objects.create(base=servicios.proyecto_habilitado(ctx.registro), **valores)
            elif any(getattr(existentes[pk], c) != v for c, v in valores.items()):
                for c, v in valores.items():
                    setattr(existentes[pk], c, v)
                existentes[pk].save()
        olvidar(ctx)

    def objetos(self, ctx):
        """Los que existían a la fecha de corte del informe."""
        pg = cache(ctx, 'pg', lambda: servicios.proyecto_habilitado(ctx.registro))
        if pg is None:
            return []
        return list(self.modelo.objects.filter(base=pg, **{f'{self.CAMPO_FECHA}__lte': ctx.registro.fecha}))

    def nivel(self, datos, config, ctx):
        return 3 if self.objetos(ctx) else 1

    def vacio(self, datos):
        return True

    def _filas_form(self, datos, ctx):
        """Filas para pintar: lo escrito si hubo errores; si no, lo guardado."""
        existentes = {o.pk: o for o in self.objetos(ctx)}
        datos = datos or {}

        def texto(v):
            if v is None:
                return ''
            if isinstance(v, Decimal):
                return f'{v:.2f}'
            return v.isoformat() if isinstance(v, date) else str(v)

        filas, bloqueadas = [], []
        if 'filas' in datos or 'eliminar' in datos:
            for n, f in enumerate(datos.get('filas', [])):
                filas.append({'k': f'e{n}', 'o': existentes.get(f['id']), **{c: f[c] for c in self.CAMPOS}})
            bloqueadas = [o for o in existentes.values() if self.bloqueado(o, ctx)]
        else:
            for o in existentes.values():
                if self.bloqueado(o, ctx):
                    bloqueadas.append(o)
                else:
                    filas.append({'k': f'g{o.pk}', 'o': o, **{c: texto(getattr(o, c)) for c in self.CAMPOS}})
        return filas, bloqueadas, list(existentes.values())

    def bloqueado(self, objeto, ctx):
        return False


@registrar
class PlanillasWidget(FilasWidget):
    slug = 'planillas_widget'
    nombre = 'Planillas de pago'
    plantilla = PLANTILLAS + 'planillas.html'
    icono = 'file-text'
    modelo = PlanillaPago
    CAMPOS = ('numero', 'monto', 'presentada', 'aprobada', 'pagada')
    CAMPO_FECHA = 'presentada'

    def leer(self, post, files, config, ctx=None):
        existentes = {str(o.pk): o for o in self.objetos(ctx)}
        eliminar = [existentes[x].pk for x in _lista(post, self.nombre_campo('eliminar')) if x in existentes]
        filas, errores = [], []
        for f in self._crudas(post):
            if not any(f[c] for c in ('id', 'numero', 'monto')):
                continue   # fila en blanco
            pk = f.pop('id')
            if pk and pk not in existentes:
                errores.append('Una planilla del formulario ya no existe: vuelve a abrir el capítulo.')
                continue
            filas.append({'id': int(pk) if pk else None, **f})
            nombre = f'Planilla {f["numero"] or len(filas)}'
            monto = _decimal(f['monto'])
            fechas = {c: _fecha(f[c]) for c in ('presentada', 'aprobada', 'pagada')}
            if not f['numero'] or len(f['numero']) > 30:
                errores.append(f'{nombre}: indica su número (hasta 30 caracteres).')
            if monto is None or monto < 0:
                errores.append(f'{nombre}: el monto no es válido.')
            if any(f[c] and fechas[c] is None for c in fechas):
                errores.append(f'{nombre}: hay una fecha no válida.')
            elif fechas['presentada'] is None:
                errores.append(f'{nombre}: indica cuándo se presentó.')
            elif fechas['presentada'] > ctx.registro.fecha:
                errores.append(f'{nombre}: la presentación no puede ser posterior al corte del informe.')
            elif fechas['aprobada'] and fechas['aprobada'] < fechas['presentada']:
                errores.append(f'{nombre}: no puede aprobarse antes de presentarse.')
            elif fechas['pagada'] and (not fechas['aprobada'] or fechas['pagada'] < fechas['aprobada']):
                errores.append(f'{nombre}: para estar pagada necesita una aprobación anterior al pago.')
        datos = {}
        if filas or eliminar:
            datos = {'filas': filas, 'eliminar': eliminar}
        return datos, errores

    def valores(self, f):
        return {'numero': f['numero'], 'monto': _decimal(f['monto']).quantize(Decimal('0.01')),
                'presentada': _fecha(f['presentada']), 'aprobada': _fecha(f['aprobada']), 'pagada': _fecha(f['pagada'])}

    def contexto(self, datos, config, ctx):
        filas, _, todas = self._filas_form(datos, ctx)
        med = medicion(ctx)
        corte = ctx.registro.fecha
        vista = [{'o': o, 'estado': o.estado_al(corte)[0], 'estado_texto': o.estado_al(corte)[1]} for o in todas]
        return {'etiqueta': config.get('label', self.nombre), 'prefijo': self.slug, 'med': med, 'filas': filas,
                'vista': vista, 'fila_nueva': {'k': '__k__', 'o': None, 'numero': '', 'monto': '',
                                               'presentada': corte.isoformat(), 'aprobada': '', 'pagada': ''}}


@registrar
class CambiosWidget(FilasWidget):
    slug = 'cambios_widget'
    nombre = 'Cambios y reclamos'
    plantilla = PLANTILLAS + 'cambios.html'
    icono = 'user-switch'
    modelo = OrdenCambio
    CAMPOS = ('tipo', 'descripcion', 'monto', 'dias', 'fecha_solicitud', 'estado', 'fecha_resolucion')
    CAMPO_FECHA = 'fecha_solicitud'

    def _aprueba(self, ctx):
        return ctx.user is not None and tiene_capacidad(ctx.user, 'reg.gabinete_base.linea_base', ctx.registro.empresa)

    def bloqueado(self, objeto, ctx):
        """Lo ya recogido en la línea base no se toca; lo resuelto solo lo edita quien puede aprobar."""
        return objeto.linea_base_id is not None or (objeto.estado in OrdenCambio.RESUELTOS and not self._aprueba(ctx))

    def leer(self, post, files, config, ctx=None):
        existentes = {str(o.pk): o for o in self.objetos(ctx)}
        eliminar, errores, filas = [], [], []
        for x in _lista(post, self.nombre_campo('eliminar')):
            if x in existentes and not self.bloqueado(existentes[x], ctx):
                eliminar.append(existentes[x].pk)
        for f in self._crudas(post):
            if not any(f[c] for c in ('id', 'descripcion')):
                continue
            pk = f.pop('id')
            if pk and (pk not in existentes or self.bloqueado(existentes[pk], ctx)):
                errores.append('Un cambio del formulario ya no se puede editar: vuelve a abrir el capítulo.')
                continue
            filas.append({'id': int(pk) if pk else None, **f})
            nombre = existentes[pk].codigo if pk else f'Cambio {len(filas)}'
            solicitud, resolucion = _fecha(f['fecha_solicitud']), _fecha(f['fecha_resolucion'])
            if not f['descripcion'] or len(f['descripcion']) > 2000:
                errores.append(f'{nombre}: escribe la descripción (hasta 2000 caracteres).')
            if f['tipo'] not in OrdenCambio.Tipo.values or f['estado'] not in OrdenCambio.Estado.values:
                errores.append(f'{nombre}: tipo o estado no válidos.')
                continue
            if f['monto'] and _decimal(f['monto']) is None:
                errores.append(f'{nombre}: el monto no es válido.')
            if f['dias'] and not (f['dias'].lstrip('+-').isdigit() and abs(int(f['dias'])) <= 3650):
                errores.append(f'{nombre}: los días deben ser un número entero.')
            if solicitud is None:
                errores.append(f'{nombre}: indica la fecha de solicitud.')
            elif solicitud > ctx.registro.fecha:
                errores.append(f'{nombre}: la solicitud no puede ser posterior al corte del informe.')
            if f['estado'] in OrdenCambio.RESUELTOS:
                if not self._aprueba(ctx):
                    errores.append(f'{nombre}: aprobar o rechazar requiere el permiso de línea base.')
                elif resolucion is None or (solicitud and resolucion < solicitud) or resolucion > date.today():
                    errores.append(f'{nombre}: indica la fecha de aprobación o rechazo (entre la solicitud y hoy).')
        return ({'filas': filas, 'eliminar': eliminar} if filas or eliminar else {}), errores

    def valores(self, f):
        resuelto = f['estado'] in OrdenCambio.RESUELTOS
        return {'tipo': f['tipo'], 'descripcion': f['descripcion'], 'estado': f['estado'],
                'monto': (_decimal(f['monto']) or calculo.CERO).quantize(Decimal('0.01')), 'dias': int(f['dias'] or 0),
                'fecha_solicitud': _fecha(f['fecha_solicitud']),
                'fecha_resolucion': _fecha(f['fecha_resolucion']) if resuelto else None}

    def contexto(self, datos, config, ctx):
        filas, bloqueadas, todas = self._filas_form(datos, ctx)
        corte = ctx.registro.fecha
        vista = [{'o': o, 'estado': o.estado_al(corte)} for o in todas]
        pg = cache(ctx, 'pg', lambda: servicios.proyecto_habilitado(ctx.registro))
        aprueba = self._aprueba(ctx)
        estados = [(v, t) for v, t in OrdenCambio.Estado.choices if aprueba or v not in OrdenCambio.RESUELTOS]
        return {'etiqueta': config.get('label', self.nombre), 'prefijo': self.slug, 'filas': filas,
                'bloqueadas': bloqueadas, 'vista': vista, 'tipos': OrdenCambio.Tipo.choices, 'estados': estados,
                'aprueba': aprueba, 'pg': pg,
                'por_aplicar': servicios.cambios_por_aplicar(pg).count() if pg else 0,
                'fila_nueva': {'k': '__k__', 'o': None, 'tipo': 'cambio', 'descripcion': '', 'monto': '', 'dias': '',
                               'fecha_solicitud': corte.isoformat(), 'estado': 'solicitada', 'fecha_resolucion': ''}}
