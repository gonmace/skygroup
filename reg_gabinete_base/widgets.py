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
from .models import Hito, OrdenCambio, PlanillaPago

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
    titulo_propio = True   # el detalle no repite su título ni la marca «opcional»: lo pinta su plantilla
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
                'curva_svg': grafico.svg_curva(med['curva'], corte=ctx.registro.fecha,
                                                    valores={'programado': med['ind']['pct_programado'], 'real': med['ind']['pct_real']}), 'ind': med['ind'],
                'visitas': cache(ctx, 'visitas', lambda: servicios.fotos_de_campo(ctx.registro))}


class SoloLectura(WidgetBase):
    guarda_datos = False

    def nivel(self, datos, config, ctx):
        return 3


@registrar
class EstadoGeneralWidget(WidgetBase):
    """Estado general del proyecto en la semana. Lo fija el supervisor, pero parte del análisis de lo ejecutado: el
    sistema propone el estado (SPI y plazo, `calculo.estado_sugerido`) y la persona lo confirma. Solo puede
    cambiarlo por uno PEOR, justificándolo (`calculo.estados_admitidos`). Sin el avance físico cargado no hay análisis y no se puede fijar.
    POST: `__estado` y `__justificacion`. Datos: {estado, sugerido, justificacion}."""
    slug = 'estado_general_widget'
    nombre = 'Estado general'
    plantilla = PLANTILLAS + 'estado_general.html'
    icono = 'chart'
    OPCIONES = calculo.ESTADOS_GENERALES

    def _sugerido(self, ctx):
        med = medicion(ctx)
        return med['estado_sugerido'][1] if med else None

    def _analisis_listo(self, ctx):
        return cache(ctx, 'avance_cargado', lambda: servicios.avance_cargado(ctx.registro))

    def leer(self, post, files, config, ctx=None):
        if not self._analisis_listo(ctx):
            return {}, []   # sin análisis no hay estado que fijar; el resto del capítulo sí se guarda y el estado queda pendiente
        sugerido = self._sugerido(ctx)
        estado = str(post.get(self.nombre_campo('estado')) or '').strip() or sugerido
        justificacion = ' '.join(str(post.get(self.nombre_campo('justificacion')) or '').split())
        if estado not in self.OPCIONES:
            return {}, ['Elige el estado general: En plazo, Con atraso o Crítico.']
        if estado not in calculo.estados_admitidos(sugerido):
            return {}, [f'El análisis del avance indica «{sugerido}»: el estado no puede ser mejor que ese. '
                        'Si los volúmenes no reflejan lo ejecutado, corrígelos en Avance físico.']
        if estado != sugerido and len(justificacion) < 10:
            return {}, [f'El análisis del avance indica «{sugerido}». Para fijar «{estado}», explica por qué (mínimo 10 caracteres).']
        return {'estado': estado, 'sugerido': sugerido, 'justificacion': justificacion if estado != sugerido else ''}, []

    def nivel(self, datos, config, ctx):
        estado = (datos or {}).get('estado')
        if not estado:
            return 1
        # Guardado mejor que el análisis de hoy (cambiaron los volúmenes): hay que confirmarlo. Lo emitido ya no se revisa.
        sugerido = None if ctx is None or ctx.registro.concluido else self._sugerido(ctx)
        return 2 if sugerido and estado not in calculo.estados_admitidos(sugerido) else 3

    def contexto(self, datos, config, ctx):
        datos = datos or {}
        med = medicion(ctx)
        sugerido = self._sugerido(ctx)
        listo = self._analisis_listo(ctx)
        elegido = calculo.estado_efectivo(datos.get('estado'), sugerido) if listo else datos.get('estado', '')
        return {'etiqueta': config.get('label', self.nombre), 'med': med, 'prefijo': self.slug,
                'opciones': calculo.estados_admitidos(sugerido),
                'sugerido': sugerido, 'listo': listo, 'elegido': elegido, 'justificacion': datos.get('justificacion', ''),
                'cambio_analisis': bool(datos.get('estado') and datos.get('sugerido') and datos['sugerido'] != sugerido),
                'guardado_sugerido': datos.get('sugerido', ''),
                'mejoraba': bool(listo and datos.get('estado') and datos['estado'] not in calculo.estados_admitidos(sugerido)), 'capitulo_avance': 'gb_avance_fisico'}


@registrar
class HitosWidget(WidgetBase):
    """Plazo e hitos. Los hitos de ítems se calculan solos; en los de contrato (sin ítems) el supervisor marca la
    fecha en que se cumplieron. Esa fecha vive en `Hito.cumplido` (no en el informe, como las planillas): cada informe la lee contra su
    corte. POST: `__cumplido_<id del hito>` (fecha o vacío)."""
    slug = 'hitos_widget'
    nombre = 'Plazo e hitos'
    plantilla = PLANTILLAS + 'hitos.html'
    icono = 'calendar'

    def _de_contrato(self, ctx):
        """Hitos de contrato de la línea base vigente al corte, con su fila (para leer y guardar `cumplido`)."""
        med = medicion(ctx)
        if not med:
            return []
        ids = [h['id'] for h in med['hitos'] if h['tipo'] == 'contrato' and h['id']]
        filas = Hito.objects.filter(base=med['pg'], pk__in=ids).in_bulk()
        return [(h, filas[h['id']]) for h in med['hitos'] if h['tipo'] == 'contrato' and h['id'] in filas]

    def editables(self, ctx):
        """Los que este informe puede marcar: sin cumplir, o cumplidos hasta su corte (uno marcado desde un informe
        posterior no se toca aquí)."""
        corte = ctx.registro.fecha
        return [(h, o) for h, o in self._de_contrato(ctx) if o.cumplido is None or o.cumplido <= corte]

    def leer(self, post, files, config, ctx=None):
        corte, cambios, errores = ctx.registro.fecha, {}, []
        for h, o in self.editables(ctx):
            campo = self.nombre_campo(f'cumplido_{o.pk}')
            if campo not in post:
                continue
            texto = str(post.get(campo) or '').strip()
            valor = _fecha(texto) if texto else None
            if texto and valor is None:
                errores.append(f'«{o.nombre}»: la fecha de cumplimiento no es válida.')
            elif valor and valor > corte:
                errores.append(f'«{o.nombre}»: no puede cumplirse después del corte del reporte ({corte:%d/%m/%Y}).')
            elif valor != o.cumplido:
                cambios[o.pk] = valor
        return ({'cumplidos': cambios} if cambios else {}), errores

    def persistir(self, datos, config, ctx):
        for pk, valor in datos.pop('cumplidos', {}).items():   # en `DatoPaso` no queda nada
            Hito.objects.filter(pk=pk).update(cumplido=valor)
        olvidar(ctx)

    def nivel(self, datos, config, ctx):
        return 3

    def vacio(self, datos):
        return True

    def contexto(self, datos, config, ctx):
        editables = {o.pk for _, o in self.editables(ctx)}
        return {'etiqueta': config.get('label', self.nombre), 'med': medicion(ctx), 'editables': editables,
                'prefijo': self.slug}


@registrar
class ResumenHallazgosWidget(SoloLectura):
    slug = 'resumen_hallazgos_widget'
    nombre = 'Observaciones de campo'
    plantilla = PLANTILLAS + 'hallazgos.html'
    icono = 'alert-triangle'

    def nivel(self, datos, config, ctx):
        """Sin observaciones en el período no hay nada que mostrar. Una abierta al corte sin comentario de este reporte deja
        el capítulo con pendientes (las cerradas después del corte ya no se tocan desde aquí); cerrada o comentada, atendida."""
        resumen = cache(ctx, 'hallazgos', lambda: servicios.hallazgos_del_periodo(ctx.registro))
        if not resumen['lista']:
            return 1
        return 2 if any(not h.cerrado_al_corte and h.estado != 'cerrado' and not h.comentario for h in resumen['lista']) else 3

    def contexto(self, datos, config, ctx):
        return {'etiqueta': config.get('label', self.nombre), 'registro_pk': ctx.registro.pk, 'corte': ctx.registro.fecha,
                'puede_cerrar': bool(ctx.puede_escribir and not ctx.registro.concluido),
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


ETAPA_ANEXO = 'gb_anexos'   # etapa (de `reg_fotos.Foto`) de las imágenes propias que se suben al anexo


@registrar
class FotosCampoWidget(WidgetBase):
    """Anexo del reporte: elige, entre las fotos de las visitas de campo del período, las que van al informe, y agrega
    imágenes propias (planos, capturas, documentos…; no exigen fecha ni ubicación y van todas al anexo).
    POST: `__foto` (ids de campo) y `__desc_<id>` (pie de cada imagen propia). Las propias se suben con su propio botón
    (`views.anexo_subir`, AJAX), no con este formulario."""
    slug = 'fotos_campo_widget'
    titulo_propio = True   # el detalle no repite su título ni «opcional»: lo pinta su plantilla en dos secciones
    nombre = 'Anexos'
    plantilla = PLANTILLAS + 'fotos_campo.html'
    icono = 'camera'
    MAXIMO = 40
    MINIMO = 3   # imágenes (de campo elegidas + propias) para dar el anexo por completo

    def _visitas(self, ctx):
        return cache(ctx, 'visitas', lambda: servicios.fotos_de_campo(ctx.registro))

    def propias(self, ctx):
        from django.contrib.contenttypes.models import ContentType
        from reg_fotos.models import Foto
        ct = ContentType.objects.get_for_model(type(ctx.registro))
        return list(Foto.objects.filter(content_type=ct, object_id=ctx.registro.pk, etapa=ETAPA_ANEXO))

    def leer(self, post, files, config, ctx=None):
        validas = {str(f.pk) for v in self._visitas(ctx) for f in v['fotos']}
        elegidas = [int(x) for x in _lista(post, self.nombre_campo('foto')) if x in validas]
        propias = self.propias(ctx)
        errores = [f'Elige como máximo {self.MAXIMO} imágenes de campo.'] if len(elegidas) > self.MAXIMO else []
        pies = {str(f.pk): ' '.join(str(post.get(self.nombre_campo(f'desc_{f.pk}'), f.descripcion) or '').split())[:128]
                for f in propias}
        datos = {}
        if elegidas:
            datos['fotos'] = elegidas
        if pies:
            datos['pies'] = pies   # se guarda en cada Foto (persistir) y no queda en el paso
        return datos, errores

    def persistir(self, datos, config, ctx):
        pies = datos.pop('pies', {})
        for f in self.propias(ctx):
            nuevo = pies.get(str(f.pk))
            if nuevo is not None and nuevo != f.descripcion:
                f.descripcion = nuevo
                f.save(update_fields=['descripcion'])

    def nivel(self, datos, config, ctx):
        total = len((datos or {}).get('fotos') or []) + len(self.propias(ctx))
        return 3 if total >= self.MINIMO else 2 if total else 1

    def contexto(self, datos, config, ctx):
        from django.urls import reverse
        elegidas = set((datos or {}).get('fotos') or [])
        visitas = [v for v in self._visitas(ctx) if v['fotos']]
        pk = ctx.registro.pk
        return {'etiqueta': config.get('label', self.nombre), 'campo': self.nombre_campo('foto'), 'visitas': visitas,
                'elegidas': elegidas, 'maximo': self.MAXIMO, 'minimo': self.MINIMO, 'propias': self.propias(ctx), 'prefijo': self.slug,
                'url_subir': reverse('reg_gabinete_base:anexo_subir', args=[pk]),
                'url_quitar': reverse('reg_gabinete_base:anexo_quitar', args=[pk, 0])}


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
    titulo_propio = True   # el detalle no repite su título ni la marca «opcional»: lo pinta su plantilla
    nombre = 'Planillas de pago'
    plantilla = PLANTILLAS + 'planillas.html'
    icono = 'file-text'
    modelo = PlanillaPago
    CAMPOS = ('tipo', 'numero', 'monto', 'presentada', 'aprobada', 'pagada')
    CAMPO_FECHA = 'presentada'
    TIPOS = PlanillaPago.Tipo.choices

    def leer(self, post, files, config, ctx=None):
        existentes = {str(o.pk): o for o in self.objetos(ctx)}
        eliminar = [existentes[x].pk for x in _lista(post, self.nombre_campo('eliminar')) if x in existentes]
        filas, errores = [], []
        for f in self._crudas(post):
            if not any(f[c] for c in ('id', 'numero', 'monto')):
                continue   # fila en blanco
            f['tipo'] = f['tipo'] or PlanillaPago.Tipo.AVANCE
            pk = f.pop('id')
            if pk and pk not in existentes:
                errores.append('Una planilla del formulario ya no existe: vuelve a abrir el capítulo.')
                continue
            filas.append({'id': int(pk) if pk else None, **f})
            nombre = f'{"Anticipo" if f["tipo"] == PlanillaPago.Tipo.ANTICIPO else "Planilla"} {f["numero"] or len(filas)}'
            if f['tipo'] not in PlanillaPago.Tipo.values:
                errores.append(f'{nombre}: el tipo no es válido.')
            monto = calculo.leer_monto(f['monto'])
            fechas = {c: _fecha(f[c]) for c in ('presentada', 'aprobada', 'pagada')}
            if len(f['numero']) > 30:   # el número es opcional
                errores.append(f'{nombre}: el número admite hasta 30 caracteres.')
            if monto is None or monto < 0:
                errores.append(f'{nombre}: el monto no es válido.')
            if any(f[c] and fechas[c] is None for c in fechas):
                errores.append(f'{nombre}: hay una fecha no válida.')
            elif fechas['presentada'] is None:
                errores.append(f'{nombre}: indica cuándo se presentó.')
            elif fechas['presentada'] > ctx.registro.fecha:
                errores.append(f'{nombre}: la presentación no puede ser posterior al corte del reporte.')
            elif fechas['aprobada'] and fechas['aprobada'] < fechas['presentada']:
                errores.append(f'{nombre}: no puede aprobarse antes de presentarse.')
            elif fechas['pagada'] and (not fechas['aprobada'] or fechas['pagada'] < fechas['aprobada']):
                errores.append(f'{nombre}: para estar pagada necesita una aprobación anterior al pago.')
        datos = {}
        if filas or eliminar:
            datos = {'filas': filas, 'eliminar': eliminar}
        return datos, errores

    def valores(self, f):
        return {'tipo': f['tipo'], 'numero': f['numero'], 'monto': calculo.leer_monto(f['monto']).quantize(Decimal('0.01')),
                'presentada': _fecha(f['presentada']), 'aprobada': _fecha(f['aprobada']), 'pagada': _fecha(f['pagada'])}

    def contexto(self, datos, config, ctx):
        filas, _, todas = self._filas_form(datos, ctx)
        med = medicion(ctx)
        corte = ctx.registro.fecha
        vista = [{'o': o, 'estado': o.estado_al(corte)[0], 'estado_texto': o.estado_al(corte)[1]} for o in todas]
        return {'etiqueta': config.get('label', self.nombre), 'prefijo': self.slug, 'med': med, 'filas': filas,
                'vista': vista, 'tipos': self.TIPOS, 'fila_nueva': {'k': '__k__', 'o': None, 'tipo': PlanillaPago.Tipo.AVANCE, 'numero': '', 'monto': '',
                                               'presentada': corte.isoformat(), 'aprobada': '', 'pagada': ''}}


@registrar
class CambiosWidget(FilasWidget):
    slug = 'cambios_widget'
    nombre = 'Solicitudes de cambio'
    plantilla = PLANTILLAS + 'cambios.html'
    icono = 'user-switch'
    modelo = OrdenCambio
    CAMPOS = ('descripcion', 'dias', 'fecha_solicitud', 'estado', 'fecha_resolucion')
    CAMPOS_ITEM = ('item', 'cod', 'desc', 'und', 'cant', 'pu')   # una lista por campo: la fila i de cada una es un ítem
    CAMPO_FECHA = 'fecha_solicitud'

    def _items_base(self, ctx):
        """Ítems de la versión de la línea base vigente al corte (de donde se eligen los ítems existentes)."""
        pg = cache(ctx, 'pg', lambda: servicios.proyecto_habilitado(ctx.registro))
        version = servicios.version_al(pg, ctx.registro.fecha) if pg else None
        return [{'id': i['id'], 'codigo': i.get('codigo') or '', 'descripcion': i['descripcion'], 'unidad': i['unidad'],
                 'cantidad': i['cantidad'], 'precio_unitario': i['precio_unitario']} for i in (version.datos['items'] if version else [])]

    def _crudas(self, post):
        for k in _lista(post, self.nombre_campo('fila')):
            valor = lambda campo, k=k: str(post.get(self.nombre_campo(f'{campo}_{k}')) or '').strip()   # noqa: E731
            listas = {c: [str(x).strip() for x in _lista(post, self.nombre_campo(f'it_{c}_{k}'))] for c in self.CAMPOS_ITEM}
            n = max((len(v) for v in listas.values()), default=0)
            items = [{c: (listas[c][i] if i < len(listas[c]) else '') for c in self.CAMPOS_ITEM} for i in range(n)]
            yield {'id': valor('id'), **{c: valor(c) for c in self.CAMPOS}, 'comentario': valor('comentario'),
                   'tipos': [t.strip() for t in _lista(post, self.nombre_campo(f'tipo_{k}'))], 'items_crudos': items}

    def _leer_items(self, crudos, base, nombre, errores):
        """Filas de la tabla de ítems ya validadas ([] si no hay). Las filas totalmente vacías se ignoran."""
        por_id = {str(i['id']): i for i in base}
        salida = []
        for n, c in enumerate(crudos, 1):
            if not any(c[x] for x in ('item', 'cod', 'desc', 'und', 'cant', 'pu')):
                continue
            etiqueta = f'{nombre}, ítem {n}'
            accion = 'cantidad' if c['item'] else 'nueva'   # con ítem del contrato = cambia su cantidad; sin ítem = actividad nueva
            existente = por_id.get(c['item']) if c['item'] else None
            if c['item'] and existente is None:
                errores.append(f'{etiqueta}: el ítem elegido ya no está en la línea base vigente.')
                continue
            if existente:
                c['cod'] = c['cod'] or existente['codigo']
                c['desc'] = c['desc'] or existente['descripcion']
                c['und'] = c['und'] or existente['unidad']
                c['pu'] = c['pu'] or existente['precio_unitario']
            cant, pu = _decimal(c['cant']), calculo.leer_monto(c['pu'] or '0')
            if not c['desc'] or len(c['desc']) > 300:
                errores.append(f'{etiqueta}: escribe la descripción (hasta 300 caracteres).')
            elif cant is None or cant == 0 or (accion == 'nueva' and cant < 0):
                errores.append(f'{etiqueta}: la cantidad debe ser un número distinto de cero'
                               f'{" y positivo" if accion == "nueva" else ""}.')
            elif pu is None or pu < 0:
                errores.append(f'{etiqueta}: el precio unitario no es válido.')
            else:
                salida.append({'accion': accion, 'item': int(c['item']) if c['item'] else None, 'codigo': c['cod'][:30],
                               'descripcion': c['desc'], 'unidad': c['und'][:20], 'cantidad': str(cant), 'precio_unitario': format(pu.normalize(), 'f')})
        return salida

    def bloqueado(self, objeto, ctx):
        """Una solicitud es solo seguimiento: nunca se bloquea."""
        return False

    @staticmethod
    def heredado(objeto, ctx):
        """Identificado en un reporte anterior (antes del período de este): en este solo se le cambia el estado."""
        return bool(ctx.registro.periodo_desde and objeto.fecha_solicitud < ctx.registro.periodo_desde)

    def leer(self, post, files, config, ctx=None):
        existentes = {str(o.pk): o for o in self.objetos(ctx)}
        base = self._items_base(ctx)
        eliminar, errores, filas = [], [], []
        for x in _lista(post, self.nombre_campo('eliminar')):
            if x in existentes and not self.bloqueado(existentes[x], ctx) and not self.heredado(existentes[x], ctx):
                eliminar.append(existentes[x].pk)
        for f in self._crudas(post):
            if not any(f[c] for c in ('id', 'descripcion')):
                continue
            pk = f.pop('id')
            if pk and (pk not in existentes or self.bloqueado(existentes[pk], ctx)):
                errores.append('Una solicitud del formulario ya no se puede editar: vuelve a abrir el capítulo.')
                continue
            nombre = existentes[pk].codigo if pk else f'Solicitud {len(filas) + 1}'
            f['historial'] = list(existentes[pk].historial or []) if pk else []
            if pk and self.heredado(existentes[pk], ctx):
                o = existentes[pk]   # de un reporte anterior: se conserva todo y solo se toma el estado (y su fecha de cierre)
                f.pop('items_crudos')
                f.update(descripcion=o.descripcion, tipos=list(o.tipos or []), dias=str(o.dias or ''),
                         fecha_solicitud=o.fecha_solicitud.isoformat(), items=list(o.items or []))
            else:
                f['items'] = self._leer_items(f.pop('items_crudos'), base, nombre, errores)
            filas.append({'id': int(pk) if pk else None, **f})
            solicitud, resolucion = _fecha(f['fecha_solicitud']), _fecha(f['fecha_resolucion'])
            if not f['descripcion'] or len(f['descripcion']) > 2000:
                errores.append(f'{nombre}: escribe la descripción (hasta 2000 caracteres).')
            if not f['tipos'] or any(t not in OrdenCambio.Tipo.values for t in f['tipos']):
                errores.append(f'{nombre}: marca al menos una opción (qué cambia o su impacto).')
                continue
            if f['estado'] not in OrdenCambio.Estado.values:
                errores.append(f'{nombre}: estado no válido.')
                continue
            if pk and f['estado'] != existentes[pk].estado:
                comentario = ' '.join(f['comentario'].split())
                if len(comentario) < 10:
                    errores.append(f'{nombre}: explica por qué cambia el estado (al menos 10 caracteres).')
                else:
                    usuario = ctx.user
                    f['historial'].append({
                        'fecha': date.today().strftime('%d/%m/%Y'), 'reporte': ctx.registro.numero,
                        'de': OrdenCambio.Estado(existentes[pk].estado).label, 'a': OrdenCambio.Estado(f['estado']).label,
                        'comentario': comentario[:500],
                        'por': (usuario.get_full_name() or usuario.get_username()) if usuario else ''})
            if 'plazo' not in f['tipos']:
                f['dias'] = ''   # sin «Impacto en el plazo» no hay días
            elif not f['dias'] or (f['dias'].lstrip('+-').isdigit() and not int(f['dias'])):
                errores.append(f'{nombre}: si marcas «Impacto en el plazo», indica los días (+/−).')
            if f['dias'] and not (f['dias'].lstrip('+-').isdigit() and abs(int(f['dias'])) <= 3650):
                errores.append(f'{nombre}: los días deben ser un número entero.')
            if solicitud is None:
                errores.append(f'{nombre}: indica la fecha de identificación.')
            elif solicitud > ctx.registro.fecha:
                errores.append(f'{nombre}: la fecha de identificación no puede ser posterior al corte del reporte.')
            if f['estado'] in OrdenCambio.RESUELTOS:
                if resolucion is None or (solicitud and resolucion < solicitud) or resolucion > date.today():
                    errores.append(f'{nombre}: indica la fecha de cierre (entre la identificación y hoy).')
        return ({'filas': filas, 'eliminar': eliminar} if filas or eliminar else {}), errores

    def valores(self, f):
        resuelto = f['estado'] in OrdenCambio.RESUELTOS
        return {'tipos': [t for t in OrdenCambio.Tipo.values if t in f['tipos']], 'items': f['items'],
                'descripcion': f['descripcion'], 'estado': f['estado'], 'historial': f['historial'],
                'monto': sum((OrdenCambio.impacto_item(i['accion'], i['cantidad'], i['precio_unitario']) for i in f['items']), calculo.CERO),
                'dias': int(f['dias'] or 0) if 'plazo' in f['tipos'] else 0,
                'fecha_solicitud': _fecha(f['fecha_solicitud']),
                'fecha_resolucion': _fecha(f['fecha_resolucion']) if resuelto else None}

    def _filas_form(self, datos, ctx):
        filas, bloqueadas, todas = super()._filas_form(datos, ctx)
        errores = 'filas' in (datos or {}) or 'eliminar' in (datos or {})
        for fila in filas:
            fila['heredado'] = fila['o'] is not None and self.heredado(fila['o'], ctx)
            if fila['heredado'] or (not errores and fila['o'] is not None):
                fila['tipos'], fila['items'] = fila['o'].tipos, fila['o'].items
            fila['items'] = [{**i, 'monto': OrdenCambio.impacto_item(i['accion'], i['cantidad'], i['precio_unitario'])}
                             for i in fila.get('items') or []]
        return filas, bloqueadas, todas

    def contexto(self, datos, config, ctx):
        filas, bloqueadas, todas = self._filas_form(datos, ctx)
        corte = ctx.registro.fecha
        vista = [{'o': o, 'estado': o.estado_al(corte)} for o in todas]
        pg = cache(ctx, 'pg', lambda: servicios.proyecto_habilitado(ctx.registro))
        estados = OrdenCambio.Estado.choices
        return {'etiqueta': config.get('label', self.nombre), 'prefijo': self.slug, 'filas': filas,
                'bloqueadas': bloqueadas, 'vista': vista, 'tipos': [(v, t, OrdenCambio.AYUDAS[v]) for v, t in OrdenCambio.Tipo.choices if v not in OrdenCambio.IMPACTOS],
                'impactos': [(v, t, OrdenCambio.AYUDAS[v]) for v, t in OrdenCambio.Tipo.choices if v in OrdenCambio.IMPACTOS], 'estados': estados,
                'items_base': self._items_base(ctx),
                'fila_nueva': {'k': '__k__', 'o': None, 'tipos': [], 'items': [], 'descripcion': '', 'dias': '',
                               'fecha_solicitud': corte.isoformat(), 'estado': 'solicitada', 'fecha_resolucion': ''}}
