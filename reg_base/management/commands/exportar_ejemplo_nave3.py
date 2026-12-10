"""Regenera `reg_base/datos_ejemplo/nave3/` desde un proyecto existente (imágenes recomprimidas al mínimo legible).

    python manage.py exportar_ejemplo_nave3 [--proyecto 342]
"""
from django.core.management.base import BaseCommand

from reg_base import ejemplo_nave3


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument('--proyecto', type=int, default=342, help='Id del proyecto a exportar (por defecto 342).')

    def handle(self, *args, proyecto, **opts):
        ejemplo_nave3.exportar(proyecto, salida=self.stdout.write)
        self.stdout.write(self.style.SUCCESS('Exportado.'))
