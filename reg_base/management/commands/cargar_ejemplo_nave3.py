"""Crea el proyecto de ejemplo «Ampliación de planta de envasado – Nave 3» en una empresa (ver reg_base/ejemplo_nave3.py).

    python manage.py cargar_ejemplo_nave3 emb [--usuario correo] [--dry-run]
"""
from django.core.management.base import BaseCommand, CommandError

from reg_base import ejemplo_nave3


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument('empresa', help='Slug de la empresa donde se crea.')
        parser.add_argument('--usuario', help='Correo de quien figura como autor si una persona del ejemplo no existe.')
        parser.add_argument('--dry-run', action='store_true', help='Ejecuta todo y revierte, sin escribir archivos.')

    def handle(self, *args, empresa, usuario, dry_run, **opts):
        try:
            proyecto = ejemplo_nave3.cargar(empresa, usuario=usuario, dry_run=dry_run, salida=self.stdout.write)
        except ValueError as exc:
            raise CommandError(str(exc))
        self.stdout.write(self.style.SUCCESS('[dry-run, revertido]' if dry_run else f'Listo: «{proyecto.nombre}» creado.'))
