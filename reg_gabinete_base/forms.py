from datetime import date

from django import forms
from django.db.models import Exists, OuterRef, Q

from panel.forms import EstiloMixin, _estilizar
from proyectos import eleccion_servicio
from proyectos.models import Proyecto, ServicioProyecto
from reg_base.alcance import responsables_posibles

from .models import ProyectoGabinete

FECHA = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
DIAS = ((0, 'Lunes'), (1, 'Martes'), (2, 'Miércoles'), (3, 'Jueves'), (4, 'Viernes'), (5, 'Sábado'), (6, 'Domingo'))


class ValoresForm(forms.ModelForm):
    """Los valores del contrato que hacen falta para medir (el contrato en sí no se carga). Sin `instance` guardada
    incluye el proyecto a habilitar y su servicio (con uno solo no se pregunta; sin ninguno se crea «Servicio 1»)."""

    proyecto = forms.ModelChoiceField(label='Proyecto', queryset=Proyecto.objects.none())

    class Meta:
        model = ProyectoGabinete
        fields = ('presupuesto', 'moneda', 'fecha_inicio', 'plazo_dias', 'contratista')
        widgets = {'fecha_inicio': FECHA}

    def __init__(self, *args, empresa, puede_gestionar_servicios=False, **kwargs):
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
            libres = ServicioProyecto.objects.filter(empresa=empresa, gabinete__isnull=True).activos()
            # Se ofrecen los proyectos con un servicio sin habilitar y los que aún no tienen servicios.
            activos = ServicioProyecto.objects.filter(proyecto=OuterRef('pk'), activo=True)
            self.fields['proyecto'].queryset = (
                Proyecto.objects.de_empresa(empresa).activos()
                .filter(Q(Exists(libres.filter(proyecto=OuterRef('pk')))) | ~Q(Exists(activos)))
                .order_by('codigo', 'nombre'))
            self.order_fields(['proyecto'])
            eleccion_servicio.agregar_campo(self, empresa, libres, url_servicios=puede_gestionar_servicios)
        _estilizar(self)

    def clean(self):
        datos = super().clean()
        if 'servicio' in self.fields:
            eleccion_servicio.resolver(self)
        return datos

    def save(self, commit=True):
        if not self.instance.pk:
            servicio = eleccion_servicio.servicio_para(self.cleaned_data['proyecto'], self.cleaned_data.get('servicio'))
            self.instance.servicio = servicio
            self.instance.contratista = self.instance.contratista or servicio.contratista
        return super().save(commit)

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
        habilitados = ServicioProyecto.objects.filter(empresa=empresa, gabinete__habilitado_en__isnull=False)
        self.fields['proyecto'].queryset = (Proyecto.objects.de_empresa(empresa).activos()
                                            .filter(Exists(habilitados.filter(proyecto=OuterRef('pk'))))
                                            .order_by('codigo', 'nombre'))
        eleccion_servicio.agregar_campo(self, empresa, habilitados, url_servicios=False)
        if puede_elegir_responsable:
            self.fields['user'].queryset = responsables_posibles(usuario, empresa)
            self.fields['user'].label_from_instance = lambda u: u.get_full_name() or u.email
            self.fields['user'].required = True
        else:
            del self.fields['user']
        _estilizar(self)

    def clean(self):
        datos = super().clean()
        eleccion_servicio.resolver(self)
        if self.cleaned_data.get('proyecto') and not self.cleaned_data.get('servicio') and not self.errors:
            self.add_error('proyecto', 'No tiene servicios habilitados para Supervisión Gabinete.')
        return datos

    def clean_fecha(self):
        if self.cleaned_data['fecha'] > date.today().replace(year=date.today().year + 1):
            raise forms.ValidationError('La fecha de corte está demasiado lejos.')
        return self.cleaned_data['fecha']
