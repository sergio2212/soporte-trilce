BEGIN;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='tipos_equipo' AND column_name='prioridad_base') THEN
  ALTER TABLE tipos_equipo ADD COLUMN prioridad_base TEXT CHECK (prioridad_base IN ('critica','alta','media','baja'));
  UPDATE tipos_equipo SET prioridad_base=CASE lower(trim(nombre)) WHEN 'pc' THEN 'critica' WHEN 'monitor' THEN 'media' WHEN 'cpu' THEN 'media' WHEN 'impresora' THEN 'baja' WHEN 'proyector' THEN 'media' WHEN 'internet' THEN 'media' END;
 END IF;
 IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='tipos_falla' AND column_name='prioridad_excepcion') THEN
  ALTER TABLE tipos_falla ADD COLUMN prioridad_excepcion TEXT CHECK (prioridad_excepcion IN ('critica','alta','media','baja'));
  UPDATE tipos_falla f SET prioridad_excepcion='critica' FROM tipos_equipo t WHERE f.tipo_equipo_id=t.id AND lower(trim(t.nombre))='cpu' AND lower(trim(f.descripcion)) IN ('no enciende','se apaga inesperadamente');
 END IF;
END $$;
CREATE TABLE IF NOT EXISTS matriz_sla (prioridad_base TEXT NOT NULL CHECK(prioridad_base IN ('critica','alta','media','baja')), en_clase BOOLEAN NOT NULL, prioridad_resultante TEXT CHECK(prioridad_resultante IN ('critica','alta','media','baja')), minutos INTEGER CHECK(minutos>0), version INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(prioridad_base,en_clase), CHECK ((minutos IS NULL)=(prioridad_resultante IS NULL)));
INSERT INTO matriz_sla (prioridad_base,en_clase,prioridad_resultante,minutos) VALUES ('critica',true,'critica',15),('critica',false,'media',30),('alta',true,NULL,NULL),('alta',false,NULL,NULL),('media',true,'media',30),('media',false,'baja',50),('baja',true,'baja',50),('baja',false,'baja',50) ON CONFLICT DO NOTHING;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS sla_prioridad_base TEXT;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS sla_urgencia TEXT;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS sla_minutos INTEGER;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS sla_version INTEGER;
COMMIT;
