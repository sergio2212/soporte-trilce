-- Preparación compatible con el backend anterior, sin modificar tickets existentes.
BEGIN;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS clave_idempotencia TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_tickets_idempotencia
    ON tickets (docente_id, clave_idempotencia) WHERE clave_idempotencia IS NOT NULL;
COMMIT;
