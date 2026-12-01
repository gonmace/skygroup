"""Ayuda de Tareas: quién puede hacer qué en la empresa activa.

Los cargos y la respuesta «¿tú puedes?» salen de las capacidades efectivas (matriz de la empresa y excepciones por
persona). Las reglas que no son capacidades (creador, participante, estado del ticket…) están escritas aquí: si
cambian en `servicios.py` o `views.py`, hay que actualizar también esta ayuda.
El superusuario no se menciona en las ayudas, ni las acciones que son solo suyas.
"""
from cuentas import capacidades
from cuentas.capacidades import tiene_capacidad
from cuentas.participacion import cargos_que_participan

# Cada fila: (acción, capacidades que se exigen TODAS, quién más puede / en qué tickets, condición).
# `propios`: además puede alguien por su relación con el ticket, aunque su cargo no tenga la capacidad.
SECCIONES = (
    ('Ver', (
        dict(accion='Ver todos los tickets de la empresa', caps=('tar.tickets.view_all',),
             propios='Sin este permiso, cada persona ve en las listas los tickets que creó o donde participa.'),
        dict(accion='Ver la columna Entrada', caps=('tar.tickets.view_backlog',), o_caps=('tar.tickets.assign',),
             nota='La ve también todo el que puede asignar tickets.'),
        dict(accion='Ver la columna Suspendido/Cancelado', caps=('tar.tickets.view_waiting',)),
        dict(accion='Ver el Seguimiento de los chats', caps=('tar.chat.view_all',)),
        dict(accion='Ver el Resumen con las métricas', caps=('tar.dashboard.view',)),
    )),
    ('Crear y trabajar', (
        dict(accion='Crear tickets', caps=('tar.tickets.create',)),
        dict(accion='Dividir y derivar tickets', caps=('tar.tickets.create',), nota='Sobre los tickets que puede ver.'),
        dict(accion='Editar un ticket', caps=('tar.tickets.edit_any',)),
        dict(accion='Asignar personas', caps=('tar.tickets.assign',), nota='Al crear o editar el ticket.'),
        dict(accion='Mover su propio subticket en el tablero', caps=('tar.tickets.move',),
             nota='No se puede mientras el ticket está suspendido.'),
        dict(accion='Mover el subticket de otra persona', caps=('tar.tickets.move', 'tar.tickets.assign')),
        dict(accion='Concluir su subticket desde el detalle', caps=None,
             propios='Quien esté asignado como ejecutor.', nota='No se puede mientras el ticket está suspendido.'),
        dict(accion='Escribir en el chat', caps=('tar.chat.write',), nota='En los tickets que puede abrir.'),
        dict(accion='Editar o borrar un mensaje', caps=('tar.tickets.edit_any',),
             propios='Su autor.', nota='Solo el último mensaje del ticket.'),
    )),
    ('Aprobar y cerrar', (
        dict(accion='Aprobar o rechazar una conclusión', caps=('tar.tickets.close',),
             nota='Para rechazar hay que indicar el motivo.'),
        dict(accion='Suspender, cancelar o reactivar', caps=('tar.tickets.close',)),
    )),
    ('Archivar', (
        dict(accion='Archivar un ticket', caps=('tar.tickets.edit_any',),
             propios='Quien lo creó o participa en él.', nota='Solo si está Concluido o Suspendido/Cancelado.'),
        dict(accion='Desarchivar un ticket', caps=('tar.tickets.unarchive',), nota='De los tickets que puede ver.'),
    )),
    ('Configurar', (
        dict(accion='Gestionar tipos de actividad', caps=('tar.etiquetas.manage',)),
    )),
)


def secciones(user, empresa):
    """[(título, filas)] con los cargos que tienen cada permiso, si el administrador de sistema lo tiene sin ser
    miembro, y lo que puede quien consulta: 'si', 'propios' (según su relación con el ticket) o 'no'."""
    cargos = cargos_que_participan(empresa, 'tar')
    de_cargo = {c.pk: capacidades._conjunto_rol(c) for c in cargos}
    registro = capacidades.todas()

    resultado = []
    for titulo, definiciones in SECCIONES:
        filas = []
        for d in definiciones:
            caps = d['caps']
            # `caps` se exigen todas; `o_caps` es una segunda vía que da el mismo acceso.
            vias = [v for v in (caps, d.get('o_caps')) if v]
            if any(all(tiene_capacidad(user, c, empresa) for c in v) for v in vias):
                tu = 'si'
            elif d.get('propios'):
                tu = 'propios'
            else:
                tu = 'no'
            filas.append({
                **d, 'tu': tu,
                'cargos': [c for c in cargos if any(set(v) <= de_cargo[c.pk] for v in vias)],
                # Lo que recibe un administrador de sistema sin cargo (ver `capacidades_de`).
                'admin': bool(caps) and all(registro[c].solo_empresa or registro[c].admin_lectura for c in caps),
            })
        resultado.append((titulo, filas))
    return resultado
