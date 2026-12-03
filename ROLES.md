# Roles y permisos

**Vocabulario de la interfaz:** *Cargo* = `RolEmpresa` (el nombre propio que pone cada empresa: ITO, Supervisor…; **no lleva nivel**). *Rol* = `RolBase` (los cuatro niveles RACI fijos, que definen los permisos por defecto) y **se fija en cada módulo**, no en el cargo.

**El Rol vive por ámbito** (`general`, `reg`, `tar`, `jor`, `apu`; `cuentas/roles.py::ambito_de`): cada cargo tiene un Rol en cada ámbito (`RolEmpresa.roles_modulo`) y una persona puede tener uno distinto solo en un ámbito (`Membresia.roles_modulo`; manda la persona, luego el cargo: `rol_en`). Un mismo cargo puede ser Coordinador en Tareas y Ejecutor en Registros. «General» agrupa lo que no es de un módulo (Proyectos, Usuarios, Cargos, marca, contratistas, Mensajería). Dónde se fija: pestaña **Permisos** de cada módulo (primera fila de la matriz) y, para «General», en **Inicio → Roles** (pestañas Roles y Permisos); Participantes de Tareas y Registros trae el selector de Rol por cargo y por persona. Un cargo nuevo arranca como Ejecutor en todos los ámbitos. `RolEmpresa.rol_base` sobrevive solo como respaldo cuando un ámbito no está en `roles_modulo`. En el código se conservan los nombres `RolEmpresa`/`rol_base`.

«Coordina» (coordinar un módulo sin ser Coordinador) **ya no existe como interruptor aparte**: es tener el Rol Coordinador en ese ámbito. `AccesoModulo` solo guarda si la persona participa en el módulo.

La plataforma tiene **cuatro roles de empresa**, alineados a la matriz RACI de PMBOK. **Ser superusuario o administrador de sistema no es un nivel de la RACI**; un administrador que además tiene un cargo está en ella por ese cargo (ver [más abajo](#superusuario-y-administradores-de-sistema)). Cada empresa pone sus propios nombres de cargo y ajusta el Rol y la matriz de permisos de cada uno en la pestaña *Permisos* del módulo.

| Rol base | RACI | Quién es | Ejemplos de nombre por módulo |
|---|---|---|---|
| **Coordinador** | A (Accountable) | La cabeza de la empresa: responde por el resultado, administra miembros, roles y configuración, y aprueba. | reg: Coordinador de obra · tar: Coordinador · jor: Supervisor / Jefe de proyecto |
| **Ejecutor** | R (Responsible) | Ejecuta el trabajo. | reg: ITO, Buscador · tar: Ejecutor · jor: Empleado |
| **Especialista** | C (Consulted) | Asesora: consulta y comenta, sin ejecutar el flujo. | reg: Revisor técnico · tar: Experto · jor: Empleado técnico |
| **Observador** | I (Informed) | Solo ve: un ejecutivo, un mandante o un externo con acceso de consulta. No ejecuta ni aprueba. | reg: Visita, Mandante · tar: Seguimiento · jor: — (Asistencia no tiene observadores) |

## Coordinador acotado

Solo un **Coordinador en un ámbito** cuya membresía tiene `contratista` queda **acotado a ese contratista en ese ámbito** (es el «administrador de contratista» de Registros). Los demás roles con contratista (Ejecutor, Observador…) **no se acotan**: conservan sus capacidades normales. El Coordinador acotado conserva las de gestión, pero **no recibe por rol las de ámbito empresa**: gestionar miembros y roles, marca, contratistas, crear/editar proyectos (`proyectos.manage`), la configuración de cada módulo, el perfil de jornadas de cada persona, `reg.alcance.todo`, y en Asistencia y Tareas todo lo que abarca a la empresa entera (`jor.equipo.ver`, `jor.reportes.ver`, `jor.certificado.generar`, `msj.ver_todos_proyectos`, `tar.tickets.view_all`). En Registros ve solo lo de su contratista (`reg.alcance.contratista`); en Asistencia y Tareas las vistas no filtran por contratista, por eso esas capacidades quedan fuera.

Las capacidades de ámbito empresa se marcan al registrarlas con un tercer elemento: `'cuentas.usuarios.manage': ('Gestionar miembros', {R.COORDINADOR}, {'empresa': True})`. Una excepción por persona (`UsuarioPermiso`) puede devolvérselas a un Coordinador acotado.

## Superusuario y administradores de sistema

Estos papeles no son niveles de la RACI. Se definen, solo por el superusuario, en **Plataforma → Administradores** (`/panel/administradores/`) o con el interruptor «Administrador de esta empresa» al editar a un usuario. Un administrador puede tener además un cargo (p. ej. Coordinador): por ese cargo sí está en la RACI.

- **Superusuario** (`User.is_superuser`): administra toda la plataforma, todas las empresas y a los demás administradores; puede bloquear, eliminar y restaurar cuentas.
- **Administrador de sistema** (`User.empresas_administradas`): se le asignan una o varias empresas. En ellas entra aunque no sea miembro y tiene las capacidades de **ámbito empresa** (miembros, cargos, marca, contratistas, proyectos, y las de Asistencia/Tareas/Mensajería que abarcan a la empresa entera). Las capacidades de cada módulo solo las tiene si además es miembro con un cargo. No ve Plataforma ni puede bloquear, eliminar o restaurar cuentas.

**Excepción en Asistencia, Registros y Tareas:** en su pantalla *Roles* los administradores van solo en su tarjeta. La tarjeta fija el **Rol del grupo** (solo el superusuario; empieza en Coordinador), que reemplaza al del cargo; cada uno puede tener además un Rol propio. Un administrador sin cargo puede así tener Rol en el módulo, guardado con un cargo interno que no se lista ni se elige.

Si el administrador además es miembro, suma ambas cosas. Las excepciones por persona (`UsuarioPermiso`) se aplican al final y solo sobre la membresía.

## Capacidades por defecto

`✔` = el rol la tiene por defecto. La matriz se edita por empresa; en la BD solo se guardan las diferencias.

| Capacidad | Coord. | Ejecutor | Espec. | Observ. |
|---|:-:|:-:|:-:|:-:|
| `proyectos.view` | ✔ | ✔ | ✔ | ✔ |
| `proyectos.manage` ¹ | ✔ | | | |
| `cuentas.usuarios.manage` · `cuentas.roles.manage` ¹ | ✔ | | | |
| `empresas.marca.manage` · `empresas.contratistas.manage` ¹ | ✔ | | | |
| **Registros** `reg.txtss.ver` · `reg.construccion.ver` · `reg.construccion_base.ver` | ✔ | ✔ | ✔ | ✔ |
| `reg.alcance.todo` ¹ | ✔ | | | ✔ |
| `reg.alcance.contratista` | ✔ | | | |
| `reg.cargar_datos` · `reg.concluir` | ✔ | ✔ | | |
| `reg.activar` · `reg.cambiar_responsable` · `reg.reabrir` ² | ✔ | | | |
| `reg.config.manage` (sin rol por defecto: solo superusuario) | | | | |
| **Tareas** `tar.tickets.create` · `edit_any` · `assign` · `close` · `unarchive` · `view_backlog` · `tar.etiquetas.manage` | ✔ | | | |
| `tar.tickets.move` | ✔ | ✔ | | |
| `tar.tickets.view_all` ¹ · `view_waiting` · `tar.chat.view_all` | ✔ | | | ✔ |
| `tar.tickets.board_by_ticket` · `tar.dashboard.view` | ✔ | | ✔ | ✔ |
| `tar.chat.write` | ✔ | ✔ | ✔ | |
| **Asistencia** `jor.fichar` · `jor.ausencias.solicitar` | ✔ | ✔ | ✔ | |
| `jor.equipo.ver` ¹ · `ausencias.gestionar` · `calendario.manage` · `reportes.ver` ¹ · `certificado.generar` ¹ · `etiquetas.manage` | ✔ | | | |
| `jor.stats.view` | ✔ | | | |
| `jor.perfiles.manage` · `jor.config.manage` ¹ · `jor.excepciones.gestionar` ¹ | ✔ | | | |
| **Mensajería** `msj.usar` | ✔ | ✔ | ✔ | ✔ |
| `msj.ver_todos_proyectos` ¹ | ✔ | | | |

¹ Capacidad de ámbito empresa: un Coordinador acotado a un contratista no la recibe por rol.

² En los tipos de registro con revisiones (hoy «Supervisión Campo»), `reg.cargar_datos` permite **crear** una revisión y `reg.reabrir` permite **elegir cuál es la vigente**. Un registro emitido no se reabre: se corrige con una revisión nueva.

## Decisiones y notas

- **Asistencia no tiene observadores.** Al importar desde skylog, todos los empleados (incluidos los de cargo PM o Supervisor) entran como Ejecutor y conservan su cargo en el perfil de jornadas; quien deba administrar y ver a todo el equipo se asciende a Coordinador a mano. El rol Observador no recibe ninguna capacidad `jor.*`.
- **Proyectos desde Asistencia.** La entrada «Proyectos» del menú de Asistencia abre la lista de Proyectos; ahí, quien tenga `jor.etiquetas.manage` **y** `proyectos.manage` (hoy solo el Coordinador con ámbito empresa) puede agregar al modelo los proyectos que los reportes mencionan.
- **Observador y Entrada.** Tampoco ve la columna Entrada de Tareas (tickets sin refinar) ni figura en la leyenda del tablero. Se puede habilitar en la matriz.
- **Planilla de pago:** el certificado incluye los perfiles activos de Coordinador, Especialista y Ejecutor. La cabeza de la empresa, si no va en planilla, se excluye desactivando su perfil en Asistencia.
- **Sin comparar nombres de cargo en el código:** se razona siempre por capacidades (`cuentas.capacidades`) o, en pocos casos, por el Rol en el ámbito (`cuentas.roles.rol_en(m, ámbito)`, `cuentas.participacion.ids_con_rol`); nunca por `rol.rol_base` directo.

## Migración desde los seis roles PMBOK anteriores

| Antes | Ahora |
|---|---|
| PMO · Director de Proyecto | Coordinador |
| Patrocinador · Interesado | Observador |
| Especialista · Miembro | igual (Miembro pasa a llamarse Ejecutor; el valor interno sigue siendo `MIEMBRO`, ver `cuentas/0004_rol_miembro_ejecutor.py`) |

La migración `cuentas/0003_roles_raci.py` convierte los roles de cada empresa: fusiona los roles sembrados («PMO» y «Director de Proyecto» en «Coordinador»; «Patrocinador» e «Interesado» en «Observador») moviendo sus membresías y accesos por módulo al rol que se conserva. Los roles con nombre propio (ITO, Supervisor…) se conservan y solo cambian de nivel. Después, `cuentas/0029_rol_por_ambito.py` repartió el nivel de cada cargo a todos los ámbitos y absorbió `modulos_coordinador`, `coordina_modulos` y `AccesoModulo.rol_override` como Rol por ámbito. Las diferencias de permisos del rol que se conserva se mantienen: conviene revisarlas.

**Mensajería (módulo `msj`).** Se activa por empresa y, como los demás módulos, se puede deshabilitar a una persona (`AccesoModulo`): sin `msj.usar` no hay chat. Quien lo tiene lee y escribe en *General* y en sus mensajes directos; el canal de un *proyecto* lo ve su equipo y quien tenga `msj.ver_todos_proyectos` (Coordinador ¹). Los directos son privados.
