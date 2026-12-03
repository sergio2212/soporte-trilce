-- Fase 6 (preparación): conserva categorías, fallas y referencias históricas.
-- No ejecutar en producción antes de validar respaldo y esquema en una copia aislada.
-- Las fallas nuevas se insertan inactivas para no exponerlas al backend anterior.
-- La activación coordinada requiere validar qué filas son nuevas y sus estados previos.
BEGIN;
INSERT INTO tipos_equipo (nombre)
SELECT v.nombre FROM (VALUES ('Monitor'), ('CPU')) AS v(nombre)
WHERE NOT EXISTS (SELECT 1 FROM tipos_equipo t WHERE lower(t.nombre)=lower(v.nombre));

WITH propuestas(equipo, descripcion, es_otro, orden) AS (VALUES
 ('Monitor','No enciende',false,1), ('Monitor','Pantalla negra',false,2),
 ('Monitor','Imagen que parpadea',false,3), ('Monitor','Imagen distorsionada',false,4),
 ('Monitor','Otro problema',true,99),
 ('CPU','No enciende',false,1), ('CPU','Se apaga inesperadamente',false,2),
 ('CPU','Se reinicia constantemente',false,3), ('CPU','Funciona muy lento',false,4),
 ('CPU','El sistema se congela',false,5), ('CPU','Otro problema',true,99),
 ('Impresora','No enciende',false,1), ('Impresora','No imprime',false,4),
 ('Impresora','Impresión borrosa o incompleta',false,5),
 ('Impresora','No reconoce la impresora',false,6), ('Impresora','Otro problema',true,99),
 ('Proyector','No proyecta imagen',false,4), ('Proyector','Imagen borrosa',false,5),
 ('Proyector','No reconoce la conexión',false,6), ('Proyector','Otro problema',true,99),
 ('Internet','Conexión intermitente',false,3), ('Internet','No se conecta al Wi-Fi',false,4),
 ('Internet','Otro problema',true,99)
)
INSERT INTO tipos_falla (tipo_equipo_id, descripcion, es_otro, orden, activo)
SELECT t.id, p.descripcion, p.es_otro, p.orden, false FROM propuestas p
JOIN tipos_equipo t ON lower(t.nombre)=lower(p.equipo)
WHERE NOT EXISTS (SELECT 1 FROM tipos_falla f WHERE f.tipo_equipo_id=t.id AND lower(f.descripcion)=lower(p.descripcion));
COMMIT;
