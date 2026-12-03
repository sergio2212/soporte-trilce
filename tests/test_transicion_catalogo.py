"""Pruebas sin base de datos para la transición del catálogo docente."""
import unittest
from main import _catalogo_tipos, calcular_prioridad


class CursorCatalogo:
    def __init__(self, filas):
        self.filas = filas

    def execute(self, sql, parametros):
        self.parametros = parametros

    def fetchall(self):
        return self.filas


def fila(ident, nombre):
    return {"tipo_id": ident, "tipo": nombre, "id": ident,
            "descripcion": "No enciende", "es_otro": False}


class CursorPrioridad:
    def __init__(self, nombre, descripcion):
        self.fila = {"nombre": nombre, "descripcion": descripcion}

    def execute(self, sql, parametros):
        pass

    def fetchone(self):
        return self.fila


class TransicionCatalogo(unittest.TestCase):
    def nombres(self, *nombres):
        cursor = CursorCatalogo([fila(i, nombre) for i, nombre in enumerate(nombres, 1)])
        resultado = _catalogo_tipos(cursor)
        return [tipo["nombre"] for tipo in resultado]

    def test_conserva_pc_si_faltan_categorias_nuevas(self):
        self.assertEqual(self.nombres("PC", "Impresora"), ["PC", "Impresora"])
        self.assertEqual(self.nombres("PC", "CPU"), ["PC"])
        self.assertEqual(self.nombres("PC", "Monitor"), ["PC"])

    def test_oculta_pc_solo_si_ambas_categorias_estan_disponibles(self):
        self.assertEqual(self.nombres("PC", "CPU", "Monitor"), ["PC"])

    def test_transicion_completa_conserva_audio_e_internet(self):
        nombres = ["PC", "Monitor", "CPU", "Impresora", "Proyector", "Internet"]
        filas = [fila(i, nombre) for i, nombre in enumerate(nombres, 1)]
        filas += [{**fila(3, "CPU"), "id": 90, "descripcion": "No hay audio"},
                  {**fila(6, "Internet"), "id": 91, "descripcion": "No hay internet"}]
        self.assertEqual([t["nombre"] for t in _catalogo_tipos(CursorCatalogo(filas))], nombres[1:])

    def test_no_oculta_la_unica_categoria_si_pc_no_existe(self):
        self.assertEqual(self.nombres("CPU"), ["CPU"])

    def test_prioridades_historicas_y_cpu(self):
        self.assertEqual(calcular_prioridad(CursorPrioridad("PC", "No enciende"), 1, True), ("critica", 15))
        self.assertEqual(calcular_prioridad(CursorPrioridad("CPU", "No enciende"), 1, True), ("critica", 15))
        self.assertEqual(calcular_prioridad(CursorPrioridad("CPU", "Funciona muy lento"), 1, True), ("media", 30))
        self.assertEqual(calcular_prioridad(CursorPrioridad("CPU", "No enciende"), 1, False), ("media", 30))


if __name__ == "__main__":
    unittest.main()
