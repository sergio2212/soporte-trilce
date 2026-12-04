# Plan de publicación y recuperación — Fases 7.2–7.7

## Estado y bloqueos

Estado al 2026-12-04: no se hizo push ni despliegue. La persona solicitante reporta que verificó manualmente en Neon production las 16 tablas, columnas principales de 004–006 y ocho valores SLA aprobados; esos datos no se cotejaron independientemente en esta sesión. En Render se observó previamente Auto-Deploy desactivado en backend y frontends; los ajustes/build/start siguen sin revisión completa. GET /salud y /salud/db dieron HTTP 200 en una revisión previa. La sesión de Computer Use está inaccesible para este chat, por lo que quedan sin verificar índices/restricciones en producción, comparación actual de datos, configuración/billing de Neon y la restauración vigente. El respaldo y clon aislado registrados en esta fase son evidencia de ensayo, no certificación de los datos de producción actuales.

Los SLA aprobados y reportados manualmente por la persona solicitante para producción (pendientes de cotejo independiente en esta sesión):

| Prioridad base | Urgencia | Prioridad resultante | SLA (min) |
|---|---|---|---:|
| Crítica | En clase | Crítica | 15 |
| Crítica | Fuera de clase | Media | 30 |
| Media | En clase | Media | 30 |
| Media | Fuera de clase | Baja | 50 |
| Baja | En clase | Baja | 50 |
| Baja | Fuera de clase | Baja | 50 |
| Alta | En clase | Alta | 20 |
| Alta | Fuera de clase | Alta | 40 |

Valores observados en la base aislada `trilce_f75_validacion`; verificar nuevamente contra el respaldo de producción inmediatamente antes de cualquier migración. La capacidad de Neon y el presupuesto para evidencias siguen siendo bloqueos de autorización. Cada archivo puede aportar hasta 2 MiB de BYTEA: 1000 archivos máximos representan ~1.95 GiB de contenido bruto, además de TOAST/filas, WAL y copias de seguridad.

## Procedimiento de publicación

1. **Aprobar alcance y ventana.** Obtener aprobación para ambos SLA de prioridad alta o documentar formalmente que siguen sin configurar y confirmar que las reglas impiden habilitarlos. Designar operador de publicación y responsable de rollback; congelar cambios durante la ventana.
2. **Verificar artefactos.** Confirmar rama de release descendiente de `codex/fase-7-7-integracion`, revisión de los commits y CI aprobado. Verificar que el paquete contenga solo código, migraciones 004–006 y registros necesarios; excluir capturas F7.2, `.env`, dumps, logs y archivos temporales. No incluir valores de secretos en comandos, logs ni este plan.
3. **Preflight de servicios.** En consola autorizada de Neon, confirmar proyecto/branch/host, tamaño usado, cuota/límite, crecimiento, backups/PITR, conexiones y espacio esperado para evidencias/WAL. En Render, registrar servicio, rama, región, runtime, build/start command, health check y nombres de variables (nunca sus valores). Verificar que frontend y API usarán el mismo release.
4. **Respaldo y restauración de ensayo.** En una sesión segura donde `DATABASE_URL` apunte al Neon de producción aprobado, ejecutar `pg_dump --format=custom --no-owner --no-privileges --file .\backup_fase7_pre.dump --dbname="$env:DATABASE_URL"`. Comprobar `pg_restore --list .\backup_fase7_pre.dump`. Restaurar el archivo en un destino aislado vacío mediante `pg_restore --exit-on-error --no-owner --no-privileges --dbname="$env:RESTORE_VERIFY_DATABASE_URL" .\backup_fase7_pre.dump`. Comparar en origen/restore conteos de tablas críticas, último ID/fecha de tickets e historial, número y bytes de evidencias, tipos/fallas y ocho filas SLA; confirmar lecturas de tickets históricos y descarga de evidencia. No continuar si restaura con errores o hay diferencias no explicadas.
5. **Preflight de migración en restore.** Aplicar en el destino restaurado, en este orden y una vez adicional para comprobar idempotencia: `psql --dbname="$env:RESTORE_VERIFY_DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/004_fase72_catalogo.sql`, luego 005 y luego 006. Verificar las ocho filas de `matriz_sla`, seis tiempos aprobados y dos altas NULL; comprobar que los valores previos de tickets, claves, historial y evidencias no cambiaron. Las migraciones son aditivas; no usar un restore sobre la base viva.
6. **Ventana de producción.** Con aprobación escrita y backup/restore verificados, detener cambios administrativos durante la migración. Usar el DSN protegido de Neon aprobado y aplicar 004, 005 y 006 con `psql --dbname="$env:DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/004_fase72_catalogo.sql` y repetir para 005/006. No rellenar los SLA pendientes. Guardar salida de éxito sin imprimir DSN ni datos personales. Verificar esquema, ocho filas, seis valores y NULL de prioridad alta antes de despliegue.
7. **Publicación.** Desplegar el commit aprobado en el servicio Render existente, conservando exactamente su build/start/environment actuales; volver a publicar los tres portales en el hosting ya configurado. Como referencia de compatibilidad de API, el backend es FastAPI y las dependencias están en `requirements.txt`; no cambiar comandos/configuración de servicio hasta confirmarlos en el dashboard.
8. **Validación inmediata.** Comprobar HTTP 200 de `/salud`, `/salud/db`, `/catalogo` y carga de docente/soporte/admin/favicon. Con cuenta autorizada verificar OTP por buzón de prueba, permisos 401/403, cinco tipos vigentes, fallas, consulta QR, activos, reporte y seguimiento, diagnóstico/evidencia, historial y SLA congelado. Verificar paginación/exportación, encuesta, reintento sin doble escritura y una lectura autenticada. Usar destinatario de correo de prueba aprobado; nunca enviar OTP/correos a personas reales para validar.
9. **Observación.** Durante la ventana revisar errores, latencias p95/p99, conexiones y almacenamiento en dashboards Render/Neon; medir un arranque frío sin mantener el servicio artificialmente activo. Comparar con línea base productiva equivalente. Revisar crecimiento de BYTEA/WAL/backups y detener nuevas evidencias si el presupuesto de almacenamiento aprobado se supera.

## Recuperación / rollback

1. Si el despliegue falla, detener publicación progresiva y volver Render y el frontend al release previamente operativo desde el historial del servicio; confirmar `/salud`, `/salud/db` y flujos de lectura. Las migraciones son aditivas y deben permanecer aplicadas al volver el binario; no ejecutar SQL destructivo ni migración inversa.
2. Si la base no supera la verificación antes de desplegar, cancelar publicación y mantener la aplicación previa. Si hay que recuperar datos, restaurar el dump solo a una base nueva y aislada, validar conteos/hash funcionales y coordinar explícitamente el cambio de conexión. No sobrescribir Neon live con `pg_restore`.
3. Tras escrituras de usuarios, no retroceder la base sin reconciliar los cambios desde el respaldo. Capturar métricas y errores, mantener la versión compatible con el esquema aditivo y solicitar decisión del responsable de datos.
4. Cerrar la ventana solo con responsable de servicio confirmando estabilidad, respaldo accesible y evidencia de pruebas. Documentar commit, timestamps, resultado y cualquier incidencia sin guardar credenciales ni datos personales.

## Evidencia local de preparación

En `trilce_f75_validacion`, migraciones 004–006 se ejecutaron dos veces cada una; el hash de campos históricos de tickets y los conteos de 350 tickets, 133 eventos y 3 evidencias (70 bytes) permanecieron iguales. Suite local de transición/SLA: 5 pruebas aprobadas. Performance local loopback está en `METRICAS_F76.csv`; no representa Render/Neon. Los health checks públicos de Render respondieron 200, pero eso no verifica cuotas, settings privados ni capacidad Neon.


## Estado F7.7 (2026-12-04)

Preflight de producción reportado por el operador: conteos/hash del respaldo coinciden (13/13; tickets 50 y eventos 224 con hashes documentados), cero huérfanos en siete verificaciones, tablas/columnas/restricciones e índice de 004–006 presentes, catálogo y ocho SLA aprobados correctos. Tamaño PostgreSQL 9,338,880 bytes. Auto-Deploy permanece apagado en backend y tres frontends. Capacidad observada previamente en Neon: 1.07 GB disponibles; uso reportado 33.19 MB. La copia restaurada aislada preservó filas y hashes tras ejecutar las migraciones dos veces.

La rama se integrará por fast-forward y se publicará en GitHub. Luego desplegar manualmente primero backend y verificar `/salud` y `/salud/db`; si pasan, desplegar docente, soporte y administración al mismo commit. Confirmar recursos estáticos/commit en cada servicio, hacer pruebas ligeras autenticadas con cuentas y datos de prueba, sin OTP a correos reales, y revisar latencias/errores. No activar Auto-Deploy. Detener y aplicar el procedimiento de recuperación del plan ante fallo crítico; no revertir la base ni perder escrituras nuevas.
## F7.8 — resultado productivo (2026-12-04)

El backend y los tres frontends servidos corresponden al commit `dcd8f0b`; los HTML de los tres portales coincidieron por Git blob con el commit. GET de salud, DB y catálogo: 200; cinco categorías vigentes. Las tres pruebas GET sin credenciales a rutas admin/soporte protegidas respondieron 401. El favicon devolvió 404 en las tres raíces porque el SVG compartido estaba fuera del directorio estático publicado. La rama de cierre incluye el SVG bajo cada raíz y enlaza `./favicon.svg`. Sin Auto-Deploy, esta corrección necesita deploy manual de los tres frontends; backend no cambió.

Cinco lecturas secuenciales normales de `/salud/db`: 164–179 ms (media 168.6 ms); cold start no medido. Sin escrituras, correos ni carga concurrente. Las pruebas que requieren OTP, QR válido, ticket sintético y credenciales de rol quedan pendientes hasta contar con cuenta(s) QA autorizada(s) y correo controlado. No iniciar carga de producción; confirmar conteos/hashes tras terminar esas pruebas.