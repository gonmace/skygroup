"""Widgets de los pasos de «Construcción (base)»: hallazgos de la visita y seguimiento de los anteriores."""
from datetime import date

from reg_actividades.widgets import registrar
from reg_actividades.widgets.base import WidgetBase

from . import servicios
from .models import Hallazgo, SeguimientoHallazgo

Resultado = SeguimientoHallazgo.Resultado


@registrar
class HallazgosWidget(WidgetBase):
    """Hallazgos levantados en ESTA visita, escritos en el propio paso como una lista (una fila por hallazgo). Cada
    fila es una entidad `Hallazgo` (código, fotos y seguimiento); en el paso solo se guarda «sin hallazgos».

    POST: `__fila` (una clave por fila) y, por clave, `__id_<k>` (vacío = nuevo), `__descripcion_<k>`, `__tipo_<k>`,
    `__severidad_<k>` y `__plazo_<k>`. Borrar es EXPLÍCITO (`__eliminar` = id): un hallazgo que no venga en el
    formulario (p. ej. agregado desde otro equipo) no se toca."""
    slug = 'hallazgos_widget'
    nombre = 'Observaciones'
    plantilla = 'reg_construccion_base/widgets/hallazgos.html'
    icono = 'alert-triangle'
    CAMPO = 'sin_hallazgos'
    opcional_por_defecto = True   # el paso de observaciones nunca bloquea la emisión: no declarar nada es válido
    MAX_DESCRIPCION = 2000

    def leer(self, post, files, config, ctx=None):
        def lista(que):
            nombre = self.nombre_campo(que)
            return post.getlist(nombre) if hasattr(post, 'getlist') else list(post.get(nombre) or [])

        def valor(que, k):
            return str(post.get(self.nombre_campo(f'{que}_{k}')) or '').strip()

        existentes = {str(h.pk): h for h in self._hallazgos(ctx)} if ctx is not None else {}
        filas, eliminar, errores = [], [], []
        for pk in lista('eliminar'):
            h = existentes.get(pk)
            if h is None:
                continue
            if h.seguimientos.exists():
                errores.append(f'{h.codigo}: ya tiene seguimientos en otras visitas y no se puede eliminar.')
            else:
                eliminar.append(h.pk)
        for k in lista('fila'):
            pk, texto, plazo = valor('id', k), valor('descripcion', k), valor('plazo', k)
            if not (pk or texto or plazo):
                continue   # fila en blanco: se descarta
            h = existentes.get(pk)
            n = h.codigo if h else f'Observación {len(filas) + 1}'
            fila = {'id': h.pk if h else None, 'descripcion': texto, 'plazo': plazo,
                    'tipo': valor('tipo', k) or Hallazgo.Tipo.CALIDAD.value,
                    'severidad': valor('severidad', k) or Hallazgo.Severidad.MAYOR.value}
            filas.append(fila)
            if pk and h is None:
                errores.append('Una observación del formulario ya no existe: vuelve a abrir el paso.')
            if not texto:
                errores.append(f'{n}: escribe la descripción o quítalo de la lista.')
            elif len(texto) > self.MAX_DESCRIPCION:
                errores.append(f'{n}: la descripción supera los {self.MAX_DESCRIPCION} caracteres.')
            if fila['tipo'] not in Hallazgo.Tipo.values or fila['severidad'] not in Hallazgo.Severidad.values:
                errores.append(f'{n}: tipo o severidad no válidos.')
            if plazo:
                try:
                    date.fromisoformat(plazo)
                except ValueError:
                    errores.append(f'{n}: la fecha del plazo no es válida.')
        quedan = bool(filas) or any(pk not in eliminar for pk in (h.pk for h in existentes.values()))
        # Solo se guarda cuando está marcado: un `False` guardado contaría como dato (ver `_lleno`) y pintaría la visita.
        datos = {self.CAMPO: True} if self.nombre_campo(self.CAMPO) in post and not quedan else {}
        if filas or eliminar:
            datos.update(filas=filas, eliminar=eliminar)
        return datos, errores

    def persistir(self, datos, config, ctx):
        # `filas` y `eliminar` van a la tabla de hallazgos: se sacan de `datos` para que no queden en el paso.
        filas, eliminar = datos.pop('filas', []), datos.pop('eliminar', [])
        visita = ctx.registro
        existentes = {h.pk: h for h in self._hallazgos(ctx)}
        for pk in eliminar:
            existentes[pk].is_deleted = True
            existentes[pk].save(update_fields=['is_deleted', 'actualizado'])
        for f in filas:
            campos = {'descripcion': f['descripcion'], 'tipo': f['tipo'], 'severidad': f['severidad'],
                      'plazo': date.fromisoformat(f['plazo']) if f['plazo'] else None}
            if f['id'] is None:
                Hallazgo.objects.create(empresa_id=visita.empresa_id, proyecto=visita.proyecto, visita=visita,
                                        creado_por=ctx.user, **campos)
                continue
            h = existentes[f['id']]
            if any(getattr(h, c) != v for c, v in campos.items()):
                for c, v in campos.items():
                    setattr(h, c, v)
                h.save(update_fields=[*campos, 'actualizado'])

    def _hallazgos(self, ctx):
        return ctx.registro.hallazgos.filter(is_deleted=False).order_by('numero') if getattr(ctx.registro, 'pk', None) else []

    def nivel(self, datos, config, ctx):
        if (datos or {}).get(self.CAMPO):
            return 3
        if ctx is None or not self._hallazgos(ctx).exists():
            return 1
        # Con hallazgos, el paso lleva al menos una imagen en su botón «Imágenes» (etapa = nombre del paso).
        return 3 if self._hay_imagen(ctx) else 2

    def conteo(self, datos, config, ctx):
        return self._hallazgos(ctx).count() if ctx is not None and getattr(ctx.registro, 'pk', None) else 0

    def _hay_imagen(self, ctx):
        return ctx.registro.fotos.filter(etapa=ctx.paso.nombre).exists()

    def html_pdf(self, pw, datos, ctx, archivo):
        from html import escape
        hallazgos = list(self._hallazgos(ctx))
        etiqueta = escape(pw.config.get('label') or self.nombre)
        if not hallazgos:
            return f'<h3>{etiqueta}</h3><p>Sin observaciones en esta visita.</p>' if (datos or {}).get(self.CAMPO) else ''
        filas = ''.join(
            f'<tr><td>{h.codigo}</td><td>{h.get_tipo_display()}</td>'
            f'<td>{h.get_severidad_display()}</td><td>{escape(h.descripcion)}</td>'
            f'<td>{h.plazo.strftime("%d/%m/%Y") if h.plazo else ""}</td></tr>'
            for h in hallazgos)
        return (f'<h3>{etiqueta}</h3><table width="100%"><tr><th>Cód.</th><th>Tipo</th><th>Severidad</th>'
                f'<th>Descripción</th><th>Plazo</th></tr>{filas}</table>')

    def contexto(self, datos, config, ctx):
        hallazgos = {h.pk: h for h in self._hallazgos(ctx)}
        datos = datos or {}

        def fila(k, h=None, **v):
            return {'k': k, 'h': h, 'descripcion': '', 'plazo': '', 'tipo': Hallazgo.Tipo.CALIDAD.value,
                    'severidad': Hallazgo.Severidad.MAYOR.value, 'bloqueado': bool(h and h.seguimientos.exists()), **v}

        if 'filas' in datos or 'eliminar' in datos:   # hubo errores: se repinta lo que la persona escribió
            filas = [fila(f'e{i}', hallazgos.get(f['id']), **{c: f[c] for c in ('descripcion', 'plazo', 'tipo', 'severidad')})
                     for i, f in enumerate(datos.get('filas', []))]
        else:
            filas = [fila(f'h{h.pk}', h, descripcion=h.descripcion, tipo=h.tipo, severidad=h.severidad,
                          plazo=h.plazo.isoformat() if h.plazo else '') for h in hallazgos.values()]
        return {'falta_imagen': bool(hallazgos) and not self._hay_imagen(ctx), 'etapa_imagenes': ctx.paso.nombre,
                'campo': self.nombre_campo(self.CAMPO), 'sin_hallazgos': bool(datos.get(self.CAMPO)),
                'hallazgos': list(hallazgos.values()), 'total': len(hallazgos),
                'filas': filas or [fila('v0')], 'fila_nueva': fila('__k__'), 'eliminados': datos.get('eliminar', []),
                'prefijo': self.slug, 'tipos': Hallazgo.Tipo.choices, 'severidades': Hallazgo.Severidad.choices,
                'etiqueta': config.get('label', self.nombre)}


@registrar
class SeguimientoWidget(WidgetBase):
    """Verificación de los hallazgos abiertos de visitas anteriores. Es el único camino para cerrarlos. Si no hay
    hallazgos pendientes el widget queda completo solo."""
    slug = 'seguimiento_widget'
    nombre = 'Verificación de observaciones previas'
    plantilla = 'reg_construccion_base/widgets/seguimiento.html'
    icono = 'check-square'

    def _campo(self, que, pk):
        return self.nombre_campo(f'{que}_{pk}')

    def leer(self, post, files, config, ctx=None):
        items, errores = [], []
        validos = {r.value for r in Resultado}
        for h in servicios.pendientes_de_seguimiento(ctx.registro):
            estado = (post.get(self._campo('estado', h.pk)) or '').strip()
            comentario = (post.get(self._campo('comentario', h.pk)) or '').strip()[:1000]
            if not estado:
                continue   # sin verificar todavía
            if estado not in validos:
                errores.append(f'{h.codigo}: resultado inválido.')
                continue
            items.append({'hallazgo': h.pk, 'estado': estado, 'comentario': comentario})
        return {'items': items}, errores

    def persistir(self, datos, config, ctx):
        visita = ctx.registro
        pendientes = {h.pk: h for h in servicios.pendientes_de_seguimiento(visita)}
        elegidos = []
        for it in datos.get('items', []):
            h = pendientes.get(it['hallazgo'])
            if h is None:
                continue
            servicios.registrar_seguimiento(visita, h, it['estado'], it['comentario'])
            elegidos.append(h.pk)
        servicios.quitar_seguimientos_salvo(visita, elegidos)

    def es_opcional(self, config, ctx):
        """Sin observaciones previas abiertas no hay nada que verificar: el paso es opcional (gris)."""
        return not servicios.pendientes_de_seguimiento(ctx.registro).exists()

    def nivel(self, datos, config, ctx):
        pendientes = list(servicios.pendientes_de_seguimiento(ctx.registro).values_list('pk', flat=True))
        if not pendientes:
            return 1
        hechos = {i['hallazgo'] for i in (datos or {}).get('items', [])}
        n = len(hechos & set(pendientes))
        # Con observaciones previas por verificar el paso va en amarillo hasta verificarlas todas (nunca en rojo).
        return 2 if n < len(pendientes) else 3

    def vacio(self, datos):
        return not (datos or {}).get('items')

    def html_pdf(self, pw, datos, ctx, archivo):
        from html import escape
        seguimientos = list(ctx.registro.seguimientos.select_related('hallazgo').order_by('hallazgo__numero'))
        if not seguimientos:
            return ''
        filas = ''.join(f'<tr><td>{s.hallazgo.codigo}</td><td>{escape(s.hallazgo.descripcion)}</td>'
                        f'<td>{s.get_estado_display()}</td><td>{escape(s.comentario)}</td></tr>' for s in seguimientos)
        return (f'<h3>{escape(pw.config.get("label") or self.nombre)}</h3><table width="100%"><tr><th>Cód.</th>'
                f'<th>Observación</th><th>Resultado</th><th>Comentario</th></tr>{filas}</table>')

    def contexto(self, datos, config, ctx):
        previos = {i['hallazgo']: i for i in (datos or {}).get('items', [])}
        filas = []
        for h in servicios.pendientes_de_seguimiento(ctx.registro):
            it = previos.get(h.pk, {})
            filas.append({'h': h, 'estado': it.get('estado', ''), 'comentario': it.get('comentario', ''),
                          'campo_estado': self._campo('estado', h.pk), 'campo_comentario': self._campo('comentario', h.pk),
                          'etapa': f'seguimiento-{h.pk}'})
        return {'filas': filas, 'resultados': Resultado.choices, 'etiqueta': config.get('label', self.nombre)}
