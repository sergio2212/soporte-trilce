# Preparación de la publicación de fase 6 — pendiente de verificación

Fecha: 3 de diciembre de 2026. Integración local sobre `origin/main` 54dbc90 y desarrollo c6e1738. Este documento es un plan de trabajo; no acredita respaldo, permisos, esquema ni una migración ejecutada en Neon.

## Hallazgos previos

- El catálogo público consultado el 2 de diciembre ofrecía PC, Impresora y Proyector; Monitor y CPU no aparecían. Debe consultarse de nuevo al preparar la publicación.
- `001_fase6_catalogo_docente.sql` añade Monitor y CPU y fallas mediante inserciones condicionales; no elimina PC ni reasigna claves. Su idempotencia se probó en PostgreSQL local, no en una copia de producción. La creación de fallas usa el valor predeterminado de `activo` y no garantiza que Internet exista.
- La versión antigua enumera todas las fallas activas y asigna prioridad media por defecto a CPU; la fase 6 asigna crítica a «No enciende» y «Se apaga inesperadamente» durante clase. Por tanto, ejecutar 001 con fallas activas antes del despliegue puede exponer CPU con una regla de prioridad distinta. La migración **no está aprobada para ejecutarse tal como está**.
- La fase 6 filtra PC del catálogo: desplegarla antes de que Monitor y CPU estén activos puede dejar al docente sin esas opciones. No se ha verificado el esquema real ni las restricciones y valores predeterminados de Neon.

## Condiciones previas bloqueantes

1. Acceder a los proyectos correctos de Neon y Render mediante sesiones autorizadas; identificar base, rama, servicios, versiones, orden de publicación y despliegue automático, sin registrar credenciales en Git.
2. Verificar un punto de recuperación o respaldo recuperable y su alcance. Restaurarlo en un entorno aislado y comprobar que es utilizable, antes de tocar producción. No considerar una copia local sintética como copia de producción.
3. En la copia, inspeccionar estructura y valores predeterminados de `tipos_equipo`, `tipos_falla`, `equipos`, `tickets` y sus claves foráneas; detectar categorías y fallas existentes, duplicados por normalización y disponibilidad de Internet. Registrar recuentos y relaciones de referencia sin exportar datos personales.
4. Verificar los tickets históricos de PC y las reglas de prioridad y SLA con ambas versiones. Revisar IDs y fallas realmente presentes; no reasignar ni eliminar registros históricos.

## Transición propuesta — aún no implementada ni validada

1. Preparar y probar primero una versión de compatibilidad que, mientras las fallas nuevas estén inactivas, mantenga disponible PC con sus reglas actuales; la nueva versión debe admitir PC durante la transición sin afectar la confidencialidad de prioridad. Comprobar el comportamiento con aplicaciones antiguas y nuevas.
2. Diseñar una migración expansiva adaptada al esquema real: insertar de forma idempotente las nuevas categorías y fallas inicialmente inactivas, identificando exactamente las filas nuevas. Conservar IDs históricos. Si un registro ya existe, preservar sus datos y estado; resolver diferencias antes de continuar.
3. Aplicar a la copia aislada; comprobar restricciones, concurrencia, idempotencia, reportes de PC, catálogo y flujos completos de Docente, Soporte y Administración en ambos estados, incluidos SLA de CPU. Ejercitar una recuperación en la copia.
4. Solo tras pasar las comprobaciones y confirmar el control de Render: desplegar la versión compatible; verificar cada servicio y el catálogo antiguo; activar de forma controlada únicamente las fallas verificadas; comprobar catálogo nuevo y prioridades, sin generar reportes ni notificaciones reales. Acordar el tratamiento de Internet según evidencia institucional y esquema.
5. Integrar la rama preparada sobre el `origin/main` vigente, volver a comprobar que no cambió y que los servicios Render correspondientes apuntan al commit esperado. Un push puede activar despliegues automáticos; no realizarlo antes de validar el orden para API y portales estáticos.

## Recuperación propuesta

Mantener los IDs, categorías, fallas y tickets nuevos. Si falla la activación, detener el cambio y volver al catálogo compatible, revirtiendo solo los estados de visibilidad cuya titularidad y valores anteriores se hayan registrado. Si falla el despliegue, coordinar la versión anterior de cada servicio con el estado compatible del catálogo; comprobar PC y flujos de consulta. Una restauración completa de base puede perder escrituras posteriores y requiere una decisión explícita y un procedimiento ensayado; no ejecutarla automáticamente.

La rama de integración local es `codex/integracion-fase6-20261203`; no se ha publicado ni aplicado migración de producción.
