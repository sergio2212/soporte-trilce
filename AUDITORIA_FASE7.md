# FASE 7.1 — Auditoría técnica selectiva

Base: código del workspace y registro `PROGRESO_TRILCE.txt` (publicación Fase 6, 3 dic 2026). Solo lectura; los datos de producción se citan únicamente cuando el registro los documenta. En evidencia, `L` indica línea del archivo.

| ID | Requerimiento | Estado | Evidencia (archivo y línea) | Acción pendiente | Dependencias |
|---|---|---|---|---|---|
| A01 | Catálogo de tipos administrable CRUD | PARCIAL | `main.py` L221-L254: lectura; sin rutas CRUD de tipo/falla. `schema.sql` L24-L42 | Añadir administración segura de tipos y fallas, orden/activo. | Esquema y rol admin |
| A02 | Diferenciar tipo de activo y activo individual | IMPLEMENTADO | `local_schema.sql` L20-L47: `tipos_equipo`, `tipos_falla`, `equipos`; `main.py` L1522-L1637: inventario individual | Reutilizar esa separación al administrar tipos. | Catálogo A01 |
| A03 | Fallas configurables por tipo | PARCIAL | `local_schema.sql` L25-L32; `main.py` L221-L245 limita nombres a `EQUIPOS_DOCENTES` | Quitar lista fija; CRUD de fallas enlazado al tipo. | A01, compatibilidad histórica |
| A04 | Prioridad configurable por tipo | IMPLEMENTADO | `main.py` L302: endpoint administrador; `web/admin/index.html` selector | Definir valores de tipos nuevos por administración. | Migraciones 004 y 005 |
| A05 | Matriz SLA configurable: 4 prioridades × 2 urgencias | IMPLEMENTADO | `migrations/005_fase73_sla.sql` L12; `main.py` L282 | Aprobar y registrar los dos tiempos de prioridad alta. | Decisión del profesor; migración 005 |
| A06 | Conservar SLA histórico por ticket | IMPLEMENTADO | `main.py` L925; `migrations/005_fase73_sla.sql` L14 | Los tickets anteriores a la migración conservan prioridad y plazo existentes; snapshot adicional no reconstruido. | Migración 005 |
| A07 | Subtipos/componentes por tipo | IMPLEMENTADO | `migrations/006_fase74_gestion_tecnica.sql` L2; `main.py` L323 | Administrar componentes desde el catálogo. | Migración 006; permisos admin y soporte |
| A08 | Diagnóstico, solución y evidencia | IMPLEMENTADO | `main.py` L1261, L1320 y L1673; `web/soporte/index.html` | Diagnóstico y solución obligatorios; componente y evidencia opcionales. | PostgreSQL persistente; PNG/JPEG/PDF hasta 2 MB; migración 006 |
| A09 | Bitácora automática de estados y tiempos | IMPLEMENTADO | `main.py` L1231, L1288, L1320 y L1651; `migrations/006_fase74_gestion_tecnica.sql` | Mantener transacciones y registrar acciones del flujo existente. | Migración 006 |
| R01 | Arranque en frío Render | PARCIAL | `web/docente/index.html`: estado conectando/espera y recuperación; demora local simulada de 16 s verificada en 8005 | Medir arranque frío y recuperación en Render con telemetría autorizada. | Infraestructura/telemetría Render; no reproducible en local |
| R02 | Lentitud puntual GET /catalogo | PARCIAL | `main.py` L246-L256 caché TTL 15 s; `METRICAS_F76.csv`: en loopback, p95 estable VU1/10/25/50 bajó 61.78/309.27/730.21/1667.51 ms a 15.54/35.86/105.89/638.32 ms; EXPLAIN y carga incluidos | Repetir con datos/observabilidad de producción; resultados locales no representan Render/Neon. | Volumen, configuración y métricas Render/Neon |
| R03 | Reintentos: backoff, jitter, Retry-After | IMPLEMENTADO | `web/docente/index.html` L982-L1020; `web/soporte/index.html` L1208-L1248; `web/admin/index.html` L1391-L1431: reintentos acotados solo GET/HEAD, backoff+jitter y Retry-After | Mantener límites; observar errores reales tras publicación. | API puede devolver Retry-After |
| R04 | Idempotencia tickets y registro docente | IMPLEMENTADO | `main.py` L607 bloqueo transaccional OTP por correo; L963 bloqueo por docente/clave idempotente antes de crear ticket; índice único existente en migración 003; concurrencia local aprobada | Validar concurrencia productiva después de publicar. | Migración 003 existente; base aislada |
| R05 | Caché de catálogo | IMPLEMENTADO | `main.py` L213-L256: caché de proceso TTL 15 s, copia defensiva y bloqueo; invalidación tras CRUD en L402-L468; pruebas TTL, aislamiento e invalidación aprobadas | Cambios en otros procesos pueden tardar hasta TTL; consistencia distribuida inmediata requeriría infraestructura aprobada. | Sin datos por usuario; sin dependencia externa |
| R06 | Polling y pestañas ocultas | IMPLEMENTADO | `web/docente/index.html` L1760-L1815; `web/soporte/index.html` L1450-L1500; `web/admin/index.html` L1630-L1680: temporizadores secuenciales, pausa al ocultar, reanudación y detención al cerrar/logout; navegador local aprobado | Vigilar carga y comportamiento real tras publicación. | Eventos de visibilidad del navegador |
| R07 | Favicon en los tres portales | IMPLEMENTADO | `web/favicon.svg`; los tres portales lo enlazan en L5; servido como SVG HTTP 200 en local | Ninguna. | Sin dependencias |
| C01 | OTP y autorización | IMPLEMENTADO | `PROGRESO_TRILCE.txt` L629: regresión local OTP/permisos; `main.py` L538-L660 OTP, L134-L173 roles; informe QA previo | Mantener casos de regresión OTP, roles y aislamiento en F7.2. | Evidencia de Fase 6 vigente; escritura prod no probada |
| C02 | Número de ticket en confirmación | IMPLEMENTADO | `web/docente/index.html` L1702-L1711 muestra `Reporte #id`; soporte/admin usan formato INC en `web/soporte/index.html` L1241, `web/admin/index.html` L1399 | Conservar formato e incluirlo coherentemente en confirmación. | Sin dependencia adicional |
| C03 | Navegación, borradores y validaciones | IMPLEMENTADO | `FASE6_DEPENDENCIAS.md` L27-L39 y `PROGRESO_TRILCE.txt` L421-L518: navegación, borradores, validaciones y confirmación verificados localmente | Preservar regresión al extender formulario. | Evidencia local Fase 6; no equivale a prod autenticada |
| C04 | Paginación, scroll, contraste y modo oscuro (soporte/admin) | IMPLEMENTADO | `main.py` L1216-L1290, L1338-L1436 y L1460-L1675; `web/admin/index.html` y `web/soporte/index.html`: API paginada, filtros, orden, estados de carga y navegación | Mantener regresión; optimización de caché/polling queda para F7.6 | Sin migración; BD local aislada `trilce_f75_validacion` |
| C05 | Conservar mejoras de fase 6 | IMPLEMENTADO | `PROGRESO_TRILCE.txt` L626-L630: publicación 338e137; cinco categorías y flujos verificados en copia aislada | Baseline de regresión; tratar migraciones/esquema de producción como bloqueados hasta acceso autorizado. | Esquema real Neon no revalidado desde auditoría solo lectura |

## Reutilización existente

- **Catálogo:** `tipos_equipo` (tipo), `tipos_falla` (fallas por tipo) y sus columnas activo/orden son base directa; `equipos` representa activos individuales. Ya existen `GET /catalogo`, `GET /qr/{token}` y endpoints de inventario `GET/POST /soporte/activos`, `POST /soporte/activos/{id}`. La interfaz de selección está en `web/docente/index.html`; soporte/admin comparten el panel de inventario, sin administración actual de tipos.
- **SLA:** `tickets.prioridad`, `tickets.plazo_atencion` y `ticket_historial`; `calcular_prioridad()` y la creación de ticket congelan hoy prioridad/plazo calculados. Se pueden reutilizar los campos, la consulta/listado y `/soporte/tickets/{id}/historial`; faltan tablas/configuración para la matriz y snapshot/versionado explícito.
- **Trazabilidad:** `atendido_en`, `tecnico_enviado_en`, `resuelto_en`, historial y notas al resolver sirven como base para bitácora y tiempos, pero no cubren diagnóstico estructurado ni evidencias.

## Resumen

Estados iniciales de Fase 7.1: **IMPLEMENTADO 5**, **PARCIAL 8**, **PENDIENTE 5**, **NO VERIFICADO 2** (20 filas). Fase 7.2 implementa localmente A01/A03 en `/admin/catalogo/*`, reutiliza `tipos_equipo`/`tipos_falla`, conserva datos históricos y publica dinámicamente tipos con fallas activas. La migración 004 es necesaria para persistir estado y orden de los tipos. Tipos sin regla de prioridad vigente permanecen desactivados; el control dinámico de reglas queda para F7.3. Ver `PROGRESO_TRILCE.txt` para pruebas y límites. Producción no fue modificada.


## Validación local posterior

En `trilce_f72_validacion`: permisos 401/403, tipo duplicado 409, bloqueo de falla sin SLA 409, creación/activación/desactivación de falla Monitor y aparición dinámica docente verificados. Siguen pendientes revisión visual completa y flujos QR, inventario, tickets históricos y CRUD integral.


## Integración y preparación F7.7

- Rama `codex/fase-7-7-integracion` parte de 147765e; cadena 8ac15ca → F7.2–F7.6 verificada. `origin/main` (3ed0d0b) es ancestro; fetch no encontró commits exclusivos remotos ni hubo conflictos.
- Migraciones 004, 005 y 006 revisadas y ejecutadas dos veces cada una en `trilce_f75_validacion`. Conteo/hash de campos históricos de tickets, historial, evidencias y filas SLA se mantuvieron; 350 tickets, 133 eventos, 3 evidencias/70 bytes; 8 combinaciones SLA, 6 configuradas y 2 altas pendientes. SQL no destructivo e idempotente.
- Valores locales: crítica/en clase 15 min; crítica/fuera 30; media/en clase 30; media/fuera 50; baja/en clase y fuera 50. Alta/en clase y alta/fuera permanecen NULL y no deben completarse sin aprobación. Monitor, CPU, Impresora, Proyector e Internet siguen activos; PC histórico inactivo.
- Regresión acumulada F7.2–F7.6 reutilizada; 5/5 pruebas unitarias actualizadas para el contrato SQL/SLA vigente. Se conservan evidencias previas de OTP, permisos, catálogo, QR, inventario, incidencias, diagnóstico/evidencia, bitácora, encuestas, exportación y paginación. Harness autenticado local con lectura/escritura a 1/10/25/50 VU y pico 50: 0 errores; sin correos reales.
- Render `/salud` y `/salud/db` respondieron HTTP 200 en GET de solo lectura. No hay acceso autorizado a consola/API de Neon ni a ajustes privados de Render: cuota/capacidad Neon y variables/build/start no verificados. Límite por archivo 2 MiB (~1.95 GiB de contenido bruto por 1000 archivos máximos, más sobrecarga). Procedimiento de respaldo, restauración verificada, migración, publicación, validación y rollback: `PLAN_DESPLIEGUE_FASE7.md`. Sin cambios productivos.

## Validación final F7.2

CRUD de tipos y fallas, permisos, duplicados, orden, bloqueo SLA y catálogo docente verificados por API en `trilce_f72_validacion`; QR, inventario, ticket, atención, seguimiento y consulta histórica aprobados. Brave: 360×740, 390×844, 768×1024, 1150×727, 1366×768 y 1920×1080 en ambos temas; sin desbordamiento horizontal ni errores JavaScript. Botón + Falla y mensaje SLA verificados en interfaz. La migración `migrations/004_fase72_catalogo.sql` añade estado y orden del tipo; se aplicó dos veces únicamente en la base aislada. Su aplicación futura requiere revisión del destino y despliegue coordinado; no se aplicó en producción.

## Validación F7.3

Base local aislada: ocho combinaciones configuradas y verificadas con tickets; autorización, valores inválidos, persistencia, modificación posterior sin alterar el snapshot, nuevo tipo, QR, inventario y ciclo de atención aprobados. Se verificó la transición CPU y la privacidad docente. Brave: seis resoluciones y ambos temas; formulario de matriz y flujo de tipo nuevo verificados. Migración 005 aplicada y repetida localmente sobre 004; los dos tiempos de prioridad alta quedan sin configurar hasta aprobación. Los tickets anteriores conservan prioridad y plazo, con columnas de snapshot nuevas vacías.

## Validación F7.4

Componentes con CRUD y baja lógica; diagnóstico, solución y componente se guardan al resolver, con nombre del componente conservado. Evidencia opcional PNG/JPEG/PDF con límite 2 MB, validación de firma y cierre, almacenada en PostgreSQL y descargada por personal autorizado por sede. La bitácora registra creación, asignación/inicio de atención, envío y resolución junto con responsables y marcas de servidor. Tiempo hasta atención y tiempo desde envío hasta resolución se muestran por separado.

En `trilce_f74_validacion`: CRUD y permisos, duplicados, evidencia válida/inválida y mayor de 2 MB, descarga por rol/sede y tras reiniciar, fallo inducido con rollback, OTP, QR, inventario, seguimiento e historial aprobados; se compararon prioridad y SLA de 35 tickets preexistentes. Brave: administración y soporte en seis resoluciones y ambos temas; alta de componente y resolución con evidencia verificadas en UI. Migración 006 aplicada y repetida únicamente en base aislada, posterior a 004/005. Valores de prioridad alta permanecen pendientes de aprobación.

## Integración y preparación F7.7

- Rama `codex/fase-7-7-integracion` parte de 147765e; cadena 8ac15ca → F7.2–F7.6 verificada. `origin/main` (3ed0d0b) es ancestro; fetch no encontró commits exclusivos remotos ni hubo conflictos.
- Migraciones 004, 005 y 006 revisadas y ejecutadas dos veces cada una en `trilce_f75_validacion`. Conteo/hash de campos históricos de tickets, historial, evidencias y filas SLA se mantuvieron; 350 tickets, 133 eventos, 3 evidencias/70 bytes; 8 combinaciones SLA, 6 configuradas y 2 altas pendientes. SQL no destructivo e idempotente.
- Valores locales: crítica/en clase 15 min; crítica/fuera 30; media/en clase 30; media/fuera 50; baja/en clase y fuera 50. Alta/en clase y alta/fuera permanecen NULL y no deben completarse sin aprobación. Monitor, CPU, Impresora, Proyector e Internet siguen activos; PC histórico inactivo.
- Regresión acumulada F7.2–F7.6 reutilizada; 5/5 pruebas unitarias actualizadas para el contrato SQL/SLA vigente. Se conservan evidencias previas de OTP, permisos, catálogo, QR, inventario, incidencias, diagnóstico/evidencia, bitácora, encuestas, exportación y paginación. Harness autenticado local con lectura/escritura a 1/10/25/50 VU y pico 50: 0 errores; sin correos reales.
- Render `/salud` y `/salud/db` respondieron HTTP 200 en GET de solo lectura. No hay acceso autorizado a consola/API de Neon ni a ajustes privados de Render: cuota/capacidad Neon y variables/build/start no verificados. Límite por archivo 2 MiB (~1.95 GiB de contenido bruto por 1000 archivos máximos, más sobrecarga). Procedimiento de respaldo, restauración verificada, migración, publicación, validación y rollback: `PLAN_DESPLIEGUE_FASE7.md`. Sin cambios productivos.


## Cierre de publicación F7.7 — 2026-12-04

- Verificación manual de Neon production reportada por el operador: 13/13 conteos históricos coinciden; los hashes de 50 tickets (`f7237bf18f63bc7c1fd1422d15c3f4eb`) y 224 eventos (`57c71de649fd1bc93682a4ca6bc9ad9e`) coinciden con el respaldo; 7/7 conteos de huérfanos en cero; 16 tablas; restricciones validadas; PK/FK/checks e índice único esperados presentes; cinco tipos activos y PC inactivo; matriz SLA 15/30, 20/40, 30/50, 50/50 con alta versión 2. `pg_database_size`: 9,338,880 bytes. Auto-Deploy apagado en los cuatro servicios.
- Contraste con migraciones 004–006: catálogo y orden/estado (004), prioridad/SLA y snapshot de tickets (005), componentes/evidencias/diagnóstico/bitácora (006); el índice único `idx_componente_tipo_nombre` y restricciones reportados corresponden a las definiciones originales. Evidencia de ensayo ya existente: migraciones repetidas en clon restaurado; 13 conteos sin cambios, hashes históricos iguales, cero huérfanos/constraints inválidas.
- Compatibilidad local: el backend lee la matriz persistida, rechaza combinaciones incompletas y guarda plazo/versión en cada ticket; CRUD de matriz y ocho combinaciones ya validados en clon aislado. Valores de alta configurados en el clon y reportados en producción: 20/40, versión 2. Pruebas regresivas acumuladas 5/5 y carga local 1/10/25/50 + pico sin errores; no repetidas.
- Capacidad Neon: UI previamente mostró 1.07 GB de espacio disponible (lectura del 2026-12-03); el tamaño PostgreSQL actual reportado es 9.34 MB. No hay bloqueo de cuota observado para publicación inicial; vigilar crecimiento de evidencia, con máximo de 2 MiB por archivo. Sin cambio de plan.
- Preparación lista para push y despliegue manual. No se ejecutaron migraciones de producción ni despliegues desde esta actualización. Validaciones de portales y métricas públicas quedan para después del despliegue manual.