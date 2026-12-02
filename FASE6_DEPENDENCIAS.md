# Fase 6: dependencias y decisiones pendientes

Base: `origin/main` en `1857533`. La rama incorpora presentación local, navegación por etapas, privacidad de prioridad y una migración de catálogo aplicada solo a PostgreSQL local.

## Referencia y arquitectura

La portada de Base44 se pudo observar desde el editor autenticado: fondo neutro, tipografía sencilla, contenido centrado y acciones apiladas. La vista previa de `/acceso` devolvió «Preview not available yet», por lo que no se pudieron recorrer todas las pantallas. Se visualizaron los nombres de los componentes y la hoja `index.css`; la edición está restringida por el plan. No se exportó el proyecto.

El portal es HTML, CSS y JavaScript en un solo archivo. `main.py` expone API FastAPI; `correos.py` contiene plantillas y envío Brevo; `seguridad.py` implementa contraseñas y tokens; la encuesta tiene interfaz y flujo independientes. La aplicación local sirve HTML mediante `local_dev.py`, con sustitución de la dirección de API. Antes de separar recursos hay que confirmar cómo Render sirve archivos estáticos y adaptar el servidor local, ya que el wrapper actual devuelve contenido como HTML. `schema.sql` histórico y `local_schema.sql` no representan necesariamente el esquema completo de producción; se debe inspeccionar mediante una fuente autorizada antes de preparar migraciones definitivas.

## Catálogo y datos históricos

El catálogo docente local contiene Monitor, CPU, Impresora, Proyector e Internet, cada uno con fallas propias y «Otro problema». Los nombres y fallas proceden de PostgreSQL. PC permanece para consultas y reportes históricos, pero deja de ofrecerse para reportes nuevos; las categorías no confirmadas también quedan excluidas de la oferta docente. Fallas equivalentes se agrupan en la oferta sin borrar sus registros.

`tipos_falla.tipo_equipo_id`, `equipos.tipo_equipo_id` y referencias de tickets conectan categorías con historial, QR, inventario y reportes. La migración `migrations/001_fase6_catalogo_docente.sql` inserta categorías y fallas sin reasignar ni eliminar registros. Se ejecutó dos veces en `trilce_local`; la segunda ejecución no insertó filas. Antes de cualquier publicación se debe revisar y aplicar la migración en el destino correspondiente, con su propio respaldo; no se ha ejecutado en producción.

Fallas propuestas para revisión: Monitor: no enciende, pantalla negra, parpadeo, imagen distorsionada y otro; CPU: no enciende, apagado inesperado, reinicios, lentitud, congelamiento y otro; Impresora: no enciende, no imprime, atasco, impresión incompleta o borrosa, no reconoce la impresora y otro; Proyector: no enciende, no proyecta, imagen borrosa, no reconoce conexión y otro; Internet: sin conexión, lenta, intermitente, no conecta a Wi-Fi y otro. Evitar duplicados semánticos y mantener la descripción obligatoria para «Otro problema».

## Prioridad y contratos

El backend calcula prioridad por equipo y si está en clase; soporte y administración la usan en listados, filtros, indicadores y plazos. La rama elimina prioridad de la creación, recuperación idempotente, reportes docentes y seguimiento; las consultas de soporte y administración la conservan. En CPU, «No enciende» y «Se apaga inesperadamente» son críticas durante clase porque impiden operar el equipo; reinicios, lentitud, congelamiento y «Otro» son medias. Fuera de clase se aplica la reducción existente: crítica a media y media a baja. Los plazos existentes son 15, 30 y 50 minutos respectivamente. Monitor sigue la regla media existente. Se probaron seis combinaciones de CPU y las respuestas docentes no exponen la prioridad.

## Ubicación

El flujo manual actual exige piso y aula numérica con patrón 101–606; la tabla `ambientes` y los paneles de gestión admiten ambientes con nombre. Una impresora podría estar fuera de un aula. Propuesta: consultar ambientes reales y activos por sede, ofrecer selección de ambiente y conservar el flujo QR; acordar validaciones y cobertura de datos antes de modificar contratos o migrar. No inventar ubicaciones.

## Navegación pendiente

La rama muestra una etapa por vez y usa History API con identificador efímero y nombre de etapa. El identificador se conserva en `sessionStorage` para recuperar la asociación tras recargar; al cerrar sesión o enviar se invalida. El token del QR entrante se retira de la URL y del estado de historial y se conserva en la pestaña para la recarga. Se probaron QR válido e inválido, retroceso, avance, recarga, borrador y cierre. Las flechas de Brave se pulsaron en una ventana real; Android físico y gestos móviles no se probaron.

## Validación pendiente

Playwright con Brave permitió verificar los seis tamaños solicitados con dimensiones efectivas, ambos temas, formulario y modal, sin desbordamiento horizontal; se revisaron capturas de móvil. Se verificaron foco, teclado y flujos locales concretos, pero esto no equivale a una auditoría WCAG AA ni a una prueba en Android físico. El objetivo de 30 segundos requiere una prueba con participantes y no se presenta como resultado alcanzado.

## Sesión

«Cambiar correo» autenticado ejecutaba el mismo cierre de sesión y abría el acceso; no modificaba una cuenta ni conservaba una sesión diferente. Se eliminó esa opción y se conservó el cierre con confirmación y aviso de borrador. «Usar otro correo» permanece durante OTP, cuando aún no existe sesión activa.

## Inicio y conteos

El endpoint autenticado `/docentes/mis-reportes` conserva sus primeros 50 resultados por defecto y añade el nombre del docente y conteos agregados de todos sus tickets. «Pendientes de atención» cuenta exclusivamente el estado `nuevo`; los estados en proceso siguen incluidos en el total. El historial solicita `?todos=true` para ofrecer todos los reportes propios. Esa consulta completa puede requerir paginación si el volumen crece. No se cambió el esquema ni se exponen prioridades al docente.


## Auditoría local de navegación y visualización (2 de diciembre de 2026)

El historial interno conserva el origen real de la vista individual y el identificador del reporte en cada entrada. Volver desde el historial abierto en Inicio utiliza la entrada anterior. El formulario conserva su identificador durante visitas al historial y puede restaurarse tras recargar; al enviar o cerrar sesión se invalida. Se corrigió también el ajuste de textos largos en el resumen del seguimiento.

Se probaron 0, 1, 2, 3, 10, 50 y 100 reportes sintéticos: el inicio muestra hasta tres, los contadores usan el total y el historial ofrece todos. La carga de 100 en esta base local tardó aproximadamente 0,38 s; no se infiere rendimiento con volúmenes mayores y el endpoint completo aún no pagina. Los datos sintéticos se limpiaron al terminar.

Se verificaron los once tamaños solicitados y sus orientaciones inversas en Brave; Firefox, WebKit, Chrome y Edge se probaron en cuatro tamaños representativos y ambos temas. Los perfiles de iPhone, iPad, Pixel y Galaxy fueron emulados; no sustituyen dispositivos físicos. No se verificaron Samsung Internet, Safari/iOS reales, teclado virtual ni gestos o botón físico de retroceso. Axe se ejecutó en inicio, historial, detalle, formulario y confirmación tras las transiciones sin infracciones automáticas; no sustituye lector de pantalla ni auditoría completa con usuarios.
