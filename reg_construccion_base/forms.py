from datetime import date

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from panel.forms import EstiloMixin, _estilizar
from proyectos import eleccion_servicio
from proyectos.models import Proyecto
from reg_base import habilitacion
from reg_base.alcance import responsables_posibles

from .models import Hallazgo, RegConstruccionBase

FECHA = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')


def _contratistas(campo, empresa):
    campo.queryset = empresa.contratistas.filter(is_deleted=False, activo=True)
    campo.label_from_instance = str   # «Nombre (CÓDIGO)»
    campo.required = False


class NuevaVisitaForm(EstiloMixin, forms.Form):
    proyecto = forms.ModelChoiceField(label='Proyecto', queryset=Proyecto.objects.none())
    fecha = forms.DateField(label='Fecha de la visita', initial=date.today, widget=FECHA)
    # Ni el supervisor ni el contratista se eligen aquí: salen del servicio (Reportes → Proyectos): el equipo
    # (`habilitacion.responsable_para`) y el contratista de su contrato.

    def __init__(self, *args, empresa, usuario, puede_gestionar_servicios=False, solo_equipo=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['proyecto'].label = empresa.termino_proyecto_singular or 'Proyecto'
        # Solo los proyectos con algún servicio habilitado para Supervisión Campo (Reportes → Proyectos); el
        # supervisor sin `reg.activar` (`solo_equipo`), solo los servicios en cuyo equipo es supervisor.
        libres = (habilitacion.servicios_supervisados(usuario, empresa, 'campo') if solo_equipo
                  else habilitacion.servicios_habilitados(empresa, 'campo'))
        self.fields['proyecto'].queryset = (Proyecto.objects.filter(pk__in=libres.values('proyecto_id'))
                                            .select_related('tipo').order_by('codigo', 'nombre'))
        self.fields['fecha'].input_formats = ['%Y-%m-%d']
        eleccion_servicio.agregar_campo(self, empresa, libres,
                                        url_servicios='reg_base:proyecto' if puede_gestionar_servicios else False)
        _estilizar(self)

    def clean(self):
        datos = super().clean()
        eleccion_servicio.resolver(self)
        if datos.get('proyecto') and not datos.get('servicio') and not self.errors:
            self.add_error('proyecto', 'No tiene servicios habilitados para Supervisión Campo.')
        return datos


class DatosVisitaForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = RegConstruccionBase
        fields = ('fecha', 'contratista', 'user')
        widgets = {'fecha': FECHA}

    def __init__(self, *args, usuario=None, puede_cambiar_responsable=False, **kwargs):
        super().__init__(*args, **kwargs)
        empresa = self.instance.empresa
        self.fields['fecha'].input_formats = ['%Y-%m-%d']
        if self.instance.servicio_id:
            del self.fields['contratista']   # es el del contrato del servicio (Reportes → Proyectos)
        else:
            _contratistas(self.fields['contratista'], empresa)
        if puede_cambiar_responsable:
            posibles = responsables_posibles(usuario, empresa)
            supervisores, _ = habilitacion.equipo(self.instance.servicio) if self.instance.servicio_id else ([], [])
            if supervisores:   # con equipo fijado en Reportes → Proyectos, solo sus supervisores
                posibles = posibles.filter(pk__in=[m.user_id for m in supervisores])
            self.fields['user'].queryset = get_user_model().objects.filter(
                Q(pk__in=posibles.values('pk')) | Q(pk=self.instance.user_id)).order_by('first_name', 'email')
            self.fields['user'].label = 'Supervisor'
            self.fields['user'].required = True
        else:
            del self.fields['user']
        _estilizar(self)


class HallazgoForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = Hallazgo
        fields = ('descripcion', 'tipo', 'severidad', 'plazo')
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 4}), 'plazo': FECHA}

    def __init__(self, *args, empresa, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['plazo'].input_formats = ['%Y-%m-%d']
        _estilizar(self)
