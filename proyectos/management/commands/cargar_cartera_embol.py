"""Carga la planilla oficial «Lista de Proyectos» de EMBOL. La planilla manda sobre lo que haya en el sistema.

    python manage.py cargar_cartera_embol emb RUTA.xlsx             # simulación: muestra y revierte
    python manage.py cargar_cartera_embol emb RUTA.xlsx --aplicar

Alcance: las filas de la hoja «Base de datos» (actualiza las equivalentes y crea las demás) más las filas de los
resúmenes que corresponden a un proyecto ya existente (solo se actualizan). No borra nada. Las equivalencias sin
confirmar quedan como están. Las equivalencias son de esta carga (revisadas a mano el 2026-11-25). Idempotente.
"""
from collections import Counter
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import load_workbook

from empresas.models import Empresa
from proyectos.campos import activar
from proyectos.models import Proyecto, TipoProyecto

# N° de «Base de datos» → nombre que el proyecto tenía en el sistema.
EQUIVALENTES = {
    1: 'Aducción de Agua – Pozo #6 (ex Hilandería)', 3: 'Nueva Línea K-168',
    9: 'Incremento de Capacidad OW – Líneas K140 y C380', 29: 'Pozo Profundo PPA09',
    30: 'Pavimento Rígido Av. Elías Meneses', 31: 'Módulo de Tesorería / Liquidación Praxair',
    32: 'Módulo de Servicios (Piñami 1)', 33: 'Obras Playa Este Piñami 2',
    36: 'Tratamiento de Efluentes + PEM', 39: 'Línea de Soplado PI-51 – Sopladora REF-PET',
    40: 'Montaje de Tanques de Jarabe Simple – Fase 2', 45: 'Sistema CIP – Fase 3',
    53: 'Sistema de pre-encalado de la planta de agua (Fase 1)',
    55: 'Checkmat Fase 2 – Unidad de Inspección de Botellas (K-108)',
    58: 'Subestación Eléctrica 5.5 MVA (Fases I y II)', 67: 'Bodegas de Sacaba y KM 10',
    89: 'Perforación de Pozo Profundo PPA-08', 91: 'Cerramiento del Predio El Paso y Sede del Complejo Deportivo',
}
# N° sin confirmar: posiblemente ya está dentro de un proyecto del sistema. No se crea ni se cambia nada.
PENDIENTES = {56: 'Ampliación de pisos Piñami 1: podría estar en el proyecto del túnel de pallets (TSPP).'}
# (regional, nombre en el resumen) → nombre en el sistema. La PTAR queda fuera hasta confirmarla.
RESUMEN = {
    ('SCZ', 'CD SUR'): 'CD Sur', ('CBB', 'Taller Central Electromecanico'): 'Taller Electromecánico',
    ('LPZ', 'Montaje de compresor 7 bar'): 'Montaje de Compresor de Aire 7 Bar',
    ('SCZ', 'Rehabilitación de pisos en Picking predio PI06'): 'Rehabilitación de Pisos en Picking (PI06)',
    ('CBB', 'Reposicion Pisos Piñami 3'): 'Reposición de Pisos Piñami 3',
    ('SCZ', 'Remodelación de oficinas OFCOM'): 'Remodelación de Oficinas OFCOM y Oficina Central',
}
# Nombre en «Base de datos» → nombre de la misma fila en los resúmenes.
ALIAS_RESUMEN = {'Módulo de Servicios Fase I': 'Módulo de Servicios'}
REGIONALES = {'CBB', 'LPZ', 'NAL', 'PTS', 'SCR', 'SCZ', 'TJA'}
ESTADO = {'EN CURSO': Proyecto.Estado.EN_CURSO, 'STAND BY': Proyecto.Estado.STAND_BY,   # se muestra como «Postergado»
          'SIN INICIAR': Proyecto.Estado.SIN_INICIAR}


def texto(v):
    return ' '.join(str(v if v is not None else '').split())


def clave(v):
    return texto(v).casefold()


def leer(ruta):
    try:
        wb = load_workbook(ruta, data_only=True)
        base_ws, resumen_ws = wb['Base de datos '], wb['Resumen (2)']
    except (OSError, KeyError) as exc:
        raise CommandError(f'No se pudo leer la planilla: {exc}')
    base = []
    for r in base_ws.iter_rows(min_row=2, values_only=True):
        if not isinstance(r[0], (int, float)) or not texto(r[8]):   # filas vacías o de relleno
            continue
        codigo = texto(r[2])
        base.append(dict(num=int(r[0]), gestion=r[1], codigo='' if codigo.endswith('___') else codigo,
                         tipo_inversion=texto(r[3]), region=texto(r[4]), tipo=texto(r[5]), solicitante=texto(r[6]),   # columna «Área» de la planilla
                         nombre=texto(r[8]), estatus=texto(r[9]).upper(), cuenta=texto(r[7])))
    montos, region = {}, None
    for r in resumen_ws.iter_rows(min_row=6, values_only=True):
        nombre = texto(r[0])
        if nombre in REGIONALES:
            region = nombre
        elif nombre and nombre != 'Total general':
            bp = Decimal(str(r[1])).quantize(Decimal('0.01')) if isinstance(r[1], (int, float)) else None
            montos[(region, clave(nombre))] = (nombre, bp)
    return base, montos


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument('slug')
        parser.add_argument('planilla')
        parser.add_argument('--aplicar', action='store_true', help='guarda los cambios (sin esto solo se muestran)')

    def handle(self, *args, slug, planilla, aplicar, **opts):
        try:
            self.empresa = Empresa.objects.get(slug=slug)
        except Empresa.DoesNotExist:
            raise CommandError(f'No existe la empresa «{slug}».')
        base, montos = leer(planilla)
        self.n = Counter()
        with transaction.atomic():
            self.cargar(base, montos)
            activar(self.empresa, {'codigo', 'tipo', 'ciudad', 'gestion', 'tipo_inversion', 'solicitante',
                                   'cuenta', 'presupuesto'})   # los campos que trae la planilla quedan en uso
            if not aplicar:
                transaction.set_rollback(True)
        for k, v in self.n.items():
            self.stdout.write(f'  {k}: {v}')
        self.stdout.write(self.style.SUCCESS('Cambios guardados.') if aplicar else
                          self.style.WARNING('Simulación: no se guardó nada. Usa --aplicar para guardar.'))

    def activos(self):
        return Proyecto.objects.de_empresa(self.empresa).activos()

    def uno(self, **filtro):
        halladas = list(self.activos().filter(**filtro)[:2])
        if len(halladas) > 1:
            raise CommandError(f'Hay más de un proyecto con {filtro}; no se cambió nada.')
        return halladas[0] if halladas else None

    def buscar(self, nombre, region, codigo=''):
        """El proyecto ya cargado: por código; si no, por nombre oficial y regional (o sin regional aún)."""
        p = self.uno(codigo__iexact=codigo) if codigo else None
        return p or self.uno(nombre=nombre, ciudad=region)

    def guardar(self, p, datos, etiqueta):
        if p is None:
            Proyecto.objects.create(empresa=self.empresa, **datos)
            self.n['creados'] += 1
            return
        cambios = [k for k, v in datos.items() if getattr(p, k) != v]
        if not cambios:
            self.n['sin cambios'] += 1
            return
        if 'nombre' in cambios:
            self.stdout.write(f'  [{etiqueta}] «{p.nombre}» → «{datos["nombre"]}»')
        if 'estado' in cambios:
            self.stdout.write(f'  [{etiqueta}] estado: {p.get_estado_display()} → {Proyecto.Estado(datos["estado"]).label}')
        for k in cambios:
            setattr(p, k, datos[k])
        p.save(update_fields=cambios + ['actualizado'])
        self.n['actualizados'] += 1

    def cargar(self, base, montos):
        usados = set()
        for f in base:
            k = (f['region'], clave(ALIAS_RESUMEN.get(f['nombre'], f['nombre'])))
            usados.add(k)
            if f['num'] in PENDIENTES:
                self.stdout.write(self.style.WARNING(f'  [N° {f["num"]}] sin confirmar, no se toca: {PENDIENTES[f["num"]]}'))
                self.n['pendientes de confirmar'] += 1
                continue
            p = self.buscar(f['nombre'], f['region'], f['codigo'])
            if p is None and f['num'] in EQUIVALENTES:
                p = self.uno(nombre=EQUIVALENTES[f['num']])
                if p is None:
                    raise CommandError(f'N° {f["num"]}: no se encontró «{EQUIVALENTES[f["num"]]}»; no se cambió nada.')
            if f['estatus'] not in ESTADO:
                raise CommandError(f'N° {f["num"]}: estatus «{f["estatus"]}» desconocido.')
            datos = {c: f[c] for c in ('nombre', 'gestion', 'tipo_inversion', 'solicitante')}
            datos['ciudad'] = f['region']   # la regional de la planilla va en «Ciudad/Sede/Localidad»
            if f['cuenta']:
                datos['cuenta'] = f['cuenta']
            if f['codigo']:
                datos['codigo'] = f['codigo']
            datos['estado'] = ESTADO[f['estatus']]   # la fase no viene en la planilla: no se toca
            if k in montos:
                datos['presupuesto'] = montos[k][1]
            if f['tipo']:
                datos['tipo'] = (TipoProyecto.objects.filter(empresa=self.empresa, nombre__iexact=f['tipo']).first()
                                 or TipoProyecto.objects.create(empresa=self.empresa, nombre=f['tipo']))
            self.guardar(p, datos, f'N° {f["num"]}')
        for (region, en_resumen), anterior in RESUMEN.items():
            k = (region, clave(en_resumen))
            if k not in montos or k in usados:
                raise CommandError(f'Resumen: no se encontró la fila «{en_resumen}» ({region}).')
            nombre, bp = montos[k]
            p = self.buscar(nombre, region) or self.uno(nombre=anterior)
            if p is None:
                raise CommandError(f'Resumen: no se encontró «{anterior}»; no se cambió nada.')
            datos = {'nombre': nombre, 'ciudad': region}
            if bp is not None:
                datos['presupuesto'] = bp
            self.guardar(p, datos, 'resumen')
