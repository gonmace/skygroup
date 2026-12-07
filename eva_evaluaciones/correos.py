"""Invitaciones y recordatorios a los evaluadores (enlace personal, sin cuenta)."""
import logging

from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.utils import timezone

from cuentas.correos import _remitente
from empresas.tenancy import empresa_url

from .models import Evaluador

log = logging.getLogger(__name__)


def enlace(evaluador):
    return empresa_url(evaluador.ronda.empresa, 'eva_evaluaciones:publica', evaluador.token)


def enviar(evaluador, recordatorio=False):
    """Envía la invitación (o el recordatorio) y anota la fecha. Devuelve True si salió."""
    ronda = evaluador.ronda
    pendientes = evaluador.asignaciones.filter(evaluado__excluido=False, completada_en__isnull=True).count()
    total = evaluador.asignaciones.filter(evaluado__excluido=False).count()
    contexto = {'evaluador': evaluador, 'ronda': ronda, 'empresa': ronda.empresa, 'enlace': enlace(evaluador),
                'recordatorio': recordatorio, 'pendientes': pendientes, 'total': total}
    asunto = ' '.join(render_to_string('eva_evaluaciones/email/invitacion_asunto.txt', contexto).split())
    cuerpo = render_to_string('eva_evaluaciones/email/invitacion.txt', contexto)
    try:
        EmailMessage(asunto, cuerpo, _remitente(ronda.empresa), [evaluador.email]).send()
    except Exception:
        log.exception('No se pudo enviar la invitación de evaluación a %s', evaluador.email)
        return False
    campo = 'recordado_en' if recordatorio else 'invitado_en'
    Evaluador.objects.filter(pk=evaluador.pk).update(**{campo: timezone.now()})
    return True
