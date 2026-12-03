"""Ayudas de pruebas."""
from cuentas.models import RolPermiso
from cuentas.roles import RolBase

GESTION = ('cuentas.usuarios.manage', 'cuentas.roles.manage', 'empresas.marca.manage')


def permitir_gestion(*empresas):
    """De partida el Coordinador no gestiona usuarios, cargos ni marca; las pruebas de esas pantallas se los conceden a su
    cargo, como haría el superusuario en Permisos generales."""
    for empresa in empresas:
        for rol in empresa.roles.filter(rol_base=RolBase.COORDINADOR):
            for capacidad in GESTION:
                RolPermiso.objects.update_or_create(rol_empresa=rol, capacidad=capacidad, defaults={'habilitado': True})


def permitir_config_jornadas(*empresas):
    """La Configuración de Asistencia es solo del superusuario; las pruebas de esas pantallas la conceden al cargo
    Coordinador para ejercitarlas."""
    for empresa in empresas:
        for rol in empresa.roles.filter(rol_base=RolBase.COORDINADOR):
            for capacidad in ('jor.config.manage', 'jor.etiquetas.manage'):
                RolPermiso.objects.update_or_create(rol_empresa=rol, capacidad=capacidad, defaults={'habilitado': True})


def permitir_reportes_jornadas(*empresas):
    """Ningún Rol trae de partida los reportes de Asistencia (reporte, estadísticas, certificado); las pruebas de esas
    pantallas los conceden al cargo Coordinador. Las de ámbito empresa siguen sin llegar al Coordinador acotado."""
    for empresa in empresas:
        for rol in empresa.roles.filter(rol_base=RolBase.COORDINADOR):
            for capacidad in ('jor.reportes.ver', 'jor.stats.view', 'jor.certificado.generar'):
                RolPermiso.objects.update_or_create(rol_empresa=rol, capacidad=capacidad, defaults={'habilitado': True})


def permitir_gestion_asistencia(*empresas):
    """De partida el Coordinador no ve las jornadas del personal ni gestiona ausencias o excepciones; las pruebas de esas
    pantallas se lo conceden a su cargo, como haría el superusuario en Asistencia → Permisos. El Coordinador acotado a un
    contratista sigue sin recibirlas (son de ámbito empresa)."""
    for empresa in empresas:
        for rol in empresa.roles.filter(rol_base=RolBase.COORDINADOR):
            for capacidad in ('jor.equipo.ver', 'jor.ausencias.gestionar', 'jor.excepciones.gestionar'):
                RolPermiso.objects.update_or_create(rol_empresa=rol, capacidad=capacidad, defaults={'habilitado': True})
