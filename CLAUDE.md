# SkyGroup — reglas del proyecto

## Ser administrador no es parte de la RACI (pero un administrador puede tener cargo)
Lo que queda fuera de la RACI es el **papel** de superusuario o de administrador de sistema, no la persona. La RACI son solo
los cuatro **Roles** de `RolBase` (Coordinador, Ejecutor, Especialista, Observador); «Administrador» y «Superusuario» no se
listan como un Rol más. Hay dos casos distintos:
- **Administrador sin cargo:** no está en la RACI.
- **Administrador con cargo** (p. ej. Coordinador y administrador): está en la RACI **por su cargo**, que se muestra y cuenta
  como el de cualquiera; la administración se suma aparte y no cambia su nivel.

Detalle en `ROLES.md`.

## El módulo se llama «Reportes» (código `reg`)
En toda la interfaz el módulo es **Reportes** y cada elemento es **un reporte** (TX/TSS, Construcción, Supervisión Campo…;
«Tipos de reporte», «Nuevo reporte», «Concluir reporte»). Su ruta es `/<empresa>/reportes/…`; las antiguas `/registros/…`
redirigen con 301 (`reg_base.views.redirigir_registros`). Lo interno no cambia: apps `reg_*`, ámbito y capacidades `reg.*`,
`Empresa.modulos`, nombres de URL, `.mod-reg`, variables `registro`/`tipo_registro`. **No escribir «Registros» en textos
visibles.** Asistencia conserva su propio «Reportes» / «Mis reportes» (reporte diario); «registro» con otro sentido (alta de
cuenta, fila de un Excel, «Registro fotográfico») no se toca.

## Cargo y Rol (RACI)
**Cargo** = nombre propio de la empresa (`RolEmpresa`), sin nivel. **Rol** = nivel RACI (`RolBase`), que se fija **en cada
módulo** (ámbitos `general`, `reg`, `tar`, `jor`, `apu`): por cargo (`RolEmpresa.roles_modulo`) y con excepción por persona
(`Membresia.roles_modulo`). Se lee siempre con `cuentas.roles.rol_en(membresia, ámbito)` / `rol_cargo(cargo, ámbito)`, nunca
con `rol.rol_base` (solo respaldo). Se edita en la pestaña **Permisos** de cada módulo (fila «Rol») y en Roles de
Tareas y Reportes. «Coordina» ya no es un interruptor: es el Rol Coordinador en ese módulo. Detalle en `ROLES.md`.

**Inicio → Roles** (`panel/views_coordinadores.py`, administradores y superusuario): en Inicio todos entran, así que no hay
participación; solo se fija quién es Coordinador del ámbito `general`, por cargo y con excepción por persona.

**Asistencia → Configuración** (General, Categorías, Etiquetas) es **solo del superusuario** (`jor.config.manage`,
`jor.etiquetas.manage` sin Rol).

**Asistencia no usa el Rol Especialista** (`cuentas.roles.ROLES_FUERA`): no se ofrece y quien lo tenga se lee como Ejecutor.
Las listas de Roles de un ámbito salen de `opciones_rol(ámbito)`.

**En Asistencia el Coordinador no lleva jornada propia**: no tiene Mi jornada, Mis reportes, Mis ausencias ni Calendario
(`jor.fichar`, `jor.ausencias.solicitar`, `jor.calendario.ver`).

**Hilos por proyecto:** un directo o un grupo tiene un hilo «General» y uno por proyecto (`Conversacion.proyecto`), con un
selector al abrirlo; en la lista es una sola fila. Se ofrecen los proyectos que la persona ve; un hilo ya creado lo lee
quien lee la conversación. Los canales de proyecto siguen aparte.
**Avatares del chat:** color del Rol en Mensajería (`servicios.colores`); administradores rosa, superusuario ámbar; el de un
grupo, el del Rol de su cargo.
En el chat no se listan conversaciones sin mensajes (General y los grupos sí).
**Grupos** del chat = un canal por cargo (`Conversacion.Tipo.GRUPO`): lo ven las personas del cargo, y el superusuario y los
administradores ven todos; el buscador encuentra personas y grupos. Qué cargos tienen grupo se fija en **Mensajería →
Permisos** (`RolEmpresa.grupo_chat`). Con «@», en un canal de proyecto se puede mencionar a
cualquiera que participe en Mensajería y la mención le da acceso a ese canal; los directos siguen siendo de dos.

**Mensajería** tiene su propio Rol (ámbito `msj`; sin fijar usa el de Inicio, `cuentas.roles.HEREDA`) y su pantalla
**Roles-Mensajería**, que se abre con el botón de la cabecera de la ventana del chat (solo superusuario y administradores).

**Pantalla Roles (Asistencia, Reportes, Tareas y Mensajería comparten una sola: `panel/roles_modulo.py` + `roles_modulo.html`; Tareas
agrega «Asigna»): los administradores van solo en su tarjeta** (no en la de su cargo), con interruptor y selector de Rol.
El que no tiene cargo recibe al incluirlo una membresía con el **cargo interno** «Administrador» (`RolEmpresa.oculto`,
`participacion.membresia_de_administrador`): guarda su Rol en cada módulo, no participa en otros
módulos, no se lista ni se elige (`RolEmpresa.objects` y `empresa.roles` lo excluyen; `RolEmpresa.todos` lo incluye) y en
Usuarios sigue saliendo como administrador sin cargo. Si deja de ser administrador, esa membresía se desactiva.
El encabezado de esa tarjeta fija el **Rol del grupo** (solo el superusuario; `participacion.definir_rol_administradores`,
leído por `cuentas.roles.rol_en`; empieza en **Coordinador**): manda el Rol propio de la persona y, si no tiene, el del
grupo; el de su cargo no cuenta. **Excepción a «la administración no cambia su nivel»** en esos tres módulos (`cuentas.roles.AMBITOS_GRUPO_ADMIN`).

## Colores por Rol (regla de interfaz)
**El cargo es neutro** (`badge-cargo`, gris) en Cargos y en las listas fuera de un módulo. **Usuarios** pinta a cada persona con
el color de su Rol en Inicio (ámbito `general`, el que se fija en Inicio → Roles). **El Rol se
pinta solo dentro del módulo donde se fija** (`{{ m|color_rol:'tar' }}`, `{{ m|avatar_rol:'jor' }}` de `panel/templatetags/interfaz.py`;
la cabecera usa `mi_cargo_clase`). No usar `badge-rol-N` para un cargo sin indicar su ámbito.

Los colores identifican **quién accede**. Al agregar o cambiar pantallas, menús o insignias, respétalos:

| Nivel | Color | Clase CSS | Dónde |
|---|---|---|---|
| Rol Coordinador (A), dentro de un módulo | violeta | `badge-rol-0` | avatares e insignias del módulo |
| Ejecutor (R) / Especialista (C) / Observador (I) | azul / verde / gris | `badge-rol-1` / `-2` / `-3` | ídem |
| Administrador de sistema | rosa | `badge-plat-admin` | cabecera, lista de Administradores |
| Superusuario | ámbar | `badge-plat-super` | cabecera, lista de Administradores |

No usar estos colores para otra cosa (el rojo es solo para errores/«Bloqueado»; el azul de marca no identifica un rol).
Las clases viven en `theme/static_src/src/styles.css`; tras tocarlas, recompilar con `cd theme/static_src && npm run build`.

### Barra lateral: puntos de acceso (superusuario y administradores)
Las entradas del menú **no** llevan contorno ni fondo de color según quién accede. Solo el superusuario y los administradores de sistema ven, a la derecha de cada
entrada, puntos que dicen quién puede abrirla (`panel/menu.py::_marcar_accesos`): **violeta** Coordinador, **azul** Ejecutor,
**verde** Especialista, **gris** Observador (por sus permisos de partida), **rosa** administrador de sistema; **ámbar**
solo en lo exclusivo del superusuario. Debajo del menú ven el resumen de Roles (`components/leyenda_roles.html`). Los demás no ven marcas, y la línea del superusuario del resumen solo la ve él. Lo que abre cualquiera
lleva los puntos de todos. **Usuarios, Cargos, Alta por dominio y Marca no son del Coordinador** (administradores y superusuario);
**Proyectos, Contratistas y Sedes** los ve todo Rol (`*.view`) y los crea o edita solo el Coordinador y el administrador
(`*.manage`; las pantallas ocultan las acciones). Quien pertenece a un contratista solo ve el suyo.

Cada entrada tiene un `nivel` interno del que salen los puntos: se calcula de su `capacidad`, `solo_admin=True` o
`solo_superusuario=True` (`registrar_item`); las creadas a mano en `_items_config`, `construir_menu` y `_items_plataforma` deben
pasar `nivel=` con `_nivel_item(...)`.

### Barra lateral: secciones, orden y buscador
- **Secciones**: una entrada sin `seccion` va antes de todas las que la llevan; si va después, queda bajo el encabezado
  anterior. Al registrar entradas de gestión (Participantes, Imágenes…) darles su `seccion` (p. ej. «Gestión»); el shell
  pinta una línea simple cuando se vuelve a entradas sin sección.
- **Orden**: la primera entrada visible es a la que lleva el selector de aplicaciones: debe ser la pantalla de trabajo
  (Tareas abre en Tablero), no un resumen. Excepción: Reportes abre en Resumen, porque ningún tipo de reporte (TX/TSS, Construcción…) debe quedar como prioritario. Dentro de un mismo menú, **cada entrada con su propio icono**.
- **Secciones en todos los módulos, en este orden**: pantallas de trabajo (sin título) → Consulta/Reportes → **Gestión** (operar
  datos de la empresa) → **Ajustes** (configuración de la empresa) → Administración (superusuario, la pone el shell). Una
  sección con una sola entrada pierde su título (`_sin_secciones_solas` en `panel/menu.py`).
- **Varias entradas = una pantalla con pestañas**: cuando listas casi iguales (mismo objeto, otro filtro) ocupaban varias
  entradas, se fusionan en una con `{% encabezado … pestanas=pestanas %}` o `{% pestanas pestanas %}`
  (`templates/components/pestanas.html`; lista `[{nombre, url, activa}]`). La entrada apunta a la primera pestaña y las demás
  rutas se registran con `activo_en`; las URLs de siempre se conservan. Ejemplo: Tareas → **Tickets** (Míos · Seguimiento ·
  Archivados, `tar_tickets/views.py::_pestanas_tickets`). Otras ya hechas: Reportes → **TX/TSS** (una pestaña por tipo de
  proyecto), **Configuración** (Tipos de reporte · Pasos · Plantillas · Tipos de proyecto, que enlaza a Proyectos → Tipos, la
  única pantalla que los gestiona), Supervisión Gabinete → **Informes / Línea base**; Asistencia → **Reportes** (cada pestaña
  exige su permiso; la entrada abre la primera visible) y **Jornadas** (Jornadas · Ausencias · Excepciones, con contador de
  pendientes; las propias son «Mi jornada», «Mis reportes» y «Mis ausencias»). En Asistencia **«equipo» es el dispositivo de
  marcación** (computador/celular habitual), nunca el grupo de personas, que es el «personal»; APU → **Catálogo** (Insumos · Categorías). Una pantalla larga se
  **Eliminados / Borrados** (solo superusuario) son una pestaña de la misma lista (`?ver=eliminados`, `panel.views.pestanas_eliminados`
  en Usuarios y Contratistas; `?ver=borrados` en TX/TSS), no un bloque al pie. Una pantalla larga se
  divide en secciones con `.segmentado` y `?sec=` (Estadísticas de Asistencia) o `?panel=` (Resumen de Reportes con 3+ paneles).
- **Buscador Ctrl/⌘ K** (`#paleta` en `shell.html`, código en `shell.js`): lista las mismas entradas del menú de todos los
  módulos que la persona puede abrir (`construir_menu()['paleta']`). No tiene lista propia: una entrada nueva aparece sola.
- **Módulos siempre a la vista**: arriba de la barra lateral hay una fila de iconos (Inicio y cada módulo habilitado, con el activo
  marcado) para cambiar de módulo con un clic; el selector de la cabecera se conserva. Sale de `apps_menu`: un módulo nuevo aparece solo.
- La entrada **Roles** va siempre alineada al pie de la barra lateral, en todos los módulos (`_roles_al_pie`).
- El logo de la barra lateral lleva a Inicio; en el móvil el menú se cierra al tocar una entrada.

### Cabecera
Bajo el nombre del usuario (arriba a la derecha) se muestra su **cargo** en la empresa activa (neutro; con el color de su Rol dentro de un módulo); si no
tiene cargo, su papel de plataforma («Administrador» rosa). **Un superusuario siempre se identifica como «Superusuario»
(ámbar)**, aunque además sea miembro con un cargo. Lo provee `empresas.context_processors.papel_plataforma`
(`mi_cargo`, `papel_plataforma`).

### Superusuario que además es miembro de una empresa
Un superusuario **se ve como «Superusuario» (ámbar)**, no como administrador. Solo se ve como **«Administrador» (rosa)** si
además está asignado como administrador de esa empresa (`Membresia.es_admin_aqui`). En Usuarios, los administradores sin cargo
salen como filas de la tabla (rosa; más la ámbar si además es superusuario). Un superusuario que no tiene cargo ni está
asignado como administrador de esa empresa **no se lista** (no recibe mensajes ni tareas);
en la lista de Administradores (plataforma) también se muestran ambas insignias. Usar siempre las propiedades de `Membresia`
al mostrar cargo o color de una persona, nunca `m.rol.nombre` / `badge-rol-{{ m.rol.jerarquia }}` directamente:
`m.cargo_visible`, `m.clase_color`, `m.clase_avatar`. En Usuarios su cargo no es editable (se muestra fijo) y, además de
la insignia de plataforma, se muestra la de su cargo con el color de su nivel (`m.cargo_adicional`,
`m.clase_cargo_adicional`).

Ser administrador de la empresa **se suma** al cargo: solo el superusuario lo define, con el interruptor «Administrador de
esta empresa» al editar a la persona (o en Plataforma → Administradores). En Usuarios, un miembro que además administra
muestra la insignia rosa «Administrador» junto a su cargo, que sigue siendo editable (`m.es_admin_aqui`).

## Estándar de interfaz (regla única de estilo)

Referencia visual y viva: **`docs/estandar-interfaz.html`** (ábrelo en el navegador; el selector de arriba cambia el color de módulo).
Todo lo nuevo se construye con las clases del sistema y este estándar; no se inventan colores, radios ni sombras por pantalla.
**Excepción: los cards de módulo de Inicio (`.mod-card*`, `home/templates`) no se tocan.**

**Cuatro principios.** (1) Contorno fino de 1 px en todo lo que se toca o agrupa. (2) Color = fondo pastel + texto del color; el relleno
pleno solo al pasar el cursor. (3) El color dice algo: el del módulo (`--mod-soft/-ink/-line`) identifica dónde estás; verde, rojo, ámbar y
azul son solo de estado; violeta, rosa y ámbar de plataforma son de nivel de acceso y no se reutilizan. (4) Formas: píldora (botones,
insignias, segmentado), 12 px (campos, fichas, iconos), 16 px (tarjetas, tablas). Nada más.

- **Botones** (`.btn`): de color = pastel + contorno 1 px + texto del color; al pasar el cursor se rellenan. El principal toma el color del
  módulo; los de estado (`-success`, `-error`, `-warning`, `-info`), el suyo. Fantasma y neutro llevan anillo de 1 px. Una acción principal
  por zona. Nunca `border: 0` ni relleno sólido en reposo. Destructivas siempre con confirmación (toast).
  **Excepciones al estándar (pedidas expresamente; ver «Excepción: botones de los pasos» abajo).**
- **Iconos** (`templates/components/icon.html`, trazo 1,8, sin relleno; 16 px junto a texto, 20 en botones de icono, 24 en encabezados,
  32 en tarjetas de módulo). Acciones repetidas en filas = solo icono con `title` y `aria-label` (nunca texto ni `▲ ▼ ✕ ✓`).
  Color por significado: ver/abrir/info = **azul**; editar/renombrar = **turquesa** (`--edit`); guardar/confirmar/agregar = **verde**;
  eliminar/borrar/error = **rojo intenso**, en botón de fila **solo el icono** (sin fondo ni contorno) y en una ficha con pastel + contorno;
  neutro/mover/fusionar/copiar = gris (copiar pasa a check verde 1,5 s); encabezados, vacíos e IA = color del módulo en ficha.
  **Icono de PDF** (`name="pdf"`): siempre con el **color propio de PDF, rojo `#d93025`** (fijo dentro de `icon.html`, no hereda el color del botón ni
  el de «error»). Va en botones de «Generar PDF» / «Descargar PDF», con o sin texto, en cualquier módulo; no se le pone `icono-ver` ni otra clase de color.
  Ficha de icono (avisos, estados, tarjetas): 38 px, 12 px de radio, pastel + contorno 1 px. Persona = círculo con iniciales.
- **Campos** (`.input`, `.select`, `.textarea`, también filtros): borde 1 px del color del módulo; al enfocar, color pleno y halo. Elegir una
  opción entre 2–4 = **control segmentado** (`.segmentado`: pista con contorno, activa = pastel + tinta + contorno), no un desplegable.
- **Interruptor**: `role="switch"`; apagado gris con contorno; encendido pastel verde + perilla verde + check; pequeño en tablas.
  Un cambio que afecta a otra persona pide confirmación en toast.
- **Tarjetas y tablas** (`.card`, `.superficie`, `.table-card`): 16 px, filete 1 px del módulo (`--elev-1/-2`) y sombra corta; las que son
  enlace (`.card-enlace`) suben 2 px al pasar el cursor. Recuadros de dato `.dato-tile` (el principal `.dato-tile-fuerte`).
  Tabla: cabecera propia, títulos en gris pequeño, línea tenue entre filas, acciones en la última columna solo con iconos.
- **Estado en filas**: franja izquierda de 4 px + fondo al 6 % + línea teñida + **insignia con icono y texto** (nunca solo color).
  Concluido/completo = verde, parcial = ámbar, vacío/sin precio = rojo, sin estado = neutro. Variante sobria (listas largas): solo franja.
- **Insignias y píldoras**: pastel + contorno fino + texto en negrita; `.dato-resumen` para cifras con punto de estado. Los cargos conservan
  `badge-rol-*`.
- **Miniaturas**: recorte centrado (`object-fit: cover`), carga diferida y `alt` siempre; 12 px de radio y contorno del módulo. Tres formatos:
  cuadrada 88 px (adjuntos), tarjeta de galería 4:3 (Reportes → Imágenes) y chat (≤ 220 px). Estados: normal, hover (zoom 5 % + ojo),
  elegida, cargando, archivo, error y «+N». Acciones sobre la imagen en cuadros de 24 px; quitar = único rojo, solo icono.
- **Mensajes**: ver la sección siguiente (toast con superficie del 9 % del color del estado, contorno, ficha, título + detalle, acción
  opcional, cierre con icono y barra de tiempo que se pausa al pasar el cursor).
- **Estructura de pantalla**: enlace de vuelta, título de 24 px + descripción corta + acciones (una principal), resumen en recuadros, luego
  tablas o tarjetas. Se abre con `{% load interfaz %}{% encabezado titulo="…" descripcion="…" %}acciones{% endencabezado %}`
  (migas incluidas; `templates/components/encabezado.html`). Pantalla nueva = con el componente. Ya migrado: `panel` (sin Usuarios), `tar_tickets`
  (menos detalle y resumen), `jor_*` (listas, ajustes y formularios; no Mi jornada, Resumen, Estadísticas, Equipo ni mapa) y las
  pantallas simples de `reg_*` y `proyectos`. `apu_*` (migas; su título propio pasó a `h2`). Las pantallas densas de trabajo
  (listas, Resumen de cada módulo, Usuarios, informes) llevan solo las migas con `{% migas titulo="…" %}`, para no quitarles altura.
  Pendientes: Mi jornada, mapa y los pasos de un registro (pantallas de campo).
- Dentro de un módulo (`[data-modulo]`) filete, anillos y campos toman el color del módulo; fuera de uno, gris/marca.
Las clases viven en `theme/static_src/src/styles.css`; tras tocarlas, `cd theme/static_src && npm run build`.

### Excepción: botones de los pasos de un registro
Los botones circulares de la línea de pasos (`.btn.btn-circle.btn-tactil`, `reg_actividades/_boton_paso.html`) **no** siguen el estilo
plano y pastel del estándar. Vale **solo para ellos**: no extenderlo a otros botones sin que se pida, ni «corregirlo» al unificar estilos.
- **Volumen de pulsador:** cara convexa (reflejo arriba, sombra abajo y biseles), canto inferior de 5 px, sombra marcada; al presionar se
  hunden. Es la excepción a «sombra corta, sin relieve».
- **Colores vivos y fijos** (se miran en obra, a pleno sol): verde, ámbar y rojo parten de `#22c55e`, `#fbbf24` y `#ef4444`, no de los
  pasteles del tema; icono y contorno oscuros. El opcional sin datos (`.tactil-fijo`) es gris marcado, con contorno. En oscuro: cara
  saturada e icono blanco. Es la excepción a «relleno pastel en reposo».
- Los puntos de la leyenda de la línea de pasos usan **el mismo color que la cara del botón**: ambos salen de `--paso-verde/-ambar/-rojo/-gris`
  (clases `.punto-paso-*`). Para cambiar un color se cambia solo la variable.
- El significado de los colores no cambia (siguen siendo colores de estado). Quedan documentados también en `docs/estandar-interfaz.html`
  (sección 9c). Estilos al final del bloque `.btn-tactil` de `styles.css`.

## El superusuario no figura en las ayudas
Las ayudas y leyendas para usuarios (ventana «?» del tablero —la única ayuda de Tareas—, Roles de Tareas, «¿Qué es RACI?» y las que se
agreguen) no mencionan al superusuario ni las acciones que son solo suyas: para ellas no existe.

## Participación en Tareas
No todos los cargos o personas participan en Tareas. Solo superusuario y administradores de sistema lo definen en
**Tareas → Roles**: un interruptor por cargo (`RolEmpresa.modulos_excluidos`) y excepciones por persona
(`AccesoModulo`); manda la excepción. Quien no participa no entra al módulo, no se le asigna ni recibe sus avisos y no
figura en la leyenda del tablero ni en su ventana «?»; sus tickets anteriores se conservan. No afecta al superusuario; un
administrador de sistema conserva el acceso que le da serlo. En la misma pantalla, el interruptor
**Asigna** (`tar_tickets/asignacion.py`) no guarda un dato aparte: escribe los permisos del cargo o de la persona
(`tar.tickets.assign` y, si no podía crear ni editar, `tar.tickets.create`). **Quien puede asignar ve la columna
Entrada** (`servicios.ve_entrada`). La regla vive en `cuentas/participacion.py`: usarla en toda
lista nueva de personas o cargos del módulo.

**Reportes → Roles** (`reg_base/views_participantes.py`) aplica la misma participación al módulo `reg` y suma
**Rol** (selector por cargo y por persona, reemplaza al antiguo «Coordina»): el Rol Coordinador da en ese módulo los permisos
de Coordinador sin cambiar el cargo. Quien tiene contratista y Rol Coordinador queda acotado: no recibe las de ámbito empresa.

## Cargos y permisos: los cargos en Inicio, los permisos junto a Roles
**Cargos** (crear, editar, eliminar; sin nivel) están en Inicio → Personas y accesos → **Cargos** (`/config/cargos/`, sin pestañas). Los **permisos** ya no se
editan por cargo con todos los módulos juntos: cada módulo tiene su matriz «capacidades × cargos» (`panel/permisos.py`, plantilla
`panel/permisos.html`; la primera fila fija el Rol del cargo en ese módulo; solo se guardan las diferencias con los permisos de ese Rol, `RolPermiso`). Dónde está: Tareas y Reportes →
pestaña **Permisos** junto a Roles (quien gestiona cargos sin ser administrador la ve como entrada propia,
`cuentas.participacion.sin_participantes`); Asistencia y APU → entrada **Permisos** en Ajustes; lo general (Proyectos,
cuentas, empresas, Mensajería) → **Inicio → Roles** (`/config/roles/`), pestaña **Permisos** (`/config/permisos/`); quien gestiona cargos sin ser
administrador la ve como entrada propia. Un módulo nuevo con capacidades suma su URL
`permisos_<módulo>` en `panel/urls.py` y su entrada o pestaña. `/config/cargos/<id>/permisos/` redirige a los generales.
Cambiar el Rol de un cargo (interruptor o selector) devuelve sus permisos de ese ámbito a los del Rol (`restablecer_permisos`).

## Construcción: tabla de ítems y avance (`tabla_avance_widget`)
La estructura (plantilla, ítems, incidencias) la define **solo el administrador de sistema de la empresa o el
superusuario**, con el botón «Editar ítems» del paso; el resto ve la tabla fija y carga el % actual
(`reg.cargar_datos`, que también necesita quien edita para poder guardar). Un sitio sin ítems arranca con la **primera
plantilla** del paso, que queda guardada al guardar el paso.

## Servicios del proyecto (`proyectos.ServicioProyecto`)
Un proyecto puede tener varios **servicios** (construcción, suministro e importación, montaje…), **cada uno con su
contrato**: contratista, monto, plazo y línea base propios. Se gestionan en **Proyectos → detalle → Servicios**
(`proyectos.manage`); el nombre es libre y se cambia cuando se quiera. Un servicio con línea base o reportes no se
elimina, se desactiva.
- **Sin servicios** no se pide nada: al habilitar Gabinete o crear un reporte de campo se crea **«Servicio 1»**
  (`servicio_por_defecto`).
- **Con uno solo no se muestra ni se menciona** en Reportes (formularios, listas, detalle ni PDF); solo con dos o más
  se elige y se nombra. Formularios: `proyectos/eleccion_servicio.py` (`agregar_campo` + `resolver` +
  `servicio_para`, JS `static/js/servicio-proyecto.js`, que también ofrece «Agregar o renombrar servicios» con
  `?next=` a quien tiene `proyectos.manage`). Para mostrar el nombre: `con_varios_servicios` / `nombre_con_servicio`.
- Distinguen por servicio: **Supervisión Gabinete** y los **reportes de campo** (`RegConstruccion.servicio`,
  `RegConstruccionBase.servicio`). TX/TSS y APU no. Gabinete toma de campo las visitas de su servicio y las que no
  tienen servicio.

## Supervisión Gabinete (`reg_gabinete_base`, clave `gabinete-base`)
Informe **semanal** de supervisión hecho en escritorio (PMBOK). **Supervisión Campo no mide avance**: el avance programado y real
nace aquí; las visitas de campo son solo respaldo (actividades, recursos en texto libre, fotos y hallazgos) y campo no se modifica.
- **Primero se habilita el servicio del proyecto** (Línea base → Habilitar, capacidad `reg.gabinete_base.linea_base`;
  `ProyectoGabinete.servicio`, uno por servicio). Informes, numeración y cortes van por servicio. **El contrato no se
  carga**: solo presupuesto del contrato, inicio, plazo, moneda y contratista; luego ítems (Excel o APU), cronograma e hitos.
  Las cifras salen del contrato, nunca de `Proyecto.presupuesto` (inversión).
- **Cronograma**: a mano o **desde MS Project** (XML MSPDI, «Guardar como → XML»; `reg_gabinete_base/project.py`): solo pone
  inicio y fin a los ítems que ya existen, emparejados por código (EDT/WBS o número al comienzo del nombre) o por nombre;
  no crea ítems ni toca cantidades o precios. El `.mpp` no se lee (necesitaría Java/MPXJ en el servidor).
- **Hito** = uno o varios ítems elegidos de la planilla; sin fechas ni estado propios (se calculan).
- **Línea base versionada** (`LineaBase.datos`): cada informe mide contra la versión vigente a su corte. Tras habilitar solo se
  edita con una orden de cambio aprobada sin aplicar; un ítem ya congelado no se borra (cantidad 0).
- Avance por **cantidad ejecutada en la semana**; acumulado calculado. Valor ganado simple (`calculo.py`: PV, EV, SPI, SV); sin
  costo real. Planillas y cambios viven en sus modelos y su estado se evalúa a la fecha de corte.
- **Pantalla de escritorio** (barra lateral de capítulos, botones del estándar; **sin** `.btn-tactil`): capítulos = pasos del motor
  de `reg_actividades` (`estandar.py`, pasos `gb_*`). El PDF (`pdf/reporte.py`) usa los nombres de paso `gb_*`: un paso propio de la
  empresa se ve en pantalla pero no sale en el PDF.

## Mensajes al usuario: siempre en toast (regla de interfaz)

Todo mensaje que la interfaz le muestre a la persona sale como **toast** arriba a la derecha, no como banner dentro de la
página, `alert()` ni `confirm()` del navegador:

- **Avisos** (éxito, error, advertencia, información; también los de acciones AJAX y el progreso de una operación larga):
  `window.avisar(texto, tipo, {fijo, titulo, accion: {texto, alClick}})` de `static/js/shell.js`. `tipo` es `success`, `error`, `warning` o
  `info`. El aviso lleva ficha con icono, **título** (por defecto «Listo», «No se pudo completar», «Atención», «Información») y el `texto`
  como detalle, una acción opcional («Deshacer», «Reintentar», «Ver») y cierre con icono. Se cierra solo (error a los 12 s, el resto a los
  6 s) con una barra de tiempo que se detiene al pasar el cursor; `{fijo: true}` es para el progreso (sin barra): devuelve el elemento, y quien
  lo creó lo actualiza y lo quita (`el.remove()`). `window.Alert` (Tareas) es solo un adaptador de `avisar`; no hay otro sistema de avisos.
  Estilos `.aviso*` y `.ficha*` en `styles.css`.
- **Mensajes de Django** (`messages.success/error/...` en la vista): ya los pinta `templates/shell.html` con el mismo marcado; no
  hace falta nada más.
- **Confirmaciones**: `await window.confirmarUI(mensaje, {titulo, aceptar, tipo})` (Promise<boolean>), con el mismo aspecto (ficha, título,
  mensaje y botones Cancelar + acción). En botones, formularios y `<option>` sin JS propio basta `data-confirmar="…"`. Si el mensaje es
  destructivo, `tipo: 'peligro'` (ficha roja con papelera).
- Si la página se recarga justo después de la acción, el toast se perdería: guardarlo en `sessionStorage` y mostrarlo en
  `DOMContentLoaded` (`window.avisar` se define al terminar de cargar; ver `static/js/reg-imagenes.js`).
- Las respuestas JSON de las vistas llevan un `message` legible y **específico** (qué pasó y por qué), no un «0» a secas;
  el JS lo muestra tal cual en el toast.
- Los errores de validación de un formulario junto a su campo (`templates/components/campos.html`) siguen en línea,
  porque señalan qué campo corregir; el resumen del resultado (guardado, falló) sí va en toast.

**Qué va en toast y qué se queda en línea.** El toast es para el **resultado de una acción** (guardó, falló, se envió): es
momentáneo. Se quedan **en línea** (alerta dentro de la página, con icono) los avisos que describen un **estado que sigue
vigente** y que la persona necesita releer: bloqueos de un registro o paso (`aviso_bloqueo` en `reg_construccion/detalle.html`
y `reg_actividades/paso.html`), advertencias de configuración o seguridad (`panel/almacenamiento.html`), notas de situación
(`jor_diario/inicio.html`), el resultado detallado de una prueba de conexión (`panel/nextcloud.html`, con sus datos) y los
**errores de validación** de un formulario, también los de `non_field_errors` (`panel/correo.html`, `panel/credenciales.html`,
`components/campos.html`), porque señalan qué corregir. Un aviso en línea que describe un estado no se migra a toast: se
perdería a los 6 s. Pendiente de revisar caso por caso (son mensajes de resultado): `proyectos/importar.html`
(si es corto), `apu_catalogo/incidencias.html` (`huerfanos`) y la página de login (mensajes de Django).

## Credenciales de servicios externos (propias de cada empresa)
Las claves de servicios externos (hoy: Google Maps y la API de n8n con que se mide la IA de APU) son **propias de cada
empresa** y nunca se comparten: las carga el superusuario en **empresa → Credenciales** (`/<slug>/config/credenciales/`,
menú «Empresa», contorno ámbar) y viven en `cuentas.models.CredencialesEmpresa` (una por empresa). El `.env`
(`GOOGLE_MAPS_API_KEY`, `N8N_API_URL`, `N8N_API_KEY`) es solo el respaldo del servidor para la empresa que no tiene las
suyas. Para leerlas usar siempre **con la empresa**: `CredencialesEmpresa.clave_google_maps(empresa)` /
`CredencialesEmpresa.n8n_api(empresa)` (o `reg_actividades.mapas.clave_google(empresa)`), nunca `settings.…` directo.
Una credencial nueva = un campo nuevo en ese modelo + su formulario en `panel/forms.py` (`CredencialesForm`); el campo
nunca se muestra entero (solo cómo termina). Los campos de clave deben admitir claves largas (la de n8n es un JWT de ~290).

## Dictado por voz en los textarea
Todo `<textarea>` (también los que se insertan por JS) recibe solo un botón de micrófono: `static/js/dictado.js`
(Web Speech API del navegador; sin soporte, p. ej. Firefox, no aparece). Escribe en la posición del cursor y dispara
`input`. Para excluir uno: `data-sin-dictado`. Estilos `.dictado-*` en `styles.css`. Los errores salen como toast.

## APU (Análisis de Precios Unitarios, módulo `apu`, en Beta)
Se llama **APU** en toda la interfaz. La palabra «especificación» no se usa en este módulo (modelos, URLs, plantillas,
campos ni textos): queda reservada para el futuro módulo de especificaciones. Tampoco se agrega nada a la app `proyectos`;
el APU solo se enlaza al proyecto por FK (`ItemModelo.proyecto`).
- **Apps**: `apu_motor` (cálculo en Python puro, sin país), `apu_catalogo` (insumos, precios, APU = `ItemModelo`,
  perfiles, incidencias por proyecto `ProyectoAPU`, base de APU) y `apu_generador` (asistente con IA, créditos, consumo).
- **Se entra desde el módulo APU** (menú lateral), no desde el proyecto. **Primer paso: habilitar un proyecto para APU**
  (APU → Proyectos → Habilitar, solo quien gestiona perfiles): se elige su perfil de cálculo —siempre uno de la empresa; una
  plantilla se copia—, y la región de sus precios (`ProyectoAPU.region`, editable en Incidencias). La descripción del proyecto es la que ya tiene: no se pide ni se valida al habilitar ni en el generador, y la IA nunca la cuestiona. El generador y «reutilizar» solo trabajan con proyectos
  habilitados (`ProyectoAPU`); sin ninguno, «Nuevo APU» lleva a habilitar. Todo APU pertenece a un proyecto; la base de APU
  se reutiliza en otros proyectos (copia con `origen`) y se puede modificar con un prompt.
- **Plantillas de trabajo y prompts editables** (`PlantillaAPU`, `PromptAPU`; **APU → Plantillas**, solo superusuario): un APU
  no se genera con un prompt «para todo». Se elige un **tipo de trabajo** (obras civiles, montaje mecánico y tuberías,
  eléctrica e instrumentación, mantenimiento…) en el paso 1, y cada plantilla tiene el prompt y el **modelo** (OpenAI, de
  `TarifaModeloIA`; razonamiento) de cada paso. El prompt se arma con casillas (rol, criterios del tipo de trabajo, reglas
  de respuesta, notas); cada guardado es una versión nueva (historial, restaurar) y el editor trae un **banco de pruebas**
  (corre el paso con lo del formulario sin guardar ni cobrar). Django manda `ia.<paso> = {prompt, modelo, razonamiento}` en
  el payload (`apu_generador.ia.config`); sin prompt o modelo el paso se detiene con un aviso, no hay respaldo en n8n. Los
  prompts son genéricos **dentro de su tipo de trabajo** (nunca reglas para una actividad concreta). `APUBorrador.plantilla`
  e `ItemModelo.plantilla` guardan con cuál se generó; `LlamadaIA.prompt_version` con qué versión y modelo. La carga inicial
  está en `apu_catalogo/prompts_semilla.py` (idempotente; parte de `semilla/prompts_base.json`).
- **La IA vive SOLO en n8n** (`n8n/workflows/APU_*.json`, ver su README): Django arma el payload (con el prompt y el modelo de la plantilla), llama con
  `core.n8n.llamar_webhook_seguro` (vía `apu_generador/ia.py`), normaliza y guarda. Nada de SDKs de LLM ni prompts en
  Python. Los workflows se construyen con **nodos nativos editables** (sin nodos Code; el nodo «Prompt · …» de Edit
  Fields solo lee `body.ia.<paso>`; sticky notes) en el n8n de desarrollo (Docker) y luego se migran a producción. Modelo: API de OpenAI.
- **Generador** (`apu_generador`): borrador `APUBorrador` que guarda el paso; cada paso tiene un endpoint «proponer»
  (llama a n8n, no guarda) y otro «guardar» (solo lo marcado). **Sin vuelta atrás**: un paso guardado queda cerrado
  (409) y su URL redirige al paso actual. Si se corta, queda en *Pendientes*.
- **Vocabulario por empresa**: lo confirmado se agrega al catálogo `Insumo` de la empresa (sin duplicar por mayúsculas,
  tildes o espacios) y la IA debe reutilizar el término exacto. La IA pregunta ante dudas (consultas `opciones`/`dato`).
- **Créditos** (`apu_generador/creditos.py`): 1 crédito por generar (al guardar), reutilizar y cada modificación con IA.
  Límite por persona (3/día, 10/mes por defecto) y por empresa (20/día, 100/mes); si la empresa lo agota, nadie genera.
  Superusuario no consume; el administrador no tiene límite personal pero sí consume el de la empresa.
- **Jornada**: si la empresa tiene Asistencia (`jor`), todo APU exige jornada en curso (`acceso_apu`); exentos
  superusuario y administradores. Usar `acceso_apu(...)` en toda vista nueva del módulo, nunca `acceso_modulo` directo.
- **Incidencias por proyecto** (`ProyectoAPU`): ajustes de porcentaje/factor del perfil solo para ese proyecto; el precio
  unitario no se guarda, se calcula con `apu_catalogo.calculo.analizar`.
- **Eliminar un APU** (`apu_lineas:apu_eliminar`): solo quien lo creó (`ItemModelo.creado_por`) y el superusuario —ni siquiera
  otro coordinador o administrador—; un APU sin creador solo lo elimina el superusuario. Se borra su composición, no los
  insumos ni sus precios, y no se puede si otro APU lo usa como sub-análisis. Los botones solo aparecen para quien puede.
- **Semáforo de precios** (excepción a la regla de colores, pedida expresamente): en *APU → lista* la barra izquierda de
  cada fila indica qué tan completos están los precios de sus insumos (sub-análisis incluidos): verde = todos con precio,
  amarillo = faltan algunos, rojo = ninguno tiene precio (`calculo.Analisis.estado_precios`). Son colores de estado
  (`success`/`warning`/`error`), no de nivel de acceso, y siempre van con texto (leyenda, `title` y `sr-only`).
- **Precios estimados por IA**: en el paso de precios, «Sugerir precios con IA» (`apu-precios`, búsqueda web) propone
  precios de los insumos sin precio como **recomendación**: no se guardan solos ni cobran créditos; los que la persona
  acepta se guardan con `PrecioInsumo.estimado=True` y se muestran con la insignia «Estimado» hasta que los corrija.
- **Tokens y costo** (solo superusuario): `LlamadaIA` guarda la ejecución de n8n; el uso se lee de la API de n8n DE LA EMPRESA
  de cada llamada (empresa → Credenciales; el `.env` es el respaldo) y el costo sale de `TarifaModeloIA` (botón «Verificar tarifas»).
