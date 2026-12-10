"""Elimina el proyecto de ejemplo «Nave 3» (SCZ.ED.2801) de una empresa, con todos sus reportes, fotos y datos.

    python manage.py borrar_ejemplo_nave3 emb [--dry-run] [--si]

Sin `--si` pide confirmación. Solo toca el proyecto que cargó `cargar_ejemplo_nave3` (marcado `legacy_source='ejemplo-nave3'`) y los contratistas
de ejemplo que ese comando creó y nadie más usa. Si algo ajeno al ejemplo dependiera del proyecto, se niega a borrar.
"""
from django.core.management.base import BaseCommand, CommandError

from reg_base import ejemplo_nave3


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument('empresa', help='Slug de la empresa de la que se elimina.')
        parser.add_argument('--dry-run', action='store_true', help='Solo cuenta lo que se borraría.')
        parser.add_argument('--si', action='store_true', help='No pedir confirmación.')

    def handle(self, *args, empresa, dry_run, si, **opts):
        try:
            if not (dry_run or si):
                self.stdout.write(f'Se eliminaría de «{empresa}»:')
                if not ejemplo_nave3.borrar(empresa, dry_run=True, salida=self.stdout.write):
                    return
                if input('¿Eliminar? [s/N] ').strip().lower() != 's':
                    raise CommandError('Cancelado.')
            ejemplo_nave3.borrar(empresa, dry_run=dry_run, salida=self.stdout.write)
        except ValueError as exc:
            raise CommandError(str(exc))
        self.stdout.write(self.style.SUCCESS('[dry-run, no se borró nada]' if dry_run else 'Eliminado.'))
