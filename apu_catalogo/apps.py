from django.apps import AppConfig


class ApuCatalogoConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apu_catalogo'
    verbose_name = 'APU · Catálogo'

    def ready(self):
        from cuentas.capacidades import registrar
        from cuentas.roles import RolBase as R

        registrar('apu', {
            'apu.ver': ('Ver el catálogo de insumos, ítems y perfiles de cálculo',
                        {R.COORDINADOR, R.ESPECIALISTA, R.MIEMBRO, R.OBSERVADOR}),
            'apu.catalogo.manage': ('Gestionar insumos, precios e ítems', {R.COORDINADOR, R.ESPECIALISTA, R.MIEMBRO}),
            'apu.perfiles.manage': ('Gestionar los perfiles de cálculo de la empresa', {R.COORDINADOR}, {'empresa': True}),
        })

        from panel.menu import registrar_item
        # Trabajo primero (Nuevo APU y Pendientes, en apu_generador); el Resumen va debajo. Sin título de sección.
        registrar_item('apu', 'Resumen', 'apu_catalogo:inicio', 'calculator', capacidad='apu.ver', orden=18, exacto=True)
        registrar_item('apu', 'APU', 'apu_catalogo:items', 'list', capacidad='apu.ver', orden=30, seccion='Base')
        registrar_item('apu', 'Proyectos', 'apu_catalogo:proyectos', 'folder', capacidad='apu.ver', orden=40, seccion='Base')
        # Catálogo: Insumos y Categorías son pestañas de una sola entrada (`apu_catalogo.views.pestanas_catalogo`).
        registrar_item('apu', 'Catálogo', 'apu_catalogo:insumos', 'tag', capacidad='apu.ver', orden=45, seccion='Catálogo',
                       activo_en=('apu_catalogo:categorias',))
        registrar_item('apu', 'Perfiles de cálculo', 'apu_catalogo:perfiles', 'settings', capacidad='apu.ver', orden=50, seccion='Catálogo')
