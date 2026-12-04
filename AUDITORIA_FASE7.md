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
| R01 | Arranque en frío Render | NO VERIFICADO | `PROGRESO_TRILCE.txt` L626-L630 registra API activa/publicada; no mide latencia fría | Medir con telemetría/sonda autorizada en ventana representativa. | Métricas Render; fuera de auditoría local |
| R02 | Lentitud puntual GET /catalogo | NO VERIFICADO | `main.py` L248-L254: consulta sedes y catálogo por petición; no hay datos de duración | Medir p50/p95 y SQL en registros existentes, sin prueba de carga. | Logs/métricas Render y Neon |
| R03 | Reintentos: backoff, jitter, Retry-After | PARCIAL | `web/docente/index.html` L984-L1006: espera fija 8 s; excluye 429 de reintento; no lee Retry-After. Soporte/admin sin wrapper equivalente verificado | Backoff exponencial con jitter y Retry-After; criterios por método/estado. | Política de reintento y API |
| R04 | Idempotencia tickets y registro docente | PARCIAL | Tickets: `main.py` L694-L703, L718-L738; registro OTP L662-L688: consulta y luego inserta sin clave idempotente | Asegurar concurrencia de tickets y deduplicar registro/emisión OTP con clave/índice. | Índices y contrato cliente |
| R05 | Caché de catálogo | PENDIENTE | `web/docente/index.html` L1425-L1433 carga catálogo; `main.py` L248-L254 consulta BD. Sin caché evidenciada | Caché con invalidación/TTL apropiado y política HTTP coherente. | Catálogo administrable A01 |
| R06 | Polling y pestañas ocultas | PARCIAL | `web/soporte/index.html` L1113, L1347-L1349 y `web/admin/index.html` L1271, L1505-L1507: 15 s; docente L1758-L1773: 5 s. Sin suspensión por visibilidad evidenciada | Pausar ocultas, reanudar con refresco y revisar intervalo según uso. | UX y carga API |
| R07 | Favicon en los tres portales | PENDIENTE | `web/docente/index.html` L1-L8, `web/soporte/index.html` L1-L8, `web/admin/index.html` L1-L8: sin declaración de icono | Añadir favicon compartido y verificar ruta/servido. | Recurso gráfico |
| C01 | OTP y autorización | IMPLEMENTADO | `PROGRESO_TRILCE.txt` L629: regresión local OTP/permisos; `main.py` L538-L660 OTP, L134-L173 roles; informe QA previo | Mantener casos de regresión OTP, roles y aislamiento en F7.2. | Evidencia de Fase 6 vigente; escritura prod no probada |
| C02 | Número de ticket en confirmación | IMPLEMENTADO | `web/docente/index.html` L1702-L1711 muestra `Reporte #id`; soporte/admin usan formato INC en `web/soporte/index.html` L1241, `web/admin/index.html` L1399 | Conservar formato e incluirlo coherentemente en confirmación. | Sin dependencia adicional |
| C03 | Navegación, borradores y validaciones | IMPLEMENTADO | `FASE6_DEPENDENCIAS.md` L27-L39 y `PROGRESO_TRILCE.txt` L421-L518: navegación, borradores, validaciones y confirmación verificados localmente | Preservar regresión al extender formulario. | Evidencia local Fase 6; no equivale a prod autenticada |
| C04 | Paginación, scroll, contraste, modo oscuro (soporte/admin) | PARCIAL | `FASE6_DEPENDENCIAS.md` L41 y `PROGRESO_TRILCE.txt` L439-L480: temas/usabilidad comprobados; historial docente completo sin paginar. Portales gestión no tienen en este registro evidencia vigente de paginación exhaustiva | Auditar scroll/contraste/paginación de gestión y acordar límites API/UI. | Volumen esperado; datos QA previos |
| C05 | Conservar mejoras de fase 6 | IMPLEMENTADO | `PROGRESO_TRILCE.txt` L626-L630: publicación 338e137; cinco categorías y flujos verificados en copia aislada | Baseline de regresión; tratar migraciones/esquema de producción como bloqueados hasta acceso autorizado. | Esquema real Neon no revalidado desde auditoría solo lectura |

## Reutilización existente

- **Catálogo:** `tipos_equipo` (tipo), `tipos_falla` (fallas por tipo) y sus columnas activo/orden son base directa; `equipos` representa activos individuales. Ya existen `GET /catalogo`, `GET /qr/{token}` y endpoints de inventario `GET/POST /soporte/activos`, `POST /soporte/activos/{id}`. La interfaz de selección está en `web/docente/index.html`; soporte/admin comparten el panel de inventario, sin administración actual de tipos.
- **SLA:** `tickets.prioridad`, `tickets.plazo_atencion` y `ticket_historial`; `calcular_prioridad()` y la creación de ticket congelan hoy prioridad/plazo calculados. Se pueden reutilizar los campos, la consulta/listado y `/soporte/tickets/{id}/historial`; faltan tablas/configuración para la matriz y snapshot/versionado explícito.
- **Trazabilidad:** `atendido_en`, `tecnico_enviado_en`, `resuelto_en`, historial y notas al resolver sirven como base para bitácora y tiempos, pero no cubren diagnóstico estructurado ni evidencias.

## Resumen

Estados iniciales de Fase 7.1: **IMPLEMENTADO 5**, **PARCIAL 8**, **PENDIENTE 5**, **NO VERIFICADO 2** (20 filas). Fase 7.2 implementa localmente A01/A03 en `/admin/catalogo/*`, reutiliza `tipos_equipo`/`tipos_falla`, conserva datos históricos y publica dinámicamente tipos con fallas activas. La migración 004 es necesaria para persistir estado y orden de los tipos. Tipos sin regla de prioridad vigente permanecen desactivados; el control dinámico de reglas queda para F7.3. Ver `PROGRESO_TRILCE.txt` para pruebas y límites. Producción no fue modificada.


## Validación local posterior

En `trilce_f72_validacion`: permisos 401/403, tipo duplicado 409, bloqueo de falla sin SLA 409, creación/activación/desactivación de falla Monitor y aparición dinámica docente verificados. Siguen pendientes revisión visual completa y flujos QR, inventario, tickets históricos y CRUD integral.


## Validación final F7.2

CRUD de tipos y fallas, permisos, duplicados, orden, bloqueo SLA y catálogo docente verificados por API en `trilce_f72_validacion`; QR, inventario, ticket, atención, seguimiento y consulta histórica aprobados. Brave: 360×740, 390×844, 768×1024, 1150×727, 1366×768 y 1920×1080 en ambos temas; sin desbordamiento horizontal ni errores JavaScript. Botón + Falla y mensaje SLA verificados en interfaz. La migración `migrations/004_fase72_catalogo.sql` añade estado y orden del tipo; se aplicó dos veces únicamente en la base aislada. Su aplicación futura requiere revisión del destino y despliegue coordinado; no se aplicó en producción.

## Validación F7.3

Base local aislada: ocho combinaciones configuradas y verificadas con tickets; autorización, valores inválidos, persistencia, modificación posterior sin alterar el snapshot, nuevo tipo, QR, inventario y ciclo de atención aprobados. Se verificó la transición CPU y la privacidad docente. Brave: seis resoluciones y ambos temas; formulario de matriz y flujo de tipo nuevo verificados. Migración 005 aplicada y repetida localmente sobre 004; los dos tiempos de prioridad alta quedan sin configurar hasta aprobación. Los tickets anteriores conservan prioridad y plazo, con columnas de snapshot nuevas vacías.

## Validación F7.4

Componentes con CRUD y baja lógica; diagnóstico, solución y componente se guardan al resolver, con nombre del componente conservado. Evidencia opcional PNG/JPEG/PDF con límite 2 MB, validación de firma y cierre, almacenada en PostgreSQL y descargada por personal autorizado por sede. La bitácora registra creación, asignación/inicio de atención, envío y resolución junto con responsables y marcas de servidor. Tiempo hasta atención y tiempo desde envío hasta resolución se muestran por separado.

En `trilce_f74_validacion`: CRUD y permisos, duplicados, evidencia válida/inválida y mayor de 2 MB, descarga por rol/sede y tras reiniciar, fallo inducido con rollback, OTP, QR, inventario, seguimiento e historial aprobados; se compararon prioridad y SLA de 35 tickets preexistentes. Brave: administración y soporte en seis resoluciones y ambos temas; alta de componente y resolución con evidencia verificadas en UI. Migración 006 aplicada y repetida únicamente en base aislada, posterior a 004/005. Valores de prioridad alta permanecen pendientes de aprobación.
