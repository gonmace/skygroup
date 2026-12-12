from datetime import date

from django import forms
from django.db.models import Exists, OuterRef, Q

from panel.forms import EstiloMixin, _estilizar
from panel.widgets import MontoField
from proyectos import eleccion_servicio
from proyectos.models import Proyecto
from reg_base import habilitacion
from cuentas.capacidades import tiene_capacidad

from . import servicios
from .models import ActualizacionBase, ProyectoGabinete

FECHA = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
DIAS = ((0, 'Lunes'), (1, 'Martes'), (2, 'Miércoles'), (3, 'Jueves'), (4, 'Viernes'), (5, 'Sábado'), (6, 'Domingo'))


class ValoresForm(forms.ModelForm):
    """Los valores del contrato que hacen falta para medir (el contrato en sí no se carga). El contratista no se
    elige: es el del servicio. Sin `instance` guardada ni servicio de entrada incluye el proyecto y su servicio: solo los habilitados para Supervisión Gabinete en Reportes → Proyectos que aún
    no tienen línea base (con uno solo no se pregunta)."""

    proyecto = forms.ModelChoiceField(label='Proyecto', queryset=Proyecto.objects.none())

    class Meta:
        model = ProyectoGabinete
        fields = ('presupuesto', 'moneda', 'fecha_inicio', 'plazo_dias', 'spi_tolerado', 'spi_critico', 'atraso_tolerado_pct')   # el contratista es el del servicio
        widgets = {'fecha_inicio': FECHA}
        field_classes = {'presupuesto': MontoField}

    def __init__(self, *args, empresa, puede_gestionar_servicios=False, libres=None, servicio=None, inicio_bloqueado=False,
                 **kwargs):
        """`servicio`: se entró desde ese servicio (lista de Supervisión Gabinete): proyecto y servicio quedan fijos."""
        super().__init__(*args, **kwargs)
        self.servicio_fijo = servicio
        self.inicio_bloqueado = inicio_bloqueado   # quien no coordina no cambia una orden de proceder ya fijada
        self.fields['fecha_inicio'].input_formats = ['%Y-%m-%d']
        self.fields['fecha_inicio'].label = 'Inicio (orden de proceder)'
        self.fields['presupuesto'].label = 'Monto del contrato'
        self.fields['presupuesto'].help_text = 'No el presupuesto de inversión del proyecto.'
        self.fields['plazo_dias'].label = 'Plazo (días calendario)'
        self.fields['moneda'].widget.attrs.update({'maxlength': '3', 'autocomplete': 'off'})
        if self.instance.pk:
            del self.fields['proyecto']
            if self.instance.habilitado:
                self.fields['fecha_inicio'].disabled = True
            else:
                self._reservar_inicio(self.instance.servicio)
        elif servicio is not None:
            del self.fields['proyecto']
            self.instance.empresa, self.instance.proyecto, self.instance.servicio = empresa, servicio.proyecto, servicio
            if servicio.fecha_inicio:
                if not self.is_bound:
                    self.initial['fecha_inicio'] = servicio.fecha_inicio
                self._reservar_inicio(servicio)
        else:
            self.instance.empresa = empresa
            self.fields['proyecto'].label = empresa.termino_proyecto_singular or 'Proyecto'
            if libres is None:   # quién prepara qué lo decide la vista (`views_base.libres_para`)
                libres = habilitacion.servicios_habilitados(empresa, 'gabinete').filter(gabinete__isnull=True)
            self.fields['proyecto'].queryset = (
                Proyecto.objects.de_empresa(empresa).activos()
                .filter(Exists(libres.filter(proyecto=OuterRef('pk')))).order_by('codigo', 'nombre'))
            self.order_fields(['proyecto'])
            eleccion_servicio.agregar_campo(self, empresa, libres,
                                            url_servicios='reg_base:proyecto' if puede_gestionar_servicios else False)
            sid = str(self.initial.get('servicio') or '')
            if not self.is_bound and sid.isdigit():    # la orden de proceder fijada en Reportes → Proyectos
                servicio = libres.filter(pk=sid).first()
                if servicio and servicio.fecha_inicio:
                    self.initial['fecha_inicio'] = servicio.fecha_inicio
                    self._reservar_inicio(servicio)
        _estilizar(self)

    def _reservar_inicio(self, servicio):
        """La orden de proceder ya fijada solo la corrige el Coordinador, y con reserva: se avisa y se pide confirmar al
        guardar (`static/js/gabinete-valores.js`, que lee `data-original`). Los demás la ven bloqueada."""
        if servicio is None or not servicio.fecha_inicio:
            return
        campo = self.fields['fecha_inicio']
        if self.inicio_bloqueado:
            campo.disabled = True
            campo.help_text = 'Ya está fijada: solo el Coordinador puede cambiarla.'
            self.initial['fecha_inicio'] = servicio.fecha_inicio
            return
        campo.widget.attrs['data-original'] = servicio.fecha_inicio.isoformat()
        self.inicio_fijado = servicio.fecha_inicio   # la plantilla lo resalta en una nota

    def clean(self):
        datos = super().clean()
        if 'servicio' in self.fields:
            eleccion_servicio.resolver(self)
            if datos.get('proyecto') and not datos.get('servicio') and not self.errors:
                self.add_error('proyecto', 'No tiene servicios habilitados para Supervisión Gabinete sin línea base.')
        # Sin servicio de entrada el campo no llega bloqueado: se comprueba con el servicio elegido.
        elegido, fecha = datos.get('servicio'), datos.get('fecha_inicio')
        if self.inicio_bloqueado and elegido and elegido.fecha_inicio and fecha and fecha != elegido.fecha_inicio:
            self.add_error('fecha_inicio', f'La orden de proceder ya está fijada ({elegido.fecha_inicio:%d/%m/%Y}): '
                                           'solo el Coordinador puede cambiarla.')
        tolerado, critico, atraso = (datos.get(k) for k in ('spi_tolerado', 'spi_critico', 'atraso_tolerado_pct'))
        if tolerado is not None and critico is not None and not (0 < critico < tolerado <= 1):
            self.add_error('spi_critico', 'El SPI crítico debe ser menor que el tolerado, y el tolerado no puede pasar de 1,00.')
        if atraso is not None and not (0 <= atraso <= 20):
            self.add_error('atraso_tolerado_pct', 'Va entre 0 y 20 % del plazo.')
        return datos

    def save(self, commit=True):
        if not self.instance.pk:
            servicio = self.servicio_fijo or self.cleaned_data['servicio']
            self.instance.servicio = servicio
        # El contratista no se elige aquí: es el del servicio (Reportes → Proyectos).
        self.instance.contratista = self.instance.servicio.contratista
        pg = super().save(commit)
        servicio = pg.servicio
        if commit and servicio.fecha_inicio != pg.fecha_inicio:   # misma orden de proceder que el servicio
            servicio.fecha_inicio = pg.fecha_inicio
            servicio.save(update_fields=['fecha_inicio'])
        return pg

    def _post_clean(self):
        if self.servicio_fijo is not None:
            self.instance.servicio = self.servicio_fijo
        if 'proyecto' in self.fields and self.cleaned_data.get('proyecto'):
            self.instance.proyecto = self.cleaned_data['proyecto']
        super()._post_clean()


class NuevoInformeForm(EstiloMixin, forms.Form):
    proyecto = forms.ModelChoiceField(label='Proyecto', queryset=Proyecto.objects.none())
    fecha = forms.DateField(label='Fecha de corte', widget=FECHA, input_formats=['%Y-%m-%d'],
                            help_text='Hasta hoy como máximo. El reporte cubre desde el corte anterior hasta este día.')
    # El supervisor no se elige aquí: sale del equipo del servicio (Reportes → Proyectos; `habilitacion.responsable_para`).

    def __init__(self, *args, empresa, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['proyecto'].label = empresa.termino_proyecto_singular or 'Proyecto'
        # Con línea base confirmada y Supervisión Gabinete encendida en Reportes → Proyectos.
        habilitados = habilitacion.servicios_habilitados(empresa, 'gabinete').filter(gabinete__habilitado_en__isnull=False)
        if not (usuario.is_superuser or tiene_capacidad(usuario, 'reg.alcance.todo', empresa)):
            # Quien no ve toda la empresa solo crea reportes de los servicios en cuyo equipo está.
            habilitados = habilitados.filter(pk__in=habilitacion.servicios_del_usuario(usuario, empresa))
        if habilitacion.pmo_acotado(usuario, empresa):   # estar de especialista en otro proyecto no basta
            supervisados = habilitacion.servicios_supervisados(usuario, empresa, 'gabinete').values('pk')
            habilitados = habilitados.filter(Q(pk__in=habilitacion.servicios_pmo(usuario, empresa)) | Q(pk__in=supervisados))
        self.fields['proyecto'].queryset = (Proyecto.objects.de_empresa(empresa).activos()
                                            .filter(Exists(habilitados.filter(proyecto=OuterRef('pk'))))
                                            .order_by('codigo', 'nombre'))
        eleccion_servicio.agregar_campo(self, empresa, habilitados, url_servicios=False)
        _estilizar(self)

    def clean(self):
        datos = super().clean()
        eleccion_servicio.resolver(self)
        if self.cleaned_data.get('proyecto') and not self.cleaned_data.get('servicio') and not self.errors:
            self.add_error('proyecto', 'No tiene servicios habilitados para Supervisión Gabinete.')
        return datos

    def clean_fecha(self):
        if self.cleaned_data['fecha'] > date.today():
            raise forms.ValidationError(f'El corte no puede ser una fecha futura: hoy es {date.today():%d/%m/%Y}.')
        return self.cleaned_data['fecha']


class ActualizacionForm(forms.ModelForm):
    """Abrir la actualización de la línea base de un servicio vigente: el documento que respalda el cambio, el motivo, desde
    cuándo rige y las solicitudes de cambio que atiende. No se guarda con `save()`: la vista usa `servicios.abrir_actualizacion`."""

    class Meta:
        model = ActualizacionBase
        fields = ('documento_tipo', 'documento_otro', 'documento_numero', 'documento_fecha', 'motivo', 'vigente_desde', 'cambios')
        widgets = {'documento_tipo': forms.RadioSelect, 'documento_fecha': FECHA, 'vigente_desde': FECHA,
                   'cambios': forms.CheckboxSelectMultiple}

    def __init__(self, *args, pg, **kwargs):
        super().__init__(*args, **kwargs)
        self.pg = pg
        self.minimo = servicios.fecha_minima_version(pg)
        self.fields['documento_tipo'].choices = ActualizacionBase.Documento.choices
        self.fields['documento_tipo'].initial = ActualizacionBase.Documento.CONTRATO
        self.fields['documento_otro'].label = '¿Qué documento es?'
        self.fields['documento_otro'].help_text = ''
        self.fields['documento_otro'].widget.attrs.update({'placeholder': 'Ej.: Acta de acuerdo, adenda', 'autocomplete': 'off'})
        self.fields['documento_numero'].widget.attrs.update({'placeholder': 'Opcional. Ej.: 02/2026', 'autocomplete': 'off'})
        self.fields['motivo'].label = 'Motivo'
        self.fields['motivo'].widget.attrs.update({'placeholder': 'Ej.: ampliación de plazo y volúmenes adicionales'})
        self.fields['vigente_desde'].label = 'Rige desde'
        self.fields['vigente_desde'].initial = max(date.today(), self.minimo)
        self.fields['vigente_desde'].widget.attrs['min'] = self.minimo.isoformat()
        self.fields['cambios'].queryset = servicios.cambios_disponibles(pg)
        self.fields['cambios'].required = False
        self.fields['cambios'].label_from_instance = lambda c: f'{c.codigo} · {c.tipos_texto}'
        _estilizar(self)

    def clean_documento_fecha(self):
        fecha = self.cleaned_data['documento_fecha']
        if fecha > date.today():
            raise forms.ValidationError('El documento no puede tener fecha futura.')
        return fecha

    def clean_documento_otro(self):
        return ' '.join(self.cleaned_data['documento_otro'].split())

    def clean(self):
        datos = super().clean()
        if datos.get('documento_tipo') == ActualizacionBase.Documento.OTRO:
            if not datos.get('documento_otro') and 'documento_otro' not in self.errors:
                self.add_error('documento_otro', 'Indica qué documento es.')
        else:
            datos['documento_otro'] = ''
        return datos

    def clean_documento_numero(self):
        return ' '.join(self.cleaned_data['documento_numero'].split())

    def clean_vigente_desde(self):
        desde = self.cleaned_data['vigente_desde']
        if desde < self.minimo:
            raise forms.ValidationError(f'Debe regir desde el {self.minimo:%d/%m/%Y}: no cambia lo ya emitido.')
        return desde
