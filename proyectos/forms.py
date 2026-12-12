from django import forms
from django.forms import inlineformset_factory
from django.utils import timezone

from panel.forms import EstiloMixin
from panel.widgets import MontoField

from .campos import campos_de
from .estados import FASES, clave_inicial, enlazar_fase_y_estado, opciones
from .models import Proyecto, ProyectoUbicacion, ServicioProyecto, TipoProyecto


class ProyectoForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = Proyecto
        fields = ('nombre', 'codigo', 'codigo_operador', 'tipo', 'fase', 'estado', 'fecha_estado',
                  'region', 'comuna', 'ciudad', 'gestion', 'tipo_inversion', 'solicitante',
                  'cuenta', 'presupuesto', 'descripcion')
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 3}),
                   'fecha_estado': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}
        field_classes = {'presupuesto': MontoField}

    def __init__(self, *args, empresa, es_superusuario=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.empresa = empresa
        self.instance.empresa = empresa
        self.fields['tipo'].queryset = empresa.tipos_proyecto.all()
        self.fields['tipo'].required = False
        lista = opciones(empresa)
        if self.instance.pk and self.instance.estado not in dict(lista):   # un estado que ya no está en la lista
            lista.append((self.instance.estado, self.instance.get_estado_display()))
        elif not self.instance.pk:
            self.initial['estado'] = clave_inicial(empresa)
        self.fields['estado'] = forms.ChoiceField(label='Estado', choices=lista)
        fases = opciones(empresa, FASES)
        if self.instance.pk and self.instance.fase and self.instance.fase not in dict(fases):
            fases.append((self.instance.fase, self.instance.fase_info['nombre']))
        self.fields['fase'] = forms.ChoiceField(label='Fase', choices=[('', '—'), *fases], required=False)
        for nombre in ('estado', 'fase'):
            self.fields[nombre].widget.attrs['class'] = 'select select-bordered w-full'
            self.fields[nombre].clase_celda = 'sm:col-start-1'     # Estado queda debajo de Fase
        enlazar_fase_y_estado(empresa, self['fase'], self['estado'])
        if es_superusuario:   # los demás no la ven en el formulario: se anota sola al cambiar el estado
            fecha = self.fields['fecha_estado']
            fecha.clase_celda = 'sm:col-start-1'
            fecha.help_text = 'Se pone sola al cambiar el estado. Puedes corregirla.'
            hoy = timezone.localdate().isoformat()
            fecha.widget.attrs['max'] = hoy
            self.fields['estado'].widget.attrs.update({'data-fecha-estado': 'fecha_estado', 'data-hoy': hoy})
        else:
            del self.fields['fecha_estado']
        for clave, campo in campos_de(empresa).items():
            if campo['usar']:
                self.fields[clave].label = campo['nombre']
            else:
                del self.fields[clave]      # fuera del formulario: el dato guardado no se toca

    def clean_fecha_estado(self):
        fecha = self.cleaned_data['fecha_estado']
        if fecha and fecha > timezone.localdate():
            raise forms.ValidationError('La fecha del estado no puede ser futura.')
        return fecha

    def clean_codigo(self):
        codigo = self.cleaned_data['codigo'].strip()
        if not codigo:
            return codigo
        repetidos = Proyecto.objects.filter(empresa=self.empresa, is_deleted=False, codigo__iexact=codigo)
        if self.instance.pk:
            repetidos = repetidos.exclude(pk=self.instance.pk)
        if repetidos.exists():
            raise forms.ValidationError('Ya existe un registro con ese código.')
        return codigo


class UbicacionForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = ProyectoUbicacion
        fields = ('etiqueta', 'lat', 'lon')


UbicacionFormSet = inlineformset_factory(
    Proyecto, ProyectoUbicacion, form=UbicacionForm, extra=1, can_delete=True,
)


class TipoProyectoForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = TipoProyecto
        fields = ('nombre', 'descripcion')

    def __init__(self, *args, empresa, **kwargs):
        super().__init__(*args, **kwargs)
        self.empresa = empresa
        self.instance.empresa = empresa

    def clean_nombre(self):
        nombre = self.cleaned_data['nombre'].strip()
        repetidos = self.empresa.tipos_proyecto.filter(nombre__iexact=nombre)
        if self.instance.pk:
            repetidos = repetidos.exclude(pk=self.instance.pk)
        if repetidos.exists():
            raise forms.ValidationError('Ya existe un tipo con ese nombre.')
        return nombre


class ServicioForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = ServicioProyecto
        fields = ('nombre', 'contratista', 'con_contrato', 'numero_oc')

    def __init__(self, *args, proyecto, **kwargs):
        super().__init__(*args, **kwargs)
        self.proyecto = proyecto
        self.instance.proyecto, self.instance.empresa_id = proyecto, proyecto.empresa_id
        campo = self.fields['contratista']
        campo.queryset = proyecto.empresa.contratistas.filter(is_deleted=False, activo=True)
        campo.label_from_instance = lambda c: c.nombre
        if not self.instance.pk:
            self.initial.setdefault('nombre', ServicioProyecto.nombre_libre(proyecto))

    def clean_numero_oc(self):
        return ' '.join((self.cleaned_data.get('numero_oc') or '').split())

    def clean_nombre(self):
        nombre = ' '.join(self.cleaned_data['nombre'].split())
        repetidos = self.proyecto.servicios.filter(nombre__iexact=nombre)
        if self.instance.pk:
            repetidos = repetidos.exclude(pk=self.instance.pk)
        if repetidos.exists():
            raise forms.ValidationError('Este proyecto ya tiene un servicio con ese nombre.')
        return nombre

    def save(self, commit=True):
        servicio = super().save(commit)
        if commit and 'contratista' in self.changed_data:
            # La línea base de Supervisión Gabinete usa el contratista del servicio (no se elige allí).
            from django.apps import apps
            try:
                ProyectoGabinete = apps.get_model('reg_gabinete_base', 'ProyectoGabinete')
            except LookupError:
                return servicio
            ProyectoGabinete.objects.filter(servicio=servicio).update(contratista=servicio.contratista)
        return servicio
