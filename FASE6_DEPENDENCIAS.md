# Fase 6: dependencias y decisiones pendientes

Base: `origin/main` en `1857533`. La rama incorpora presentación local, navegación por etapas y eliminación de prioridad de las respuestas destinadas al docente. El catálogo y las reglas de negocio siguen pendientes de la definición de prioridad de CPU.

## Referencia y arquitectura

La portada de Base44 se pudo observar desde el editor autenticado: fondo neutro, tipografía sencilla, contenido centrado y acciones apiladas. La vista previa de `/acceso` devolvió «Preview not available yet», por lo que no se pudieron recorrer todas las pantallas. Se visualizaron los nombres de los componentes y la hoja `index.css`; la edición está restringida por el plan. No se exportó el proyecto.

El portal es HTML, CSS y JavaScript en un solo archivo. `main.py` expone API FastAPI; `correos.py` contiene plantillas y envío Brevo; `seguridad.py` implementa contraseñas y tokens; la encuesta tiene interfaz y flujo independientes. La aplicación local sirve HTML mediante `local_dev.py`, con sustitución de la dirección de API. Antes de separar recursos hay que confirmar cómo Render sirve archivos estáticos y adaptar el servidor local, ya que el wrapper actual devuelve contenido como HTML. `schema.sql` histórico y `local_schema.sql` no representan necesariamente el esquema completo de producción; se debe inspeccionar mediante una fuente autorizada antes de preparar migraciones definitivas.

## Catálogo y datos históricos

El catálogo local activo obtenido de `/catalogo` contiene PC, Internet, Impresora y Proyector. PC tiene «No enciende», «Se apagó sola» y «Otro problema»; Internet tiene «No hay internet» y «Wifi lento»; Impresora y Proyector tienen cuatro opciones cada uno, incluyendo «Otro problema». El catálogo real se obtiene de PostgreSQL; el frontend no debe sustituirlo por opciones fijas.

`tipos_falla.tipo_equipo_id`, `equipos.tipo_equipo_id` y referencias de tickets conectan categorías con historial, QR, inventario y reportes. Mantener PC y sus identificadores para datos existentes; agregar Monitor y CPU mediante migración versionada, idempotente y no destructiva cuando se aprueben fallas y reglas. No reasignar tickets antiguos. Verificar además el impacto en estadísticas, filtros, correos y ambos portales de gestión.

Fallas propuestas para revisión: Monitor: no enciende, pantalla negra, parpadeo, imagen distorsionada y otro; CPU: no enciende, apagado inesperado, reinicios, lentitud, congelamiento y otro; Impresora: no enciende, no imprime, atasco, impresión incompleta o borrosa, no reconoce la impresora y otro; Proyector: no enciende, no proyecta, imagen borrosa, no reconoce conexión y otro; Internet: sin conexión, lenta, intermitente, no conecta a Wi-Fi y otro. Evitar duplicados semánticos y mantener la descripción obligatoria para «Otro problema».

## Prioridad y contratos

El backend calcula prioridad por equipo y si está en clase; soporte y administración la usan en listados, filtros, indicadores y plazos. La rama elimina prioridad de la creación, recuperación idempotente, reportes docentes y seguimiento; las consultas de soporte y administración la conservan. Se probó el contrato local. El código documenta Monitor con prioridad media por defecto; falta confirmar la equivalencia de CPU con PC antes de agregarla.

## Ubicación

El flujo manual actual exige piso y aula numérica con patrón 101–606; la tabla `ambientes` y los paneles de gestión admiten ambientes con nombre. Una impresora podría estar fuera de un aula. Propuesta: consultar ambientes reales y activos por sede, ofrecer selección de ambiente y conservar el flujo QR; acordar validaciones y cobertura de datos antes de modificar contratos o migrar. No inventar ubicaciones.

## Navegación pendiente

La rama muestra una etapa por vez y usa History API con identificador efímero y nombre de etapa; no añade datos personales al estado del historial. Se comprobó avance y retroceso, restauración de borrador y cierre de sesión. Faltan pruebas completas de QR, invalidación de dependencias, avance nativo en móvil y navegación tras envío. El enlace QR existente todavía utiliza parámetros en la URL y requiere revisión de compatibilidad antes de cambiarlo.

## Validación pendiente

Las verificaciones parciales no constituyen una auditoría WCAG AA. Se probó teclado en el acceso y un flujo local en navegador; faltan las seis resoluciones solicitadas, pruebas móviles nativas y regresión integral. El control de tamaño de la herramienta de navegador no alteró las dimensiones efectivas del viewport. El objetivo de 30 segundos requiere una prueba específica con participantes y no se presenta como resultado alcanzado.
