from datetime import date

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from panel.forms import EstiloMixin, _estilizar
from proyectos import eleccion_servicio
from proyectos.models import Proyecto
from reg_base.alcance import responsables_posibles
from reg_base.habilitacion import solo_proyectos_pmo

from proyectos.estados import FASES, enlazar_fase_y_estado, opciones

from .models import DESCRIPCION_DEFAULT, RegConstruccion


def proyectos_de_obra(empresa):
    """Proyectos donde puede haber obra: todos los activos de la empresa."""
    return Proyecto.objects.de_empresa(empresa).activos().select_related('tipo')


class ActivarConstruccionForm(EstiloMixin, forms.Form):
    proyecto = forms.ModelChoiceField(label='Proyecto', queryset=Proyecto.objects.none())
    fecha = forms.DateField(label='Fecha de la visita', initial=date.today,
                            widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))
    contratista = forms.ModelChoiceField(label='Contratista', queryset=None, required=False)
    user = forms.ModelChoiceField(label='Responsable', queryset=None, required=False)

    def __init__(self, *args, empresa, usuario, puede_elegir_responsable, puede_gestionar_servicios=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.empresa = empresa
        self.fields['proyecto'].label = empresa.termino_proyecto_singular or 'Proyecto'
        self.fields['proyecto'].queryset = solo_proyectos_pmo(usuario, empresa, proyectos_de_obra(empresa))
        self.fields['fecha'].input_formats = ['%Y-%m-%d']
        self.fields['contratista'].queryset = empresa.contratistas.filter(is_deleted=False, activo=True)
        self.fields['contratista'].label_from_instance = lambda c: c.nombre
        if puede_elegir_responsable:
            self.fields['user'].queryset = responsables_posibles(usuario, empresa)
            self.fields['user'].required = True
        else:
            del self.fields['user']
        eleccion_servicio.agregar_campo(self, empresa, url_servicios=puede_gestionar_servicios)
        _estilizar(self)

    def clean(self):
        datos = super().clean()
        eleccion_servicio.resolver(self)
        return datos


class DatosObraForm(EstiloMixin, forms.ModelForm):
    # La fase y el estado de la obra son los del proyecto: se editan aquí pero se guardan en Proyecto.
    fase_obra = forms.ChoiceField(label='Fase de la obra', required=False)
    estado_obra = forms.ChoiceField(label='Estado de la obra')

    class Meta:
        model = RegConstruccion
        fields = ('fecha', 'descripcion', 'revision', 'contratista', 'user')
        widgets = {'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}

    def __init__(self, *args, usuario=None, puede_cambiar_responsable=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['fecha'].input_formats = ['%Y-%m-%d']
        lista = opciones(self.instance.empresa)
        if self.instance.proyecto_id:
            actual = self.instance.proyecto.estado
            self.initial['estado_obra'] = actual
            if actual not in dict(lista):
                lista.append((actual, self.instance.proyecto.get_estado_display()))
        self.fields['estado_obra'].choices = lista
        fases = opciones(self.instance.empresa, FASES)
        if self.instance.proyecto_id and self.instance.proyecto.fase:
            actual = self.instance.proyecto.fase
            self.initial['fase_obra'] = actual
            if actual not in dict(fases):
                fases.append((actual, self.instance.proyecto.fase_info['nombre']))
        self.fields['fase_obra'].choices = [('', '—'), *fases]
        for nombre in ('fase_obra', 'estado_obra'):
            self.fields[nombre].clase_celda = 'sm:col-start-1'     # Estado queda debajo de Fase
        enlazar_fase_y_estado(self.instance.empresa, self['fase_obra'], self['estado_obra'])
        if puede_cambiar_responsable:   # reasignar la visita a otro ITO/Buscador (reg.cambiar_responsable)
            posibles = responsables_posibles(usuario, self.instance.empresa)
            # quien ya es el responsable sigue siendo una opción válida aunque ya no figure entre los posibles
            self.fields['user'].queryset = get_user_model().objects.filter(
                Q(pk__in=posibles.values('pk')) | Q(pk=self.instance.user_id)).order_by('first_name', 'email')
            self.fields['user'].label = 'ITO responsable'
            self.fields['user'].required = True
        else:
            del self.fields['user']
        self.fields['contratista'].queryset = self.instance.empresa.contratistas.filter(is_deleted=False)
        self.fields['contratista'].label_from_instance = lambda c: c.nombre
        self.fields['contratista'].required = False
        self.fields['descripcion'].required = False
        _estilizar(self)

    def save(self, commit=True):
        registro = super().save(commit=commit)
        proyecto, estado = registro.proyecto, self.cleaned_data['estado_obra']
        # Si el envío no trae la fase, se conserva la del proyecto.
        fase = self.cleaned_data['fase_obra'] if self.add_prefix('fase_obra') in self.data else None
        if fase is None and proyecto:
            fase = proyecto.fase
        if commit and proyecto and (proyecto.estado, proyecto.fase) != (estado, fase):
            proyecto.estado, proyecto.fase = estado, fase
            proyecto.save(update_fields=['estado', 'fase', 'actualizado'])
        return registro
