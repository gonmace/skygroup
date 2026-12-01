from datetime import date

from django import forms

from panel.forms import EstiloMixin, _estilizar
from proyectos.models import Proyecto
from reg_base.alcance import responsables_posibles

from .models import ProyectoGabinete

FECHA = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
DIAS = ((0, 'Lunes'), (1, 'Martes'), (2, 'Miércoles'), (3, 'Jueves'), (4, 'Viernes'), (5, 'Sábado'), (6, 'Domingo'))


class ValoresForm(forms.ModelForm):
    """Los valores del contrato que hacen falta para medir (el contrato en sí no se carga). Sin `instance` guardada
    incluye el proyecto a habilitar."""

    proyecto = forms.ModelChoiceField(label='Proyecto', queryset=Proyecto.objects.none())

    class Meta:
        model = ProyectoGabinete
        fields = ('presupuesto', 'moneda', 'fecha_inicio', 'plazo_dias', 'contratista')
        widgets = {'fecha_inicio': FECHA}

    def __init__(self, *args, empresa, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['fecha_inicio'].input_formats = ['%Y-%m-%d']
        self.fields['presupuesto'].help_text = 'Monto del contrato (no el presupuesto de inversión del proyecto).'
        campo = self.fields['contratista']
        campo.queryset = empresa.contratistas.filter(is_deleted=False, activo=True)
        campo.label_from_instance = lambda c: c.nombre
        if self.instance.pk:
            del self.fields['proyecto']
            if self.instance.habilitado:
                self.fields['fecha_inicio'].disabled = True
        else:
            self.instance.empresa = empresa
            self.fields['proyecto'].label = empresa.termino_proyecto_singular or 'Proyecto'
            self.fields['proyecto'].queryset = (Proyecto.objects.de_empresa(empresa).activos()
                                                .filter(gabinete__isnull=True).order_by('codigo', 'nombre'))
            self.order_fields(['proyecto'])
        _estilizar(self)

    def _post_clean(self):
        if 'proyecto' in self.fields and self.cleaned_data.get('proyecto'):
            self.instance.proyecto = self.cleaned_data['proyecto']
        super()._post_clean()


class NuevoInformeForm(EstiloMixin, forms.Form):
    proyecto = forms.ModelChoiceField(label='Proyecto', queryset=Proyecto.objects.none())
    fecha = forms.DateField(label='Fecha de corte', widget=FECHA, input_formats=['%Y-%m-%d'],
                            help_text='El informe cubre desde el corte anterior hasta este día.')
    user = forms.ModelChoiceField(label='Supervisor', queryset=None, required=False)

    def __init__(self, *args, empresa, usuario, puede_elegir_responsable, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['proyecto'].label = empresa.termino_proyecto_singular or 'Proyecto'
        self.fields['proyecto'].queryset = (Proyecto.objects.de_empresa(empresa).activos()
                                            .filter(gabinete__habilitado_en__isnull=False).order_by('codigo', 'nombre'))
        if puede_elegir_responsable:
            self.fields['user'].queryset = responsables_posibles(usuario, empresa)
            self.fields['user'].label_from_instance = lambda u: u.get_full_name() or u.email
            self.fields['user'].required = True
        else:
            del self.fields['user']
        _estilizar(self)

    def clean_fecha(self):
        if self.cleaned_data['fecha'] > date.today().replace(year=date.today().year + 1):
            raise forms.ValidationError('La fecha de corte está demasiado lejos.')
        return self.cleaned_data['fecha']
