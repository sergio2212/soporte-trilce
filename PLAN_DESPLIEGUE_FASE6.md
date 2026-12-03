# Preparación de la publicación de fase 6 — pendiente de verificación

> Actualización del 3 de diciembre de 2026: la fase 6 fue integrada y publicada
> en `main` mediante el commit de aplicación `338e137`. Las secciones históricas
> siguientes describen el estado que existía antes de la publicación.

Fecha: 3 de diciembre de 2026. Integración local sobre `origin/main` 54dbc90 y desarrollo c6e1738. Este documento es un plan de trabajo; no acredita respaldo, permisos, esquema ni una migración ejecutada en Neon.

## Hallazgos previos

- El catálogo público consultado el 2 de diciembre ofrecía PC, Impresora y Proyector; Monitor y CPU no aparecían. Debe consultarse de nuevo al preparar la publicación.
- `001_fase6_catalogo_docente.sql` añade Monitor y CPU y fallas mediante inserciones condicionales; no elimina PC ni reasigna claves. Su idempotencia se probó en PostgreSQL local, no en una copia de producción. La preparación local ahora inserta fallas nuevas con `activo=false`, sin cambiar las existentes; aún no garantiza que Internet exista.
- La versión antigua enumera todas las fallas activas y asigna prioridad media por defecto a CPU; la fase 6 asigna crítica a «No enciende» y «Se apaga inesperadamente» durante clase. Por tanto, ejecutar 001 con fallas activas antes del despliegue puede exponer CPU con una regla de prioridad distinta. La preparación evita activar fallas nuevas, pero **no está validada para ejecutarse en producción** ni define aún una activación segura de registros previamente existentes.
- La fase 6 filtra PC del catálogo: desplegarla antes de que Monitor y CPU estén activos puede dejar al docente sin esas opciones. No se ha verificado el esquema real ni las restricciones y valores predeterminados de Neon.

## Condiciones previas bloqueantes

1. Acceder a los proyectos correctos de Neon y Render mediante sesiones autorizadas; identificar base, rama, servicios, versiones, orden de publicación y despliegue automático, sin registrar credenciales en Git.
2. Verificar un punto de recuperación o respaldo recuperable y su alcance. Restaurarlo en un entorno aislado y comprobar que es utilizable, antes de tocar producción. No considerar una copia local sintética como copia de producción.
3. En la copia, inspeccionar estructura y valores predeterminados de `tipos_equipo`, `tipos_falla`, `equipos`, `tickets` y sus claves foráneas; detectar categorías y fallas existentes, duplicados por normalización y disponibilidad de Internet. Registrar recuentos y relaciones de referencia sin exportar datos personales.
4. Verificar los tickets históricos de PC y las reglas de prioridad y SLA con ambas versiones. Revisar IDs y fallas realmente presentes; no reasignar ni eliminar registros históricos.

## Transición propuesta — aún no implementada ni validada

1. La versión local preparada conserva y acepta PC si Monitor y CPU no están disponibles simultáneamente, y los oculta parcialmente para evitar una transición incompleta; cuando ambos están disponibles, deja de ofrecer PC, aunque sigue aceptando reportes de clientes antiguos. Cuatro pruebas unitarias y una prueba local con tablas temporales pasaron. Falta validar el comportamiento con el esquema y ambas aplicaciones sobre una copia de producción.
2. Adaptar la migración expansiva al esquema real: la preparación inserta de forma idempotente las nuevas categorías y fallas inicialmente inactivas; falta identificar de manera verificable las filas nuevas y preparar su activación controlada. Conservar IDs históricos. Si un registro ya existe, preservar sus datos y estado; resolver diferencias antes de continuar.
3. Aplicar a la copia aislada; comprobar restricciones, concurrencia, idempotencia, reportes de PC, catálogo y flujos completos de Docente, Soporte y Administración en ambos estados, incluidos SLA de CPU. Ejercitar una recuperación en la copia.
4. Solo tras pasar las comprobaciones y confirmar el control de Render: desplegar la versión compatible; verificar cada servicio y el catálogo antiguo; activar de forma controlada únicamente las fallas verificadas; comprobar catálogo nuevo y prioridades, sin generar reportes ni notificaciones reales. Acordar el tratamiento de Internet según evidencia institucional y esquema.
5. Integrar la rama preparada sobre el `origin/main` vigente, volver a comprobar que no cambió y que los servicios Render correspondientes apuntan al commit esperado. Un push puede activar despliegues automáticos; no realizarlo antes de validar el orden para API y portales estáticos.

## Recuperación propuesta

Mantener los IDs, categorías, fallas y tickets nuevos. Si falla la activación, detener el cambio y volver al catálogo compatible, revirtiendo solo los estados de visibilidad cuya titularidad y valores anteriores se hayan registrado. Si falla el despliegue, coordinar la versión anterior de cada servicio con el estado compatible del catálogo; comprobar PC y flujos de consulta. Una restauración completa de base puede perder escrituras posteriores y requiere una decisión explícita y un procedimiento ensayado; no ejecutarla automáticamente.

La rama de integración local es `codex/integracion-fase6-20261203`; no se ha publicado ni aplicado migración de producción.

## Verificaciones locales del 3 de diciembre de 2026

La API de Render figura activa en el commit 54dbc90 mediante despliegue automático; los tres portales estáticos figuran desplegados. Las pruebas locales de navegación, API, permisos, idempotencia, encuesta y acceso a los portales de soporte y administración pasaron contra la versión integrada. Neon no presentó una sesión autenticada en la ventana accesible, por lo que no se verificó respaldo, copia de producción ni permisos de base; las pruebas con datos sintéticos locales no sustituyen esas verificaciones.

## Ensayo en Neon del 3 de diciembre de 2026

- En el proyecto `soporte-trilce` se creó la rama de respaldo `respaldo-fase6-20261203` a partir de producción y, desde ella, la rama aislada `ensayo-fase6-20261203`. El respaldo y su descendiente fueron consultados con éxito y coincidieron en 50 tickets, 232 equipos, 5 categorías, 36 fallas y 25 tickets asociados a PC. La clonación demuestra que la instantánea es legible; no demuestra una restauración completa de producción ni garantiza conservar escrituras posteriores.
- En la copia se inspeccionaron columnas y restricciones, incluidas claves foráneas de tickets y equipos. PC tiene ID 1, Monitor ID 3 y 72 equipos asociados; Monitor existía con dos fallas inactivas. Internet existía con nueve fallas inactivas y tres reportes históricos. La falla activa «No hay internet» está asociada a PC.
- La migración preparatoria 001 se ensayó en la rama aislada: insertó CPU y 19 fallas inactivas. Una repetición no insertó duplicados. El primer intento transcrito manualmente tuvo un error de sintaxis; la transacción fue revertida antes de repetir correctamente. Tras el ensayo había 50 tickets, 232 equipos, 6 categorías y 55 fallas; las verificaciones agregadas no encontraron tickets con tipos o fallas huérfanos.
- La preparación no activa las fallas nuevas y tampoco activa el registro histórico inactivo «Otro problema» de Monitor, que ya existía. La activación posterior debe escoger las filas concretas, preservar su estado previo para recuperación y probarse en la copia con ambas versiones de la aplicación. Evitar activar duplicados históricos.
- Al ocultar PC cuando Monitor y CPU estén activos, la falla «No hay internet» dejaría de ofrecerse si no se activa y verifica una alternativa equivalente. Igualmente debe revisarse «No hay audio», actualmente asociada a PC. No desplegar hasta resolver y probar estos recorridos y sus prioridades y SLA.
- Pendiente: conexión segura de la aplicación a la rama de ensayo para probar registro, recepción, seguimiento y compatibilidad de las tres interfaces; prueba de activación y recuperación; coordinación del despliegue automático de API y portales. No se ejecutó migración en producción ni se publicó la integración en GitHub.

## Verificación adicional de la copia y transición

- La aplicación se conectó a la rama aislada; el secreto se conservó fuera del repositorio. Se comparó el respaldo con la copia recuperada mediante resúmenes de filas históricas de sedes, ambientes, equipos, docentes, usuarios, tickets, historial, encuestas, mensajes, tipos y fallas. Coincidieron, excluyendo la nueva columna de idempotencia y los valores de activación modificados deliberadamente en el ensayo. La recuperación total de una base activa no debe sobrescribir escrituras posteriores al punto de respaldo.
- Se probó `002_fase6_activar_catalogo.sql` dos veces: expone los cinco activos sin duplicados textuales, mantiene «No hay audio» en CPU y «No hay internet» en Internet, y conserva las referencias históricas. Una reversión simulada en una transacción recuperó la oferta histórica de PC y al revertir la transacción volvió a la oferta nueva. Antes de activar en producción hay que guardar los valores previos por ID y registrar también los IDs insertados, para poder desactivar solo las opciones afectadas sin borrar tickets.
- En la copia se crearon datos sintéticos y se verificaron los cinco recorridos de registro, idempotencia, visibilidad y atención en Soporte, resolución, consulta de estado y encuesta; Administración pudo consultar tickets, indicadores e inventario. Las prioridades y SLA se comprobaron para todas las fallas activas en los dos contextos de clase. Se comprobaron privacidad entre dos docentes, registro, reenvío y verificación OTP, neutralidad y QR válido e inválido, sin enviar correos reales.
- La interfaz docente se ejecutó en Brave con viewport móvil y solicitudes dirigidas a la API de prueba conectada a la copia. Se verificaron los cinco equipos y las fallas de cada uno en los pasos 4 y 5. No equivale a pruebas en un dispositivo físico. Las fuentes y otros recursos externos no se sirvieron mediante el intermediario de prueba.
- `003_fase6_idempotencia.sql` prepara la columna y el índice antes del despliegue, sin modificar tickets existentes. Se ejecutó dos veces en la copia. El backend solo recuerda su inicialización después del commit de la transacción y evita ejecutar DDL si los objetos ya existen.
- La API nueva exige autenticación en `/seguimiento/{token}`, mientras que el portal anterior llama a ese endpoint sin credenciales. Un despliegue de API antes del frontend puede detener temporalmente la actualización del estado de páginas antiguas; no se debe eliminar la verificación de identidad para ocultar esta incompatibilidad. Es necesario ensayar y coordinar los servicios Render y contemplar la recarga de sesiones antiguas antes de la publicación.

## Publicación y comprobaciones posteriores

- Se comparó el respaldo con producción en once tablas antes del cambio y se comprobó la recuperación mediante una rama hija. Se aplicaron primero `001` y `003` en producción: las fallas existentes conservaron sus estados y las nuevas quedaron inactivas.
- Render desplegó y confirmó la API `338e137`; después se ejecutó `002`, guardando fuera del repositorio los estados previos y los cambios para recuperación. El catálogo público ofrece Monitor, CPU, Impresora, Proyector e Internet, con audio en CPU y falta de internet en Internet. Permanecieron los 50 reportes existentes contabilizados en ese momento.
- La integración en `main` fue por avance directo desde `54dbc90`; el portal docente y Soporte desplegaron `338e137`. Administración mantuvo su despliegue anterior porque sus archivos no cambiaron y su contenido servido coincidió con el repositorio.
- Los tres portales respondieron HTTP 200 y se abrieron en Brave emulado a 390 × 844 y 1366 × 768 sin errores de JavaScript ni desbordamiento horizontal en las pantallas públicas. Salud y conexión a base de la API respondieron correctamente. No se crearon reportes ni cuentas de prueba en producción; los flujos autenticados completos se probaron en la copia aislada, no en producción. Los usuarios con la interfaz antigua abierta podrían necesitar recargar para usar el seguimiento autenticado.
- GitHub no devolvió estados de comprobación ni ejecuciones de Actions para el commit de aplicación al consultarse después del push. La ausencia de resultados no acredita una ejecución de CI.
