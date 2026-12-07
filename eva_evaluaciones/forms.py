import re

from django import forms
from django.core.validators import validate_email

from .models import Criterio, Ronda

_INPUT = 'input input-bordered w-full'


class RondaForm(forms.ModelForm):
    class Meta:
        model = Ronda
        fields = ['nombre', 'desde', 'hasta', 'vence', 'mensaje']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': _INPUT}),
            'desde': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}, format='%Y-%m-%d'),
            'hasta': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}, format='%Y-%m-%d'),
            'vence': forms.DateInput(attrs={'class': _INPUT, 'type': 'date'}, format='%Y-%m-%d'),
            'mensaje': forms.Textarea(attrs={'class': 'textarea textarea-bordered w-full', 'rows': 3}),
        }

    def clean(self):
        datos = super().clean()
        desde, hasta, vence = datos.get('desde'), datos.get('hasta'), datos.get('vence')
        if desde and hasta and hasta < desde:
            self.add_error('hasta', 'La fecha final no puede ser anterior a la inicial.')
        if vence and desde and vence < desde:
            self.add_error('vence', 'El plazo no puede ser anterior al inicio del período.')
        return datos


class EvaluadoresForm(forms.Form):
    """Solo los correos: uno por línea, o separados por comas, punto y coma o espacios (se pueden pegar desde Outlook,
    «Nombre <correo>»). El nombre y el cargo los completa, si quiere, el propio evaluador al entrar."""
    lineas = forms.CharField(
        label='Evaluadores', widget=forms.Textarea(attrs={'class': 'textarea textarea-bordered w-full font-mono text-sm',
                                                          'rows': 4, 'data-sin-dictado': True,
                                                          'placeholder': 'jperez@embol.com\nmrojas@embol.com'}),
        help_text='Solo los correos: uno por línea o separados por comas. Puede pegarlos tal como vienen de Outlook.')

    def clean_lineas(self):
        texto = self.cleaned_data['lineas']
        correos, errores = [], []
        for pieza in re.split(r'[\s,;]+', re.sub(r'"[^"]*"', ' ', texto)):
            pieza = pieza.strip('<>()[]\'"')
            if '@' not in pieza:
                continue                                   # nombres y otras palabras que vengan pegadas: se ignoran
            try:
                validate_email(pieza)
            except forms.ValidationError:
                errores.append(f'«{pieza}» no es un correo válido.')
                continue
            if pieza.lower() not in correos:
                correos.append(pieza.lower())
        if errores:
            raise forms.ValidationError(errores)
        if not correos:
            raise forms.ValidationError('Escriba al menos un correo.')
        return [{'email': c} for c in correos]


class DatosEvaluadorForm(forms.Form):
    """Lo que el evaluador escribe al entrar: sus iniciales (obligatorias, antes de empezar) y, si quiere, su cargo."""
    nombre = forms.CharField(label='Sus iniciales', max_length=10, required=True,
                             error_messages={'required': 'Escriba sus iniciales para empezar.'},
                             widget=forms.TextInput(attrs={'class': _INPUT + ' uppercase placeholder:normal-case', 'autocomplete': 'off',
                                                           'placeholder': 'Ej.: JP', 'maxlength': 10}))
    cargo = forms.CharField(label='Cargo o área', max_length=120, required=False,
                            widget=forms.TextInput(attrs={'class': _INPUT, 'autocomplete': 'organization-title'}))

    def clean_nombre(self):
        iniciales = ''.join(self.cleaned_data['nombre'].split()).upper()   # «j p» → «JP»
        if not any(c.isalpha() for c in iniciales):
            raise forms.ValidationError('Escriba sus iniciales con letras (por ejemplo, JP).')
        return iniciales


class CriterioForm(forms.ModelForm):
    class Meta:
        model = Criterio
        fields = ['texto', 'ayuda', 'aplica_a', 'requerido']
        widgets = {
            'texto': forms.TextInput(attrs={'class': _INPUT}),
            'ayuda': forms.TextInput(attrs={'class': _INPUT}),
            'aplica_a': forms.TextInput(attrs={'class': _INPUT}),
        }
        labels = {'texto': 'Pregunta', 'ayuda': 'Texto de ayuda', 'requerido': 'Obligatoria'}
