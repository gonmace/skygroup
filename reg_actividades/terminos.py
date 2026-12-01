"""Cómo se llama el documento de un registro y su acción de cierre («Concluir visita», «Emitir Reporte»…).
Lo define cada Plantilla; si lo deja en blanco, vale el predeterminado de su tipo de registro. Son listas cerradas
para que la concordancia (el/la, emitido/emitida) salga bien."""

ACCIONES = {'concluir': ('Concluir', 'conclui'), 'emitir': ('Emitir', 'emiti')}   # (verbo, raíz)
DOCUMENTOS = {'visita': True, 'reporte': False, 'informe': False, 'registro': False}   # True = femenino

PREDETERMINADOS = {
    'txtss': ('concluir', 'registro'),
    'construccion': ('emitir', 'reporte'),
    'construccion-base': ('emitir', 'reporte'),
    'gabinete-base': ('emitir', 'informe'),
}


class Terminos:
    def __init__(self, accion, documento):
        self.verbo, raiz = ACCIONES[accion]
        femenino = DOCUMENTOS[documento]
        self.doc = documento
        self.Doc = documento.capitalize()
        o = 'a' if femenino else 'o'
        self.hecho = f'{raiz}d{o}'                          # concluida / emitido
        self.Hecho = self.hecho.capitalize()
        self.reabierto, self.eliminado = f'reabiert{o}', f'eliminad{o}'
        self.el, self.un, self.este = ('la', 'una', 'esta') if femenino else ('el', 'un', 'este')
        self.El, self.Un = self.el.capitalize(), self.un.capitalize()
        self.lo = 'la' if femenino else 'lo'                 # «reabrirla» / «reabrirlo»

    # Textos de la franja de acciones (reg_base/_acciones.html).
    @property
    def titulo_accion(self):
        return f'{self.verbo} {self.Doc}'

    @property
    def titulo_hecho(self):
        return f'{self.Doc} {self.hecho}'

    @property
    def ayuda(self):
        return f'Al {self.verbo.lower()} queda de solo lectura.'

    @property
    def confirmar_accion(self):
        return f'¿{self.verbo} {self.el} {self.doc}? Quedará de solo lectura.'

    @property
    def confirmar_reabrir(self):
        return f'¿Reabrir {self.el} {self.doc} {self.hecho}? Volverá a ser editable.'

    @property
    def confirmar_eliminar(self):
        return f'¿Eliminar {self.este} {self.doc}?'


def terminos(registro, clave):
    from .servicios import plantilla_de
    plantilla = plantilla_de(registro, clave)
    accion, documento = PREDETERMINADOS.get(clave, ('concluir', 'registro'))
    if plantilla is not None:
        accion, documento = plantilla.accion_cierre or accion, plantilla.documento or documento
    return Terminos(accion, documento)
