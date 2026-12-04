"""Pruebas sin base de datos para el catálogo activo y cálculo SLA vigente."""
import unittest
from fastapi import HTTPException

from main import _catalogo_tipos, calcular_prioridad


class CursorCatalogo:
    def __init__(self, filas):
        self.filas = filas
        self.sql = ""

    def execute(self, sql, parametros=None):
        self.sql = sql
        if parametros is not None:
            raise AssertionError("La consulta del catálogo no usa parámetros")

    def fetchall(self):
        # Simula el filtro que ejecuta PostgreSQL en _catalogo_tipos.
        return [r for r in self.filas if r["tipo"].strip().lower() != "pc"]


def fila(ident, nombre, descripcion="No enciende"):
    return {
        "tipo_id": ident, "tipo": nombre, "tipo_orden": ident,
        "id": ident, "descripcion": descripcion, "es_otro": False,
    }


class CursorPrioridad:
    matriz = {
        ("critica", True): ("critica", 15),
        ("critica", False): ("media", 30),
        ("media", True): ("media", 30),
        ("media", False): ("baja", 50),
        ("alta", True): (None, None),
        ("alta", False): (None, None),
    }

    def __init__(self, base, excepcion=None):
        self.base = base
        self.excepcion = excepcion
        self.fila = None

    def execute(self, sql, parametros):
        en_clase, _tipo_falla_id = parametros
        base = self.excepcion or self.base
        prioridad, minutos = self.matriz[(base, en_clase)]
        self.fila = {
            "base": base, "prioridad_resultante": prioridad,
            "minutos": minutos, "version": 1,
        }

    def fetchone(self):
        return self.fila


class IntegracionCatalogoSla(unittest.TestCase):
    def catalogo(self, *nombres):
        rows = [fila(i, nombre) for i, nombre in enumerate(nombres, 1)]
        cursor = CursorCatalogo(rows)
        resultado = _catalogo_tipos(cursor)
        self.assertIn("te.activo", cursor.sql)
        self.assertIn("lower(trim(te.nombre)) <> 'pc'", cursor.sql)
        return resultado

    def test_categorias_actuales_visibles_y_pc_historico_oculto(self):
        self.assertEqual(
            [t["nombre"] for t in self.catalogo(
                "PC", "Monitor", "CPU", "Impresora", "Proyector", "Internet"
            )],
            ["Monitor", "CPU", "Impresora", "Proyector", "Internet"],
        )

    def test_categoria_nueva_activa_se_incluye_sin_cambiar_frontend(self):
        result = self.catalogo("Tipo nuevo")
        self.assertEqual(result[0]["nombre"], "Tipo nuevo")
        self.assertEqual(result[0]["icono"], "generico")

    def test_fallas_del_tipo_se_conservan(self):
        rows = [fila(1, "Internet", "No hay Internet"),
                {**fila(1, "Internet", "Conexión intermitente"), "id": 2}]
        cursor = CursorCatalogo(rows)
        result = _catalogo_tipos(cursor)
        self.assertEqual([f["descripcion"] for f in result[0]["fallas"]],
                         ["No hay Internet", "Conexión intermitente"])

    def test_prioridades_y_urgencias_vigentes(self):
        cases = [
            ("critica", None, True, "critica", 15),
            ("media", "critica", True, "critica", 15),
            ("media", None, True, "media", 30),
            ("media", None, False, "baja", 50),
            ("media", "critica", False, "media", 30),
        ]
        for base, exception, in_class, priority, minutes in cases:
            with self.subTest(base=base, exception=exception, in_class=in_class):
                result = calcular_prioridad(
                    CursorPrioridad(base, exception), 1, in_class
                )
                self.assertEqual(
                    (result["prioridad_resultante"], result["minutos"]),
                    (priority, minutes),
                )

    def test_rechaza_combinacion_sla_alta_sin_configuracion(self):
        cursor = CursorPrioridad("alta")
        with self.assertRaises(HTTPException) as raised:
            calcular_prioridad(cursor, 1, True)
        self.assertEqual(raised.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
