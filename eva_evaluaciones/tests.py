from datetime import date, datetime, timedelta
from io import BytesIO

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook

from cuentas.models import RolEmpresa, User
from cuentas.roles import RolBase
from cuentas.services import agregar_miembro, crear_empresa, rol_por_base
from jor_diario.models import Jornada
from jor_diario.tests import AJUSTES
from jor_empleados.models import Perfil

from . import cuestionario, servicios
from .models import Asignacion, Evaluador, Respuesta, Ronda

DESDE, HASTA = date(2026, 6, 1), date(2026, 11, 30)


def aware(dia, hora=8):
    return timezone.make_aware(datetime(dia.year, dia.month, dia.day, hora))


@override_settings(**AJUSTES)
class EvaluacionesBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = crear_empresa(nombre='Embol', slug='emb', modulos=['jor', 'eva'])
        cls.b = crear_empresa(nombre='Otra', slug='otra', modulos=['jor', 'eva'])
        miembro = RolBase.MIEMBRO
        cls.c_pm = RolEmpresa.objects.create(empresa=cls.a, nombre='Project Manager', rol_base=miembro)
        cls.c_sup = RolEmpresa.objects.create(empresa=cls.a, nombre='Supervisor', rol_base=miembro)
        cls.c_alm = RolEmpresa.objects.create(empresa=cls.a, nombre='Encargado Almacén', rol_base=miembro)
        cls.pm = cls.persona('pm@x.cl', cls.a, cls.c_pm)
        cls.sup = cls.persona('sup@x.cl', cls.a, cls.c_sup)
        cls.alm = cls.persona('alm@x.cl', cls.a, cls.c_alm)
        cls.fuera = cls.persona('fuera@x.cl', cls.a, cls.c_sup)          # jornada fuera del período
        cls.sin = cls.persona('sin@x.cl', cls.a, cls.c_sup)              # nunca inició jornada (igual se evalúa)
        cls.ajeno = cls.persona('ajeno@x.cl', cls.b, rol_por_base(cls.b, miembro))
        for u in (cls.pm, cls.sup, cls.alm):
            cls.jornada(u, cls.a, date(2026, 7, 10))
        cls.jornada(cls.fuera, cls.a, date(2026, 3, 10))
        cls.jornada(cls.ajeno, cls.b, date(2026, 7, 10))
        cls.root = User.objects.create_superuser('root@x.cl', 'x')

    @staticmethod
    def persona(email, empresa, cargo):
        u = User.objects.create_user(email, 'x', first_name=email.split('@')[0].title())
        agregar_miembro(u, empresa, cargo)
        return u

    @staticmethod
    def jornada(user, empresa, dia):
        p = Perfil.de(user.membresias.get(empresa=empresa))
        ini = aware(dia)
        return Jornada.objects.create(empresa=empresa, perfil=p, inicio=ini, fin=ini + timedelta(hours=9),
                                      duracion_min=540, estado='completada')

    def setUp(self):
        cache.clear()

    def nueva_ronda(self, estado=Ronda.Estado.ABIERTA, evaluadores=('Ana', 'Beto')):
        ronda = Ronda.objects.create(empresa=self.a, nombre='2026 S2', desde=DESDE, hasta=HASTA, estado=estado)
        cuestionario.copiar_a(ronda)
        servicios.sincronizar(ronda)
        for nombre in evaluadores:
            ev = Evaluador.objects.create(ronda=ronda, nombre=nombre, email=f'{nombre.lower()}@embol.com')
            servicios.asignar_todos(ev)
        return ronda

    def asignacion(self, ronda, evaluador_nombre, user):
        return Asignacion.objects.get(evaluador__ronda=ronda, evaluador__nombre=evaluador_nombre,
                                      evaluado__perfil__membresia__user=user)

    def datos(self, nota='4', **extra):
        """POST completo para un evaluado sin bloque propio (todas las comunes con `nota`)."""
        post = {'frecuencia': 'semanal', 'c_continuidad': 'Sí'}
        for c in cuestionario.POR_DEFECTO:
            if c['bloque'] == cuestionario.COMUN:
                post[f"c_{c['codigo']}"] = nota
        post.update(extra)
        return post

    def url_publica(self, ev, a=None):
        return f'/emb/evaluacion/{ev.token}/' + (f'{a.pk}/' if a else '')


class QuienSeEvaluaTests(EvaluacionesBase):
    def test_todo_el_personal_activo_de_asistencia_aunque_no_haya_iniciado_jornada(self):
        ronda = self.nueva_ronda()
        nombres = {e.perfil.membresia.user.email for e in ronda.evaluados.all()}
        self.assertEqual(nombres, {'pm@x.cl', 'sup@x.cl', 'alm@x.cl', 'fuera@x.cl', 'sin@x.cl'})

    def test_no_entran_inactivos_ni_otros_roles(self):
        self.sin.membresias.filter(empresa=self.a).update(activa=False)
        User.objects.filter(pk=self.fuera.pk).update(is_active=False)
        jefe = User.objects.create_user('jefe@x.cl', 'x')
        agregar_miembro(jefe, self.a, rol_por_base(self.a, RolBase.COORDINADOR))
        ronda = self.nueva_ronda()
        nombres = {e.perfil.membresia.user.email for e in ronda.evaluados.all()}
        self.assertEqual(nombres, {'pm@x.cl', 'sup@x.cl', 'alm@x.cl'})

    def test_actualizar_suma_nuevos_y_respeta_excluidos(self):
        ronda = self.nueva_ronda()
        e = ronda.evaluados.get(perfil__membresia__user=self.alm)
        e.excluido = True
        e.save()
        nuevo = self.persona('nuevo@x.cl', self.a, self.c_sup)
        self.assertEqual(servicios.sincronizar(ronda), 1)
        self.assertTrue(ronda.evaluados.get(perfil__membresia__user=self.alm).excluido)
        ana = ronda.evaluadores.get(nombre='Ana')
        self.assertTrue(ana.asignaciones.filter(evaluado__perfil__membresia__user=nuevo).exists())

    def test_bloque_por_cargo(self):
        ronda = self.nueva_ronda()
        escala = lambda u: [c.codigo for c in servicios.criterios_para(ronda, ronda.evaluados.get(perfil__membresia__user=u))
                            if c.tipo == 'escala' and c.codigo != 'general']
        self.assertEqual(len(escala(self.pm)), 11)
        self.assertIn('pm_alcance_costo', escala(self.pm))
        self.assertEqual(len(escala(self.sup)), 12)
        self.assertIn('sup_libro_obra', escala(self.sup))
        self.assertEqual(len(escala(self.alm)), 9)

    def test_el_bloque_sale_del_cargo_y_no_del_puesto(self):
        p = Perfil.de(self.pm.membresias.get(empresa=self.a))
        p.cargo = 'Supervisor Mecánico Regional'
        p.save()
        ronda = self.nueva_ronda()
        codigos = [c.codigo for c in servicios.criterios_para(ronda, ronda.evaluados.get(perfil=p))]
        self.assertIn('pm_planificacion', codigos)
        self.assertNotIn('sup_ejecucion', codigos)

    def test_acotar_asignaciones_conserva_las_respondidas(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        a_pm = self.asignacion(ronda, 'Ana', self.pm)
        a_pm.frecuencia, a_pm.completada_en = 'sin_trato', timezone.now()
        a_pm.save()
        solo_sup = ronda.evaluados.get(perfil__membresia__user=self.sup)
        servicios.fijar_asignaciones(ana, [solo_sup.pk])
        ana.refresh_from_db()
        self.assertFalse(ana.evalua_a_todos)
        self.assertEqual({a.evaluado.perfil.membresia.user for a in ana.asignaciones.all()}, {self.pm, self.sup})


class EnlacePublicoTests(EvaluacionesBase):
    def test_lista_sin_sesion_y_registra_acceso(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        r = self.client.get(self.url_publica(ana))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Pm')
        self.assertEqual(r['X-Robots-Tag'], 'noindex, nofollow')
        self.assertEqual(r['Referrer-Policy'], 'same-origin')
        self.assertNotContains(r, 'theme-init.js')                       # siempre en tema claro
        self.assertContains(r, 'data-theme="light"')
        ana.refresh_from_db()
        self.assertEqual(ana.accesos, 1)

    def test_el_formulario_pasa_la_verificacion_csrf_como_en_el_navegador(self):
        """Con «Referrer-Policy: no-referrer» el navegador manda «Origin: null» y Django rechazaba el envío (403)."""
        from django.test import Client
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        a = self.asignacion(ronda, 'Ana', self.alm)
        c = Client(enforce_csrf_checks=True)
        r = c.get(self.url_publica(ana, a))
        self.assertNotIn('no-referrer', r['Referrer-Policy'] + r.content.decode())
        post = self.datos('4', csrfmiddlewaretoken=r.context['csrf_token'])
        r = c.post(self.url_publica(ana, a), post, HTTP_ORIGIN='http://testserver')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Asignacion.objects.get(pk=a.pk).completada)

    def test_token_invalido_otra_empresa_borrador_o_desactivado_es_404(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        self.assertEqual(self.client.get('/emb/evaluacion/no-existe/').status_code, 404)
        self.assertEqual(self.client.get(f'/otra/evaluacion/{ana.token}/').status_code, 404)
        ana.activo = False
        ana.save()
        self.assertEqual(self.client.get(self.url_publica(ana)).status_code, 404)
        borrador = self.nueva_ronda(estado=Ronda.Estado.BORRADOR, evaluadores=('Caro',))
        self.assertEqual(self.client.get(self.url_publica(borrador.evaluadores.get())).status_code, 404)

    def test_no_abre_la_asignacion_de_otro_evaluador(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        de_beto = self.asignacion(ronda, 'Beto', self.alm)
        self.assertEqual(self.client.get(self.url_publica(ana, de_beto)).status_code, 404)
        self.assertEqual(self.client.post(self.url_publica(ana, de_beto), self.datos()).status_code, 404)

    def test_quien_tiene_sesion_en_otra_empresa_tambien_puede_abrirlo(self):
        ronda = self.nueva_ronda()
        self.client.force_login(self.ajeno)
        self.assertEqual(self.client.get(self.url_publica(ronda.evaluadores.get(nombre='Ana'))).status_code, 200)
        self.assertEqual(self.client.get('/emb/evaluaciones/').status_code, 403)   # el resto sigue cerrado

    def test_formulario_muestra_estadisticas_y_el_bloque_del_cargo(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        r = self.client.get(self.url_publica(ana, self.asignacion(ronda, 'Ana', self.sup)))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Lo que registró')
        self.assertContains(r, 'libro de obra')
        self.assertNotContains(r, 'alcance y el costo')

    def test_guardar_completa_y_sigue_con_la_siguiente(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        a = self.asignacion(ronda, 'Ana', self.alm)
        r = self.client.post(self.url_publica(ana, a), self.datos('4', c_calidad='na', c_fortalezas=' Ordenado ', seguir='1'))
        self.assertEqual(r.status_code, 302)
        a.refresh_from_db()
        self.assertTrue(a.completada)
        self.assertEqual(a.respuestas.get(criterio__codigo='calidad').valor_texto, 'N/A')
        self.assertEqual(a.respuestas.get(criterio__codigo='fortalezas').valor_texto, 'Ordenado')
        self.assertFalse(a.respuestas.filter(criterio__codigo='datos_coinciden').exists())   # opcional en blanco
        self.assertRegex(r['Location'], rf'/emb/evaluacion/{ana.token}/\d+/$')

    def test_faltan_obligatorias_no_guarda_nada(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        a = self.asignacion(ronda, 'Ana', self.alm)
        datos = self.datos()
        del datos['c_plazos'], datos['c_continuidad']
        r = self.client.post(self.url_publica(ana, a), datos)
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, 'Elija una opción', status_code=400)
        a.refresh_from_db()
        self.assertFalse(a.completada)
        self.assertFalse(a.respuestas.exists())

    def test_general_no_admite_na_ni_valores_fuera_de_escala(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        a = self.asignacion(ronda, 'Ana', self.alm)
        for malo in ({'c_general': 'na'}, {'c_plazos': '7'}, {'c_continuidad': 'Tal vez'}):
            self.assertEqual(self.client.post(self.url_publica(ana, a), self.datos(**malo)).status_code, 400, malo)

    def test_sin_trato_no_pide_calificaciones(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        a = self.asignacion(ronda, 'Ana', self.pm)
        r = self.client.post(self.url_publica(ana, a), {'frecuencia': 'sin_trato'})
        self.assertEqual(r.status_code, 302)
        a.refresh_from_db()
        self.assertTrue(a.completada and a.sin_trato)
        self.assertFalse(a.respuestas.exists())

    def test_ronda_cerrada_o_vencida_no_acepta_respuestas(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        a = self.asignacion(ronda, 'Ana', self.alm)
        ronda.estado = Ronda.Estado.CERRADA
        ronda.save()
        self.assertEqual(self.client.get(self.url_publica(ana)).status_code, 200)        # ve su lista, sin enlaces
        r = self.client.post(self.url_publica(ana, a), self.datos())
        self.assertRedirects(r, self.url_publica(ana), fetch_redirect_response=False)
        ronda.estado, ronda.vence = Ronda.Estado.ABIERTA, timezone.localdate() - timedelta(days=1)
        ronda.save()
        self.client.post(self.url_publica(ana, a), self.datos())
        a.refresh_from_db()
        self.assertFalse(a.completada)


class ResultadosTests(EvaluacionesBase):
    def responder(self, ronda, evaluador, user, **post):
        a = self.asignacion(ronda, evaluador, user)
        criterios = servicios.criterios_para(ronda, a.evaluado)
        valores = servicios.leer_formulario(post, criterios)
        self.assertEqual(servicios.validar(valores, criterios), {})
        servicios.guardar(a, valores, criterios)

    def test_promedios_excluyen_na_y_sin_trato(self):
        ronda = self.nueva_ronda(evaluadores=('Ana', 'Beto', 'Caro'))
        self.responder(ronda, 'Ana', self.alm, **self.datos('5', c_calidad='na', c_general='5'))
        self.responder(ronda, 'Beto', self.alm, **self.datos('3', c_continuidad='No'))
        self.responder(ronda, 'Caro', self.alm, frecuencia='sin_trato')
        f = next(f for f in servicios.resultados(ronda)['filas'] if f['evaluado'].perfil.membresia.user == self.alm)
        self.assertEqual(f['n'], 2)
        self.assertFalse(f['representativo'])
        calidad = next(x for x in f['competencias'] if x['codigo'] == 'calidad')
        self.assertEqual((calidad['prom'], calidad['n'], calidad['na']), (3, 1, 1))
        self.assertEqual(next(x for x in f['competencias'] if x['codigo'] == 'plazos')['prom'], 4)
        self.assertEqual(f['general'], 5)
        self.assertEqual(f['continuidad_no'], 1)
        self.assertTrue(f['alerta'])
        self.assertEqual(f['del_cargo'], [])

    def test_evaluador_desactivado_no_cuenta(self):
        ronda = self.nueva_ronda()
        self.responder(ronda, 'Ana', self.alm, **self.datos('5'))
        self.responder(ronda, 'Beto', self.alm, **self.datos('1'))
        Evaluador.objects.filter(nombre='Beto').update(activo=False)
        f = next(f for f in servicios.resultados(ronda)['filas'] if f['evaluado'].perfil.membresia.user == self.alm)
        self.assertEqual((f['n'], f['prom_comun']), (1, 5))


class AccesoModuloTests(EvaluacionesBase):
    def test_sin_acceso_no_entra_ni_ve_el_modulo(self):
        self.client.force_login(self.sup)
        self.assertEqual(self.client.get('/emb/evaluaciones/').status_code, 403)
        self.assertEqual(self.client.get('/emb/evaluaciones/acceso/').status_code, 403)
        r = self.client.get('/emb/')
        self.assertNotIn('eva', [a['codigo'] for a in r.context['apps_menu']])
        self.client.force_login(self.root)
        self.assertIn('eva', [a['codigo'] for a in self.client.get('/emb/').context['apps_menu']])

    def test_administrador_entra_siempre(self):
        admin = User.objects.create_user('admin@x.cl', 'x')
        admin.empresas_administradas.add(self.a)
        self.client.force_login(admin)
        self.assertEqual(self.client.get('/emb/evaluaciones/').status_code, 200)
        self.assertEqual(self.client.get('/emb/evaluaciones/acceso/').status_code, 200)

    def test_dar_y_quitar_el_acceso_a_una_persona(self):
        m = self.sup.membresias.get(empresa=self.a)
        self.client.force_login(self.root)
        self.client.post(f'/emb/evaluaciones/acceso/{m.pk}/', {'acceso': '1'})
        self.client.force_login(self.sup)
        self.assertEqual(self.client.get('/emb/evaluaciones/').status_code, 200)
        self.assertEqual(self.client.get('/emb/evaluaciones/acceso/').status_code, 403)   # el acceso no se delega
        self.client.force_login(self.root)
        self.client.post(f'/emb/evaluaciones/acceso/{m.pk}/', {'acceso': '0'})
        self.client.force_login(self.sup)
        self.assertEqual(self.client.get('/emb/evaluaciones/').status_code, 403)

    def test_empresa_sin_el_modulo_es_404(self):
        type(self.a).objects.filter(pk=self.a.pk).update(modulos=['jor'])
        cache.clear()
        self.client.force_login(self.root)
        self.assertEqual(self.client.get('/emb/evaluaciones/').status_code, 404)


class AdministracionTests(EvaluacionesBase):

    def test_crear_ronda_copia_cuestionario_y_carga_evaluados(self):
        self.client.force_login(self.root)
        r = self.client.post('/emb/evaluaciones/nueva/', {'nombre': 'S2', 'desde': '2026-06-01', 'hasta': '2026-11-30'})
        ronda = Ronda.objects.get(nombre='S2')
        self.assertRedirects(r, f'/emb/evaluaciones/{ronda.pk}/', fetch_redirect_response=False)
        self.assertEqual(ronda.criterios.count(), len(cuestionario.POR_DEFECTO))
        self.assertEqual(ronda.evaluados.count(), 5)
        self.assertEqual(ronda.estado, Ronda.Estado.BORRADOR)

    def test_agregar_evaluadores_e_invitar(self):
        ronda = self.nueva_ronda(evaluadores=())
        self.client.force_login(self.root)
        self.client.post(f'/emb/evaluaciones/{ronda.pk}/evaluadores/agregar/',
                         {'lineas': 'ana@embol.com\n"Pérez, Beto" <Beto@Embol.com>; ana@embol.com'})
        self.assertEqual(set(ronda.evaluadores.values_list('email', flat=True)), {'ana@embol.com', 'beto@embol.com'})
        self.assertFalse(ronda.evaluadores.exclude(nombre='').exists())   # solo el correo: el nombre lo pone él
        self.assertEqual(Asignacion.objects.filter(evaluador__ronda=ronda).count(), 10)   # 2 evaluadores × 5 evaluados
        self.client.post(f'/emb/evaluaciones/{ronda.pk}/evaluadores/invitar/')
        self.assertEqual(len(mail.outbox), 2)
        ana = ronda.evaluadores.get(email='ana@embol.com')
        cuerpo = next(m.body for m in mail.outbox if m.to == ['ana@embol.com'])
        self.assertTrue(cuerpo.startswith('Hola:'))
        self.assertIn(f'/emb/evaluacion/{ana.token}/', cuerpo)
        ana.refresh_from_db()
        self.assertIsNotNone(ana.invitado_en)
        self.client.post(f'/emb/evaluaciones/{ronda.pk}/evaluadores/invitar/')
        self.assertEqual(len(mail.outbox), 2)                          # ya invitados: no se repite

    def test_correo_invalido_no_agrega_a_nadie(self):
        ronda = self.nueva_ronda(evaluadores=())
        self.client.force_login(self.root)
        self.client.post(f'/emb/evaluaciones/{ronda.pk}/evaluadores/agregar/', {'lineas': 'ana@embol.com\nbeto@embol'})
        self.assertEqual(ronda.evaluadores.count(), 0)

    def test_marcas_del_borrador_local(self):
        """El borrador en localStorage (static/js/eva-evaluacion-borrador.js) se apoya en estas marcas."""
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        a = self.asignacion(ronda, 'Ana', self.alm)
        lista = self.client.get(self.url_publica(ana))
        self.assertContains(lista, 'eva-evaluacion-borrador.js')
        self.assertContains(lista, f'data-borrador="{a.pk}"')
        self.assertContains(lista, 'data-estado-borrador hidden')
        ficha = self.client.get(self.url_publica(ana, a))
        self.assertContains(ficha, f'data-asignacion="{a.pk}"')
        self.assertNotContains(ficha, 'data-hay-errores')
        r = self.client.post(self.url_publica(ana, a), {'frecuencia': 'semanal'})   # incompleto: vuelve con errores
        self.assertContains(r, 'data-hay-errores', status_code=400)

    def test_el_evaluador_completa_sus_datos_si_quiere(self):
        ronda = self.nueva_ronda(evaluadores=())
        ev = Evaluador.objects.create(ronda=ronda, email='ana@embol.com')
        servicios.asignar_todos(ev)
        r = self.client.get(self.url_publica(ev))
        self.assertContains(r, 'Antes de empezar, escriba sus iniciales')
        a = ev.asignaciones.first()
        self.assertNotContains(r, self.url_publica(ev, a))                       # sin iniciales no se abre la lista
        self.assertRedirects(self.client.get(self.url_publica(ev, a)), self.url_publica(ev))
        self.client.post(self.url_publica(ev) + 'datos/', {'nombre': '  ', 'cargo': 'Proyectos'})   # obligatorias
        ev.refresh_from_db()
        self.assertEqual(ev.nombre, '')
        self.client.post(self.url_publica(ev) + 'datos/', {'nombre': ' a p ', 'cargo': 'Proyectos'})
        ev.refresh_from_db()
        self.assertEqual((ev.nombre, ev.cargo), ('AP', 'Proyectos'))
        self.assertContains(self.client.get(self.url_publica(ev)), 'Hola, AP')
        self.client.post(self.url_publica(ev) + 'datos/', {'nombre': '', 'cargo': ''})   # no se pueden borrar
        ev.refresh_from_db()
        self.assertEqual(ev.nombre_visible, 'AP')
        self.assertEqual(self.client.get(self.url_publica(ev, a)).status_code, 200)   # con iniciales, ya evalúa

    def test_no_invita_con_la_ronda_en_borrador(self):
        ronda = self.nueva_ronda(estado=Ronda.Estado.BORRADOR)
        self.client.force_login(self.root)
        self.client.post(f'/emb/evaluaciones/{ronda.pk}/evaluadores/invitar/')
        self.assertEqual(len(mail.outbox), 0)

    def test_regenerar_enlace_invalida_el_anterior(self):
        ronda = self.nueva_ronda()
        ana = ronda.evaluadores.get(nombre='Ana')
        viejo = ana.token
        self.client.force_login(self.root)
        self.client.post(f'/emb/evaluaciones/{ronda.pk}/evaluadores/{ana.pk}/accion/', {'accion': 'regenerar'})
        self.client.logout()
        self.assertEqual(self.client.get(f'/emb/evaluacion/{viejo}/').status_code, 404)

    def test_pantallas_y_descargas(self):
        ronda = self.nueva_ronda()
        a = self.asignacion(ronda, 'Ana', self.sup)
        criterios = servicios.criterios_para(ronda, a.evaluado)
        datos = self.datos('4', c_sup_ejecucion='5', c_sup_libro_obra='3', c_sup_registro='4', c_mejoras='Más fotos')
        servicios.guardar(a, servicios.leer_formulario(datos, criterios), criterios)
        self.client.force_login(self.root)
        base = f'/emb/evaluaciones/{ronda.pk}/'
        for ruta in ('', 'evaluados/', 'cuestionario/', 'resultados/', f'resultados/?persona={a.evaluado_id}'):
            self.assertEqual(self.client.get(base + ruta).status_code, 200, ruta)
        self.assertContains(self.client.get(base + f'resultados/?persona={a.evaluado_id}'), 'Más fotos')
        r = self.client.get(base + 'resultados/respuestas.xlsx')
        wb = load_workbook(BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ['Resumen', 'Competencias', 'Respuestas'])
        self.assertEqual(wb['Respuestas'].max_row, 2)
        r = self.client.get(base + 'resultados/informe.pdf')
        self.assertEqual(r['Content-Type'], 'application/pdf')
        self.assertTrue(r.content.startswith(b'%PDF'))

    def test_ronda_con_respuestas_no_se_elimina(self):
        ronda = self.nueva_ronda()
        a = self.asignacion(ronda, 'Ana', self.pm)
        a.frecuencia, a.completada_en = 'sin_trato', timezone.now()
        a.save()
        self.client.force_login(self.root)
        self.client.post(f'/emb/evaluaciones/{ronda.pk}/eliminar/')
        self.assertTrue(Ronda.objects.filter(pk=ronda.pk).exists())
