"""PDF del reporte ejecutivo (WeasyPrint): láminas apaisadas 16:9, una por sección del modelo."""
from pathlib import Path

from django.template.loader import render_to_string

CSS = Path(__file__).with_name('ejecutivo.css')


def html(c):
    return render_to_string('reg_ejecutivo/pdf/ejecutivo.html', {'c': c})


def pdf(c):
    """Bytes del PDF."""
    from weasyprint import CSS as Css, HTML
    return HTML(string=html(c)).write_pdf(stylesheets=[Css(filename=str(CSS))])
