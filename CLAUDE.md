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
  única pantalla que los gestiona), Supervisión Gabinete → **Reportes / Línea base**; Asistencia → **Reportes** (cada pestaña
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
- **Menú lateral contraíble** (escritorio): la flecha dentro de la barra, en la fila del logo (contraída, bajo el icono de inicio; `.sb-toggle`, `data-accion="colapsar-menu"`) deja solo los iconos (4,5 rem) y
  el estado se recuerda en `localStorage` (`menu-colapsado`, clase `sidebar-colapsado` en `<html>`, puesta por `theme-init.js`). Todo texto
  del menú que deba ocultarse al contraer lleva la clase `sb-texto`; cada entrada lleva `title` con su nombre.
  **Se contrae solo** en una pantalla con tabla ancha: el contenedor lleva `data-menu-auto` (hoy Usuarios y la tabla del Resumen de Reportes) y, si su contenido no entra a lo
  ancho con el menú abierto, `shell.js` lo contrae sin guardarlo (otra pantalla vuelve a lo que la persona eligió); si ella lo abre a mano, no se
  vuelve a contraer en esa pantalla. Solo en escritorio.
  **Tabla → tarjetas:** cuando una tabla ancha ya no entra ni con el menú contraído, se muestra como tarjetas (Usuarios bajo `xl`, 1280 px; la
  tabla del Resumen de Reportes bajo 1100 px: un bloque por proyecto y una tarjeta por servicio, con la misma franja de color). Se hace con
  dos marcados (`max-…:hidden` / `min-…:hidden`), no con una tabla que se reacomoda.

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
- **Campos** (`.input`, `.select`, `.textarea`, también filtros): borde 1 px del color del módulo; al enfocar, color pleno y halo. **Un campo envuelto (`<label class="input"><input></label>`) lleva el halo solo en el envoltorio (`:focus-within`); el `<input>` de adentro nunca dibuja contorno propio** (regla `.input > input:focus-visible { outline: 0 }`): si se ve un segundo recuadro dentro del campo al enfocar, es el `:focus-visible` global. Elegir una
  opción entre 2–4 = **control segmentado** (`.segmentado`: pista con contorno, activa = pastel + tinta + contorno), no un desplegable.
- **Interruptor**: `role="switch"`; apagado gris con contorno; encendido pastel verde + perilla verde + check; pequeño en tablas.
  Un cambio que afecta a otra persona pide confirmación en toast.
- **Tarjetas y tablas** (`.card`, `.superficie`, `.table-card`): 16 px, filete 1 px del módulo (`--elev-1/-2`) y sombra corta; las que son
  enlace (`.card-enlace`) suben 2 px al pasar el cursor. Recuadros de dato `.dato-tile` (el principal `.dato-tile-fuerte`).
  Tabla: cabecera propia, títulos en gris pequeño, línea tenue entre filas, acciones en la última columna solo con iconos.
- **Arrastrar para ordenar = autoscroll siempre** (regla para todo lo que se arrastre, hoy y en adelante). Se usa `window.autoscrollArrastre`
  de `static/js/shell.js`: `iniciar(lista, item, {extremos})` al empezar (Sortable `onStart` o `dragstart`) y `detener()` al terminar
  (`onEnd` o `dragend`), con `scroll: false` en Sortable (su autoscroll propio no sirve: el encabezado fijo tapa el borde y no pasa del
  primero). Mientras se arrastra, cerca del borde de la caja con scroll (o de la ventana) esta se desplaza sola, más rápido cuanto más cerca,
  aunque el cursor se quede quieto; con `extremos: '<selector de filas>'`, en el tope y con el cursor sobre el encabezado el elemento pasa a ser
  el primero (igual abajo con el último). Lo usan los órdenes de proyectos/servicios (`reg-orden-resumen.js`), el tablero de Tareas
  (`tareas-kanban.js`), la galería de fotos (`reg-fotos.js`) y las fotos del Reporte ejecutivo (`reg-ejecutivo.js`). Un arrastre nuevo debe
  llamarlo, y al cambiar un script estático se sube su `?v=` en la plantilla (el navegador guarda en caché estos archivos).
- **Tablas largas** (listas que crecen con los datos: Resumen de Reportes, Reporte ejecutivo, observaciones, ítems/insumos de APU,
  empresas, administradores): llevan **`.table-card.tabla-larga`**. Se desplaza **toda la página** (nada de scroll interno ni
  `max-h` en la tarjeta) y, al llegar arriba, el **encabezado se queda fijo** (`thead` sticky). En pantalla ancha el recorte es
  `overflow: clip` (conserva las esquinas redondeadas y no crea un contenedor de scroll); en angosta conserva su scroll
  horizontal. Solo para tablas que caben a lo ancho: no usarla en una con más columnas que el ancho (se recortaría), ni en las
  de un asistente o widget de paso. Una tabla **por bloque** (p. ej. una por proyecto) no la lleva. La del Resumen de Reportes
  suma `.tabla-flotante` (filete + sombra amplia: «flota» sobre el fondo); no extender la sombra a otras sin que se pida.
  Las pantallas que llenan la altura bajo sus filtros (Proyectos, Equipo de Asistencia) y la mini-tabla superior de Campo/Gabinete
  conservan su scroll propio (`overflow-auto`/`overflow-y-auto`), pero también fijan su encabezado dentro de su caja.
- **El orden de las listas se recuerda.** Hay dos: el **orden manual** de proyectos (botón de reordenar y arrastrar en Resumen,
  Proyectos, Supervisión Campo y Supervisión Gabinete; `reg_base.OrdenResumen`, se guarda **en el servidor por persona y empresa**, así que la
  acompaña en cualquier navegador) y el **orden por columna** (clic en el encabezado: `?ord=<col>&dir=asc|desc`, tercer clic = `?ord=&dir=`, ver
  `reg_base/lista_sitios.py::ordenar_columnas`), que se guarda **en el navegador** (`localStorage`, `orden-columna:<ruta>`, por pantalla y empresa) con
  `static/js/reg-recordar-orden.js`: entrar sin `ord` aplica el último orden; un `ord` vacío lo borra. Una lista nueva con orden por columna carga ese
  script antes que nada (`extra_scripts`) y deja que el tercer clic mande `ord=` vacío, no ausente.
- **Estado en filas**: franja izquierda de 4 px + fondo al 6 % + línea teñida + **insignia con icono y texto** (nunca solo color).
  Concluido/completo = verde, parcial = ámbar, vacío/sin precio = rojo, sin estado = neutro. Variante sobria (listas largas): solo franja.
- **Insignias y píldoras**: **nunca en dos líneas** (`.badge` lleva `white-space: nowrap` y no se encoge: al achicar el ancho el
  grupo de insignias baja con `flex flex-wrap gap-1` en vez de partir el texto; si una sola es larguísima, `max-w-* truncate` con `title`).
  Pastel + contorno fino + texto en negrita; `.dato-resumen` para cifras con punto de estado. Los cargos conservan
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
contrato**: contratista, monto, plazo y línea base propios. El nombre es el del contrato (no el del proyecto) y se cambia
cuando se quiera. Un servicio con línea base o reportes no se elimina, se desactiva.
  **Respaldo del servicio**: interruptor «Cuenta con contrato» (`ServicioProyecto.con_contrato`, encendido por defecto) y
  **N.º de OC** (`numero_oc`, orden de compra). Con o sin contrato el número de OC **no es obligatorio, pero siempre debería
  registrarse** (los textos lo piden y `ServicioProyecto.respaldo` muestra «sin OC» cuando falta); sin contrato el servicio
  se respalda solo con su OC.
  **Fecha de inicio (orden de proceder)** = `ServicioProyecto.fecha_inicio`, por servicio. **No** va en Reportes →
  Proyectos: se fija en **Supervisión Campo** (lista, servicio elegido; Coordinador y supervisor del servicio) o en
  **Supervisión Gabinete** (Valores del contrato), que la toma del servicio y se la devuelve
  (`reg_base.habilitacion.fijar_inicio`); con la línea base de Gabinete vigente queda fija.
  Una fecha ya fijada solo la cambia el Coordinador (en Campo y en Gabinete); el supervisor la pone si está vacía.
- **Habilitar en Reportes** (Reportes → Proyectos, `reg_base/views_proyectos.py`, capacidad `reg.proyectos.habilitar`):
  antes de supervisar se habilita el proyecto con sus servicios y, por servicio, **qué supervisión** se hace (Campo,
  Gabinete): `reg_base.models.ServicioReportes`, leído con `reg_base.habilitacion` (`servicios_habilitados(empresa,
  'campo'|'gabinete')`, `proyectos_habilitados`). El formulario pide siempre el nombre del servicio y tiene el
  interruptor «Más de un servicio» (no se guarda: sale de cuántos servicios hay).
  Al elegir el proyecto se ve su **Fase** actual y se puede cambiar ahí mismo (queda en `Proyecto.fase`).
  **Quien habilita (Coordinador de Reportes) crea ahí proyecto y contratista** aunque no tenga `proyectos.manage` ni
  `empresas.contratistas.manage` (Rol de Inicio): «＋ Agregar proyecto…» (`proyectos:nuevo`, solo crear, vuelve a Habilitar) y
  «＋ Nuevo contratista…» (`panel:contratista_rapido`). Editar o eliminar proyectos sigue siendo de `proyectos.manage`. Supervisión Campo y Gabinete
  **solo ofrecen lo habilitado y con supervisor** (mientras un servicio no tiene supervisor en su equipo no aparece en
  ninguna de las dos; si ya tiene reportes de Campo o línea base de Gabinete se sigue mostrando: `habilitacion.servicios_habilitados`)
  y no crean «Servicio 1»; apagar una supervisión no borra nada, solo deja de ofrecerla.
  Cada servicio tiene su **equipo** (`reg_base.EquipoServicio`): supervisores (Rol Ejecutor en Reportes) y
  especialistas (Rol Especialista), varios de cada uno. Se fija ahí, **en cada servicio** (pantalla del proyecto en Reportes → Proyectos; al habilitar
  se elige el PMO, que es del proyecto, y luego se va a esa pantalla), y **no** en Supervisión Campo ni Gabinete: el
  responsable de un reporte nuevo sale de `habilitacion.responsable_para` (quien lo crea si es supervisor del servicio;
  si no, el primer supervisor) y todo el equipo ve los reportes de su servicio (`reg_base.alcance.registros_visibles`).
  En Supervisión Campo el supervisor del equipo cambia **solo el Estado** de su servicio (`cambiar_estado`, queda
  `estado_por` y `fecha_estado`; sin estado propio el servicio hereda el del proyecto, `ServicioProyecto.estado_efectivo`);
  la **Fase** y el resto del proyecto los edita el Coordinador (`proyectos.manage`).
  **Proyectos manda:** al cambiar ahí el Estado (editar o importar), los servicios pierden el suyo y vuelven a heredarlo
  (`Proyecto.heredar_estado_en_servicios`).
  Si la empresa usa alguna de las dos, Proyectos → Servicios redirige ahí.
- **La lista de Supervisión Campo tiene una fila por servicio**, como la de Gabinete (`reg_construccion_base/views.py::_filas_servicios`; plantilla
  compartida `reg_base/lista_sitios.html`, que con `ListaSitios.param='servicio'` elige por `?servicio=<id>`; Construcción sigue eligiendo por `?proyecto=`).
  Cada fila lleva sus visitas, observaciones y su inicio (orden de proceder) y, con varios servicios en el proyecto, el nombre del servicio bajo el
  proyecto; los reportes de abajo son solo los del servicio elegido, y su «+» y «Nuevo reporte» crean la visita de **ese** servicio. `?proyecto=` (enlaces
  de antes) abre el primer servicio del proyecto. Una visita sin servicio (anterior a los servicios) cuenta en el primero de su proyecto. La Fase es del
  proyecto (se repite en cada fila de sus servicios); el **Estado es de cada servicio** y se cambia en su fila. En el mapa
  del Resumen (un punto por proyecto), si sus servicios difieren la ficha los lista y el color es el del servicio de la
  última visita.
  **Franja de la fila** (como en Gabinete, `_listo_para_reportar`): verde = tiene todo para reportar (Campo encendido, supervisor y fecha de inicio);
  ámbar = falta la fecha de inicio; rojo = sin supervisor o Campo apagado (con insignia que lo dice). No depende de quien mira.
- **Construcción** (y TX/TSS, que no usa servicios) no pasa por la habilitación: sin servicios crea **«Servicio 1»**
  (`servicio_por_defecto`).
- **Con uno solo no se muestra ni se menciona** en Reportes (formularios, listas, detalle ni PDF); solo con dos o más
  se elige y se nombra. Formularios: `proyectos/eleccion_servicio.py` (`agregar_campo` + `resolver` +
  `servicio_para`, JS `static/js/servicio-proyecto.js`, que también ofrece «Agregar o renombrar servicios» con
  `?next=` a quien tiene `proyectos.manage`). Para mostrar el nombre: `con_varios_servicios` / `nombre_con_servicio`.
- Distinguen por servicio: **Supervisión Gabinete** y los **reportes de campo** (`RegConstruccion.servicio`,
  `RegConstruccionBase.servicio`). TX/TSS y APU no. Gabinete toma de campo las visitas de su servicio y las que no
  tienen servicio.

## Coordinador acotado a sus proyectos (Reportes)
**«Ve todo» (Reportes → Roles)**: interruptor por cargo y por persona con Rol Coordinador (superusuario y administradores). No
guarda un dato aparte: escribe `reg.alcance.todo` (`reg_base/alcance_coordinador.py`); cambiar el Rol lo devuelve al del Rol.
Encendido por defecto. Apagado, el Coordinador queda acotado igual que el PMO de abajo (`habilitacion.pmo_acotado`, que
abarca ambos casos): coordina solo los proyectos donde es PMO, y además ve los reportes de los servicios en cuyo equipo está.
El de un contratista no usa el interruptor (su alcance es el de su contratista).

**PMO con Rol Ejecutor:**
Quien es **PMO** de un proyecto (`ServicioReportes.pmo`, cargo «Project Manager») y tiene el Rol **Ejecutor** en Reportes recibe las
capacidades `reg.*` de Coordinador **salvo las de ámbito empresa** (`reg.alcance.todo`; `cuentas.capacidades.capacidades_de`, `_es_pmo`),
y su **alcance** se limita a los servicios de los proyectos donde es PMO (más los de su equipo): `habilitacion.servicios_del_usuario` ya los suma
(`servicios_pmo`, `es_pmo`). Lo ve todo ahí (Resumen, Campo, Gabinete, Reporte ejecutivo, línea base y su aprobación: `views_base.coordina_en`) y nada
de los demás proyectos; en Reportes → Proyectos solo lista y abre los suyos (`ve_todo` en `views_proyectos`) y **sí habilita proyectos nuevos** (`puede_habilitar_nuevos`): al habilitar, el PMO es obligatorio (para cualquiera): un «Project Manager» sale elegido por defecto y puede cambiarlo; si el acotado deja a otra persona, el proyecto queda fuera de su alcance.
**Solo en sus proyectos** (`habilitacion.pmo_acotado` / `servicios_a_cargo`): estar en el equipo de otro no lo vuelve
Coordinador ahí (en Campo y Gabinete no crea reportes ni prepara líneas base en él salvo que sea supervisor, y el
Reporte ejecutivo es solo de sus proyectos). Sobre un reporte **ya creado** de un servicio de otro proyecto en cuyo
equipo está, **sí** valen sus capacidades de Coordinador (editar, emitir, reabrir, eliminar): así se decidió, no es un hueco.
No cambia ni quita el PMO ni el día de corte semanal (es de toda la empresa): eso es de quien ve todo (`alcance.ve_todo`).
Quien no es PMO, o tiene otro Rol, no cambia. Un Coordinador con «Ve todo» conserva el alcance de toda la empresa (`reg.alcance.todo`, `alcance.ve_todo`).

## Reporte ejecutivo (`reg_ejecutivo`)
Reportes → **Reporte ejecutivo** (Gestión, justo antes de Imágenes; `/<empresa>/reportes/ejecutivo/`). **Es del proyecto, no de un servicio**:
incluye todos sus servicios con Supervisión Gabinete. Se elige el proyecto; «Nuevo reporte ejecutivo» crea el N.º siguiente del proyecto
(`ReporteEjecutivo`: proyecto, `numero`, `fecha` de corte, `fuentes` = {servicio: reporte de Gabinete}) con el **último emitido de cada servicio**
(si no hay emitido, el último borrador; en «Completar» se puede elegir otro por servicio y mover el corte, nunca a futuro). Con un borrador de
base el documento lleva la marca «Borrador». Se descarga en **PDF** (WeasyPrint, láminas 16:9) y **PowerPoint** (python-pptx, objetos nativos
y editables; la curva S es un gráfico real). Estructura del modelo «Reporte diario»: portada **copia exacta de la lámina de título del modelo**
(título fino «Reporte diario ejecutivo #N», subtítulo = nombre del proyecto, trazo rojo, logo de la empresa recompuesto con «Embol S.A.» mayor y
«RedLine» menor (`portada.logo_recompuesto`, solo para la imagen de 549 × 251) y el mosaico de 7 formas; geometría en `reg_ejecutivo/pdf/portada.py`,
compartida por PDF y PowerPoint; Calibri), Desempeño del proyecto (equipo, objetivo, **semáforo vertical** con carcasa y lámparas (`pdf/semaforo.py`),
cuatro tarjetas Económico · Cronograma · Contratos/OCs · Hitos con barras y chips, y cuadrantes Bloqueo · Riesgo · Mitigación · Lookahead), Estado del
reporte, **Avance por servicio** (solo con dos o más servicios), Avance (4 KPI + curva S) y Próximas actividades y Registro fotográfico (6 por hoja).
**Solo el Rol Coordinador** (`reg.ejecutivo.generar`).
- **Desempeño**: la tarjeta «Contratos / OCs» muestra por fila el servicio (con uno solo, el contratista), su N.º de OC («Sin OC» si falta) y el monto. Los cuatro cuadrantes muestran hasta 4 textos y reparten el espacio (`contenido.cuadros`: con mucho texto baja la letra y recién ahí se recorta). El Estado general de la lámina «Estado del reporte» va un párrafo por servicio. Una solicitud de cambio sin precios cargados muestra «—», no 0.
- **Cómo se suma** (`contenido.automatico`): total = Σ presupuestos de contrato; real y plan = Σ ganado (o planificado) / Σ presupuestos (ponderado
  por monto); SPI = Σ EV / Σ PV; fin = el más tardío; semáforo = el peor entre los servicios; la curva S es el promedio ponderado de las de cada
  servicio. Con monedas distintas no se suman los importes (se muestran «—»). Las listas (riesgos, mitigación, decisiones, resumen, lookahead)
  salen de cada servicio y llevan «Servicio: » solo con dos o más. La lámina **Próximas actividades** las separa en un bloque por servicio (hasta 6 cada uno, `contenido.agrupar_por_servicio`, por el prefijo «Servicio: »; lo escrito a mano sin prefijo va al final); con un solo servicio es una lista simple.
- **Fotos**: son las que el supervisor eligió en los **Anexos** de cada reporte de Gabinete (fotos de campo del período más las propias), hasta 12 por
  servicio y 30 en total; la portada no las usa (lleva la foto fija del modelo); las leyendas se renumeran («Imagen n · Servicio»).
- **Automático + ajustes**: todo sale prellenado de Gabinete; `ReporteEjecutivo.datos` guarda **solo lo que difiere** del automático, así que lo no
  tocado sigue actualizándose. «Restablecer» vacía los ajustes. Lo que Gabinete no captura (patrocinador, propietario, bloqueos) se completa ahí.
  **Patrocinador y propietario se recuerdan** (`contenido.recordados`): parten de lo último que se puso en un reporte ejecutivo anterior del mismo
  proyecto. El **patrocinador** (suele ser un especialista) es texto libre con sugerencias: los especialistas de los equipos de los servicios y los
  demás de Reportes. El **PMO** es **uno por proyecto** (todos sus servicios): se elige al habilitar y en la pantalla del proyecto
  (Reportes → Proyectos, solo con el cargo «Project Manager», `habilitacion.CARGO_PMO`). Se guarda igual en el
  `ServicioReportes.pmo` de cada servicio: escribir con `habilitacion.fijar_pmo_proyecto`, leer con `pmo_proyecto` / `pmo`.
- **Solicitudes de cambio** (`incluir_cambios`, interruptor en «Completar»): una lámina con el detalle de los CR de todos los servicios (código, servicio, necesidad,
  qué cambia, precio, plazo, estado). **Por defecto se incluye solo si hay alguno que no salió en un reporte ejecutivo anterior** (el primero los muestra
  todos): al guardar, `ReporteEjecutivo.cambios_mostrados` recuerda los ids mostrados y los siguientes reportes parten con el interruptor apagado salvo que
  haya CR nuevos (marcados «Nuevo»). Solo cuentan los reportes ya guardados; se puede encender o apagar a mano. Sin CR no hay lámina.
- **Nueva línea base** (`incluir_base`, segundo interruptor): una lámina por cada versión de línea base de un servicio **de la 1 en adelante** (salida de una
  «Actualizar línea base» aprobada), vigente al corte de su reporte de Gabinete **o ya aprobada y aún no vigente** (se anuncia como «Aprobada · aún no rige», con
  su fecha). **Los dos interruptores (cambios y línea base) quedan deshabilitados si no hay nada que mostrar**: documento de respaldo, motivo, qué cambió respecto a la versión anterior
  (presupuesto, plazo, fin, ítems e hitos nuevos o modificados; `servicios.diferencias_entre`) y los CR que atendió, que figuran como **Resueltos** (en la lámina
  de cambios y reclamos salen con ese estado y el comentario del cierre, no como «Identificado»). Misma regla que los CR: por defecto se incluye solo si hay
  una versión que no se explicó en un reporte ejecutivo anterior guardado (`ReporteEjecutivo.bases_mostradas`, «Nueva»); un CR solo identificado, sin versión
  nueva, no activa este interruptor.
- **Primero se guarda, luego se descarga** (`ReporteEjecutivo.guardado_en`, que fija solo «Guardar»; crear u abrir «Completar» no guarda): el PDF y el
  PowerPoint solo se habilitan con el reporte guardado y el servidor rechaza la descarga de lo no guardado. Al editar sin guardar se vuelven a bloquear
  (`reg-ejecutivo.js`). Se descarga siempre lo guardado.
- Cifras, fotos y curva **no se editan aquí**: se corrigen en Gabinete. El PowerPoint no se pudo revisar visualmente en el servidor (sin LibreOffice):
  verificar abriéndolo en PowerPoint.

## Resumen de Reportes (`reg_base/resumen.py`, `reg_base/inicio.html`)
Es el **dashboard de toda la cartera** (habrá muchos proyectos): gestión por excepción, no el detalle de un proyecto (la curva S y el resto
viven en su reporte). Primero lo **transversal**: **Requieren atención** (`requieren_atencion`, de lo más grave a lo menos: crítico, plazo vencido,
hitos atrasados, observaciones vencidas, con atraso, sin reporte de la semana, línea base por aprobar), **Para ti** (lo propio: borradores,
línea base que prepara, Reporte ejecutivo) y la **tabla** con una fila por servicio (Campo y Gabinete juntos, encabezado agrupado, franja del
estado, **filtros** por texto y «solo los que requieren atención» y agrupación por proyecto cuando tiene varios servicios;
los filtros solo cambian la tabla). Sin servicios que mostrar, ofrece los tipos de reporte que la persona puede abrir. El Resumen se divide en **pestañas** (`?panel=`, `reg_base.views.inicio`): **Resumen** (lo anterior: atención, para ti y la tabla), **Supervisión Gabinete** y **Supervisión Campo** (y otro panel por tipo), cada una con su `h2` y solo lo suyo:
**Supervisión Gabinete** (cifras, `cartera`: reparto de situaciones y, por proyecto, SPI y avance programado contra real, los peores primero,
hasta 10, con la agregación del Reporte ejecutivo; `lo_que_viene`: hitos a 30 días y atrasados, plazos a 60 días; y el panel
`reg_gabinete_base/_panel.html`: reportes por semana, últimos reportes, cambios y reclamos abiertos) y **Supervisión Campo**
(`reg_construccion_base/_panel.html`: cifras con reparto por severidad, mapa, visitas por semana, últimas visitas, críticas abiertas).
**El mapa solo lo ve quien coordina** (`alcance.es_coordinador`; sin mapa en Gabinete). Cada quien ve solo sus servicios (equipo) salvo el
alcance total. Los gráficos son **SVG con los números ya formateados en Python** (`resumen._x`; barras por semana en
`reg_base/_barras_semanales.html`): la página no admite `style=""` (CSP `style-src 'self'`) y una coma decimal rompería el atributo.

## Observaciones de Supervisión Campo
En la interfaz, el PDF y los mensajes se llaman **observaciones** (código `OBS-001`; estados Abierta · En proceso ·
Cerrada; menú Reportes → **Observaciones**, que abre en «Pendientes»). Lo interno conserva `hallazgo` (modelo
`Hallazgo`, URLs, etapas `cb_hallazgos`, `hallazgo-<pk>`). **No escribir «hallazgo» en textos visibles.**

## Supervisión Gabinete (`reg_gabinete_base`, clave `gabinete-base`)
Reporte **semanal** de supervisión hecho en escritorio (PMBOK). En la interfaz es «Reporte», «Nuevo reporte», «Emitir
Reporte», como en Supervisión Campo (`reg_actividades/terminos.py`); lo interno conserva `informe`. **La tabla de servicios de la lista** muestra, como Supervisión Campo, la **Fase** del proyecto y el **Estado** del servicio (solo lectura; el estado lo cambia el supervisor en Campo) antes de la columna Línea base. **El «+» de la fila del servicio (y «Nuevo reporte» con un servicio elegido) crea el reporte al instante, con corte de hoy, sin abrir otra página** (`views.crear`, `data-ajax`: aviso en toast y se vuelve a pedir la tabla); la fila nueva queda arriba y parpadea 3 veces (`.fila-parpadeo`, `session['gb_nuevo']`). El corte es **hoy** (`servicios.corte_de_hoy`): **un reporte nunca lleva un corte a futuro** (tampoco por el formulario). Si hoy ya cae en un período cubierto por el último reporte, no crea nada y dice desde qué día se podrá. **Un solo borrador a la vez**: con un reporte sin emitir en el servicio no crea otro y dice cuál es. Sin servicio elegido (varios habilitados) «Nuevo reporte» abre el formulario de siempre (`nuevo`). **Supervisión Campo no
mide avance**: el avance programado y real nace aquí; las visitas de campo son solo respaldo (actividades, recursos en texto libre, fotos y hallazgos) y campo no se modifica.
- **Primero se habilita el servicio en Reportes → Proyectos** con Gabinete encendido; luego se prepara su línea base
  (`ProyectoGabinete.servicio`, uno por servicio). La lista de Supervisión Gabinete muestra arriba esos servicios con el
  estado de su línea base (Sin línea base · En preparación · Vigente) y su acción; el reporte solo se crea con la base
  vigente. **La preparan el Coordinador** (`reg.gabinete_base.linea_base`, todas) **y el supervisor del equipo del
  servicio** (las suyas; `views_base.puede_base` / `libres_para`). El día de corte sigue siendo del
  Coordinador. Reportes, numeración y cortes van por servicio. **El contrato no se
  carga**: solo presupuesto del contrato, inicio, plazo, moneda y contratista; luego ítems (Excel o APU), cronograma e hitos.
  Las cifras salen del contrato, nunca de `Proyecto.presupuesto` (inversión).
- **Pantalla «Línea base»** (pestaña, `views_base.proyectos`): **una sola lista de servicios** con su estado (Sin línea base · En preparación ·
  Actualización abierta · Vigente; los recuadros de arriba filtran con `?estado=`), contrato, plazo con barra de avance, versión vigente y desde
  cuándo rige, pasos que faltan y la acción que corresponde. **Día de corte del reporte semanal**: es **único por empresa**
  (`Empresa.dia_corte_gabinete`), vive en la pestaña **Reportes** (lo cambia el Coordinador; los demás lo ven) y solo decide cuándo el Resumen
  marca «Sin reporte de esta semana»: el reporte nuevo siempre lleva corte de hoy.
- **Cronograma**: a mano, **desde Excel** (Código o Descripción, Inicio, Fin; planilla descargable con los ítems,
  `planilla.leer_cronograma_excel`) o **desde MS Project** (XML MSPDI, «Guardar como → XML»; `reg_gabinete_base/project.py`): solo pone
  inicio y fin a los ítems que ya existen, emparejados por código (EDT/WBS o número al comienzo del nombre) o por nombre;
  no crea ítems ni toca cantidades o precios. Mismo principio que los ítems: el archivo no tiene que traerlos todos (los que no menciona conservan sus fechas), se avisa de las filas que no coinciden con ningún ítem y una fila que coincide con dos ítems bloquea la importación. El `.mpp` no se lee (necesitaría Java/MPXJ en el servidor).
- **Ítems desde Excel** (resumen de presupuesto): se lee la planilla del contrato tal como llega (busca la hoja con los
  encabezados, acepta «Item», «Item Descripción», «P.U.»…, capítulos en fila de título y se detiene en el total). **Un código no
  puede estar en dos ítems distintos** (única condición al importar y al agregar a mano; `planilla.clave_codigo`, vacío = sin
  código): el Excel que repite uno no se importa. **Importar es una sola acción** (`servicios.importar_planilla`, sin modos): empareja por
  código (sin código, por descripción); el ítem que no existe se **agrega como nuevo** (tras el último de su grupo, `servicios.insertar_item`)
  y el que ya existe **solo actualiza su cantidad**: descripción, unidad, grupo, precio unitario y cronograma no cambian, y si el Excel
  trae otra descripción, unidad o precio se **avisa** al importar. El Excel no tiene que traer todos los ítems; los que no menciona se
  quedan como están (nunca se elimina ni se pone en cero nada). **El precio unitario de un ítem que ya está en una versión no se cambia
  desde esta pantalla** (ni a mano ni al importar; si cambia, ese ítem queda en cantidad 0 y se agrega uno nuevo). En una actualización de
  la línea base, en **Ítems y Cronograma**, lo nuevo sale **resaltado en azul** con la insignia «Nuevo» (`.fila-estado-nuevo`) y lo que cambió
  respecto a la versión vigente en **ámbar** con «Modificado» (`.fila-estado-modificado`; en Ítems cuenta cantidad, código, descripción, unidad o grupo; en Cronograma, solo las fechas; `servicios.marcas_de_actualizacion`). La columna **Total/Parcial** es opcional: el monto siempre es cantidad × P.U., y se avisa (sin
  bloquear) si un total o el total al pie no cuadran. El cronograma se carga en su paso (Excel o MS Project; no se leen Gantt
  dibujados en Excel).
- **Avance desde Excel** (capítulo Avance físico; `planilla.leer_avance_excel`, `views.avance_excel`): columnas Código, Descripción y
  «Este período» (planilla descargable con los ítems). Empareja **solo por código**, solo **rellena las casillas** (no guarda), las filas
  sin cantidad no tocan nada y los códigos que no existen se avisan.
- **Anexos** (`fotos_campo_widget`): se eligen las fotos de campo del período con el **círculo** de cada miniatura (tocar la foto abre el
  visor con zoom, `static/js/reg-visor.js`) y se agregan **imágenes propias** (planos, capturas…; sin exigir fecha ni GPS, etapa `gb_anexos`
  de `reg_fotos.Foto`, hasta 40, con pie opcional) que van todas al anexo del PDF. **Anexos y el comentario de Recursos son obligatorios**: el anexo está
  completo con 3 o más imágenes (`FotosCampoWidget.MINIMO`), parcial con 1 o 2 y vacío sin ninguna. Suben y se quitan por AJAX (`views.anexo_subir` /
  `anexo_quitar`); el pie se guarda con el capítulo.
- **Firma del supervisor**: bajo «Recomendaciones» el PDF lleva la línea con «Supervisor», su nombre y, si el reporte está emitido, la fecha y
  hora de emisión (igual que Supervisión Campo; `.firmas`). No hay firma dibujada: el `firma_widget` sigue en el motor pero ningún capítulo lo usa.
- **Un cronograma real no bloquea**: un ítem sin fechas (no suma al PV, sí al EV) y un cronograma que pasa del plazo del
  contrato se confirman con aviso; el reporte muestra el fin contractual y el del cronograma, y el fin proyectado parte
  de la duración más larga de las dos. Lo que sí bloquea: sin ítems, sin precio o cantidad, fechas incompletas o ningún
  ítem con fechas.
- **Agregar hitos** usa un solo botón para las dos tarjetas (`views_base._agregar_hitos`): **un hito por ítem marcado** (un grupo completo es uno solo, con su nombre)
  y, aparte, un hito sin ítems con el nombre y la fecha (los dos o ninguno). Juntar varios ítems en un hito se hace editándolo con el lápiz.
- **Hito**: o uno o varios ítems de la planilla (fecha y avance se calculan de ellos), o **con fecha propia** y sin ítems
  (aprobación de planos, entrega de otro contratista, permiso…): su cumplimiento lo marca el supervisor en el reporte
  (`Hito.cumplido`, leído contra el corte de cada reporte). No se llaman «de contrato»: pueden depender de otros. **Un hito se edita** (lápiz en la tabla; `?editar=<id>` en Hitos): su nombre y, según el tipo, sus ítems o su fecha propia (el tipo no cambia); también uno ya congelado en la línea base, que sigue sin poder eliminarse, y su `cumplido` se conserva. En una actualización la tabla marca **Nuevo** (azul) y **Modificado** (ámbar: nombre, ítems o fecha, incluida la que resulta del cronograma de sus ítems; `servicios.marcas_hitos`), y el Resumen cuenta ese cambio de fecha.
- **Línea base versionada** (`LineaBase.datos`): cada reporte mide contra la versión vigente a su corte. **Tras habilitar queda
  fija** (`servicios.base_editable`): los cambios y reclamos no la tocan. Un ítem o un hito ya congelado no se borra (ítem: cantidad
  0), y una versión nueva no puede regir antes del día siguiente al corte del último reporte emitido (`servicios.fecha_minima_version`).
- **Actualizar línea base** (`ActualizacionBase`; PMBOK: control integrado de cambios, la base solo cambia con un cambio **aprobado**).
  Botón «Actualizar línea base» a la izquierda de «Nuevo reporte» en la lista de Gabinete (y su icono en la fila del servicio), con la
  base vigente. Flujo: **el supervisor del servicio** (o el Coordinador) **abre** la actualización con el **documento de respaldo**
  (contrato modificatorio · orden de cambio · orden de trabajo · otro; número y fecha; no es el «cambio o reclamo» de abajo), el motivo,
  «Rige desde» y los cambios y reclamos que atiende; **edita las mismas tablas de trabajo** con el asistente (Valores → Ítems →
  Cronograma → Hitos; la fecha de inicio no cambia) mientras los reportes siguen midiendo contra la versión vigente; en Resumen ve las
  **diferencias** y la **envía**; **solo el Coordinador** la **aprueba** (`confirmar_base` crea la `LineaBase` N+1; puede ajustar «Rige
  desde» si entretanto se emitió un reporte) o la **devuelve** con comentario (mín. 10 caracteres). Solo hay una abierta por servicio
  (restricción de base de datos). Al aprobar, los cambios y reclamos elegidos pasan a **Resuelto** con una entrada en su historial
  («Atendido en la versión N…», fecha de cierre = día de la aprobación). Descartarla restaura las tablas desde la versión vigente
  (`servicios.restaurar_desde`). `views_base.confirmar` ya solo confirma la base **inicial**; una versión nueva nunca sale de ahí. La tabla
  «Versiones» y el PDF muestran el documento de respaldo.
- **Solicitudes de cambio** (`OrdenCambio`; antes «Cambios y reclamos», que no se escribe en textos visibles): **solo es un requerimiento para que se conozca**: no aprueba nada ni modifica el contrato
  ni la línea base (la actividad puede ejecutarse antes de la orden de cambio, que es otro proceso; en la interfaz no se escribe
  «orden de cambio»; código visible `CR-01`). Cada uno es una **solicitud identificada** (la «necesidad identificada» es el texto
  principal) clasificada en uno o **varios tipos** a la vez: Modificar cantidades, Agregar actividades, Suspender la obra (verbos
  cortos y paralelos), más dos casillas de **impacto**: *Impacto en el precio* e *Impacto en el plazo* (esta pide los días +/−; sin
  ella no hay días). **No se escribe el monto**: sale del total de la **tabla opcional de ítems afectados** (informativa: ítem del
  contrato o actividad nueva, cantidad con signo, P.U.; no modifica ítems). Estados de **seguimiento**, no de aprobación:
  Identificada · Resuelta · Descartada (los dos últimos llevan «Cerrado el»; no hay «En trámite»); los edita quien edita el reporte.
  **Todo cambio de estado exige un comentario** (mín. 10 caracteres) que queda en `OrdenCambio.historial` (fecha, de → a, quién, N° de reporte)
  y sale en el formulario y bajo el cambio en el PDF.
  Un cambio identificado en un reporte anterior (antes del período del actual) **no se edita ni se elimina** en los siguientes:
  solo se le cambia el estado (y su fecha de cierre) y se pueden agregar otros nuevos (`CambiosWidget.heredado`).
- Avance por **cantidad ejecutada en el período**; acumulado calculado. **Es la mejor estimación del supervisor** del
  período, no la medición definitiva (icono de ayuda junto al título del capítulo y nota en el PDF; si no, nadie lo llena por
  temor a comprometerse): se llena en todos los reportes, y «No hubo avance» = estimó cero. Valor ganado simple (`calculo.py`: PV, EV, SPI, SV); sin
  costo real. Planillas y cambios viven en sus modelos y su estado se evalúa a la fecha de corte.
  **Pagos** (`PlanillaPago.tipo`): «Planilla de avance» o «Anticipo». El anticipo es un adelanto, no avance de obra: se informa como
  «Anticipo otorgado» (pagado) y **no** cuenta como certificado ni baja el *saldo por certificar* ni el *por ejecutar* (BAC − EV); **sí** cuenta
  como dinero desembolsado y baja el *saldo por desembolsar* (`servicios.medicion`: `desembolsado`, `saldo_desembolsar`). La amortización
  del anticipo y las retenciones no se calculan: dependen del contrato.
- **Cerrar una observación desde Calidad** (`servicios.cerrar_observacion` / `reabrir_observacion`, vistas `observacion_cerrar` /
  `observacion_reabrir`, modelo `CierreObservacion`): quien edita el reporte (no emitido) puede cerrar una observación de Campo
  pendiente **con argumento (mín. 20 caracteres) y 1 a 6 imágenes, obligatorios**. Cierra de verdad la observación (estado
  Cerrada, `cerrado_fecha` = corte del reporte, sin visita) y el cierre se ve en Calidad, en el PDF y en el detalle de la
  observación en Campo. Las imágenes son fotos del reporte (etapa `gb_cierre-<observación>`). Mientras no esté emitido se **edita** (lápiz:
  argumento, quitar o sumar imágenes; `servicios.editar_cierre`) o se reabre desde el mismo reporte
  mientras no esté emitido. En Campo el seguimiento de una visita sigue siendo el otro camino para cerrar.
  **Comentar sin cerrar** (`ComentarioObservacion`, `servicios.comentar_observacion`): una observación abierta puede complementarse con un
  comentario del supervisor (mín. 10 caracteres, uno por observación y reporte, editable y quitable mientras no esté emitido) que **no la cierra**
  ni toca Campo. Con comentario o cierre, la observación cuenta como atendida; una abierta sin ninguno deja Calidad «Con pendientes» (check naranja).
  Sale en pantalla y en el PDF.
- **Estado general** (Conclusiones): lo propone el análisis (SPI, atraso, plazo) y el supervisor **solo puede cambiarlo por uno peor**, con motivo (`calculo.estados_admitidos`);
  si luego el análisis empeora, manda el análisis (también en el PDF de un borrador). Lo emitido queda como se emitió.
  El **Reporte ejecutivo** usa ese estado (semáforo y tabla por servicio) y muestra el motivo, nombrando el servicio si hay varios.
- **Emitir**: con un capítulo obligatorio sin ningún dato el interruptor queda apagado y `emitir` lo rechaza (`servicios.vacios_para_emitir`); incompleto (parcial) se emite con confirmación.
- **Al crear un reporte** trae del anterior del servicio solo «Problemas y riesgos identificados» (`servicios.HEREDADOS`); eso no cuenta como cargado hasta guardar el capítulo.
- **PDF**: el cuadro «Proyecto» lleva siempre el **Servicio y su N.º de OC** (aunque el proyecto tenga uno solo; «Sin OC» si falta).
  El Estado general va debajo de los indicadores del Resumen ejecutivo, precedido por la explicación de cómo se define.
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
El micrófono **no entra en el orden de tabulación** (`tabindex="-1"`): Tab pasa del textarea al campo siguiente, nunca al micrófono.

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

## Proyecto de ejemplo «Nave 3» (`reg_base/ejemplo_nave3.py`)
Proyecto completo de Reportes para demostrar el módulo (SCZ.ED.2801, dos servicios, línea base con una actualización, 14 visitas de
Campo con observaciones y fotos, 7 reportes de Gabinete, 2 ejecutivos). `manage.py cargar_ejemplo_nave3 <empresa>` lo crea y
`borrar_ejemplo_nave3 <empresa>` elimina todo lo suyo, fotos incluidas (ambos con `--dry-run`). Los datos son
`reg_base/datos_ejemplo/nave3/` (JSON + imágenes recomprimidas a 800 px y calidad 40); `exportar_ejemplo_nave3` los regenera desde un proyecto
existente. Al cargar se crean filas nuevas y se reescriben los ids que viajan dentro de los JSON; las personas se buscan por correo
(las que no existen se reemplazan por `--usuario` o el primer superusuario). Si se agrega un dato con ids dentro de un JSON, hay que
sumarlo a `_Cargador.remapear`.
