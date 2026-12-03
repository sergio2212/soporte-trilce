-- Ejecutar solo DESPUÉS de desplegar y verificar el backend compatible.
-- No modifica ni elimina tipos, fallas o tickets históricos.
-- Para recuperar estados, registrar antes de ejecutar los IDs y valores activo.
BEGIN;
DO $$
DECLARE
    p record;
    tipo integer;
    falla integer;
    activos integer;
BEGIN
    FOR p IN SELECT * FROM (VALUES
        ('Monitor','No enciende',false,1),
        ('Monitor','Pantalla negra',false,2),
        ('Monitor','Imagen que parpadea',false,3),
        ('Monitor','Imagen distorsionada',false,4),
        ('Monitor','Otro problema',true,99),
        ('CPU','No enciende',false,1),
        ('CPU','Se apaga inesperadamente',false,2),
        ('CPU','Se reinicia constantemente',false,3),
        ('CPU','Funciona muy lento',false,4),
        ('CPU','El sistema se congela',false,5),
        ('CPU','No hay audio',false,6),
        ('CPU','Otro problema',true,99),
        ('Impresora','No enciende',false,1),
        ('Impresora','Atasco de papel',false,2),
        ('Impresora','No imprime',false,4),
        ('Impresora','Impresión borrosa o incompleta',false,5),
        ('Impresora','No reconoce la impresora',false,6),
        ('Proyector','No enciende',false,1),
        ('Proyector','Sin señal / cable HDMI',false,3),
        ('Proyector','No proyecta imagen',false,4),
        ('Proyector','Imagen borrosa',false,5),
        ('Proyector','No reconoce la conexión',false,6),
        ('Internet','No hay internet',false,1),
        ('Internet','Wifi lento',false,2),
        ('Internet','Conexión intermitente',false,3),
        ('Internet','No se conecta al Wi-Fi',false,4)
    ) AS v(equipo,descripcion,es_otro,orden) LOOP
        SELECT id INTO tipo FROM tipos_equipo WHERE lower(trim(nombre))=lower(p.equipo);
        IF tipo IS NULL THEN RAISE EXCEPTION 'Falta categoría %',p.equipo; END IF;
        SELECT count(*) INTO activos FROM tipos_falla
          WHERE tipo_equipo_id=tipo AND lower(trim(descripcion))=lower(p.descripcion) AND activo;
        IF activos > 1 THEN RAISE EXCEPTION 'Falla activa duplicada: % / %',p.equipo,p.descripcion; END IF;
        SELECT id INTO falla FROM tipos_falla
          WHERE tipo_equipo_id=tipo AND lower(trim(descripcion))=lower(p.descripcion)
          ORDER BY activo DESC,id LIMIT 1;
        IF falla IS NULL THEN
            INSERT INTO tipos_falla(tipo_equipo_id,descripcion,es_otro,orden,activo)
            VALUES(tipo,p.descripcion,p.es_otro,p.orden,true);
        ELSE
            UPDATE tipos_falla SET activo=true WHERE id=falla AND NOT activo;
        END IF;
    END LOOP;
    -- Mantener la opción «Otro» activa existente sin duplicarla.
    FOR p IN SELECT * FROM (VALUES ('Impresora'),('Proyector'),('Internet')) AS v(equipo) LOOP
        SELECT id INTO tipo FROM tipos_equipo WHERE lower(trim(nombre))=lower(p.equipo);
        SELECT id INTO falla FROM tipos_falla WHERE tipo_equipo_id=tipo AND es_otro
          ORDER BY activo DESC,id LIMIT 1;
        IF falla IS NULL THEN
            INSERT INTO tipos_falla(tipo_equipo_id,descripcion,es_otro,orden,activo)
            VALUES(tipo,'Otro problema',true,99,true);
        ELSE
            UPDATE tipos_falla SET activo=true WHERE id=falla AND NOT activo;
        END IF;
    END LOOP;
END $$;
COMMIT;
