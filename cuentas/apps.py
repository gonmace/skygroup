from django.apps import AppConfig


class CuentasConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'cuentas'
    verbose_name = 'Cuentas'

    def ready(self):
        from . import signals  # noqa: F401
        from .capacidades import registrar
        from .roles import RolBase

        registrar('cuentas', {
            # Usuarios, cargos, alta por dominio y marca no son del Coordinador: administradores de sistema y superusuario.
            'cuentas.usuarios.manage': ('Gestionar miembros de la empresa', set(), {'empresa': True}),
            'cuentas.roles.manage': ('Gestionar roles y permisos de la empresa', set(), {'empresa': True}),
        })
        registrar('empresas', {
            'empresas.marca.manage': ('Editar la marca de la empresa', set(), {'empresa': True}),
            # Ver (todos los Roles y el administrador) y gestionar (Coordinador y administrador) son permisos distintos.
            'empresas.sedes.view': ('Ver las sedes de la empresa', set(RolBase), {'admin_lectura': True}),
            'empresas.contratistas.view': ('Ver los contratistas de la empresa', set(RolBase), {'admin_lectura': True}),
            'empresas.sedes.manage': ('Gestionar las sedes de la empresa', {RolBase.COORDINADOR}, {'empresa': True}),
            'empresas.contratistas.manage': (
                'Gestionar los contratistas de la empresa', {RolBase.COORDINADOR}, {'empresa': True}),
        })
        registrar('proyectos', {
            'proyectos.view': (
                'Ver proyectos',
                set(RolBase),
                {'admin_lectura': True},
            ),
            'proyectos.manage': ('Crear y editar proyectos', {RolBase.COORDINADOR}, {'empresa': True}),
        })
