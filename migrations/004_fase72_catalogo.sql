BEGIN;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name='tipos_equipo' AND column_name='activo') THEN
  ALTER TABLE tipos_equipo ADD COLUMN activo BOOLEAN NOT NULL DEFAULT FALSE;
  ALTER TABLE tipos_equipo ADD COLUMN IF NOT EXISTS orden INTEGER NOT NULL DEFAULT 100;
  UPDATE tipos_equipo SET activo=TRUE, orden=CASE lower(trim(nombre)) WHEN 'monitor' THEN 1 WHEN 'cpu' THEN 2 WHEN 'impresora' THEN 3 WHEN 'proyector' THEN 4 WHEN 'internet' THEN 5 END WHERE lower(trim(nombre)) IN ('monitor','cpu','impresora','proyector','internet');
 ELSE
  ALTER TABLE tipos_equipo ADD COLUMN IF NOT EXISTS orden INTEGER NOT NULL DEFAULT 100;
 END IF;
END $$;
COMMIT;
