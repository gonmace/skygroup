import shutil
import tempfile
from datetime import date, timedelta
from importlib import import_module
from pathlib import Path

from unittest import mock

from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.http import QueryDict
from django.test import override_settings

from cuentas.roles import RolBase
from cuentas.services import crear_empresa
from reg_actividades import servicios as pasos
from reg_actividades.models import DatoPaso, Paso, PasoAsignado, Plantilla
from reg_actividades.widgets import obtener
from proyectos.models import Proyecto
from reg_base import revisiones, tipos
from reg_base.tests import BaseRegistros, persona
from reg_fotos.models import Foto
from reg_fotos.tests import STORAGES_TEST, exif_con_gps_y_fecha, imagen, subida
from reg_txtss.models import RegTxtss

from . import servicios
from .estandar import PASOS, sembrar_estandar
from .models import CLAVE, Hallazgo, RegConstruccionBase, SeguimientoHallazgo


def post(**campos):
    q = QueryDict(mutable=True)
    for k, v in campos.items():
        q.setlist(k, v) if isinstance(v, list) else q.update({k: v})
    return q


class Base(BaseRegistros):
    def setUp(self):
        super().setUp()
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        ctx = override_settings(MEDIA_ROOT=str(tmp), STORAGES=STORAGES_TEST)
        ctx.enable()
        self.addCleanup(ctx.disable)
        self.v = self.visita_nueva(self.p1)

    def visita_nueva(self, proyecto, fecha=None, user=None):
        return RegConstruccionBase.objects.create(
            empresa=self.a, proyecto=proyecto, user=user or self.ito1, contratista=self.c1, fecha=fecha or date.today())

    def paso(self, nombre, empresa=None):
        return Paso.objects.get(empresa=empresa or self.a, nombre=nombre)

    def hallazgo(self, visita=None, **kw):
        visita = visita or self.v
        datos = dict(empresa=self.a, proyecto=visita.proyecto, visita=visita, descripcion='Fisura de 2 mm en viga V-3',
                     severidad='mayor', plazo=date.today() + timedelta(days=5), creado_por=self.ito1)
        datos.update(kw)
        return Hallazgo.objects.create(**datos)

    def url(self, ruta=''):
        return f'/tekon/reportes/construccion-base/{ruta}'


class TiposHabilitadosTests(Base):
    def test_una_empresa_nueva_tiene_construccion_activa_con_su_plantilla(self):
        self.assertTrue(tipos.esta_habilitado(self.a, CLAVE))
        plantilla = Plantilla.objects.get(empresa=self.a, tipo_registro=CLAVE, activa=True)
        self.assertEqual(plantilla.asignados.count(), len(PASOS))

    def test_los_tipos_viejos_no_se_activan_solos(self):
        nueva = crear_empresa(nombre='Nueva', slug='nueva', modulos=['reg'])
        self.assertEqual([t.clave for t in tipos.habilitados(nueva)], [CLAVE])
        u = persona('n@x.cl', nueva, RolBase.COORDINADOR)
        self.client.force_login(u)
        self.assertEqual(self.client.get('/nueva/reportes/txtss/').status_code, 404)
        self.assertEqual(self.client.get('/nueva/reportes/construccion/').status_code, 404)
        self.assertEqual(self.client.get('/nueva/reportes/construccion-base/').status_code, 200)

    def test_desactivar_oculta_pero_no_borra(self):
        r = RegTxtss.objects.create(empresa=self.a, proyecto=self.p1, user=self.ito1)
        self.client.force_login(self.pmo)
        self.assertContains(self.client.get('/tekon/reportes/'), 'TX/TSS')
        tipos.deshabilitar(self.a, 'txtss')
        self.assertEqual(self.client.get('/tekon/reportes/txtss/').status_code, 404)
        self.assertEqual(self.client.get(f'/tekon/reportes/txtss/{r.pk}/').status_code, 404)
        self.assertNotContains(self.client.get('/tekon/reportes/'), 'TX/TSS Poste')
        self.assertTrue(RegTxtss.objects.filter(pk=r.pk).exists())
        tipos.habilitar(self.a, 'txtss')
        self.assertEqual(self.client.get(f'/tekon/reportes/txtss/{r.pk}/').status_code, 200)

    def test_las_rutas_genericas_tambien_respetan_el_tipo(self):
        r = RegTxtss.objects.create(empresa=self.a, proyecto=self.p1, user=self.ito1)
        tipos.deshabilitar(self.a, 'txtss')
        self.client.force_login(self.ito1)
        self.assertEqual(self.client.get(f'/tekon/reportes/txtss/{r.pk}/pasos/').status_code, 404)
        self.assertEqual(self.client.get(f'/tekon/reportes/txtss/{r.pk}/fotos/general/').status_code, 404)

    def test_pantalla_de_tipos_es_del_superusuario(self):
        url = '/tekon/reportes/config/tipos-de-reporte/'
        self.client.force_login(self.pmo)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.root)
        self.assertContains(self.client.get(url), 'Supervisión Campo')
        fresca = lambda: type(self.a).objects.get(pk=self.a.pk)   # la petición usa su propia instancia de la empresa
        self.client.post(f'{url}txtss/alternar/')
        self.assertFalse(tipos.esta_habilitado(fresca(), 'txtss'))
        self.client.post(f'{url}txtss/alternar/')
        self.assertTrue(tipos.esta_habilitado(fresca(), 'txtss'))

    def test_las_plantillas_solo_ofrecen_tipos_activos(self):
        from reg_actividades.forms import PlantillaForm
        tipos.deshabilitar(self.a, 'txtss')
        claves = [c for c, _ in PlantillaForm(empresa=self.a).fields['tipo_registro'].choices]
        self.assertNotIn('txtss', claves)
        self.assertIn(CLAVE, claves)

    def test_la_migracion_activa_solo_donde_hay_uso(self):
        otra = crear_empresa(nombre='Uso', slug='uso', modulos=['reg'])
        sin_uso = crear_empresa(nombre='Sin', slug='sin', modulos=['reg'])
        persona('uso@x.cl', otra, RolBase.COORDINADOR)
        from proyectos.models import Proyecto, Proyecto
        p = Proyecto.objects.create(empresa=otra, nombre='Sitio de uso', codigo='USO-1')
        RegTxtss.objects.create(empresa=otra, proyecto=p, user=None)
        mig = import_module('reg_base.migrations.0005_activar_tipos_en_uso')
        mig.activar_en_uso(django_apps, None)
        self.assertTrue(tipos.esta_habilitado(type(otra).objects.get(pk=otra.pk), 'txtss'))
        self.assertFalse(tipos.esta_habilitado(type(sin_uso).objects.get(pk=sin_uso.pk), 'txtss'))
        self.assertFalse(tipos.esta_habilitado(type(otra).objects.get(pk=otra.pk), 'construccion'))


class EstandarTests(Base):
    def test_sembrar_es_idempotente(self):
        antes = (Paso.objects.count(), Plantilla.objects.count(), PasoAsignado.objects.count())
        self.assertEqual(sembrar_estandar(self.a), (0, False))
        self.assertEqual((Paso.objects.count(), Plantilla.objects.count(), PasoAsignado.objects.count()), antes)

    def test_restaurar_vuelve_al_estandar_sin_perder_pasos_propios(self):
        paso = self.paso('cb_datos')
        paso.widgets.all().delete()
        propio = Paso.objects.create(empresa=self.a, nombre='mio', titulo='Mío')
        PasoAsignado.objects.create(plantilla=Plantilla.objects.get(empresa=self.a, tipo_registro=CLAVE), paso=propio, orden=99)
        sembrar_estandar(self.a, restaurar=True)
        self.assertEqual(paso.widgets.count(), 2)
        self.assertTrue(Paso.objects.filter(pk=propio.pk).exists())
        self.assertTrue(PasoAsignado.objects.filter(paso=propio).exists())

    def test_cada_empresa_edita_su_copia(self):
        self.paso('cb_datos').widgets.all().delete()
        self.assertEqual(self.paso('cb_datos', self.b).widgets.count(), 2)

    def test_todas_las_configuraciones_son_validas_y_no_se_numera(self):
        for nombre, titulo, _desc, widgets in PASOS:
            self.assertFalse(titulo[0].isdigit(), titulo)
            for slug, config in widgets:
                self.assertEqual(obtener(slug).validar_config(config), [], f'{nombre}/{slug}')

    def test_los_pasos_opcionales_no_cuentan_para_el_color(self):
        self.assertEqual(set(RegConstruccionBase.ETAPAS_OPCIONALES), {'cb_instrucciones'})
        pasos.guardar_paso(self.v, self.paso('cb_instrucciones'), post(lista_texto_widget__entradas='Corregir'), {})
        self.assertEqual(RegConstruccionBase.objects.with_estado().get(pk=self.v.pk).orden_estado, 3)   # sigue «vacía»


class WidgetsTests(Base):
    def test_tabla_lee_filas_y_descarta_las_vacias(self):
        w = obtener('tabla_widget')
        cfg = {'columnas': 'actividad | text | Actividad | | *\nestado | select | Estado | A,B | *\navance | number | Avance'}
        datos, errs = w.leer(post(tabla_widget__actividad=['Excavar', '', 'Armar'], tabla_widget__estado=['A', '', 'B'],
                                  tabla_widget__avance=['10,5', '', '']), {}, cfg)
        self.assertEqual(errs, [])
        self.assertEqual(datos['filas'], [{'actividad': 'Excavar', 'estado': 'A', 'avance': 10.5},
                                          {'actividad': 'Armar', 'estado': 'B'}])

    def test_tabla_valida_obligatorios_numeros_y_opciones(self):
        w = obtener('tabla_widget')
        cfg = {'columnas': 'actividad | text | Actividad | | *\nestado | select | Estado | A,B\navance | number | Avance'}
        _, errs = w.leer(post(tabla_widget__actividad=['', 'x'], tabla_widget__estado=['A', 'Z'],
                              tabla_widget__avance=['', 'mucho']), {}, cfg)
        self.assertEqual(len(errs), 3)
        self.assertTrue(any('obligatorio' in e for e in errs))

    def test_tabla_nivel_y_config(self):
        w = obtener('tabla_widget')
        cfg = {'columnas': 'a | text | A', 'min_filas': 2}
        self.assertEqual(w.nivel({}, cfg, None), 1)
        self.assertEqual(w.nivel({'filas': [{'a': 'x'}]}, cfg, None), 2)
        self.assertEqual(w.nivel({'filas': [{'a': 'x'}, {'a': 'y'}]}, cfg, None), 3)
        self.assertTrue(w.validar_config({'columnas': 'a | toggle | A'}))
        self.assertTrue(w.validar_config({}))

    def test_formulario_acepta_hora(self):
        w = obtener('form_dinamico_widget')
        cfg = {'campos': 'hora | time | Hora | | *'}
        self.assertEqual(w.leer(post(form_dinamico_widget__hora='08:30'), {}, cfg)[0], {'hora': '08:30'})
        self.assertTrue(w.leer(post(form_dinamico_widget__hora='25:99'), {}, cfg)[1])
        self.assertEqual(w.validar_config(cfg), [])

    def test_firma_guarda_conserva_y_valida(self):
        import base64
        w = obtener('firma_widget')
        png = 'data:image/png;base64,' + base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'0' * 40).decode()
        datos, errs = w.leer(post(firma_widget__png=png, firma_widget__nombre='Ana'), {}, {})
        self.assertEqual((errs, datos['nombre']), ([], 'Ana'))
        conservada, _ = w.leer(post(firma_widget__nombre='Ana'), {}, {}, mock.Mock(extra={'previos': datos}))
        self.assertEqual(conservada['png'], png)
        self.assertTrue(w.leer(post(firma_widget__png='data:image/png;base64,xxx'), {}, {})[1])
        self.assertTrue(w.leer(post(firma_widget__png='javascript:alert(1)'), {}, {})[1])

    def test_hallazgos_widget_no_guarda_un_falso_en_la_base(self):
        pasos.guardar_paso(self.v, self.paso('cb_hallazgos'), post(), {})
        self.assertFalse(DatoPaso.objects.get(object_id=self.v.pk, paso_nombre='cb_hallazgos').tiene_datos)
        pasos.guardar_paso(self.v, self.paso('cb_hallazgos'), post(hallazgos_widget__sin_hallazgos='on'), {})
        self.assertTrue(DatoPaso.objects.get(object_id=self.v.pk, paso_nombre='cb_hallazgos').tiene_datos)


class VisitasVistasTests(Base):
    def test_el_correlativo_es_por_proyecto(self):
        v2 = self.visita_nueva(self.p1, date.today() + timedelta(days=1))
        v3 = self.visita_nueva(self.t1)
        self.assertEqual((self.v.numero, v2.numero, v3.numero), (1, 2, 1))

    def supervisores(self):
        from cuentas.models import Membresia
        return [Membresia.objects.get(user=self.ito1, empresa=self.a).pk]

    def test_crear_visita_desde_la_vista(self):
        from reg_base import habilitacion
        self.client.force_login(self.pmo)
        # Supervisión Campo solo ofrece los proyectos habilitados en Reportes → Proyectos.
        r = self.client.get(self.url('nueva/'))
        self.assertNotIn(self.p1, r.context['form'].fields['proyecto'].queryset)
        habilitacion.habilitar(self.p1, [{'servicio': None, 'nombre': 'Construcción', 'contratista': None,
                                          'campo': True, 'gabinete': False, 'supervisores': self.supervisores()}])
        from proyectos.models import ServicioProyecto
        ServicioProyecto.objects.filter(proyecto=self.p1).update(fecha_inicio=date.today())   # sin orden de proceder no se crea
        r = self.client.post(self.url('nueva/'), {'proyecto': self.p1.pk, 'fecha': date.today().isoformat(),
                                                  'user': self.ito1.pk, 'contratista': self.c1.pk})
        nueva = RegConstruccionBase.objects.exclude(pk=self.v.pk).get()
        self.assertRedirects(r, self.url(f'{nueva.pk}/'))
        self.assertEqual(nueva.numero, 2)

    def test_un_ito_no_puede_activar_pero_si_cargar(self):
        self.client.force_login(self.ito1)
        self.assertEqual(self.client.get(self.url('nueva/')).status_code, 403)
        r = self.client.get(self.url(f'{self.v.pk}/'))
        self.assertContains(r, 'Visita 1')

    def test_alcance_un_ito_no_ve_visitas_ajenas(self):
        self.client.force_login(self.ito3)
        self.assertEqual(self.client.get(self.url(f'{self.v.pk}/')).status_code, 404)

    def test_otra_empresa_no_ve_la_visita(self):
        self.client.force_login(self.pmo_b)
        self.assertEqual(self.client.get(f'/otra/reportes/construccion-base/{self.v.pk}/').status_code, 404)

    def test_la_lista_tiene_la_estructura_de_construccion(self):
        from reg_base import habilitacion
        habilitacion.habilitar(self.v.proyecto, [{'servicio': None, 'nombre': 'Construcción', 'contratista': None, 'campo': True, 'gabinete': False, 'supervisores': self.supervisores()}])
        from proyectos.models import ServicioProyecto
        ServicioProyecto.objects.filter(proyecto=self.v.proyecto).update(fecha_inicio=date.today() - timedelta(days=3))   # los días cuentan desde la orden de proceder
        Proyecto.objects.filter(pk=self.v.proyecto_id).update(fase='CONSTRUCCION', estado='EN_CURSO')
        self.client.force_login(self.pmo)
        r = self.client.get(self.url(), {'proyecto': self.v.proyecto_id})
        sitio = r.context['sitio_sel']
        self.assertEqual((sitio['fase_obra_info']['nombre'], sitio['estado_obra_info']['nombre']),
                         ('Construcción y montaje', 'En curso'))
        self.assertGreaterEqual(sitio['dias'], 0)
        html = r.content.decode()
        for titulo in ('Fase', 'Estado', 'Reportes', 'Días'):   # el encabezado ordena por columna: el título va en un enlace
            self.assertRegex(html, rf'(?s)<th\b(?:(?!</th>).)*?>\s*{titulo}\b')
        for esperado in ('estado-toast-apilado',
                         'fila-estado-sobria', 'data-autobuscar="3"', f'proyecto/{self.v.proyecto_id}/reporte/'):
            self.assertIn(esperado, html)
        self.assertEqual(r.context['sitio_sel']['servicio_id'], r.context['sel'])   # una fila por servicio
        self.assertNotIn('Abrir la última visita', html)

    def test_al_volver_de_un_reporte_se_conservan_los_filtros(self):
        self.client.force_login(self.pmo)
        self.client.get(self.url(), {'proyecto': self.v.proyecto_id, 'estado': 'rojo', 'desde': '2020-01-01'})
        self.assertEqual(self.client.get(self.url(f'{self.v.pk}/')).context['url_lista'],
                         f'{self.url()}?proyecto={self.v.proyecto_id}&estado=rojo&desde=2020-01-01')
        self.client.get(self.url())
        self.assertEqual(self.client.get(self.url(f'{self.v.pk}/')).context['url_lista'], self.url())

    def test_lista_muestra_solo_la_revision_vigente(self):
        from reg_base import habilitacion
        habilitacion.habilitar(self.v.proyecto, [{'servicio': None, 'nombre': 'Construcción', 'contratista': None, 'campo': True, 'gabinete': False, 'supervisores': self.supervisores()}])
        self.client.force_login(self.pmo)
        self.client.get(self.url(), {'proyecto': self.v.proyecto_id})   # elige el servicio del proyecto
        rev = revisiones.crear_revision(self.v, self.pmo, 'Cambia el frente')
        self.client.force_login(self.pmo)
        r = self.client.get(self.url())
        self.assertEqual([x.pk for x in r.context['pagina']], [rev.pk])

    def test_se_puede_emitir_incompleta_con_aviso_de_lo_que_falta(self):
        self.client.force_login(self.pmo)
        r = self.client.get(self.url(f'{self.v.pk}/'))
        self.assertContains(r, 'Emitir de todas formas')
        self.assertIn('Datos de la visita', r.context['aviso_faltan'])
        r = self.client.post(self.url(f'{self.v.pk}/emitir/'), follow=True)
        self.v.refresh_from_db()
        self.assertTrue(self.v.concluido)
        self.assertContains(r, 'con datos incompletos')
        self.assertIn('Datos de la visita', servicios.faltan_para_emitir(self.v))
        self.assertIn('Instrucciones y acuerdos en sitio', servicios.faltan_para_emitir(self.v))   # falta el libro de obras

    def test_emitir_deja_la_visita_en_solo_lectura(self):
        self.client.force_login(self.pmo)
        with mock.patch.object(servicios, 'faltan_para_emitir', return_value=[]):
            self.client.post(self.url(f'{self.v.pk}/emitir/'))
        self.v.refresh_from_db()
        self.assertTrue(self.v.concluido)
        self.assertEqual((self.v.emitido_por, bool(self.v.emitido_en)), (self.pmo, True))
        self.client.force_login(self.ito1)
        self.assertEqual(self.client.post(self.url(f'{self.v.pk}/hallazgos/nuevo/'), {}).status_code, 403)
        self.assertEqual(self.client.post(f'/tekon/reportes/construccion-base/{self.v.pk}/paso/cb_recursos/guardar/', {}).status_code, 403)
        self.assertEqual(self.client.post(self.url(f'{self.v.pk}/emitir/')).status_code, 404)   # no se reabre: se revisa

    def test_pdf(self):
        h = self.hallazgo()
        pasos.guardar_paso(self.v, self.paso('cb_actividades'), post(lista_widget__entradas='Excavación\nArmado de fierro'), {})
        pasos.guardar_paso(self.v, self.paso('cb_datos'), post(
            form_dinamico_widget__motivo='Rutinaria', form_dinamico_widget__comentario='Todo en orden'), {})
        self.client.force_login(self.pmo)
        r = self.client.get(self.url(f'{self.v.pk}/pdf/'))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b'%PDF'))
        self.assertEqual(h.codigo, 'OBS-001')

    def test_el_pdf_muestra_las_observaciones_como_estaban_en_la_fecha_de_la_visita(self):
        from reg_construccion_base.pdf import reporte
        h = self.hallazgo(plazo=self.v.fecha + timedelta(days=5))
        datos = dict(empresa=self.v.empresa, proyecto=self.v.proyecto, user=self.v.user)
        v2 = RegConstruccionBase.objects.create(fecha=self.v.fecha + timedelta(days=10), **datos)
        servicios.registrar_seguimiento(v2, h, 'en_proceso')
        v3 = RegConstruccionBase.objects.create(fecha=self.v.fecha + timedelta(days=20), **datos)
        servicios.registrar_seguimiento(v3, h, 'cerrado')

        def anteriores(visita):
            return [(o.codigo, o.estado_fecha, o.vencido_fecha, o.dias_abierto)
                    for o in reporte.contexto(visita, {})['anteriores']]

        self.assertEqual(anteriores(self.v), [])   # las de la propia visita salen en el reporte siguiente
        self.assertEqual(anteriores(v2), [('OBS-001', 'en_proceso', True, 10)])
        self.assertEqual(anteriores(v3), [('OBS-001', 'cerrado', False, 20)])

    def test_panel_del_resumen(self):
        self.hallazgo(severidad='critica')
        self.client.force_login(self.pmo)
        r = self.client.get('/tekon/reportes/', {'panel': CLAVE})   # el panel de Campo tiene su pestaña
        self.assertContains(r, 'Observaciones abiertas')
        self.assertContains(r, 'Observaciones críticas abiertas')
        self.assertIn(CLAVE, [p['tipo'].clave for p in r.context['paneles']])


class SituacionDeLosTrabajosTests(Base):
    def paso_datos(self):
        return Paso.objects.get(empresa=self.a, nombre='cb_datos')

    def test_es_obligatoria_y_se_muestra_como_botones(self):
        sembrar_estandar(self.a, restaurar=True)
        config = self.paso_datos().widgets.get(widget_slug='form_dinamico_widget').config
        campos = obtener('form_dinamico_widget').contexto({}, config, None)['campos']
        self.assertEqual([c['nombre'] for c in campos], ['motivo', 'situacion', 'comentario'])
        self.assertEqual([c['botones'] for c in campos], [True, True, False])     # 4 opciones obligatorias → botones
        widget = obtener('form_dinamico_widget')
        self.assertEqual(widget.nivel({'motivo': 'Rutinaria'}, config, None), 2)
        self.assertEqual(widget.nivel({'motivo': 'Rutinaria', 'situacion': 'Paralizados'}, config, None), 3)

    def test_la_migracion_agrega_el_campo_sin_pisar_lo_personalizado(self):
        nueva = import_module('reg_construccion_base.migrations.0008_situacion_de_los_trabajos').nueva_config
        antes = {'label': 'Motivo de la visita', 'solo_obligatorios': True,
                 'campos': 'motivo | select | Motivo de la visita | A,B | *\ncomentario | textarea | Comentario'}
        despues = nueva(antes)
        self.assertEqual([l.split(' | ')[0] for l in despues['campos'].splitlines()], ['motivo', 'situacion', 'comentario'])
        self.assertEqual(despues['label'], 'Motivo y situación')
        self.assertIsNone(nueva(despues))                                        # no se agrega dos veces
        propio = nueva({'label': 'Lo nuestro', 'campos': 'motivo | text | Por qué\ncomentario | textarea | Notas'})
        self.assertEqual(propio['label'], 'Lo nuestro')
        self.assertIn('comentario | textarea | Notas', propio['campos'])
        self.assertIsNone(nueva({'campos': 'otro | text | Otro'}))


class TipoDeVisitaMigracionTests(Base):
    def test_solo_cambia_la_lista_estandar_anterior(self):
        m = import_module('reg_construccion_base.migrations.0009_tipo_de_visita')
        antes = {'label': 'Motivo y situación', 'campos': 'motivo | select | Motivo de la visita | '
                 + ','.join(m.OPCIONES_ANTES) + ' | *\ncomentario | textarea | Notas'}
        despues = m.nueva_config(antes)
        self.assertEqual(despues['label'], 'Tipo de visita y situación')
        self.assertEqual(despues['campos'].splitlines(), [m.TIPO, 'comentario | textarea | Notas'])
        self.assertIsNone(m.nueva_config(despues))
        self.assertIsNone(m.nueva_config({'campos': 'motivo | select | Motivo | Propia,Otra | *'}))


class ComentarioEnVisitaExtraordinariaTests(Base):
    def datos(self):
        sembrar_estandar(self.a, restaurar=True)
        paso = Paso.objects.get(empresa=self.a, nombre='cb_datos')
        return paso, paso.widgets.get(widget_slug='form_dinamico_widget').config, obtener('form_dinamico_widget')

    def test_el_comentario_es_obligatorio_solo_si_la_visita_es_extraordinaria(self):
        _, config, widget = self.datos()
        base = {'situacion': 'Paralizados'}
        for tipo_visita, comentario, completo in (('Extraordinaria', '', False), ('Extraordinaria', '   ', False),
                                                  ('Extraordinaria', 'Reclamo del cliente', True), ('Rutinaria', '', True)):
            envio = post(form_dinamico_widget__motivo=tipo_visita, form_dinamico_widget__situacion='Paralizados',
                         form_dinamico_widget__comentario=comentario)
            _, errores = widget.leer(envio, {}, config)
            self.assertEqual(not errores, completo, (tipo_visita, comentario, errores))
            guardado = {**base, 'motivo': tipo_visita, **({'comentario': comentario.strip()} if comentario.strip() else {})}
            self.assertEqual(widget.nivel(guardado, config, None), 3 if completo else 2)

    def test_con_la_situacion_otro_el_comentario_tambien_es_obligatorio(self):
        _, config, widget = self.datos()
        campos = widget.contexto({}, config, None)['campos']
        self.assertEqual(campos[1]['opciones'], ['En ejecución', 'En ejecución con restricciones', 'Paralizados', 'Otro'])
        envio = post(form_dinamico_widget__motivo='Rutinaria', form_dinamico_widget__situacion='Otro')
        _, errores = widget.leer(envio, {}, config)
        self.assertEqual(errores, ['Comentario: es obligatorio cuando «Situación de los trabajos» es «Otro».'])
        self.assertEqual(widget.nivel({'motivo': 'Rutinaria', 'situacion': 'Otro'}, config, None), 2)
        self.assertEqual(widget.nivel({'motivo': 'Rutinaria', 'situacion': 'Otro', 'comentario': 'x'}, config, None), 3)

    def test_un_valor_con_la_letra_o_no_parte_la_condicion(self):
        condiciones = import_module('reg_actividades.widgets.form_dinamico').condiciones
        self.assertEqual(condiciones('*si tipo=Prueba o ensayo'), [('tipo', 'Prueba o ensayo')])
        self.assertEqual(condiciones('*si a=X o si b=Otro'), [('a', 'X'), ('b', 'Otro')])

    def test_la_migracion_de_opciones_respeta_las_listas_propias(self):
        m = import_module('reg_construccion_base.migrations.0011_opciones_de_situacion')
        antes = ('situacion | select | S | ' + ','.join(m.OPCIONES_ANTES) + ' | *\n' + m.COMENTARIO_ANTES)
        self.assertEqual(m.nueva_config({'campos': antes})['campos'].splitlines(), [m.SITUACION, m.COMENTARIO])
        self.assertIsNone(m.nueva_config({'campos': 'situacion | select | S | Propia,Otra | *\n' + m.COMENTARIO_ANTES}))

    def test_la_condicion_mal_escrita_se_avisa_al_configurar(self):
        _, _, widget = self.datos()
        base = 'tipo | select | Tipo | A,B | *\n'
        self.assertEqual(widget.validar_config({'campos': base + 'nota | text | Nota |  | *si tipo=B'}), [])
        for mala in ('*si otro=B', '*si tipo=Z', '*cuando tipo=B', '*si nota=x'):
            self.assertTrue(widget.validar_config({'campos': base + f'nota | text | Nota |  | {mala}'}), mala)

    def test_la_migracion_solo_toca_la_linea_estandar(self):
        m = import_module('reg_construccion_base.migrations.0010_comentario_en_visita_extraordinaria')
        tipo = 'motivo | select | Tipo de visita | Rutinaria,Extraordinaria | *'
        nueva = m.nueva_config({'campos': tipo + '\n' + m.ANTES})
        self.assertEqual(nueva['campos'].splitlines(), [tipo, m.DESPUES])
        self.assertIsNone(m.nueva_config(nueva))
        self.assertIsNone(m.nueva_config({'campos': tipo + '\ncomentario | textarea | Notas'}))
        self.assertIsNone(m.nueva_config({'campos': 'motivo | select | M | A,B | *\n' + m.ANTES}))


class HallazgosTests(Base):
    def test_los_hallazgos_se_escriben_en_el_paso(self):
        paso = self.paso('cb_hallazgos')

        def fila(k, texto, pk=''):
            return {f'hallazgos_widget__id_{k}': str(pk), f'hallazgos_widget__descripcion_{k}': texto,
                    f'hallazgos_widget__severidad_{k}': 'mayor', f'hallazgos_widget__tipo_{k}': 'seguridad'}

        ok, _ = pasos.guardar_paso(self.v, paso, post(hallazgos_widget__fila=['a', 'b', 'c'], **fila('a', 'Fisura'),
                                                      **fila('b', 'Sin arnés'), **fila('c', '')), {}, user=self.ito1)
        self.assertTrue(ok)
        a, b = self.v.hallazgos.order_by('numero')
        self.assertEqual((a.descripcion, a.severidad, a.tipo, a.creado_por), ('Fisura', 'mayor', 'seguridad', self.ito1))
        self.assertNotIn('filas', DatoPaso.objects.get(object_id=self.v.pk, paso_nombre='cb_hallazgos').datos['hallazgos_widget'])
        # Sin descripción no se guarda nada; lo que no venga en el formulario no se borra.
        self.assertFalse(pasos.guardar_paso(self.v, paso, post(hallazgos_widget__fila=['a'], **fila('a', '', a.pk)), {})[0])
        pasos.guardar_paso(self.v, paso, post(hallazgos_widget__fila=['a'], **fila('a', 'Fisura de 3 mm', a.pk)), {})
        self.assertEqual(list(self.v.hallazgos.filter(is_deleted=False).values_list('descripcion', flat=True).order_by('numero')),
                         ['Fisura de 3 mm', 'Sin arnés'])
        pasos.guardar_paso(self.v, paso, post(hallazgos_widget__eliminar=[str(b.pk)]), {})
        b.refresh_from_db()
        self.assertTrue(b.is_deleted)

    def test_codigo_correlativo_por_proyecto_y_vencimiento(self):
        a, b = self.hallazgo(), self.hallazgo(plazo=date.today() - timedelta(days=1))
        self.assertEqual((a.codigo, b.codigo), ('OBS-001', 'OBS-002'))
        self.assertFalse(a.vencido)
        self.assertTrue(b.vencido)
        otro = self.hallazgo(visita=self.visita_nueva(self.t1))
        self.assertEqual(otro.codigo, 'OBS-001')

    def test_crear_hallazgo_desde_la_vista(self):
        self.client.force_login(self.ito1)
        r = self.client.post(self.url(f'{self.v.pk}/hallazgos/nuevo/'), {
            'descripcion': 'Fisura', 'tipo': 'calidad', 'severidad': 'critica',
            'plazo': date.today().isoformat()})
        h = Hallazgo.objects.get()
        self.assertRedirects(r, f'/tekon/reportes/hallazgos/{h.pk}/')
        self.assertEqual((h.visita, h.proyecto, h.creado_por), (self.v, self.p1, self.ito1))

    def test_visita_nueva_importa_actividades_y_recursos_de_la_anterior(self):
        post = lambda **kw: kw
        pasos.guardar_paso(self.v, self.paso('cb_actividades'), post(lista_widget__entradas='Hormigonado\nEnfierradura'), {})
        pasos.guardar_paso(self.v, self.paso('cb_recursos'), post(lista_widget__entradas='12 obreros\n1 grúa'), {})
        h = self.hallazgo()
        v2 = self.visita_nueva(self.p1)
        anterior = servicios.importar_de_anterior(v2)
        self.assertEqual(anterior, self.v)
        d = {x.paso_nombre: x.datos for x in DatoPaso.objects.filter(object_id=v2.pk)}
        self.assertEqual(d['cb_actividades']['lista_widget']['entradas'], ['Hormigonado', 'Enfierradura'])
        self.assertEqual(d['cb_recursos']['lista_widget']['entradas'], ['12 obreros', '1 grúa'])
        self.assertEqual(list(servicios.pendientes_de_seguimiento(v2)), [h])   # el hallazgo queda en verificación
        # Importado = parcial; sin cambios sigue parcial, y al cambiarlo queda completo.
        act = self.paso('cb_actividades')
        nivel = lambda: pasos._datos_por_paso(v2)['cb_actividades'].datos['lista_widget']
        pasos.guardar_paso(v2, act, post(lista_widget__entradas='Hormigonado\nEnfierradura'), {})
        self.assertTrue(nivel().get('importado'))
        pasos.guardar_paso(v2, act, post(lista_widget__entradas='Hormigonado\nRelleno'), {})
        self.assertFalse(nivel().get('importado'))

    def test_seguimiento_cierra_cambia_y_se_deshace(self):
        h = self.hallazgo()
        v2 = self.visita_nueva(self.p1, date.today() + timedelta(days=7))
        campo = f'seguimiento_widget__estado_{h.pk}'
        paso = self.paso('cb_seguimiento')
        pasos.guardar_paso(v2, paso, post(**{campo: 'cerrado', f'seguimiento_widget__comentario_{h.pk}': 'Corregido'}), {})
        h.refresh_from_db()
        self.assertEqual((h.estado, h.cerrado_en, h.cerrado_fecha), ('cerrado', v2, v2.fecha))
        pasos.guardar_paso(v2, paso, post(**{campo: 'en_proceso'}), {})
        h.refresh_from_db()
        self.assertEqual((h.estado, h.cerrado_en), ('en_proceso', None))
        pasos.guardar_paso(v2, paso, post(), {})
        h.refresh_from_db()
        self.assertEqual(h.estado, 'abierto')
        self.assertFalse(SeguimientoHallazgo.objects.exists())

    def test_solo_se_verifican_hallazgos_de_visitas_anteriores(self):
        h = self.hallazgo()
        v2 = self.visita_nueva(self.p1, date.today() + timedelta(days=7))
        self.assertEqual(list(servicios.pendientes_de_seguimiento(v2)), [h])
        self.assertEqual(list(servicios.pendientes_de_seguimiento(self.v)), [])
        self.assertEqual(list(servicios.pendientes_de_seguimiento(self.visita_nueva(self.t1))), [])   # otro proyecto

    def test_un_cerrado_deja_de_aparecer_en_visitas_posteriores(self):
        h = self.hallazgo()
        v2 = self.visita_nueva(self.p1, date.today() + timedelta(days=7))
        servicios.registrar_seguimiento(v2, h, 'cerrado')
        v3 = self.visita_nueva(self.p1, date.today() + timedelta(days=14))
        self.assertEqual(list(servicios.pendientes_de_seguimiento(v3)), [])
        self.assertEqual(list(servicios.pendientes_de_seguimiento(v2)), [h])   # la que lo cerró aún puede corregirlo

    def test_widget_de_seguimiento_nivel(self):
        w = obtener('seguimiento_widget')
        ctx = mock.Mock(registro=self.v)
        self.assertEqual(w.nivel({}, {}, ctx), 1)   # nada pendiente: nada que verificar
        self.assertTrue(w.es_opcional({}, ctx))     # y el paso va opcional (gris)
        self.hallazgo()
        v2 = self.visita_nueva(self.p1, date.today() + timedelta(days=7))
        self.assertFalse(w.es_opcional({}, mock.Mock(registro=v2)))
        self.assertEqual(w.nivel({}, {}, mock.Mock(registro=v2)), 2)   # por verificar: amarillo

    def test_la_lista_global_filtra_y_respeta_el_alcance(self):
        self.hallazgo(severidad='critica')
        cerrado = self.hallazgo(estado='cerrado')
        self.client.force_login(self.pmo)
        r = self.client.get('/tekon/reportes/hallazgos/')
        self.assertEqual(len(r.context['pagina']), 1)   # por defecto, solo pendientes
        self.assertEqual(len(self.client.get('/tekon/reportes/hallazgos/?estado=cerrado').context['pagina']), 1)
        self.assertEqual(len(self.client.get('/tekon/reportes/hallazgos/?severidad=menor').context['pagina']), 0)
        self.client.force_login(self.ito3)
        self.assertEqual(len(self.client.get('/tekon/reportes/hallazgos/').context['pagina']), 0)
        self.assertEqual(self.client.get(f'/tekon/reportes/hallazgos/{cerrado.pk}/').status_code, 404)

    def test_no_se_elimina_un_hallazgo_con_seguimientos(self):
        h = self.hallazgo()
        servicios.registrar_seguimiento(self.visita_nueva(self.p1, date.today() + timedelta(days=7)), h, 'en_proceso')
        self.client.force_login(self.ito1)
        self.client.post(f'/tekon/reportes/hallazgos/{h.pk}/eliminar/')
        h.refresh_from_db()
        self.assertFalse(h.is_deleted)


class RevisionesTests(Base):
    def cargar(self):
        """Datos en un paso de la visita."""
        pasos.guardar_paso(self.v, self.paso('cb_recursos'), post(lista_widget__entradas='12 trabajadores\n1 retroexcavadora'), {})

    def foto(self, visita, etapa):
        from reg_fotos.servicios import guardar_foto
        return guardar_foto(subida(), autor=self.ito1, registro=visita, etapa=etapa, descripcion='d')

    def test_la_revision_exige_comentario(self):
        for texto in ('', '   ', None):
            with self.assertRaises(ValidationError):
                revisiones.crear_revision(self.v, self.pmo, texto)
        self.assertEqual(RegConstruccionBase.objects.count(), 1)

    def test_crear_revision_copia_todo_y_deja_intacta_la_anterior(self):
        self.cargar()
        h = self.hallazgo()
        self.foto(self.v, 'cb_libro')
        self.foto(self.v, h.etapa_fotos)
        previa = self.visita_nueva(self.t1)   # visita de otro proyecto, no interviene
        anterior = self.hallazgo(visita=self.visita_nueva(self.p1, date.today() - timedelta(days=9)))
        self.v.numero = 3
        RegConstruccionBase.objects.filter(pk=self.v.pk).update(numero=3)
        self.v.refresh_from_db()
        servicios.registrar_seguimiento(self.v, anterior, 'en_proceso', 'Avanza')
        self.v.concluido = True
        self.v.save()

        rev = revisiones.crear_revision(self.v, self.pmo, 'Corrige hallazgos')
        self.v.refresh_from_db()

        self.assertEqual((rev.rev_numero, rev.numero, rev.serie, rev.rev_comentario), (1, 3, self.v.serie, 'Corrige hallazgos'))
        self.assertEqual((rev.rev_vigente, rev.concluido, rev.rev_origen_id), (True, False, self.v.pk))
        self.assertFalse(self.v.rev_vigente)
        self.assertTrue(self.v.concluido)   # la anterior queda como estaba
        # datos de pasos
        self.assertEqual(DatoPaso.objects.get(object_id=rev.pk, paso_nombre='cb_recursos').datos,
                         DatoPaso.objects.get(object_id=self.v.pk, paso_nombre='cb_recursos').datos)
        # fotos: archivos propios
        fv, fr = Foto.objects.filter(object_id=self.v.pk, etapa='cb_libro').get(), Foto.objects.filter(object_id=rev.pk, etapa='cb_libro').get()
        self.assertNotEqual(fv.imagen.name, fr.imagen.name)
        self.assertEqual(fr.imagen.read(), fv.imagen.read())
        # hallazgo copiado con su foto reapuntada y el original intacto
        copia = rev.hallazgos.get()
        self.assertEqual((copia.codigo, copia.origen_id, copia.descripcion), (h.codigo, h.pk, h.descripcion))
        self.assertTrue(Foto.objects.filter(object_id=rev.pk, etapa=copia.etapa_fotos).exists())
        self.assertFalse(Foto.objects.filter(object_id=rev.pk, etapa=h.etapa_fotos).exists())
        self.assertTrue(self.v.hallazgos.filter(pk=h.pk).exists())
        # seguimiento copiado
        self.assertEqual(rev.seguimientos.get().hallazgo, anterior)
        self.assertEqual(previa.rev_numero, 0)

    def test_borrar_una_foto_de_una_revision_no_afecta_a_la_otra(self):
        self.foto(self.v, 'cb_libro')
        rev = revisiones.crear_revision(self.v, self.pmo, 'Otra')
        Foto.objects.get(object_id=rev.pk, etapa='cb_libro').delete()
        f = Foto.objects.get(object_id=self.v.pk, etapa='cb_libro')
        self.assertTrue(f.imagen.storage.exists(f.imagen.name))

    def test_numeros_de_revision_correlativos_y_una_sola_vigente(self):
        r1 = revisiones.crear_revision(self.v, self.pmo, 'Uno')
        r2 = revisiones.crear_revision(r1, self.pmo, 'Dos')
        self.assertEqual([r.rev_numero for r in self.v.revisiones()], [0, 1, 2])
        self.assertEqual(list(RegConstruccionBase.objects.filter(serie=self.v.serie, rev_vigente=True)), [r2])
        revisiones.elegir_vigente(self.v)
        self.assertEqual(list(RegConstruccionBase.objects.filter(serie=self.v.serie, rev_vigente=True)), [self.v])

    def test_crear_y_elegir_desde_las_vistas(self):
        self.client.force_login(self.ito1)
        r = self.client.post(f'/tekon/reportes/construccion-base/{self.v.pk}/revisiones/nueva/', {'comentario': 'Ajuste de frente'})
        rev = RegConstruccionBase.objects.get(rev_numero=1)
        self.assertRedirects(r, self.url(f'{rev.pk}/'))
        self.assertContains(self.client.get(self.url(f'{rev.pk}/')), 'Ajuste de frente')
        # un ITO no elige la vigente; un coordinador sí
        self.assertEqual(self.client.post(f'/tekon/reportes/construccion-base/{self.v.pk}/revisiones/vigente/').status_code, 403)
        self.client.force_login(self.pmo)
        self.client.post(f'/tekon/reportes/construccion-base/{self.v.pk}/revisiones/vigente/')
        self.v.refresh_from_db()
        self.assertTrue(self.v.rev_vigente)

    def test_sin_comentario_la_vista_no_crea(self):
        self.client.force_login(self.pmo)
        self.client.post(f'/tekon/reportes/construccion-base/{self.v.pk}/revisiones/nueva/', {'comentario': ' '})
        self.assertEqual(RegConstruccionBase.objects.count(), 1)

    def test_un_observador_no_crea_revisiones(self):
        self.client.force_login(self.patro)
        r = self.client.post(f'/tekon/reportes/construccion-base/{self.v.pk}/revisiones/nueva/', {'comentario': 'x'})
        self.assertEqual(r.status_code, 403)

    def test_un_tipo_sin_revisiones_responde_404(self):
        r = RegTxtss.objects.create(empresa=self.a, proyecto=self.p1, user=self.ito1)
        self.client.force_login(self.pmo)
        self.assertEqual(self.client.post(f'/tekon/reportes/txtss/{r.pk}/revisiones/nueva/', {'comentario': 'x'}).status_code, 404)

    def test_eliminar_la_vigente_promueve_otra(self):
        rev = revisiones.crear_revision(self.v, self.pmo, 'Uno')
        self.client.force_login(self.root)
        self.client.post(self.url(f'{rev.pk}/eliminar/'))
        self.v.refresh_from_db()
        self.assertTrue(self.v.rev_vigente)

    def test_la_revision_mantiene_el_pdf_y_muestra_el_motivo(self):
        rev = revisiones.crear_revision(self.v, self.pmo, 'Motivo de prueba')
        self.client.force_login(self.pmo)
        self.assertEqual(self.client.get(self.url(f'{rev.pk}/pdf/')).status_code, 200)
        self.assertIn(('Motivo de la revisión', 'Motivo de prueba'), rev.cabecera_pdf())

    def test_otra_empresa_no_ve_las_revisiones(self):
        self.client.force_login(self.pmo_b)
        r = self.client.post(f'/otra/reportes/construccion-base/{self.v.pk}/revisiones/nueva/', {'comentario': 'x'})
        self.assertEqual(r.status_code, 404)


class ContenidoDelReporteTests(Base):
    """Un botón (widget) por viñeta del reporte, y sus reglas."""

    def botones(self, nombre):
        return [pw.widget_slug for pw in self.paso(nombre).widgets.order_by('orden')]

    def test_los_seis_pasos_y_sus_botones(self):
        plantilla = Plantilla.objects.get(empresa=self.a, tipo_registro=CLAVE)
        orden = [a.paso.nombre for a in plantilla.asignados.select_related('paso').order_by('orden')]
        self.assertEqual(orden, ['cb_datos', 'cb_actividades', 'cb_recursos', 'cb_hallazgos', 'cb_seguimiento',
                                 'cb_instrucciones'])
        self.assertEqual(self.botones('cb_datos'), ['form_dinamico_widget', 'ubicacion_widget'])
        self.assertEqual(self.botones('cb_actividades'), ['lista_widget', 'camera_widget'])
        self.assertEqual(self.botones('cb_recursos'), ['lista_widget'])
        self.assertEqual(self.botones('cb_hallazgos'), ['hallazgos_widget', 'camera_widget'])
        self.assertEqual(self.botones('cb_seguimiento'), ['seguimiento_widget', 'camera_widget'])
        self.assertEqual(self.botones('cb_instrucciones'), ['lista_texto_widget', 'camera_libro_widget'])
        self.assertFalse(Paso.objects.filter(empresa=self.a, nombre__in=['cb_seguridad', 'cb_cierre', 'cb_fotos']).exists())

    def test_motivo_es_obligatorio_y_el_comentario_no(self):
        paso = self.paso('cb_datos')
        ok, errs = pasos.guardar_paso(self.v, paso, post(form_dinamico_widget__comentario='Solo comentario'), {})
        self.assertFalse(ok)
        self.assertTrue(any('Tipo de visita' in e for es in errs.values() for e in es))
        obligatorios = {'form_dinamico_widget__motivo': 'Recepción', 'form_dinamico_widget__situacion': 'En ejecución con restricciones'}
        ok, _ = pasos.guardar_paso(self.v, paso, post(**obligatorios), {})
        self.assertTrue(ok)
        bloques, _ = pasos.construir_paso(self.v, CLAVE, paso, DatoPaso.objects.get(object_id=self.v.pk, paso_nombre='cb_datos'), None, False)
        self.assertEqual(bloques[0]['nivel'], 3)   # completo sin comentario
        pasos.guardar_paso(self.v, paso, post(**obligatorios, form_dinamico_widget__comentario='Entrega parcial'), {})
        self.assertEqual(DatoPaso.objects.get(object_id=self.v.pk, paso_nombre='cb_datos').datos['form_dinamico_widget'],
                         {'motivo': 'Recepción', 'situacion': 'En ejecución con restricciones', 'comentario': 'Entrega parcial'})

    def test_las_opciones_del_motivo(self):
        campo = obtener('form_dinamico_widget').contexto({}, self.paso('cb_datos').widgets.first().config, mock.Mock(puede_escribir=True))['campos'][0]
        self.assertEqual((campo['label'], campo['opciones']),
                         ('Tipo de visita', ['Rutinaria', 'Control de actividad crítica', 'Recepción', 'Extraordinaria']))

    def test_recursos_es_una_lista_con_minimo_de_uno(self):
        paso = self.paso('cb_recursos')
        cfg = paso.widgets.get().config
        self.assertEqual((cfg['min_items'], cfg['max_items']), (1, 50))
        w = obtener('lista_widget')
        self.assertEqual([w.nivel({'entradas': e}, cfg, None) for e in ([], ['12 trabajadores'], ['12 trabajadores', '1 grúa'],
                                                                         ['a', 'b', 'c'])], [1, 3, 3, 3])
        self.assertTrue(pasos.guardar_paso(self.v, paso, post(lista_widget__entradas='12 trabajadores\n1 retroexcavadora\n1 grúa'), {})[0])
        self.assertEqual(DatoPaso.objects.get(object_id=self.v.pk, paso_nombre='cb_recursos').datos['lista_widget']['entradas'],
                         ['12 trabajadores', '1 retroexcavadora', '1 grúa'])

    def test_recursos_no_se_exige_con_los_trabajos_paralizados(self):
        dato, _ = DatoPaso.objects.get_or_create(empresa=self.v.empresa, content_type=ContentType.objects.get_for_model(self.v),
                                                 object_id=self.v.pk, paso_nombre='cb_datos')
        for situacion, se_exige in (('En ejecución', True), ('Paralizados', False)):
            dato.datos = {'form_dinamico_widget': {'situacion': situacion}}
            dato.save()
            self.assertEqual('Recursos presentes' in servicios.faltan_para_emitir(self.v), se_exige, situacion)

    def test_la_lista_muestra_tantas_filas_vacias_como_el_minimo(self):
        w, cfg = obtener('lista_widget'), self.paso('cb_recursos').widgets.get().config
        ctx = mock.Mock(puede_escribir=True)
        self.assertEqual(len(w.contexto({}, cfg, ctx)['filas_vacias']), 1)
        self.assertEqual(len(w.contexto({'entradas': ['a']}, cfg, ctx)['filas_vacias']), 0)
        self.assertEqual(len(w.contexto({'entradas': ['a', 'b']}, cfg, ctx)['filas_vacias']), 0)
        self.assertEqual(len(w.contexto({}, {}, ctx)['filas_vacias']), 1)   # sin mínimo: una fila, como siempre

    def test_min_items_debe_ser_entero_y_no_superar_el_maximo(self):
        w = obtener('lista_widget')
        self.assertEqual(w.validar_config({'min_items': 2, 'max_items': 5}), [])
        self.assertTrue(w.validar_config({'min_items': 'dos'}))
        self.assertTrue(w.validar_config({'min_items': 6, 'max_items': 5}))

    def test_actividades_es_una_lista_y_pide_cuatro_imagenes_con_metadatos(self):
        configs = {pw.widget_slug: pw.config for pw in self.paso('cb_actividades').widgets.all()}
        self.assertEqual((configs['camera_widget']['foto_min'], configs['camera_widget'].get('exigir_metadatos', True)), (4, True))
        pasos.guardar_paso(self.v, self.paso('cb_actividades'), post(lista_widget__entradas='Excavación\nArmado'), {})
        self.assertEqual(DatoPaso.objects.get(object_id=self.v.pk, paso_nombre='cb_actividades').datos['lista_widget']['entradas'],
                         ['Excavación', 'Armado'])

    def test_las_imagenes_de_hallazgos_y_verificacion_son_opcionales_y_el_libro_no(self):
        for nombre in ('cb_hallazgos', 'cb_seguimiento'):
            for pw in self.paso(nombre).widgets.filter(widget_slug__in=['camera_widget', 'camera_libro_widget']):
                self.assertTrue(pw.config['opcional'], nombre)
                self.assertEqual(pw.config['foto_min'], 0, nombre)
                self.assertNotIn('exigir_metadatos', pw.config, nombre)
        libro = self.paso('cb_instrucciones').widgets.get(widget_slug='camera_libro_widget')
        self.assertEqual((libro.config['etapa'], libro.config['foto_min'], libro.config.get('opcional')), ('cb_libro', 1, None))

    def test_el_hallazgo_ya_no_tiene_contratista(self):
        self.assertNotIn('contratista', [f.name for f in Hallazgo._meta.get_fields()])
        self.client.force_login(self.ito1)
        r = self.client.get(self.url(f'{self.v.pk}/hallazgos/nuevo/'))
        self.assertEqual(sorted(r.context['form'].fields),
                         ['descripcion', 'plazo', 'severidad', 'tipo'])
        self.assertContains(r, 'Plazo')

    def test_con_lo_obligatorio_completo_se_puede_emitir_aunque_falten_las_imagenes_opcionales(self):
        pasos.guardar_paso(self.v, self.paso('cb_datos'), post(
            form_dinamico_widget__motivo='Rutinaria', form_dinamico_widget__situacion='En ejecución'), {})
        pasos.guardar_paso(self.v, self.paso('cb_actividades'), post(lista_widget__entradas='Excavación'), {})
        for i in range(4):
            guardar_foto = __import__('reg_fotos.servicios', fromlist=['guardar_foto']).guardar_foto
            guardar_foto(subida(datos=imagen(exif=exif_con_gps_y_fecha())), autor=self.ito1, registro=self.v, etapa='cb_actividades')
        pasos.guardar_paso(self.v, self.paso('cb_recursos'), post(lista_widget__entradas='10 trabajadores\n1 grúa'), {})
        guardar_foto(subida(datos=imagen(exif=exif_con_gps_y_fecha())), autor=self.ito1, registro=self.v, etapa='cb_libro')   # libro de obras
        pasos.guardar_paso(self.v, self.paso('cb_hallazgos'), post(hallazgos_widget__sin_hallazgos='on'), {})
        self.assertEqual(servicios.faltan_para_emitir(self.v), [])   # seguimiento: nada pendiente → completo solo
        self.client.force_login(self.pmo)
        self.client.post(self.url(f'{self.v.pk}/emitir/'))
        self.v.refresh_from_db()
        self.assertTrue(self.v.concluido)

    def test_faltando_imagenes_de_actividades_no_se_puede_emitir(self):
        pasos.guardar_paso(self.v, self.paso('cb_actividades'), post(lista_widget__entradas='Excavación'), {})
        self.assertIn('Actividades', servicios.faltan_para_emitir(self.v))


class MetadatosDeLasFotosTests(Base):
    ETAPA = 'cb_actividades'

    def subir(self, archivo, etapa=None, user=None):
        self.client.force_login(user or self.ito1)
        return self.client.post(f'/tekon/reportes/construccion-base/{self.v.pk}/fotos/{etapa or self.ETAPA}/subir/',
                                {'fotos': archivo}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def test_toda_galeria_exige_metadatos_salvo_que_su_boton_lo_desactive(self):
        regla = pasos.exige_metadatos
        for etapa in ('cb_actividades', 'cb_hallazgos', 'cb_seguimiento', 'cb_libro', 'general', 'hallazgo-1', 'seguimiento-1'):
            self.assertTrue(regla(self.v, CLAVE, etapa), etapa)
        self.sin_exigencia('cb_hallazgos')
        self.assertFalse(regla(self.v, CLAVE, 'cb_hallazgos'))

    def sin_exigencia(self, paso, **config):
        pw = self.paso(paso).widgets.get(widget_slug='camera_widget')
        pw.config = {**pw.config, 'exigir_metadatos': False, **config}
        pw.save()

    def test_la_regla_sigue_a_la_etapa_efectiva_del_widget(self):
        self.sin_exigencia('cb_hallazgos', etapa='otra-etapa')
        self.assertFalse(pasos.exige_metadatos(self.v, CLAVE, 'otra-etapa'))
        self.assertTrue(pasos.exige_metadatos(self.v, CLAVE, 'cb_hallazgos'))   # el widget ya no usa el nombre del paso

    def test_foto_sin_metadatos_se_rechaza_y_no_se_guarda(self):
        r = self.subir(subida())   # sin EXIF, como una foto reenviada por WhatsApp
        self.assertEqual(r.status_code, 400)
        self.assertIn('WhatsApp', r.json()['message'])
        self.assertFalse(Foto.objects.exists())

    def subir_sin_metadatos(self, user):
        self.client.force_login(user)
        return self.client.post(f'/tekon/reportes/construccion-base/{self.v.pk}/fotos/{self.ETAPA}/subir/',
                                {'fotos': subida(), 'sin_metadatos': '1'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def test_el_superusuario_puede_aceptar_fotos_sin_metadatos(self):
        root = get_user_model().objects.create_superuser('root_fotos@x.cl', 'x')
        self.assertEqual(self.subir_sin_metadatos(root).status_code, 200)
        self.assertEqual(Foto.objects.count(), 1)

    def test_el_administrador_puede_aceptar_fotos_sin_metadatos(self):
        self.ito1.empresas_administradas.add(self.a)   # miembro (puede cargar datos) que además administra la empresa
        self.assertEqual(self.subir_sin_metadatos(self.ito1).status_code, 200)

    def test_un_administrador_que_no_es_miembro_puede_subir_fotos(self):
        adm = get_user_model().objects.create_user('adm_fotos@x.cl', 'x')
        adm.empresas_administradas.add(self.a)
        self.assertEqual(self.subir(subida(datos=imagen(exif=exif_con_gps_y_fecha())), user=adm).status_code, 200)
        self.assertEqual(self.subir_sin_metadatos(adm).status_code, 200)
        self.assertEqual(Foto.objects.count(), 2)
        self.assertContains(self.client.get(f'/tekon/reportes/construccion-base/{self.v.pk}/fotos/{self.ETAPA}/'),
                            'data-fotos-auto')

    def test_en_un_registro_concluido_ni_el_administrador_sube(self):
        adm = get_user_model().objects.create_user('adm_fotos2@x.cl', 'x')
        adm.empresas_administradas.add(self.a)
        self.v.concluido = True
        self.v.save()
        self.assertEqual(self.subir_sin_metadatos(adm).status_code, 403)

    def test_un_ejecutor_no_puede_saltarse_la_exigencia_aunque_envie_el_interruptor(self):
        r = self.subir_sin_metadatos(self.ito1)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Foto.objects.exists())

    def test_el_interruptor_solo_se_muestra_a_administradores_y_donde_se_exigen_metadatos(self):
        self.sin_exigencia('cb_hallazgos')
        root = get_user_model().objects.create_superuser('root_fotos2@x.cl', 'x')
        url = f'/tekon/reportes/construccion-base/{self.v.pk}/fotos/{self.ETAPA}/'
        self.client.force_login(root)
        self.assertContains(self.client.get(url), 'name="sin_metadatos"')
        self.assertNotContains(self.client.get(url.replace(self.ETAPA, 'cb_hallazgos')), 'name="sin_metadatos"')
        self.client.force_login(self.ito1)
        self.assertNotContains(self.client.get(url), 'name="sin_metadatos"')

    def test_foto_con_fecha_pero_sin_gps_se_rechaza(self):
        from PIL import Image
        ex = Image.Exif()
        ex.get_ifd(0x8769)[0x9003] = '2026:03:10 12:30:00'
        r = self.subir(subida(datos=imagen(exif=ex)))
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Foto.objects.exists())

    def test_foto_con_fecha_y_gps_se_acepta(self):
        r = self.subir(subida(datos=imagen(exif=exif_con_gps_y_fecha())))
        self.assertEqual(r.status_code, 200)
        foto = Foto.objects.get()
        self.assertEqual((foto.etapa, foto.exif_lat is not None, foto.exif_fecha is not None), (self.ETAPA, True, True))

    def test_en_las_demas_etapas_tambien_se_exigen_metadatos(self):
        h = self.hallazgo()
        for etapa in ('general', 'cb_libro', 'cb_hallazgos', h.etapa_fotos):
            self.assertEqual(self.subir(subida(), etapa=etapa).status_code, 400, etapa)
        self.sin_exigencia('cb_hallazgos')
        self.assertEqual(self.subir(subida(), etapa='cb_hallazgos').status_code, 200)

    def test_en_una_subida_multiple_se_guardan_solo_las_validas(self):
        self.client.force_login(self.ito1)
        r = self.client.post(f'/tekon/reportes/construccion-base/{self.v.pk}/fotos/{self.ETAPA}/subir/',
                             {'fotos': [subida('a.jpg'), subida('b.jpg', datos=imagen(exif=exif_con_gps_y_fecha()))]},
                             HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 200)
        self.assertIn('a.jpg', r.json()['message'])
        self.assertEqual(Foto.objects.count(), 1)

    def test_la_galeria_ofrece_siempre_tomar_foto_y_elegir_de_la_galeria(self):
        self.sin_exigencia('cb_hallazgos')
        self.client.force_login(self.ito1)
        con = self.client.get(f'/tekon/reportes/construccion-base/{self.v.pk}/fotos/{self.ETAPA}/')
        self.assertContains(con, 'capture="environment"')
        self.assertContains(con, 'Capturar Imágenes')
        self.assertContains(con, 'Elegir de la galería')      # igual que en PTI; los metadatos se validan al subir
        self.assertContains(con, 'multiple')
        self.assertContains(con, 'fecha y ubicación')         # y se avisa de que se exigen
        sin = self.client.get(f'/tekon/reportes/construccion-base/{self.v.pk}/fotos/cb_hallazgos/')
        self.assertContains(sin, 'capture="environment"')      # también hay botón de cámara
        self.assertContains(sin, 'Capturar Imágenes')
        self.assertContains(sin, 'Elegir de la galería')
        self.assertContains(sin, 'multiple')
        self.assertNotContains(sin, 'fecha y ubicación')

    def test_exigir_metadatos_debe_ser_booleano(self):
        w = obtener('camera_widget')
        self.assertEqual(w.validar_config({'exigir_metadatos': True}), [])
        self.assertTrue(w.validar_config({'exigir_metadatos': 'si'}))

    def test_las_revisiones_copian_las_fotos_sin_exigir_metadatos(self):
        from reg_fotos.servicios import guardar_foto
        guardar_foto(subida(), autor=self.ito1, registro=self.v, etapa=self.ETAPA)   # una foto previa sin EXIF (p. ej. importada)
        rev = revisiones.crear_revision(self.v, self.pmo, 'Copia')
        self.assertEqual(Foto.objects.filter(object_id=rev.pk, etapa=self.ETAPA).count(), 1)


class ActualizarEstandarTests(Base):
    def antigua(self, empresa):
        """Deja la plantilla como la primera versión del estándar: con Seguridad y Cierre, y sin la regla de metadatos."""
        plantilla = Plantilla.objects.get(empresa=empresa, tipo_registro=CLAVE)
        for nombre in ('cb_seguridad', 'cb_cierre'):
            paso = Paso.objects.create(empresa=empresa, nombre=nombre, titulo=nombre)
            PasoAsignado.objects.create(plantilla=plantilla, paso=paso, orden=50)
        pw = Paso.objects.get(empresa=empresa, nombre='cb_actividades').widgets.get(widget_slug='camera_widget')
        pw.config = {'label': 'Fotos', 'foto_min': 1}
        pw.save()
        return plantilla

    def nombres(self, plantilla):
        return [a.paso.nombre for a in plantilla.asignados.select_related('paso').order_by('orden')]

    def test_restaurar_quita_los_pasos_obsoletos_sin_borrarlos_y_deja_el_orden(self):
        plantilla = self.antigua(self.a)
        propio = Paso.objects.create(empresa=self.a, nombre='mio', titulo='Mío')
        PasoAsignado.objects.create(plantilla=plantilla, paso=propio, orden=99)
        sembrar_estandar(self.a, restaurar=True)
        self.assertEqual(self.nombres(plantilla)[:-1], [n for n, *_ in PASOS])
        self.assertEqual(self.nombres(plantilla)[-1], 'mio')   # el paso propio se conserva, al final
        self.assertTrue(Paso.objects.filter(empresa=self.a, nombre='cb_seguridad').exists())   # el paso y sus datos siguen
        camara = self.paso('cb_actividades').widgets.get(widget_slug='camera_widget')
        self.assertEqual((camara.config['foto_min'], camara.config.get('exigir_metadatos', True)), (4, True))

    def test_la_migracion_solo_actualiza_las_copias_de_la_primera_version(self):
        antigua = self.antigua(self.a)
        personalizada = Plantilla.objects.get(empresa=self.b, tipo_registro=CLAVE)
        Paso.objects.get(empresa=self.b, nombre='cb_datos').widgets.all().delete()   # la empresa B editó la suya
        mig = import_module('reg_construccion_base.migrations.0004_actualizar_estandar')
        mig.actualizar(django_apps, None)
        self.assertEqual(self.nombres(antigua), [n for n, *_ in PASOS])
        self.assertEqual(Paso.objects.get(empresa=self.b, nombre='cb_datos').widgets.count(), 0)   # no se pisó
        self.assertEqual(len(self.nombres(personalizada)), len(PASOS))


class AjustesDeContenidoTests(Base):
    def test_la_migracion_desasigna_imagenes_generales_y_renombra_actividades(self):
        plantilla = Plantilla.objects.get(empresa=self.a, tipo_registro=CLAVE)
        paso = Paso.objects.create(empresa=self.a, nombre='cb_fotos', titulo='Imágenes generales')
        PasoAsignado.objects.create(plantilla=plantilla, paso=paso, orden=9)
        Paso.objects.filter(empresa=self.a, nombre='cb_actividades').update(titulo='Actividades ejecutadas')
        Paso.objects.filter(empresa=self.b, nombre='cb_actividades').update(titulo='Mis actividades')   # título editado por la empresa
        foto = __import__('reg_fotos.servicios', fromlist=['guardar_foto']).guardar_foto(
            subida(), autor=self.ito1, registro=self.v, etapa='cb_fotos')
        import_module('reg_construccion_base.migrations.0005_ajustes_de_contenido').ajustar(django_apps, None)
        self.assertFalse(PasoAsignado.objects.filter(plantilla=plantilla, paso=paso).exists())
        self.assertTrue(Paso.objects.filter(pk=paso.pk).exists())          # el paso no se borra
        self.assertTrue(Foto.objects.filter(pk=foto.pk).exists())          # ni sus fotos
        self.assertEqual(self.paso('cb_actividades').titulo, 'Actividades')
        self.assertEqual(self.paso('cb_actividades', self.b).titulo, 'Mis actividades')   # no se pisa lo editado

    def test_el_paso_se_llama_actividades(self):
        titulos = {n: t for n, t, *_ in PASOS}
        self.assertEqual(titulos['cb_actividades'], 'Actividades')
        self.assertNotIn('cb_fotos', titulos)


class InsigniaDelLibroTests(Base):
    def botones(self, paso):
        resumen = pasos.resumen(self.v, CLAVE, self.pmo, False)
        return next(p for p in resumen if p['paso'].nombre == paso)['botones']

    def test_el_libro_de_obras_lleva_su_nombre_en_la_esquina(self):
        libro = next(b for b in self.botones('cb_instrucciones') if b['slug'] == 'camera_libro_widget')
        self.assertEqual((libro['insignia'], libro['insignia_texto']), ('Libro de Obras', True))
        from reg_fotos.servicios import guardar_foto
        guardar_foto(subida(), autor=self.ito1, registro=self.v, etapa='cb_libro')
        libro = next(b for b in self.botones('cb_instrucciones') if b['slug'] == 'camera_libro_widget')
        self.assertEqual((libro['insignia'], libro['conteo']), ('Libro de Obras', ''))   # sin contador

    def test_las_demas_camaras_siguen_con_su_contador(self):
        camara = next(b for b in self.botones('cb_actividades') if b['slug'] == 'camera_widget')
        self.assertEqual((camara['insignia'], camara['insignia_texto']), ('0/4', False))

    def test_la_pantalla_pinta_el_texto_y_el_aria_label_lleva_el_conteo(self):
        self.client.force_login(self.pmo)
        r = self.client.get(f'/tekon/reportes/construccion-base/{self.v.pk}/')
        self.assertContains(r, '>Libro de Obras</span>')
        self.assertContains(r, 'aria-label="Imágenes de las actividades (0/4)"')

    def test_la_configuracion_puede_poner_otro_texto(self):
        w = obtener('camera_widget')
        self.assertEqual(w.validar_config({'insignia': 'Planos'}), [])
        self.assertTrue(w.validar_config({'insignia': 5}))
        self.assertTrue(w.validar_config({'insignia': 'x' * 31}))
        pw = self.paso('cb_hallazgos').widgets.get(widget_slug='camera_widget')
        pw.config = {**pw.config, 'insignia': 'Evidencia'}
        pw.save()
        b = next(b for b in self.botones('cb_hallazgos') if b['slug'] == 'camera_widget')
        self.assertEqual((b['insignia'], b['insignia_texto']), ('Evidencia', True))


class MenuAgrupadoTests(Base):
    def items(self, user):
        self.client.force_login(user)
        return self.client.get('/tekon/reportes/').context['menu_lateral']

    def test_supervision_campo_y_hallazgos_van_bajo_el_encabezado_supervision(self):
        items = self.items(self.pmo)
        agrupados = [(i['nombre'], i['seccion']) for i in items if i['seccion'] == 'Supervisión']
        self.assertEqual(agrupados, [('Sitios', 'Supervisión'), ('Supervisión Campo', 'Supervisión'), ('Observaciones', 'Supervisión')])   # Sitios = Reportes → Proyectos
        nombres = [i['nombre'] for i in items]
        # el grupo es contiguo y va después de las entradas sin sección
        self.assertEqual(nombres.index('Observaciones'), nombres.index('Supervisión Campo') + 1)
        self.assertLess(nombres.index('Construcción'), nombres.index('Supervisión Campo'))

    def test_el_encabezado_se_pinta_una_sola_vez(self):
        self.client.force_login(self.pmo)
        html = self.client.get('/tekon/reportes/').content.decode()
        self.assertEqual(html.count('>Supervisión</div>'), 1)

    def test_si_el_tipo_se_desactiva_desaparece_el_grupo(self):
        tipos.deshabilitar(self.a, CLAVE)
        self.assertEqual([i for i in self.items(self.pmo) if i['seccion'] == 'Supervisión'], [])


class HallazgoSinUbicacionTests(Base):
    def test_el_hallazgo_no_tiene_ubicacion_y_el_formulario_tampoco(self):
        self.assertNotIn('ubicacion', [f.name for f in Hallazgo._meta.get_fields()])
        self.client.force_login(self.ito1)
        r = self.client.get(self.url(f'{self.v.pk}/hallazgos/nuevo/'))
        self.assertNotContains(r, 'Ubicación exacta')
        self.assertNotIn('ubicacion', r.context['form'].fields)

    def test_las_pantallas_con_hallazgos_se_ven_sin_la_ubicacion(self):
        h = self.hallazgo(severidad='critica')
        self.client.force_login(self.pmo)
        for url in (f'/tekon/reportes/hallazgos/{h.pk}/', '/tekon/reportes/hallazgos/', self.url(f'{self.v.pk}/'),
                    '/tekon/reportes/', f'/tekon/reportes/construccion-base/{self.v.pk}/paso/cb_hallazgos/'):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertNotContains(r, 'Ubicación exacta', msg_prefix=url)
        self.assertContains(self.client.get('/tekon/reportes/hallazgos/'), 'Fisura de 2 mm')   # la lista muestra la descripción

    def test_el_pdf_lista_los_hallazgos_sin_columna_de_ubicacion(self):
        self.hallazgo()
        from reg_base.pdf import generar_pdf
        pdf = generar_pdf(self.v, CLAVE, self.pmo, 'Reporte')
        self.assertTrue(pdf.startswith(b'%PDF'))
        w = obtener('hallazgos_widget')
        pw = self.paso('cb_hallazgos').widgets.get(widget_slug='hallazgos_widget')
        html = w.html_pdf(pw, {}, mock.Mock(registro=self.v), None)
        self.assertIn('OBS-001', html)
        self.assertNotIn('Ubicación', html)

    def test_la_migracion_actualiza_el_texto_del_paso_solo_si_es_el_estandar(self):
        mig = import_module('reg_construccion_base.migrations.0006_quitar_ubicacion_del_hallazgo')
        Paso.objects.filter(empresa=self.a, nombre='cb_hallazgos').update(descripcion=mig.ANTES)
        Paso.objects.filter(empresa=self.b, nombre='cb_hallazgos').update(descripcion='Texto propio')
        mig.actualizar_texto(django_apps, None)
        self.assertEqual(self.paso('cb_hallazgos').descripcion, mig.AHORA)
        self.assertEqual(self.paso('cb_hallazgos', self.b).descripcion, 'Texto propio')
