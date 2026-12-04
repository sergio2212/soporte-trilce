"""API del sistema de soporte técnico multisede Trilce (versión 2).

Incluye: reporte del docente por QR, login con roles (técnico / administrador),
gestión de tickets para soporte, historial, indicadores y administración de usuarios.
"""
import hashlib
import base64
import binascii
import copy
import hmac
import os
import re
import secrets
import time
import threading
from contextlib import contextmanager
from typing import Literal, Optional

import psycopg2
import psycopg2.extras
from datetime import datetime, timezone
import math
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

import unicodedata
import correos
import seguridad

DATABASE_URL = os.environ.get("DATABASE_URL")
# En producción pon aquí las URLs de tus páginas, separadas por coma.
URL_DOCENTE = os.environ.get("URL_DOCENTE", "https://soporte-trilce-docente.onrender.com")
ORIGENES = os.environ.get("ALLOWED_ORIGINS", "*").split(",")
# Dominios de correo aceptados para docentes, separados por coma (por defecto Gmail, Hotmail, Yahoo y Outlook).
# Si la variable no existe, se usa el del colegio. Déjala vacía ("") para aceptar cualquier correo.
DOMINIOS_DOCENTES = [d.strip().lower().lstrip("@") for d in os.environ.get("DOMINIO_DOCENTES", "gmail.com,hotmail.com,yahoo.com,outlook.com").split(",") if d.strip()]
if DOMINIOS_DOCENTES and "ucss.pe" not in DOMINIOS_DOCENTES:
    DOMINIOS_DOCENTES.append("ucss.pe")          # correo institucional

# ------------------------------------------------------------------
# Prioridades y plazos se almacenan en el catálogo y la matriz SLA.
# ------------------------------------------------------------------

app = FastAPI(title="Soporte Trilce")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGENES,
    allow_methods=["*"],
    allow_headers=["*"],
)
bearer = HTTPBearer(auto_error=False)


@contextmanager
def conexion():
    """Abre una conexión a la base, confirma al salir y revierte si hubo error."""
    if not DATABASE_URL:
        raise HTTPException(status_code=500, detail="Falta la variable DATABASE_URL")
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def notificar_estado(ticket_id: int):
    """Envía al docente el correo con el estado actual de su reporte (se corre en segundo plano)."""
    try:
        with conexion() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT t.id, t.estado, t.token_seguimiento, d.correo, d.nombre AS docente_nombre, s.nombre AS sede, te.nombre AS equipo,
                       f.descripcion AS falla, t.aula_reportada AS aula, t.piso_reportado AS piso
                FROM tickets t
                JOIN docentes d ON d.id = t.docente_id
                JOIN sedes s ON s.id = t.sede_id
                JOIN tipos_falla f ON f.id = t.tipo_falla_id
                JOIN tipos_equipo te ON te.id = f.tipo_equipo_id
                WHERE t.id = %s
                """,
                (ticket_id,),
            )
            t = cur.fetchone()
        if t:
            asunto, cuerpo, plano = correos.armar_correo(t, URL_DOCENTE)
            correos.enviar(t["correo"], asunto, cuerpo, plano)
    except Exception as ex:   # noqa: BLE001  (el correo nunca debe romper el flujo)
        print("notificar_estado falló:", repr(ex))


def calcular_prioridad(cur, tipo_falla_id: int, en_clase: bool):
    cur.execute("""SELECT COALESCE(f.prioridad_excepcion,t.prioridad_base) AS base,
                          m.prioridad_resultante,m.minutos,m.version
                   FROM tipos_falla f JOIN tipos_equipo t ON t.id=f.tipo_equipo_id
                   LEFT JOIN matriz_sla m ON m.prioridad_base=COALESCE(f.prioridad_excepcion,t.prioridad_base) AND m.en_clase=%s
                   WHERE f.id=%s FOR SHARE OF f,t""",(en_clase,tipo_falla_id))
    fila=cur.fetchone()
    if not fila or not fila['base'] or not fila['prioridad_resultante'] or not fila['minutos']:
        raise HTTPException(status_code=409,detail="El tipo no tiene prioridad y SLA completos para esta urgencia")
    return fila


# ------------------------------------------------------------------
# Autenticación y roles
# ------------------------------------------------------------------
def secreto() -> str:
    valor = os.environ.get("SECRET_KEY")
    if not valor or len(valor) < 20:
        raise HTTPException(
            status_code=500, detail="Falta la variable SECRET_KEY (mínimo 20 caracteres)"
        )
    return valor


ROLES_SOPORTE = ("tecnico", "admin")   # pueden VER la información (cada uno según su sede)
ROLES_GESTION = ("tecnico",)           # solo Soporte gestiona: atender, en camino y resolver
ROLES_INVENTARIO = ("admin",)          # el inventario (activos) solo lo ve y modifica el administrador


def autenticar(cur, cred: Optional[HTTPAuthorizationCredentials], roles=ROLES_SOPORTE):
    """Devuelve el usuario del token, verificando en la base que siga activo y su rol.

    roles=None acepta a cualquiera. 'tecnico' y 'admin' usan la página de Soporte;
    El administrador solo observa; Soporte gestiona."""
    if cred is None:
        raise HTTPException(status_code=401, detail="Inicia sesión para continuar")
    datos = seguridad.leer_token(cred.credentials, secreto())
    if not datos or datos.get("rol") == "docente" or "uid" not in datos:
        raise HTTPException(status_code=401, detail="Sesión inválida o vencida")
    cur.execute(
        """
        SELECT u.id, u.nombre, u.correo, u.rol, u.sede_id, u.activo, s.nombre AS sede
        FROM usuarios u LEFT JOIN sedes s ON s.id = u.sede_id
        WHERE u.id = %s
        """,
        (datos["uid"],),
    )
    usuario = cur.fetchone()
    if not usuario or not usuario["activo"]:
        raise HTTPException(status_code=401, detail="Usuario no disponible")
    if roles is not None and usuario["rol"] not in roles:
        raise HTTPException(status_code=403, detail="Tu usuario no tiene acceso a esta sección")
    return usuario


def autenticar_docente(cur, cred: Optional[HTTPAuthorizationCredentials]):
    """Valida el token Bearer de un docente autenticado por código de un solo uso."""
    if cred is None:
        raise HTTPException(status_code=401, detail="Inicia sesión con tu código de verificación para continuar")
    datos = seguridad.leer_token_docente(cred.credentials, secreto())
    if not datos:
        raise HTTPException(status_code=401, detail="Tu sesión venció o no es válida. Inicia sesión nuevamente")
    cur.execute("SELECT id, correo, nombre, apellido FROM docentes WHERE id = %s", (datos["did"],))
    docente = cur.fetchone()
    if not docente:
        raise HTTPException(status_code=401, detail="Sesión de docente no válida")
    return docente


def exigir_admin(usuario):
    if usuario["rol"] != "admin":
        raise HTTPException(status_code=403, detail="Solo el administrador puede hacer esto")


def filtro_sede(usuario):
    """None = ve todas las sedes (administrador). Cada cuenta de Soporte ve solo su sede."""
    if usuario["rol"] == "admin":
        return None
    if usuario["sede_id"] is None:
        raise HTTPException(status_code=403, detail="Tu usuario no tiene una sede asignada")
    return usuario["sede_id"]


def datos_publicos(usuario):
    return {
        "id": usuario["id"],
        "nombre": usuario["nombre"],
        "rol": usuario["rol"],
        "sede_id": usuario["sede_id"],
        "sede": usuario["sede"] or "Todas las sedes",
    }


# ------------------------------------------------------------------
# Salud
# ------------------------------------------------------------------
@app.get("/salud")
def salud():
    return {"estado": "ok"}


@app.get("/salud/db")
def salud_db():
    with conexion() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 AS ok")
        cur.fetchone()
    return {"base_de_datos": "ok"}


# ------------------------------------------------------------------
# Página del docente (sin login)
# ------------------------------------------------------------------
ORDEN_EQUIPOS = ["Monitor", "CPU", "Impresora", "Proyector", "Internet"]
_CATALOGO_TTL_SEG = 15
_catalogo_lock = threading.RLock()
_catalogo_cache = None
_catalogo_cache_expira = 0.0

def invalidar_catalogo_cache():
    global _catalogo_cache, _catalogo_cache_expira
    with _catalogo_lock:
        _catalogo_cache = None
        _catalogo_cache_expira = 0.0

def icono_tipo(nombre: str) -> str:
    return {"monitor":"monitor", "cpu":"cpu", "pc":"pc", "impresora":"impresora", "proyector":"proyector", "internet":"internet"}.get(nombre.strip().lower(), "generico")


def _catalogo_tipos(cur):
    cur.execute(
        """
        SELECT te.id AS tipo_id, te.nombre AS tipo, te.orden tipo_orden, f.id, f.descripcion, f.es_otro
        FROM tipos_falla f JOIN tipos_equipo te ON te.id = f.tipo_equipo_id
        WHERE f.activo AND te.activo AND lower(trim(te.nombre)) <> 'pc'
        ORDER BY te.orden, te.id, f.orden, f.id
        """
    )
    tipos = {}
    for f in cur.fetchall():
        nombre = f["tipo"].strip()
        t = tipos.setdefault(f["tipo_id"], {"id": f["tipo_id"], "nombre": nombre, "orden": f["tipo_orden"], "icono": icono_tipo(nombre), "fallas": []})
        t["fallas"].append({"id": f["id"], "descripcion": f["descripcion"], "es_otro": f["es_otro"]})
    return list(tipos.values())


@app.get("/catalogo")
def catalogo():
    """Página del docente sin QR: lista de sedes y catálogo de equipos con sus fallas."""
    global _catalogo_cache, _catalogo_cache_expira
    with _catalogo_lock:
        ahora = time.monotonic()
        if _catalogo_cache is not None and ahora < _catalogo_cache_expira:
            return copy.deepcopy(_catalogo_cache)
        with conexion() as conn, conn.cursor() as cur:
            cur.execute("SELECT id, nombre FROM sedes WHERE activa ORDER BY nombre")
            sedes = cur.fetchall()
            datos = {"sedes": sedes, "tipos": _catalogo_tipos(cur)}
        _catalogo_cache = copy.deepcopy(datos)
        _catalogo_cache_expira = time.monotonic() + _CATALOGO_TTL_SEG
        return datos


class TipoCatalogo(BaseModel):
    nombre: str = Field(min_length=2, max_length=80)
    orden: int = Field(default=0, ge=0, le=10000)
    activo: bool = True

class FallaCatalogo(BaseModel):
    tipo_equipo_id: int
    descripcion: str = Field(min_length=2, max_length=120)
    es_otro: bool = False
    orden: int = Field(default=0, ge=0, le=10000)
    activo: bool = True

def _nombre_catalogo(nombre):
    nombre = " ".join(nombre.split())
    if len(nombre) < 2 or not any(c.isalpha() for c in nombre):
        raise HTTPException(400, "Nombre no válido")
    return nombre

def _validar_orden_falla(cur, tipo_id, orden, except_id=None):
    cur.execute("SELECT id FROM tipos_falla WHERE tipo_equipo_id=%s AND orden=%s AND activo" + (" AND id<>%s" if except_id else ""), (tipo_id,orden,except_id) if except_id else (tipo_id,orden))
    if cur.fetchone(): raise HTTPException(409,"Ya existe una falla activa con ese orden")

PRIORIDADES = ("critica", "alta", "media", "baja")

def _validar_tipo_sla(cur,tipo_id):
    cur.execute("SELECT prioridad_base FROM tipos_equipo WHERE id=%s",(tipo_id,))
    fila=cur.fetchone()
    if not fila: raise HTTPException(404,"Tipo no encontrado")
    if not fila['prioridad_base']: raise HTTPException(409,"Asigna una prioridad al tipo antes de habilitarlo")
    cur.execute("""SELECT DISTINCT COALESCE(f.prioridad_excepcion,t.prioridad_base) AS base
                   FROM tipos_equipo t LEFT JOIN tipos_falla f ON f.tipo_equipo_id=t.id AND f.activo
                   WHERE t.id=%s""",(tipo_id,))
    bases={x['base'] for x in cur.fetchall()} | {fila['prioridad_base']}
    cur.execute("SELECT prioridad_base,count(*) AS n FROM matriz_sla WHERE prioridad_base=ANY(%s) AND minutos>0 AND prioridad_resultante IS NOT NULL GROUP BY prioridad_base",(list(bases),))
    if {x['prioridad_base'] for x in cur.fetchall() if x['n']==2} != bases:
        raise HTTPException(409,"Configura los dos tiempos SLA de la prioridad antes de habilitar el tipo")
    cur.execute("SELECT 1 FROM tipos_falla WHERE tipo_equipo_id=%s AND activo",(tipo_id,))
    if not cur.fetchone(): raise HTTPException(409,"Agrega una falla activa antes de habilitar el tipo")

class PrioridadTipo(BaseModel):
    prioridad_base: Literal['critica','alta','media','baja']

class FilaSLA(BaseModel):
    prioridad_base: Literal['critica','alta','media','baja']
    en_clase: bool
    prioridad_resultante: Literal['critica','alta','media','baja']
    minutos: int = Field(gt=0,le=525600)

@app.get('/admin/sla')
def obtener_sla(cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred))
        cur.execute("SELECT prioridad_base,en_clase,prioridad_resultante,minutos,version FROM matriz_sla ORDER BY CASE prioridad_base WHEN 'critica' THEN 1 WHEN 'alta' THEN 2 WHEN 'media' THEN 3 ELSE 4 END,en_clase DESC")
        return {'matriz':cur.fetchall()}

@app.put('/admin/sla')
def actualizar_sla(datos:FilaSLA,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred))
        cur.execute("UPDATE matriz_sla SET prioridad_resultante=%s,minutos=%s,version=version+1 WHERE prioridad_base=%s AND en_clase=%s RETURNING version",(datos.prioridad_resultante,datos.minutos,datos.prioridad_base,datos.en_clase))
        fila=cur.fetchone()
        if not fila: raise HTTPException(404,"Combinación SLA no encontrada")
        return fila

@app.put('/admin/catalogo/tipos/{tipo_id}/prioridad')
def actualizar_prioridad_tipo(tipo_id:int,datos:PrioridadTipo,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred))
        cur.execute("UPDATE tipos_equipo SET prioridad_base=%s WHERE id=%s RETURNING activo",(datos.prioridad_base,tipo_id))
        fila=cur.fetchone()
        if not fila: raise HTTPException(404,"Tipo no encontrado")
        # La configuración explícita del tipo reemplaza excepciones heredadas de la transición.
        cur.execute("UPDATE tipos_falla SET prioridad_excepcion=NULL WHERE tipo_equipo_id=%s",(tipo_id,))
        if fila['activo']: _validar_tipo_sla(cur,tipo_id)
        return {'id':tipo_id,'prioridad_base':datos.prioridad_base}

class ComponenteDatos(BaseModel):
    tipo_equipo_id: int
    nombre: str = Field(min_length=2,max_length=80)
    orden: int = Field(default=0,ge=0,le=10000)
    activo: bool = True

@app.get('/soporte/componentes')
def listar_componentes(tipo_equipo_id:int, todos:bool=False, cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        usuario=autenticar(cur,cred)
        if todos: exigir_admin(usuario)
        cur.execute("SELECT id,tipo_equipo_id,nombre,orden,activo FROM componentes_activo WHERE tipo_equipo_id=%s"+("" if todos else " AND activo")+" ORDER BY orden,id",(tipo_equipo_id,))
        return {'componentes':cur.fetchall()}

@app.post('/admin/componentes',status_code=201)
def crear_componente(datos:ComponenteDatos,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred)); nombre=_nombre_catalogo(datos.nombre)
        cur.execute("SELECT 1 FROM tipos_equipo WHERE id=%s",(datos.tipo_equipo_id,))
        if not cur.fetchone(): raise HTTPException(404,"Tipo no encontrado")
        cur.execute("SELECT 1 FROM componentes_activo WHERE tipo_equipo_id=%s AND lower(trim(nombre))=lower(%s)",(datos.tipo_equipo_id,nombre))
        if cur.fetchone(): raise HTTPException(409,"Ya existe este componente")
        try:
            cur.execute("INSERT INTO componentes_activo(tipo_equipo_id,nombre,orden,activo) VALUES(%s,%s,%s,%s) RETURNING id",(datos.tipo_equipo_id,nombre,datos.orden,datos.activo))
        except psycopg2.errors.UniqueViolation: raise HTTPException(409,"Ya existe este componente")
        return cur.fetchone()

@app.patch('/admin/componentes/{componente_id}')
def editar_componente(componente_id:int,datos:ComponenteDatos,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred)); nombre=_nombre_catalogo(datos.nombre)
        cur.execute("SELECT tipo_equipo_id FROM componentes_activo WHERE id=%s FOR UPDATE",(componente_id,)); previo=cur.fetchone()
        if not previo: raise HTTPException(404,"Componente no encontrado")
        if previo['tipo_equipo_id'] != datos.tipo_equipo_id: raise HTTPException(400,"No se puede cambiar el tipo del componente")
        cur.execute("SELECT 1 FROM componentes_activo WHERE tipo_equipo_id=%s AND lower(trim(nombre))=lower(%s) AND id<>%s",(datos.tipo_equipo_id,nombre,componente_id))
        if cur.fetchone(): raise HTTPException(409,"Ya existe este componente")
        try: cur.execute("UPDATE componentes_activo SET nombre=%s,orden=%s,activo=%s WHERE id=%s",(nombre,datos.orden,datos.activo,componente_id))
        except psycopg2.errors.UniqueViolation: raise HTTPException(409,"Ya existe este componente")
        return {'id':componente_id}

@app.delete('/admin/componentes/{componente_id}')
def desactivar_componente(componente_id:int,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred));cur.execute("UPDATE componentes_activo SET activo=FALSE WHERE id=%s RETURNING id",(componente_id,));fila=cur.fetchone()
        if not fila: raise HTTPException(404,"Componente no encontrado")
        return fila

@app.get("/admin/catalogo/tipos")
def admin_catalogo(pagina:Optional[int]=None,tamano:int=10,q:str='',cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    if pagina is not None and (pagina<1 or not 1<=tamano<=100): raise HTTPException(400,'Paginación no válida')
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur, cred))
        texto=q.strip()[:120].lower().replace('\\','\\\\').replace('%','\\%').replace('_','\\_'); params=['%'+texto+'%'];where=" WHERE lower(t.nombre) LIKE %s"
        cur.execute('SELECT count(*)::int AS total FROM tipos_equipo t'+where,params);total=cur.fetchone()['total']
        sql="SELECT t.id,t.nombre,t.orden,t.activo,t.prioridad_base, COALESCE(json_agg(json_build_object('id',f.id,'descripcion',f.descripcion,'es_otro',f.es_otro,'orden',f.orden,'activo',f.activo) ORDER BY f.orden,f.id) FILTER (WHERE f.id IS NOT NULL),'[]') fallas FROM tipos_equipo t LEFT JOIN tipos_falla f ON f.tipo_equipo_id=t.id"+where+" GROUP BY t.id ORDER BY t.orden,t.id"
        if pagina is not None: sql+=' LIMIT %s OFFSET %s';params += [tamano,(pagina-1)*tamano]
        cur.execute(sql,params);return {"tipos":cur.fetchall(),'total':total,'pagina':pagina or 1,'tamano':tamano}

@app.post("/admin/catalogo/tipos", status_code=201)
def crear_tipo_catalogo(datos: TipoCatalogo, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur, cred)); nombre=_nombre_catalogo(datos.nombre)
        cur.execute("SELECT 1 FROM tipos_equipo WHERE lower(trim(nombre))=lower(%s)",(nombre,))
        if cur.fetchone(): raise HTTPException(409,"Ya existe un tipo con ese nombre")
        cur.execute("INSERT INTO tipos_equipo(nombre,orden,activo) VALUES(%s,%s,FALSE) RETURNING id",(nombre,datos.orden))
        resultado={"id":cur.fetchone()["id"]}
    invalidar_catalogo_cache()
    return resultado

@app.patch("/admin/catalogo/tipos/{tipo_id}")
def editar_tipo_catalogo(tipo_id:int, datos:TipoCatalogo, cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred)); nombre=_nombre_catalogo(datos.nombre)
        cur.execute("SELECT nombre FROM tipos_equipo WHERE id=%s",(tipo_id,)); previo=cur.fetchone()
        if not previo: raise HTTPException(404,"Tipo no encontrado")
        if nombre.strip().lower() != previo["nombre"].strip().lower() and previo["nombre"].strip().lower() in {"pc","monitor","cpu","internet","proyector","impresora"}:
            raise HTTPException(409,"El nombre de este tipo determina su regla de prioridad y no puede modificarse")
        cur.execute("SELECT 1 FROM tipos_equipo WHERE lower(trim(nombre))=lower(%s) AND id<>%s",(nombre,tipo_id))
        if cur.fetchone(): raise HTTPException(409,"Ya existe un tipo con ese nombre")
        if datos.activo:
            _validar_tipo_sla(cur,tipo_id)
        cur.execute("UPDATE tipos_equipo SET nombre=%s,orden=%s,activo=%s WHERE id=%s RETURNING id",(nombre,datos.orden,datos.activo,tipo_id))
        if not cur.fetchone(): raise HTTPException(404,"Tipo no encontrado")
        resultado={"id":tipo_id}
    invalidar_catalogo_cache()
    return resultado

@app.post("/admin/catalogo/fallas",status_code=201)
def crear_falla_catalogo(datos:FallaCatalogo,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred)); desc=_nombre_catalogo(datos.descripcion)
        cur.execute("SELECT EXISTS(SELECT 1 FROM tipos_equipo WHERE id=%s) existe",(datos.tipo_equipo_id,)); tipo=cur.fetchone()
        if not tipo["existe"]: raise HTTPException(404,"Tipo no encontrado")
        cur.execute("SELECT 1 FROM tipos_falla WHERE tipo_equipo_id=%s AND lower(descripcion)=lower(%s)",(datos.tipo_equipo_id,desc))
        if cur.fetchone(): raise HTTPException(409,"Ya existe esa falla en el tipo")
        _validar_orden_falla(cur,datos.tipo_equipo_id,datos.orden)
        if datos.activo: raise HTTPException(409,"Las fallas nuevas se crean inactivas; actívalas después de crearlas")
        cur.execute("INSERT INTO tipos_falla(tipo_equipo_id,descripcion,es_otro,orden,activo) VALUES(%s,%s,%s,%s,FALSE) RETURNING id",(datos.tipo_equipo_id,desc,datos.es_otro,datos.orden))
        resultado={"id":cur.fetchone()["id"]}
    invalidar_catalogo_cache()
    return resultado

@app.patch("/admin/catalogo/fallas/{falla_id}")
def editar_falla_catalogo(falla_id:int,datos:FallaCatalogo,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred)); desc=_nombre_catalogo(datos.descripcion)
        cur.execute("SELECT tipo_equipo_id FROM tipos_falla WHERE id=%s",(falla_id,)); old=cur.fetchone()
        if not old: raise HTTPException(404,"Falla no encontrada")
        if old["tipo_equipo_id"] != datos.tipo_equipo_id: raise HTTPException(400,"No se puede cambiar la relación; crea la falla bajo el tipo correcto")
        cur.execute("SELECT 1 FROM tipos_falla WHERE tipo_equipo_id=%s AND lower(descripcion)=lower(%s) AND id<>%s",(datos.tipo_equipo_id,desc,falla_id))
        if cur.fetchone(): raise HTTPException(409,"Ya existe esa falla en el tipo")
        _validar_orden_falla(cur,datos.tipo_equipo_id,datos.orden,falla_id)
        cur.execute("SELECT EXISTS(SELECT 1 FROM tipos_falla WHERE tipo_equipo_id=%s AND activo) activo",(datos.tipo_equipo_id,)); tipo=cur.fetchone()
        cur.execute("UPDATE tipos_falla SET descripcion=%s,es_otro=%s,orden=%s,activo=%s WHERE id=%s",(desc,datos.es_otro,datos.orden,datos.activo,falla_id))
        resultado={"id":falla_id}
    invalidar_catalogo_cache()
    return resultado

@app.delete("/admin/catalogo/tipos/{tipo_id}")
def desactivar_tipo_catalogo(tipo_id:int,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred)); cur.execute("SELECT 1 FROM tipos_equipo WHERE id=%s",(tipo_id,))
        if not cur.fetchone(): raise HTTPException(404,"Tipo no encontrado")
        cur.execute("UPDATE tipos_equipo SET activo=FALSE WHERE id=%s",(tipo_id,))
    invalidar_catalogo_cache()
    return {"id":tipo_id,"activo":False}

@app.delete("/admin/catalogo/fallas/{falla_id}")
def desactivar_falla_catalogo(falla_id:int,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred)); cur.execute("UPDATE tipos_falla SET activo=FALSE WHERE id=%s RETURNING id",(falla_id,))
        if not cur.fetchone(): raise HTTPException(404,"Falla no encontrada")
    invalidar_catalogo_cache()
    return {"id":falla_id,"activo":False}


@app.get("/qr/{token}")
def leer_qr(token: str):
    """Si el docente entra por un QR: devuelve su sede ya identificada y el catálogo."""
    with conexion() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT s.id AS sede_id, s.nombre AS sede
            FROM equipos e JOIN sedes s ON s.id = e.sede_id
            WHERE e.token_qr = %s AND e.activo
            """,
            (token,),
        )
        qr = cur.fetchone()
        if not qr:
            print(f"[QR] Código no reconocido: {token[:40]!r}")
            raise HTTPException(status_code=404, detail="QR no válido")
        return {"sede_id": qr["sede_id"], "sede": qr["sede"], "tipos": _catalogo_tipos(cur)}


class TicketNuevo(BaseModel):
    token_qr: Optional[str] = Field(default=None, max_length=200)
    sede_id: Optional[int] = None
    tipo_falla_id: int
    aula: str = Field(min_length=1, max_length=40)
    piso: Optional[str] = Field(default=None, max_length=20)      # se deduce del aula (505 = piso 5)
    en_clase: Optional[bool] = None
    descripcion: Optional[str] = Field(default=None, max_length=300)
    correo: Optional[str] = Field(default=None, max_length=200)
    nombre: Optional[str] = Field(default=None, max_length=60)      # solo la primera vez
    apellido: Optional[str] = Field(default=None, max_length=60)
    clave_idempotencia: Optional[str] = Field(default=None, max_length=64)


REGEX_CORREO = re.compile(r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$")
REGEX_AULA = re.compile(r"^[1-6]0[1-6]$")          # 101-106, 201-206 ... 601-606 (el 1.er número es el piso)
PARTICULAS = {"de", "del", "la", "las", "los", "y", "san", "santa"}


def _palabra_nombre_valida(palabra: str) -> bool:
    """Acepta letras Unicode, guiones y apóstrofos internos (ej. Jean-Pierre, O'Brien, Ng)."""
    if not 2 <= len(palabra) <= 30:
        return False
    limpia = palabra.replace("’", "'")
    if limpia[0] in "-'" or limpia[-1] in "-'" or "--" in limpia or "''" in limpia or "-'" in limpia or "'-" in limpia:
        return False
    tiene_letra = False
    for ch in limpia:
        if ch in "-'":
            continue
        if unicodedata.category(ch).startswith("L"):
            tiene_letra = True
        else:
            return False
    return tiene_letra


def validar_nombres(nombre: str, apellido: str):
    """Hasta 4 nombres y 3 apellidos (cuentan 'de', 'la'...), letras Unicode, guiones y apóstrofos."""
    def revisar(texto, etiqueta_vacio, etiqueta_max, maximo):
        palabras = texto.split()
        if not palabras:
            raise HTTPException(status_code=422, detail=f"Ingresa {etiqueta_vacio}.")
        if len(palabras) > maximo:
            raise HTTPException(status_code=422, detail=f"Ingresa {etiqueta_vacio} (máximo {maximo} {etiqueta_max}).")
        salida = []
        for i, p in enumerate(palabras):
            if p.lower() in PARTICULAS and i > 0:
                salida.append(p.lower())
                continue
            if not _palabra_nombre_valida(p):
                raise HTTPException(
                    status_code=422,
                    detail=f"«{p}» contiene caracteres no válidos o es muy corto. Usa solo letras, espacios, guiones o apóstrofos.",
                )
            salida.append(p)
        return " ".join(salida)

    return (
        revisar(" ".join(nombre.split()), "tus nombres", "nombres", 4),
        revisar(" ".join(apellido.split()), "tus apellidos", "apellidos", 3),
    )


def normalizar_correo(correo: str) -> str:
    correo = "".join(correo.strip().lower().split())
    if not correo:
        raise HTTPException(status_code=400, detail="Escribe tu correo electrónico.")
    if "@" not in correo:
        raise HTTPException(status_code=400, detail="El correo debe incluir el símbolo @ (por ejemplo usuario@example.invalid).")
    local, _, dominio = correo.partition("@")
    if not local or not dominio or "@" in dominio:
        raise HTTPException(status_code=400, detail="El formato del correo no es válido (ejemplo: usuario@example.invalid).")
    if "." not in dominio or dominio.startswith(".") or dominio.endswith(".") or ".." in dominio:
        raise HTTPException(status_code=400, detail="El dominio del correo no es válido (ejemplo: usuario@example.invalid).")
    tld = dominio.rsplit(".", 1)[-1]
    if len(tld) < 2 or not tld.isalpha():
        raise HTTPException(status_code=400, detail="La terminación del correo no es válida (ejemplo: .com, .pe, .edu, .io).")
    if not REGEX_CORREO.match(correo) or len(correo) > 200:
        raise HTTPException(status_code=400, detail="El correo contiene caracteres no permitidos.")
    return correo


def identificar_docente(cur, correo: str, nombre: Optional[str], apellido: Optional[str]):
    """Registro al vuelo: si el correo ya existe se usa; si no, se crea con nombre y apellido.
    Va dentro de la misma transacción que el ticket: si el ticket falla, tampoco queda el docente."""
    correo = normalizar_correo(correo)
    nombre = " ".join((nombre or "").split())
    apellido = " ".join((apellido or "").split())
    cur.execute("SELECT id, correo, nombre, apellido FROM docentes WHERE correo = %s", (correo,))
    docente = cur.fetchone()
    if docente and (docente["nombre"] or "").strip():
        return docente                                   # ya identificado: no se piden ni se devuelven nombres
    nombre, apellido = validar_nombres(nombre, apellido)
    cur.execute(
        """
        INSERT INTO docentes (correo, nombre, apellido) VALUES (%s, %s, %s)
        ON CONFLICT (correo) DO UPDATE SET nombre = COALESCE(NULLIF(docentes.nombre, ''), EXCLUDED.nombre),
                                           apellido = COALESCE(NULLIF(docentes.apellido, ''), EXCLUDED.apellido)
        RETURNING id, correo, nombre, apellido
        """,
        (correo, nombre, apellido),
    )
    return cur.fetchone()


OTP_EXPIRA_MIN = 10
OTP_MAX_INTENTOS = 5
OTP_BLOQUEO_MIN = 5
OTP_VENTANA_SEG = 900
OTP_MAX_SOLICITUDES = 5
_otp_solicitudes: dict[str, list[float]] = {}
_otp_solicitudes_lock = threading.Lock()

def bloquear_otp_docente(cur, correo: str):
    """Serializa emisión/registro por correo entre todos los workers de PostgreSQL."""
    cur.execute("SELECT pg_advisory_xact_lock(hashtext('trilce_docente_otp'), hashtext(%s))", (correo,))
_bloqueos_otp_listo = False
MENSAJE_NEUTRO_OTP = "Si tu correo está registrado y habilitado, te enviamos un código de verificación. Revisa tu bandeja de entrada y correo no deseado."
MENSAJE_NEUTRO_REENVIO_OTP = "Si tu correo está registrado y habilitado, recibirás un nuevo código. Revisa tu bandeja de entrada y correo no deseado"
MENSAJE_NEUTRO_REGISTRO_OTP = "Si tu correo es válido, te enviamos un código de verificación para completar tu registro. Revisa tu bandeja de entrada y correo no deseado."


def _asegurar_bloqueos_otp(cur):
    global _bloqueos_otp_listo
    if _bloqueos_otp_listo:
        return
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS docente_codigos (
            id          SERIAL PRIMARY KEY,
            correo      TEXT NOT NULL,
            codigo_hash TEXT NOT NULL,
            intentos    SMALLINT NOT NULL DEFAULT 0,
            expira_en   TIMESTAMPTZ NOT NULL,
            usado       BOOLEAN NOT NULL DEFAULT FALSE,
            creado_en   TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    cur.execute(
        "ALTER TABLE docente_codigos ADD COLUMN IF NOT EXISTS proposito TEXT NOT NULL DEFAULT 'login'"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_docente_codigos_correo ON docente_codigos (correo, creado_en DESC)"
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS docente_bloqueos_otp (
            correo TEXT PRIMARY KEY,
            bloqueado_hasta TIMESTAMPTZ NOT NULL
        )
        """
    )
    _bloqueos_otp_listo = True


def _segundos_bloqueo_activo(cur, correo: str) -> int:
    _asegurar_bloqueos_otp(cur)
    cur.execute(
        "SELECT bloqueado_hasta FROM docente_bloqueos_otp WHERE correo = %s AND bloqueado_hasta > now()",
        (correo,),
    )
    fila = cur.fetchone()
    if not fila:
        return 0
    ahora = datetime.now(timezone.utc)
    bh = fila["bloqueado_hasta"]
    if bh.tzinfo is None:
        bh = bh.replace(tzinfo=timezone.utc)
    return max(1, int(math.ceil((bh - ahora).total_seconds())))


def _hash_codigo(correo: str, codigo: str) -> str:
    return hashlib.sha256(f"{correo}:{codigo}:{secreto()}".encode("utf-8")).hexdigest()


def _emitir_codigo_docente(cur, correo: str, nombre: str = "", proposito: str = "login") -> str:
    """Invalida códigos previos, crea un código de 6 dígitos con vencimiento y propósito."""
    _asegurar_bloqueos_otp(cur)
    prop = proposito if proposito in ("registro", "login") else "login"
    cur.execute("UPDATE docente_codigos SET usado = TRUE WHERE correo = %s AND NOT usado", (correo,))
    codigo = f"{secrets.randbelow(1_000_000):06d}"
    cur.execute(
        """
        INSERT INTO docente_codigos (correo, codigo_hash, expira_en, proposito)
        VALUES (%s, %s, now() + make_interval(mins => %s), %s)
        """,
        (correo, _hash_codigo(correo, codigo), OTP_EXPIRA_MIN, prop),
    )
    return codigo


def _enviar_correo_codigo(correo: str, codigo: str, nombre: str = "", proposito: str = "login", reenvio: bool = False):
    try:
        asunto, html_cuerpo, texto = correos.armar_correo_codigo(
            codigo, nombre, proposito=proposito, reenvio=reenvio, expira_min=OTP_EXPIRA_MIN
        )
        correos.enviar(correo, asunto, html_cuerpo, texto)
    except Exception as ex:  # noqa: BLE001
        print("Error enviando código OTP:", repr(ex))


class DocenteVerificar(BaseModel):
    correo: str = Field(min_length=5, max_length=200)
    proposito: Literal["login", "registro"] = "login"
    reenvio: bool = False


class DocenteCodigoVerificar(BaseModel):
    correo: str = Field(min_length=5, max_length=200)
    codigo: str = Field(min_length=6, max_length=6)
    proposito: Optional[Literal["login", "registro"]] = None


@app.post("/docentes/verificar")
def docente_verificar(datos: DocenteVerificar):
    """Respuesta neutra para no revelar si un correo está registrado (O-05)."""
    normalizar_correo(datos.correo)
    return {"ok": True, "mensaje": MENSAJE_NEUTRO_OTP}


@app.post("/docentes/solicitar-codigo")
def docente_solicitar_codigo(datos: DocenteVerificar, tareas: BackgroundTasks):
    """Envía un código OTP de un solo uso si el correo existe. Respuesta siempre neutra (O-05)."""
    correo = normalizar_correo(datos.correo)
    with conexion() as conn, conn.cursor() as cur:
        bloqueado_seg = _segundos_bloqueo_activo(cur, correo)
        if bloqueado_seg > 0:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": "Has agotado los 5 intentos de verificación. Por seguridad, debes esperar antes de solicitar un nuevo código.",
                    "bloqueado_segundos": bloqueado_seg,
                },
            )
    ahora = time.monotonic()
    with _otp_solicitudes_lock:
        recientes = [t for t in _otp_solicitudes.get(correo, []) if ahora - t < OTP_VENTANA_SEG]
        if len(recientes) >= OTP_MAX_SOLICITUDES:
            _otp_solicitudes[correo] = recientes
            raise HTTPException(
                status_code=429,
                detail="Alcanzaste el límite de solicitudes de código. Espera unos minutos e inténtalo nuevamente.",
            )
        recientes.append(ahora)
        _otp_solicitudes[correo] = recientes
    codigo_a_enviar = None
    nombre = ""
    proposito_real = "login"
    with conexion() as conn, conn.cursor() as cur:
        bloquear_otp_docente(cur, correo)
        cur.execute("SELECT id, nombre FROM docentes WHERE correo = %s", (correo,))
        d = cur.fetchone()
        if d:
            nombre = (d["nombre"] or "").strip()
            if datos.proposito == "registro":
                cur.execute(
                    "SELECT 1 FROM docente_codigos WHERE correo = %s AND proposito = 'registro' LIMIT 1",
                    (correo,),
                )
                if cur.fetchone():
                    proposito_real = "registro"
            if not datos.reenvio:
                cur.execute(
                    """SELECT 1 FROM docente_codigos
                       WHERE correo=%s AND proposito=%s AND NOT usado AND expira_en>now()
                       ORDER BY creado_en DESC LIMIT 1""",
                    (correo, proposito_real),
                )
                codigo_activo = cur.fetchone()
            else:
                codigo_activo = None
            if not codigo_activo:
                codigo_a_enviar = _emitir_codigo_docente(cur, correo, nombre, proposito=proposito_real)
    if codigo_a_enviar:
        tareas.add_task(_enviar_correo_codigo, correo, codigo_a_enviar, nombre, proposito_real, bool(datos.reenvio))
    return {"ok": True, "mensaje": MENSAJE_NEUTRO_REENVIO_OTP if datos.reenvio else MENSAJE_NEUTRO_OTP}


@app.post("/docentes/verificar-codigo")
def docente_verificar_codigo(datos: DocenteCodigoVerificar):
    """Valida el código OTP (vencimiento, límite de intentos y un solo uso) y entrega sesión."""
    correo = normalizar_correo(datos.correo)
    codigo = datos.codigo.strip()
    if not codigo.isdigit() or len(codigo) != 6:
        raise HTTPException(status_code=400, detail="Ingresa el código numérico de 6 dígitos.")
    error_resp = None
    docente = None
    with conexion() as conn, conn.cursor() as cur:
        bloqueado_seg = _segundos_bloqueo_activo(cur, correo)
        if bloqueado_seg > 0:
            error_resp = JSONResponse(
                status_code=429,
                content={
                    "detail": "Has agotado los intentos de verificación. Solicita un nuevo código cuando esté disponible.",
                    "intentos_restantes": 0,
                    "bloqueado_segundos": bloqueado_seg,
                },
            )
        else:
            cur.execute(
                """
                SELECT id, codigo_hash, intentos, proposito, (expira_en < now()) AS vencido
                FROM docente_codigos
                WHERE correo = %s AND NOT usado
                ORDER BY creado_en DESC
                LIMIT 1
                FOR UPDATE
                """,
                (correo,),
            )
            reg = cur.fetchone()
            proposito_invalido = bool(reg and datos.proposito and reg.get("proposito") != datos.proposito)
            if not reg or reg["vencido"]:
                if reg and reg["vencido"]:
                    cur.execute("UPDATE docente_codigos SET usado = TRUE WHERE id = %s", (reg["id"],))
                error_resp = JSONResponse(
                    status_code=401,
                    content={"detail": "Código inválido o vencido. Solicita uno nuevo."},
                )
            elif reg["intentos"] >= OTP_MAX_INTENTOS:
                cur.execute("UPDATE docente_codigos SET usado = TRUE WHERE id = %s", (reg["id"],))
                cur.execute(
                    """
                    INSERT INTO docente_bloqueos_otp (correo, bloqueado_hasta)
                    VALUES (%s, now() + make_interval(mins => %s))
                    ON CONFLICT (correo) DO UPDATE
                    SET bloqueado_hasta = GREATEST(docente_bloqueos_otp.bloqueado_hasta, EXCLUDED.bloqueado_hasta)
                    """,
                    (correo, OTP_BLOQUEO_MIN),
                )
                error_resp = JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Has agotado los intentos de verificación. Solicita un nuevo código cuando esté disponible.",
                        "intentos_restantes": 0,
                        "bloqueado_segundos": OTP_BLOQUEO_MIN * 60,
                    },
                )
            elif proposito_invalido or not hmac.compare_digest(_hash_codigo(correo, codigo), reg["codigo_hash"]):
                nuevos = reg["intentos"] + 1
                agotado = nuevos >= OTP_MAX_INTENTOS
                cur.execute(
                    "UPDATE docente_codigos SET intentos = %s, usado = %s WHERE id = %s",
                    (nuevos, agotado, reg["id"]),
                )
                if agotado:
                    cur.execute(
                        """
                        INSERT INTO docente_bloqueos_otp (correo, bloqueado_hasta)
                        VALUES (%s, now() + make_interval(mins => %s))
                        ON CONFLICT (correo) DO UPDATE
                        SET bloqueado_hasta = GREATEST(docente_bloqueos_otp.bloqueado_hasta, EXCLUDED.bloqueado_hasta)
                        """,
                        (correo, OTP_BLOQUEO_MIN),
                    )
                    error_resp = JSONResponse(
                        status_code=429,
                        content={
                            "detail": "Has agotado los intentos de verificación. Solicita un nuevo código cuando esté disponible.",
                            "intentos_restantes": 0,
                            "bloqueado_segundos": OTP_BLOQUEO_MIN * 60,
                        },
                    )
                else:
                    restantes = OTP_MAX_INTENTOS - nuevos
                    msg = (
                        "Código incorrecto. Te queda 1 intento."
                        if restantes == 1
                        else f"Código incorrecto. Te quedan {restantes} intentos."
                    )
                    error_resp = JSONResponse(
                        status_code=401,
                        content={"detail": msg, "intentos_restantes": restantes, "bloqueado_segundos": 0},
                    )
            else:
                cur.execute("UPDATE docente_codigos SET usado = TRUE WHERE id = %s", (reg["id"],))
                cur.execute("DELETE FROM docente_bloqueos_otp WHERE correo = %s", (correo,))
                cur.execute("SELECT id, correo, nombre, apellido FROM docentes WHERE correo = %s", (correo,))
                docente = cur.fetchone()
                if not docente:
                    error_resp = JSONResponse(status_code=401, content={"detail": "Código inválido o vencido."})
    if error_resp is not None:
        return error_resp
    token = seguridad.crear_token_docente(docente["id"], secreto())
    return {
        "token": token,
        "docente": {
            "id": docente["id"],
            "correo": docente["correo"],
            "nombre": docente["nombre"],
            "apellido": docente["apellido"],
            "tiene_nombre": bool((docente["nombre"] or "").strip()),
        },
    }


class DocenteRegistro(BaseModel):
    nombre: str = Field(min_length=2, max_length=60)
    apellido: str = Field(min_length=2, max_length=60)
    correo: str = Field(min_length=5, max_length=200)


@app.post("/docentes/registrar", status_code=201)
def docente_registrar(datos: DocenteRegistro, tareas: BackgroundTasks):
    """Registra (si es nuevo) y envía código OTP de verificación. Respuesta neutra para evitar enumeración (O-05)."""
    correo = normalizar_correo(datos.correo)
    nombre = " ".join(datos.nombre.split())
    apellido = " ".join(datos.apellido.split())
    nombre, apellido = validar_nombres(nombre, apellido)
    codigo = None
    with conexion() as conn, conn.cursor() as cur:
        bloquear_otp_docente(cur, correo)
        bloqueado_seg = _segundos_bloqueo_activo(cur, correo)
        if bloqueado_seg > 0:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": "Has agotado los 5 intentos de verificación. Por seguridad, debes esperar antes de solicitar un nuevo código.",
                    "bloqueado_segundos": bloqueado_seg,
                },
            )
        cur.execute("SELECT id, nombre FROM docentes WHERE correo = %s", (correo,))
        existente = cur.fetchone()
        if not existente:
            cur.execute("INSERT INTO docentes (correo, nombre, apellido) VALUES (%s, %s, %s)", (correo, nombre, apellido))
            nombre_para_correo = nombre
            codigo = _emitir_codigo_docente(cur, correo, nombre_para_correo, proposito="registro")
        else:
            # Repetir un registro no crea otro OTP ni dispara un correo duplicado.
            nombre_para_correo = (existente["nombre"] or "").strip()
    if codigo:
        tareas.add_task(_enviar_correo_codigo, correo, codigo, nombre_para_correo, "registro", False)
    return {"ok": True, "mensaje": MENSAJE_NEUTRO_REGISTRO_OTP}


_idempotencia_lista = False


def _asegurar_idempotencia_tickets(cur):
    global _idempotencia_lista
    if _idempotencia_lista:
        return
    cur.execute("SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='tickets' AND column_name='clave_idempotencia') AS columna, to_regclass('idx_tickets_idempotencia') IS NOT NULL AS indice")
    estado = cur.fetchone()
    if not estado["columna"]:
        cur.execute("ALTER TABLE tickets ADD COLUMN IF NOT EXISTS clave_idempotencia TEXT")
    if not estado["indice"]:
        cur.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_tickets_idempotencia "
            "ON tickets (docente_id, clave_idempotencia) WHERE clave_idempotencia IS NOT NULL"
        )


@app.post("/tickets", status_code=201)
def crear_ticket(
    datos: TicketNuevo,
    tareas: BackgroundTasks,
    cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
):
    """El docente autenticado presiona 'Registrar problema'."""
    aula = datos.aula.strip()
    if not REGEX_AULA.match(aula):
        raise HTTPException(status_code=400, detail="Elige un aula válida (101 al 606)")
    piso = aula[0]                       # el primer número del aula es el piso
    en_clase = True if datos.en_clase is None else bool(datos.en_clase)
    clave_idem = (datos.clave_idempotencia or "").strip() or None
    with conexion() as conn, conn.cursor() as cur:
        _asegurar_idempotencia_tickets(cur)
        docente = autenticar_docente(cur, cred)
        if clave_idem:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext('trilce_ticket_idem'), hashtext(%s))", (f"{docente['id']}:{clave_idem}",))
            cur.execute(
                """
                SELECT t.id, t.estado, t.token_seguimiento, t.creado_en,
                       s.nombre AS sede, t.aula_reportada AS aula, t.piso_reportado AS piso,
                       te.nombre AS equipo, f.descripcion AS falla, t.descripcion
                FROM tickets t
                JOIN sedes s ON s.id = t.sede_id
                JOIN tipos_falla f ON f.id = t.tipo_falla_id
                JOIN tipos_equipo te ON te.id = f.tipo_equipo_id
                WHERE t.docente_id = %s AND t.clave_idempotencia = %s
                """,
                (docente["id"], clave_idem),
            )
            existente = cur.fetchone()
            if existente:
                return existente
        if not (docente["nombre"] or "").strip() and (datos.nombre or datos.apellido):
            nom, ape = validar_nombres(datos.nombre or "", datos.apellido or "")
            cur.execute(
                "UPDATE docentes SET nombre = %s, apellido = %s WHERE id = %s RETURNING id, correo, nombre, apellido",
                (nom, ape, docente["id"]),
            )
            docente = cur.fetchone()
        elif not (docente["nombre"] or "").strip():
            raise HTTPException(status_code=422, detail="Ingresa tus nombres y apellidos.")
        if datos.token_qr:
            cur.execute(
                "SELECT id, sede_id FROM equipos WHERE token_qr = %s AND activo",
                (datos.token_qr,),
            )
            equipo = cur.fetchone()
            if not equipo:
                raise HTTPException(status_code=404, detail="QR no válido")
        else:
            cur.execute("SELECT id FROM sedes WHERE id = %s AND activa", (datos.sede_id,))
            sede = cur.fetchone()
            if not sede:
                raise HTTPException(status_code=400, detail="Elige una sede válida")
            equipo = {"id": None, "sede_id": sede["id"]}   # reporte sin equipo registrado

        cur.execute(
            """
            SELECT f.id, f.tipo_equipo_id, f.es_otro, f.descripcion AS falla, te.nombre AS equipo
            FROM tipos_falla f JOIN tipos_equipo te ON te.id = f.tipo_equipo_id
            WHERE f.id = %s AND f.activo
            """,
            (datos.tipo_falla_id,),
        )
        falla = cur.fetchone()
        if not falla:
            raise HTTPException(status_code=400, detail="Falla no válida")
        cur.execute("SELECT activo FROM tipos_equipo WHERE id=%s",(falla["tipo_equipo_id"],))
        if not cur.fetchone()["activo"]:
            raise HTTPException(status_code=400, detail="Este tipo no está disponible para nuevos reportes")

        desc_limpia = (datos.descripcion or "").strip() or None
        if falla["es_otro"]:
            if not desc_limpia or len(desc_limpia) < 10 or sum(unicodedata.category(c).startswith("L") for c in desc_limpia) < 3:
                raise HTTPException(
                    status_code=400,
                    detail="Describe el problema con al menos 10 caracteres y 3 letras.",
                )

        sla = calcular_prioridad(cur, datos.tipo_falla_id, en_clase)
        token_seguimiento = secrets.token_urlsafe(16)

        cur.execute(
            """
            INSERT INTO tickets (sede_id, equipo_id, tipo_falla_id, descripcion,
                                 en_clase, contacto_docente, prioridad, token_seguimiento,
                                 plazo_atencion, aula_reportada, piso_reportado, tipo_equipo_id,
                                 docente_id, clave_idempotencia, sla_prioridad_base, sla_urgencia, sla_minutos, sla_version)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s,
                    now() + make_interval(mins => %s), %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, estado, token_seguimiento, creado_en
            """,
            (
                equipo["sede_id"],
                equipo["id"],
                datos.tipo_falla_id,
                desc_limpia,
                en_clase,
                docente["correo"],
                sla["prioridad_resultante"],
                token_seguimiento,
                sla["minutos"],
                aula,
                piso,
                falla["tipo_equipo_id"],
                docente["id"],
                clave_idem,
                sla["base"], "en_clase" if en_clase else "fuera_clase", sla["minutos"], sla["version"],
            ),
        )
        ticket = cur.fetchone()
        cur.execute("SELECT nombre FROM sedes WHERE id = %s", (equipo["sede_id"],))
        sede_fila = cur.fetchone()

        cur.execute(
            """
            INSERT INTO ticket_historial (ticket_id, sede_id, estado_nuevo, nota, accion)
            VALUES (%s, %s, 'nuevo', 'Ticket creado', 'creacion')
            """,
            (ticket["id"], equipo["sede_id"]),
        )
    # Solo recordar la inicialización después de confirmar la transacción que la creó.
    global _idempotencia_lista
    _idempotencia_lista = True
    tareas.add_task(notificar_estado, ticket["id"])
    return {
        **ticket,
        "sede": sede_fila["nombre"] if sede_fila else "",
        "aula": aula,
        "piso": piso,
        "equipo": falla["equipo"],
        "falla": falla["falla"],
        "descripcion": desc_limpia,
    }


@app.get("/docentes/mis-reportes")
def docente_mis_reportes(todos: bool = False, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    """Devuelve exclusivamente los reportes del docente autenticado (H-08)."""
    with conexion() as conn, conn.cursor() as cur:
        docente = autenticar_docente(cur, cred)
        cur.execute(
            """
            SELECT t.id, t.estado, t.token_seguimiento, t.creado_en,
                   t.atendido_en, t.resuelto_en, t.descripcion,
                   s.nombre AS sede, te.nombre AS equipo, f.descripcion AS falla,
                   t.aula_reportada AS aula, t.piso_reportado AS piso
            FROM tickets t
            JOIN sedes s ON s.id = t.sede_id
            JOIN tipos_falla f ON f.id = t.tipo_falla_id
            JOIN tipos_equipo te ON te.id = f.tipo_equipo_id
            WHERE t.docente_id = %s
            ORDER BY t.creado_en DESC, t.id DESC
            """ + ("" if todos else " LIMIT 50"),
            (docente["id"],),
        )
        reportes = cur.fetchall()
        cur.execute(
            """SELECT count(*) AS total,
                      count(*) FILTER (WHERE estado = 'nuevo') AS pendientes,
                      count(*) FILTER (WHERE estado = 'resuelto') AS cerrados
               FROM tickets WHERE docente_id = %s""", (docente["id"],)
        )
        resumen = cur.fetchone()
    return {"reportes": reportes, "docente": {"nombre": docente["nombre"], "apellido": docente["apellido"]}, "resumen": resumen}


@app.get("/docentes/mis-reportes/{reporte_id}")
def docente_detalle_reporte(reporte_id: int, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    """Detalle del reporte propio, sin prioridad ni notas internas."""
    with conexion() as conn, conn.cursor() as cur:
        docente = autenticar_docente(cur, cred)
        cur.execute(
            """
            SELECT t.id, t.estado, t.creado_en, t.atendido_en, t.resuelto_en,
                   t.descripcion, t.token_seguimiento, s.nombre AS sede,
                   te.nombre AS equipo, f.descripcion AS falla,
                   t.aula_reportada AS aula, t.piso_reportado AS piso,
                   EXISTS (SELECT 1 FROM encuestas e WHERE e.ticket_id=t.id) AS encuesta_respondida
            FROM tickets t JOIN sedes s ON s.id=t.sede_id
            JOIN tipos_falla f ON f.id=t.tipo_falla_id
            JOIN tipos_equipo te ON te.id=f.tipo_equipo_id
            WHERE t.id=%s AND t.docente_id=%s
            """, (reporte_id, docente["id"]),
        )
        ticket = cur.fetchone()
    if not ticket:
        raise HTTPException(status_code=404, detail="Reporte no encontrado")
    if ticket["estado"] != "resuelto" or ticket["encuesta_respondida"]:
        ticket["token_seguimiento"] = None
    return ticket


@app.get("/seguimiento/{token}")
def seguimiento(token: str, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    """Enlace de seguimiento: el docente ve en qué estado va su reporte."""
    with conexion() as conn, conn.cursor() as cur:
        docente = autenticar_docente(cur, cred)
        cur.execute(
            """
            SELECT t.id, t.estado, t.creado_en, t.atendido_en, t.resuelto_en,
                   t.descripcion, s.nombre AS sede, te.nombre AS equipo, f.descripcion AS falla,
                   t.aula_reportada AS aula, t.piso_reportado AS piso
            FROM tickets t
            JOIN sedes s ON s.id = t.sede_id
            JOIN tipos_falla f ON f.id = t.tipo_falla_id
            JOIN tipos_equipo te ON te.id = f.tipo_equipo_id
            WHERE t.token_seguimiento = %s AND t.docente_id = %s
            """,
            (token, docente["id"]),
        )
        ticket = cur.fetchone()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket no encontrado")
    return ticket


# ------------------------------------------------------------------
# Login
# ------------------------------------------------------------------
class Login(BaseModel):
    correo: str
    password: str


@app.post("/auth/login")
def login(datos: Login):
    with conexion() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT u.id, u.nombre, u.rol, u.sede_id, u.password_hash, u.activo,
                   s.nombre AS sede
            FROM usuarios u LEFT JOIN sedes s ON s.id = u.sede_id
            WHERE lower(u.correo) = lower(%s)
            """,
            (datos.correo.strip(),),
        )
        usuario = cur.fetchone()
    hash_guardado = usuario["password_hash"] if usuario else ""
    correcto = seguridad.verificar_password(datos.password, hash_guardado)
    if not usuario or not usuario["activo"] or not correcto:
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos")
    return {
        "token": seguridad.crear_token(usuario["id"], secreto()),
        "usuario": datos_publicos(usuario),
    }


@app.get("/auth/yo")
def quien_soy(cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred, roles=None)
    return datos_publicos(usuario)


# ------------------------------------------------------------------
# Página de soporte (requiere login)
# ------------------------------------------------------------------
SQL_TICKETS = """
SELECT t.id, t.estado, t.prioridad, t.en_clase, t.descripcion, t.sla_minutos, COALESCE(t.tipo_equipo_id,f.tipo_equipo_id) AS tipo_equipo_id, t.diagnostico_tecnico, t.solucion_aplicada, t.componente_id,
       COALESCE(t.componente_nombre,(SELECT nombre FROM componentes_activo WHERE id=t.componente_id)) AS componente,
       (SELECT id FROM ticket_evidencias WHERE ticket_id=t.id ORDER BY id LIMIT 1) AS evidencia_id,
       t.creado_en, t.atendido_en, t.resuelto_en, t.plazo_atencion,
       te.nombre AS equipo, te.nombre AS tipo_equipo,
       COALESCE(t.aula_reportada, a.nombre) AS ambiente,
       COALESCE(t.piso_reportado, a.piso::text) AS piso, s.nombre AS sede,
       f.descripcion AS falla, u.nombre AS tecnico,
       CASE WHEN d.id IS NULL THEN NULL
            ELSE COALESCE(NULLIF(trim(coalesce(d.nombre,'') || ' ' || coalesce(d.apellido,'')), ''), d.correo)
       END AS docente, d.correo AS docente_correo,
       t.tecnico_campo_id, tc.nombre AS tecnico_campo, t.tecnico_enviado_en,
       (COALESCE(t.atendido_en, now()) > t.plazo_atencion) AS atendido_tarde
FROM tickets t
LEFT JOIN equipos e ON e.id = t.equipo_id
LEFT JOIN ambientes a ON a.id = e.ambiente_id
JOIN sedes s ON s.id = t.sede_id
JOIN tipos_falla f ON f.id = t.tipo_falla_id
JOIN tipos_equipo te ON te.id = f.tipo_equipo_id
LEFT JOIN usuarios u ON u.id = t.tecnico_id
LEFT JOIN usuarios tc ON tc.id = t.tecnico_campo_id
LEFT JOIN docentes d ON d.id = t.docente_id
"""

ORDEN_ACTIVOS = """
ORDER BY (t.estado = 'resuelto'),
         CASE t.prioridad WHEN 'critica' THEN 0 WHEN 'alta' THEN 1
                          WHEN 'media' THEN 2 ELSE 3 END,
         t.plazo_atencion NULLS LAST, t.creado_en DESC
"""


@app.get("/soporte/tickets")
def listar_tickets(
    estado: Literal["activos", "resueltos", "todos"] = "activos",
    cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
):
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred)
        sede = filtro_sede(usuario)
        condiciones, params = [], []
        if sede is not None:
            condiciones.append("t.sede_id = %s")
            params.append(sede)
        if estado == "activos":
            condiciones.append("t.estado <> 'resuelto'")
        elif estado == "resueltos":
            condiciones.append("t.estado = 'resuelto'")
        sql = SQL_TICKETS
        if condiciones:
            sql += " WHERE " + " AND ".join(condiciones)
        sql += " ORDER BY t.resuelto_en DESC" if estado == "resueltos" else ORDEN_ACTIVOS
        sql += " LIMIT 200"
        cur.execute(sql, params)
        tickets = cur.fetchall()
        cur.execute("SELECT now() AS ahora")
        ahora = cur.fetchone()["ahora"]
    if usuario["rol"] != "admin":          # la marca «Atendido tarde» es solo del administrador
        for t in tickets:
            t.pop("atendido_tarde", None)
    return {"ahora": ahora, "tickets": tickets}


@app.get("/soporte/tickets/paginados")
def tickets_paginados(pagina:int=1, tamano:int=25, q:str="", estado:str="todos", prioridad:str="todas", sede_nombre:str="", orden:str="prioridad", cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    if pagina<1 or tamano<1 or tamano>100 or orden not in {'prioridad','recientes','antiguos'}: raise HTTPException(400,"Paginación u orden no válidos")
    if estado not in {'todos','nuevo','en_atencion','en_camino','solucionando','resuelto'} or prioridad not in {'todas','critica','alta','media','baja'}: raise HTTPException(400,"Filtro no válido")
    with conexion() as conn, conn.cursor() as cur:
        usuario=autenticar(cur,cred); sede=filtro_sede(usuario); cond=['TRUE'];params=[]
        if sede is not None: cond.append('t.sede_id=%s');params.append(sede)
        elif sede_nombre: cond.append('s.nombre=%s');params.append(sede_nombre)
        if estado!='todos': cond.append('t.estado=%s');params.append(estado)
        if prioridad!='todas': cond.append('t.prioridad=%s');params.append(prioridad)
        if q.strip():
            texto=q.strip()[:120].lower(); texto=re.sub(r'^inc-0*','',texto);texto=texto.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
            cond.append("lower(concat_ws(' ',t.id::text,'inc-'||lpad(t.id::text,4,'0'),f.descripcion,te.nombre,coalesce(t.aula_reportada,a.nombre),s.nombre,t.descripcion,u.nombre,d.nombre,d.apellido,d.correo)) LIKE %s")
            params.append('%'+texto+'%')
        donde=' WHERE '+' AND '.join(cond)
        cur.execute('SELECT count(*)::int AS total FROM ('+SQL_TICKETS+donde+') pag',params);total=cur.fetchone()['total']
        orden_sql={'prioridad':ORDEN_ACTIVOS+', t.id DESC','recientes':' ORDER BY t.creado_en DESC,t.id DESC','antiguos':' ORDER BY t.creado_en ASC,t.id ASC'}[orden]
        cur.execute(SQL_TICKETS+donde+orden_sql+' LIMIT %s OFFSET %s',params+[tamano,(pagina-1)*tamano]);items=cur.fetchall()
        if usuario['rol']!='admin':
            for item in items: item.pop('atendido_tarde',None)
        return {'tickets':items,'total':total,'pagina':pagina,'tamano':tamano}


@app.get('/soporte/tickets/{ticket_id}')
def detalle_ticket_interno(ticket_id:int,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn,conn.cursor() as cur:
        usuario=autenticar(cur,cred); sede=filtro_sede(usuario);sql=SQL_TICKETS+' WHERE t.id=%s';params=[ticket_id]
        if sede is not None: sql+=' AND t.sede_id=%s';params.append(sede)
        cur.execute(sql,params);ticket=cur.fetchone()
        if not ticket: raise HTTPException(404,'Ticket no encontrado')
        if usuario['rol']!='admin': ticket.pop('atendido_tarde',None)
        return ticket


def obtener_ticket(cur, usuario, ticket_id: int, bloquear: bool = False):  # noqa: D401
    """Busca un ticket respetando la sede del usuario; 404 si no existe o no es suyo."""
    sede = filtro_sede(usuario)
    sql = "SELECT id, sede_id, estado, tecnico_campo_id FROM tickets WHERE id = %s"
    params = [ticket_id]
    if sede is not None:
        sql += " AND sede_id = %s"
        params.append(sede)
    if bloquear:
        sql += " FOR UPDATE"
    cur.execute(sql, params)
    ticket = cur.fetchone()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket no encontrado")
    return ticket


@app.post("/soporte/tickets/{ticket_id}/atender")
def atender_ticket(
    ticket_id: int,
    tareas: BackgroundTasks,
    cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
):
    """Primera acción de atención: marca el ticket 'en atención' y registra la hora."""
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred, roles=ROLES_GESTION)
        ticket = obtener_ticket(cur, usuario, ticket_id, bloquear=True)
        if ticket["estado"] != "nuevo":
            raise HTTPException(status_code=409, detail="Este ticket ya fue tomado o resuelto")
        cur.execute(
            """
            UPDATE tickets
            SET estado = 'en_atencion', tecnico_id = %s, atendido_en = now()
            WHERE id = %s
            """,
            (usuario["id"], ticket_id),
        )
        cur.execute(
            """
            INSERT INTO ticket_historial
                (ticket_id, sede_id, estado_anterior, estado_nuevo, usuario_id, nota, accion)
            VALUES (%s, %s, 'nuevo', 'en_atencion', %s, 'Ticket asignado e iniciado por soporte', 'asignacion_atencion')
            """,
            (ticket_id, ticket["sede_id"], usuario["id"]),
        )
    tareas.add_task(notificar_estado, ticket_id)
    return {"id": ticket_id, "estado": "en_atencion"}


class EvidenciaEntrada(BaseModel):
    nombre: str = Field(min_length=1,max_length=120)
    tipo_mime: Literal['image/png','image/jpeg','application/pdf']
    base64: str = Field(min_length=4,max_length=2796204)

class NotaResolucion(BaseModel):
    nota: str = Field(max_length=500)
    diagnostico: str = Field(min_length=3,max_length=1000)
    componente_id: Optional[int] = None
    evidencia: Optional[EvidenciaEntrada] = None

def _validar_evidencia(evidencia):
    if not evidencia: return None
    try: contenido=base64.b64decode(evidencia.base64,validate=True)
    except (ValueError,binascii.Error): raise HTTPException(400,"Archivo no válido")
    firmas={'image/png':b'\x89PNG\r\n\x1a\n','image/jpeg':b'\xff\xd8\xff','application/pdf':b'%PDF-'}
    if not 1<=len(contenido)<=2097152 or not contenido.startswith(firmas[evidencia.tipo_mime]): raise HTTPException(400,"Archivo inválido o mayor a 2 MB")
    if evidencia.tipo_mime=='application/pdf' and not contenido.rstrip().endswith(b'%%EOF'): raise HTTPException(400,"PDF incompleto")
    if evidencia.tipo_mime=='image/jpeg' and not contenido.endswith(b'\xff\xd9'): raise HTTPException(400,"JPEG incompleto")
    if evidencia.tipo_mime=='image/png' and not contenido.endswith(b'IEND\xaeB`\x82'): raise HTTPException(400,"PNG incompleto")
    nombre=evidencia.nombre.replace('\\','/').split('/')[-1].strip()
    if not nombre or any(ord(c)<32 for c in nombre): raise HTTPException(400,"Nombre de archivo no válido")
    return nombre,contenido



@app.post("/soporte/tickets/{ticket_id}/en-camino")
def ticket_en_camino(
    ticket_id: int,
    tareas: BackgroundTasks,
    cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
):
    """Soporte sale hacia el aula. Desde este momento se mide el tiempo de resolución."""
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred, roles=ROLES_GESTION)
        ticket = obtener_ticket(cur, usuario, ticket_id, bloquear=True)
        if ticket["estado"] == "nuevo":
            raise HTTPException(status_code=409, detail="Primero atiende el ticket")
        if ticket["estado"] == "resuelto":
            raise HTTPException(status_code=409, detail="Este ticket ya está resuelto")
        if ticket["estado"] != "en_atencion":
            raise HTTPException(status_code=409, detail="Este ticket ya está en camino")
        cur.execute(
            "UPDATE tickets SET estado = 'en_camino', tecnico_enviado_en = now() WHERE id = %s",
            (ticket_id,),
        )
        cur.execute(
            """
            INSERT INTO ticket_historial
                (ticket_id, sede_id, estado_anterior, estado_nuevo, usuario_id, nota, accion)
            VALUES (%s, %s, 'en_atencion', 'en_camino', %s, 'Soporte en camino al aula', 'envio')
            """,
            (ticket_id, ticket["sede_id"], usuario["id"]),
        )
    tareas.add_task(notificar_estado, ticket_id)
    return {"id": ticket_id, "estado": "en_camino"}


@app.post("/soporte/tickets/{ticket_id}/resolver")
def resolver_ticket(
    ticket_id: int,
    datos: NotaResolucion,
    tareas: BackgroundTasks,
    cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
):
    """Soporte da el problema por resuelto (solo después de 'En camino')."""
    nota = datos.nota.strip()
    diagnostico=datos.diagnostico.strip()
    if len(diagnostico)<3: raise HTTPException(400,"Describe el diagnóstico técnico")
    evidencia=_validar_evidencia(datos.evidencia)
    if len(nota) < 3:
        raise HTTPException(status_code=400, detail="Describe brevemente qué se hizo")
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred, roles=ROLES_GESTION)
        ticket = obtener_ticket(cur, usuario, ticket_id, bloquear=True)
        if ticket["estado"] != "en_camino":
            raise HTTPException(status_code=409, detail="Primero presiona «En camino»" if ticket["estado"] in ("nuevo", "en_atencion") else "Este ticket ya está resuelto")
        cur.execute("SELECT COALESCE(t.tipo_equipo_id,f.tipo_equipo_id) AS tipo_id FROM tickets t JOIN tipos_falla f ON f.id=t.tipo_falla_id WHERE t.id=%s",(ticket_id,))
        tipo_id=cur.fetchone()['tipo_id']
        componente_nombre=None
        if datos.componente_id is not None:
            cur.execute("SELECT nombre FROM componentes_activo WHERE id=%s AND tipo_equipo_id=%s AND activo FOR SHARE",(datos.componente_id,tipo_id))
            componente=cur.fetchone()
            if not componente: raise HTTPException(400,"Componente no válido para este tipo")
            componente_nombre=componente['nombre']
        cur.execute("UPDATE tickets SET estado='resuelto',resuelto_en=now(),diagnostico_tecnico=%s,solucion_aplicada=%s,componente_id=%s,componente_nombre=%s WHERE id=%s",(diagnostico,nota,datos.componente_id,componente_nombre,ticket_id))
        if evidencia:
            cur.execute("INSERT INTO ticket_evidencias(ticket_id,nombre,tipo_mime,contenido,creado_por) VALUES(%s,%s,%s,%s,%s)",(ticket_id,evidencia[0],datos.evidencia.tipo_mime,psycopg2.Binary(evidencia[1]),usuario['id']))
        cur.execute(
            """
            INSERT INTO ticket_historial
                (ticket_id, sede_id, estado_anterior, estado_nuevo, usuario_id, nota, accion)
            VALUES (%s, %s, 'en_camino', 'resuelto', %s, %s, 'resolucion')
            """,
            (ticket_id, ticket["sede_id"], usuario["id"], "Resuelto: " + nota),
        )
    tareas.add_task(notificar_estado, ticket_id)
    return {"id": ticket_id, "estado": "resuelto"}


# ------------------------------------------------------------------
# Encuesta de satisfacción (la responde el docente desde el enlace del correo)
# ------------------------------------------------------------------
class EncuestaRespuesta(BaseModel):
    satisfaccion: int = Field(ge=1, le=5)
    resolucion: Literal["si", "parcial", "no"]
    comentario: Optional[str] = Field(default=None, max_length=1000)


def _ticket_de_encuesta(cur, token: str):
    cur.execute(
        """
        SELECT t.id, t.estado, t.sede_id, t.docente_id, t.tecnico_id, s.nombre AS sede,
               te.nombre AS equipo, f.descripcion AS falla,
               EXISTS (SELECT 1 FROM encuestas e WHERE e.ticket_id = t.id) AS ya_respondida
        FROM tickets t
        JOIN sedes s ON s.id = t.sede_id
        JOIN tipos_falla f ON f.id = t.tipo_falla_id
        JOIN tipos_equipo te ON te.id = f.tipo_equipo_id
        WHERE t.token_seguimiento = %s
        """,
        (token,),
    )
    t = cur.fetchone()
    if not t:
        raise HTTPException(status_code=404, detail="Este enlace de encuesta no es válido")
    return t


@app.get("/encuesta/{token}")
def encuesta_datos(token: str):
    with conexion() as conn, conn.cursor() as cur:
        t = _ticket_de_encuesta(cur, token)
    return {
        "reporte": t["id"], "equipo": t["equipo"], "falla": t["falla"], "sede": t["sede"],
        "disponible": t["estado"] == "resuelto", "ya_respondida": t["ya_respondida"],
    }


@app.post("/encuesta/{token}", status_code=201)
def encuesta_responder(token: str, datos: EncuestaRespuesta):
    comentario = (datos.comentario or "").strip() or None
    with conexion() as conn, conn.cursor() as cur:
        t = _ticket_de_encuesta(cur, token)
        if t["ya_respondida"]:
            raise HTTPException(status_code=409, detail="Esta encuesta ya fue completada")
        if t["estado"] != "resuelto":
            raise HTTPException(status_code=409, detail="La encuesta estará disponible cuando el reporte esté resuelto")
        cur.execute(
            """
            INSERT INTO encuestas (ticket_id, sede_id, docente_id, tecnico_campo_id, satisfaccion, resolucion, comentario)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (ticket_id) DO NOTHING
            RETURNING id
            """,
            (t["id"], t["sede_id"], t["docente_id"], t["tecnico_id"], datos.satisfaccion, datos.resolucion, comentario),
        )
        if not cur.fetchone():
            raise HTTPException(status_code=409, detail="Esta encuesta ya fue completada")
    return {"ok": True}


@app.get("/soporte/encuestas")
def soporte_encuestas(
    dias: int = 0, pagina:int=1, tamano:int=200, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)
):
    """Resultados de las encuestas (dias=0: todo el historial). Lo ven Soporte y el administrador."""
    if pagina<1 or not 1<=tamano<=200: raise HTTPException(400,"Paginación no válida")
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred)
        sede = filtro_sede(usuario)
        cond, params = ["TRUE"], []
        cond_t, params_t = ["t.estado = 'resuelto'"], []
        if sede is not None:
            cond.append("e.sede_id = %s"); params.append(sede)
            cond_t.append("t.sede_id = %s"); params_t.append(sede)
        if dias and dias > 0:
            cond.append("e.creado_en >= now() - make_interval(days => %s)"); params.append(min(dias, 3650))
            cond_t.append("t.resuelto_en >= now() - make_interval(days => %s)"); params_t.append(min(dias, 3650))
        donde = " AND ".join(cond)
        cur.execute(
            f"""
            SELECT count(*)::int AS total,
                   round(avg(satisfaccion)::numeric, 2)::float AS promedio,
                   count(*) FILTER (WHERE satisfaccion = 1)::int AS s1,
                   count(*) FILTER (WHERE satisfaccion = 2)::int AS s2,
                   count(*) FILTER (WHERE satisfaccion = 3)::int AS s3,
                   count(*) FILTER (WHERE satisfaccion = 4)::int AS s4,
                   count(*) FILTER (WHERE satisfaccion = 5)::int AS s5,
                   count(*) FILTER (WHERE resolucion = 'si')::int AS r_si,
                   count(*) FILTER (WHERE resolucion = 'parcial')::int AS r_parcial,
                   count(*) FILTER (WHERE resolucion = 'no')::int AS r_no
            FROM encuestas e WHERE {donde}
            """,
            params,
        )
        r = cur.fetchone()
        cur.execute(f"SELECT count(*)::int AS n FROM tickets t WHERE {' AND '.join(cond_t)}", params_t)
        resueltos = cur.fetchone()["n"]
        cur.execute(
            f"""
            SELECT s.nombre AS sede, count(*)::int AS total,
                   round(avg(e.satisfaccion)::numeric, 2)::float AS promedio
            FROM encuestas e JOIN sedes s ON s.id = e.sede_id
            WHERE {donde} GROUP BY s.nombre ORDER BY s.nombre
            """,
            params,
        )
        por_sede = cur.fetchall()
        cur.execute(
            f"""
            SELECT e.id, e.ticket_id, e.satisfaccion, e.resolucion, e.comentario, e.creado_en,
                   s.nombre AS sede, tc.nombre AS tecnico,
                   COALESCE(NULLIF(trim(coalesce(d.nombre,'') || ' ' || coalesce(d.apellido,'')), ''), d.correo) AS docente,
                   te.nombre AS equipo, f.descripcion AS falla
            FROM encuestas e
            JOIN sedes s ON s.id = e.sede_id
            JOIN tickets t ON t.id = e.ticket_id
            JOIN tipos_falla f ON f.id = t.tipo_falla_id
            JOIN tipos_equipo te ON te.id = f.tipo_equipo_id
            LEFT JOIN docentes d ON d.id = e.docente_id
            LEFT JOIN usuarios tc ON tc.id = e.tecnico_campo_id
            WHERE {donde} ORDER BY e.creado_en DESC,e.id DESC LIMIT %s OFFSET %s
            """,
            params+[tamano,(pagina-1)*tamano],
        )
        lista = cur.fetchall()
    total = r["total"]
    satisfechos = r["s4"] + r["s5"]
    return {
        "total": total,
        "promedio": r["promedio"],
        "satisfechos_pct": round(100 * satisfechos / total) if total else None,
        "distribucion": [r["s1"], r["s2"], r["s3"], r["s4"], r["s5"]],
        "resolucion": {"si": r["r_si"], "parcial": r["r_parcial"], "no": r["r_no"]},
        "resueltos": resueltos,
        "tasa_respuesta_pct": min(100, round(100 * total / resueltos)) if resueltos else None,
        "por_sede": por_sede,
        "encuestas": lista,
    }


@app.delete("/admin/encuestas/{encuesta_id}")
def admin_habilitar_encuesta(encuesta_id: int, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    """Solo el administrador: borra la respuesta para que el docente pueda responder de nuevo."""
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur, cred))
        cur.execute("DELETE FROM encuestas WHERE id = %s RETURNING id", (encuesta_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="No existe esa encuesta")
    return {"ok": True}


# ------------------------------------------------------------------
# Mensajes del administrador a Soporte (por ticket o por encuesta)
# ------------------------------------------------------------------
class MensajeNuevo(BaseModel):
    ticket_id: Optional[int] = None
    encuesta_id: Optional[int] = None
    texto: str = Field(min_length=3, max_length=200)


@app.post("/admin/mensajes", status_code=201)
def enviar_mensaje(datos: MensajeNuevo, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    """Solo el administrador. El mensaje le llega a Soporte de la sede del ticket o de la encuesta."""
    if datos.ticket_id is None and datos.encuesta_id is None:
        raise HTTPException(status_code=400, detail="Indica el ticket o la encuesta")
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred)
        exigir_admin(usuario)
        ticket_id = datos.ticket_id
        if datos.encuesta_id is not None:
            cur.execute("SELECT ticket_id FROM encuestas WHERE id = %s", (datos.encuesta_id,))
            e = cur.fetchone()
            if not e:
                raise HTTPException(status_code=404, detail="Encuesta no encontrada")
            ticket_id = e["ticket_id"]
        cur.execute("SELECT id, sede_id FROM tickets WHERE id = %s", (ticket_id,))
        t = cur.fetchone()
        if not t:
            raise HTTPException(status_code=404, detail="Ticket no encontrado")
        cur.execute(
            """
            INSERT INTO mensajes (sede_id, ticket_id, encuesta_id, de_usuario_id, texto)
            VALUES (%s, %s, %s, %s, %s) RETURNING id
            """,
            (t["sede_id"], t["id"], datos.encuesta_id, usuario["id"], datos.texto.strip()),
        )
        nuevo = cur.fetchone()
    return {"id": nuevo["id"]}


@app.get("/soporte/mensajes")
def listar_mensajes(cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    """Soporte ve los mensajes de su sede; el administrador ve todos los que envió."""
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred)
        sede = filtro_sede(usuario)
        sql = """
            SELECT m.id, m.ticket_id, m.encuesta_id, m.texto, m.creado_en, m.leido_en,
                   s.nombre AS sede, u.nombre AS de
            FROM mensajes m JOIN sedes s ON s.id = m.sede_id JOIN usuarios u ON u.id = m.de_usuario_id
        """
        params = []
        if sede is not None:
            sql += " WHERE m.sede_id = %s"
            params.append(sede)
        cur.execute(sql + " ORDER BY m.creado_en DESC LIMIT 100", params)
        return {"mensajes": cur.fetchall()}


@app.post("/soporte/mensajes/{mensaje_id}/leido")
def marcar_mensaje_leido(mensaje_id: int, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred, roles=ROLES_GESTION)
        sede = filtro_sede(usuario)
        sql = "UPDATE mensajes SET leido_en = COALESCE(leido_en, now()) WHERE id = %s"
        params = [mensaje_id]
        if sede is not None:
            sql += " AND sede_id = %s"
            params.append(sede)
        cur.execute(sql + " RETURNING id", params)
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Mensaje no encontrado")
    return {"ok": True}


# ------------------------------------------------------------------
# Soporte: qué docentes reportan y con qué frecuencia
# ------------------------------------------------------------------
@app.get("/soporte/docentes")
def soporte_docentes(
    dias: int = 0, pagina:int=1, tamano:int=100, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)
):
    """Ranking de docentes por cantidad de incidencias (dias=0: todo el historial)."""
    if pagina<1 or not 1<=tamano<=100: raise HTTPException(400,"Paginación no válida")
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred)
        sede = filtro_sede(usuario)
        condiciones, params = ["t.docente_id IS NOT NULL", "t.tipo_equipo_id IS NOT NULL"], []
        if sede is not None:
            condiciones.append("t.sede_id = %s")
            params.append(sede)
        if dias and dias > 0:
            condiciones.append("t.creado_en >= now() - make_interval(days => %s)")
            params.append(min(dias, 3650))
        cur.execute("SELECT count(DISTINCT t.docente_id)::int AS docentes,count(*)::int AS incidencias FROM tickets t WHERE "+' AND '.join(condiciones),params)
        totales=cur.fetchone()
        cur.execute("SELECT count(*) FILTER (WHERE n>=3)::int AS reincidentes,COALESCE(max(n),0)::int AS maximo FROM (SELECT count(*) AS n FROM tickets t WHERE "+' AND '.join(condiciones)+" GROUP BY t.docente_id) resumen",params); ranking=cur.fetchone()
        cur.execute(
            f"""
            SELECT d.id, d.correo,
                   COALESCE(NULLIF(trim(coalesce(d.nombre,'') || ' ' || coalesce(d.apellido,'')), ''), d.correo) AS nombre,
                   count(*) AS total,
                   count(*) FILTER (WHERE t.estado <> 'resuelto') AS abiertos,
                   max(t.creado_en) AS ultimo,
                   mode() WITHIN GROUP (ORDER BY te.nombre) AS equipo_frecuente
            FROM tickets t
            JOIN docentes d ON d.id = t.docente_id
            JOIN tipos_equipo te ON te.id = t.tipo_equipo_id
            WHERE {" AND ".join(condiciones)}
            GROUP BY d.id
            ORDER BY total DESC, ultimo DESC, d.id ASC
            LIMIT %s OFFSET %s
            """,
            params+[tamano,(pagina-1)*tamano],
        )
        docentes = cur.fetchall()
    return {
        "docentes": docentes,
        "total_docentes": totales["docentes"],
        "total_incidencias": totales["incidencias"],
        "reincidentes": ranking["reincidentes"],
        "maximo": ranking["maximo"],
    }


@app.get("/soporte/docentes/{docente_id}/tickets")
def soporte_docente_tickets(
    docente_id: int, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)
):
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred)
        sede = filtro_sede(usuario)
        condiciones, params = ["t.docente_id = %s"], [docente_id]
        if sede is not None:
            condiciones.append("t.sede_id = %s")
            params.append(sede)
        cur.execute(
            SQL_TICKETS + " WHERE " + " AND ".join(condiciones) + " ORDER BY t.creado_en DESC LIMIT 50",
            params,
        )
        tickets = cur.fetchall()
    return {"tickets": tickets}


@app.get("/soporte/tickets/{ticket_id}/historial")
def historial_ticket(
    ticket_id: int, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)
):
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred)
        obtener_ticket(cur, usuario, ticket_id)
        cur.execute(
            """
            SELECT h.estado_anterior, h.estado_nuevo, h.nota, h.accion, h.creado_en,
                   u.nombre AS usuario
            FROM ticket_historial h
            LEFT JOIN usuarios u ON u.id = h.usuario_id
            WHERE h.ticket_id = %s
            ORDER BY h.creado_en, h.id
            """,
            (ticket_id,),
        )
        eventos = cur.fetchall()
    return {"eventos": eventos}


@app.get('/soporte/tickets/{ticket_id}/evidencia/{evidencia_id}')
def descargar_evidencia(ticket_id:int,evidencia_id:int,cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        usuario=autenticar(cur,cred);obtener_ticket(cur,usuario,ticket_id)
        cur.execute("SELECT tipo_mime,contenido FROM ticket_evidencias WHERE id=%s AND ticket_id=%s",(evidencia_id,ticket_id));fila=cur.fetchone()
        if not fila: raise HTTPException(404,"Evidencia no encontrada")
        return Response(content=bytes(fila['contenido']),media_type=fila['tipo_mime'],headers={'Content-Disposition':'attachment; filename="evidencia"','X-Content-Type-Options':'nosniff','Cache-Control':'no-store'})

@app.get("/soporte/indicadores")
def indicadores(cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    """Indicadores de gestión: primera respuesta, MTTR, por sede y fallas recurrentes."""
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred)
        sede = filtro_sede(usuario)
        filtro, params = "", []
        if sede is not None:
            filtro, params = "WHERE t.sede_id = %s", [sede]

        cur.execute(
            f"""
            SELECT
              (count(*) FILTER (WHERE t.estado <> 'resuelto'))::int AS abiertos,
              count(*)::int AS total,
              ((avg(extract(epoch FROM (t.atendido_en - t.creado_en)))
                 FILTER (WHERE t.atendido_en IS NOT NULL)) / 60)::float8
                 AS primera_respuesta_min,
              ((avg(extract(epoch FROM (t.resuelto_en - t.tecnico_enviado_en)))
                 FILTER (WHERE t.resuelto_en IS NOT NULL AND t.tecnico_enviado_en IS NOT NULL)) / 60)::float8 AS mttr_min,
              (count(*) FILTER (
                 WHERE COALESCE(t.atendido_en, now()) > t.plazo_atencion
              ))::int AS atendidos_tarde,
              (count(*) FILTER (
                 WHERE COALESCE(t.atendido_en, now()) > t.plazo_atencion
              ))::int AS en_clase_fuera_de_plazo
            FROM tickets t {filtro}
            """,
            params,
        )
        resumen = cur.fetchone()

        cur.execute(
            f"""
            SELECT s.nombre AS sede, count(*)::int AS tickets
            FROM tickets t JOIN sedes s ON s.id = t.sede_id {filtro}
            GROUP BY s.nombre ORDER BY tickets DESC
            """,
            params,
        )
        por_sede = cur.fetchall()

        cur.execute(
            f"""
            SELECT te.nombre AS equipo,
                   COALESCE(t.aula_reportada, a.nombre) AS ambiente, s.nombre AS sede,
                   count(*)::int AS fallas
            FROM tickets t
            LEFT JOIN equipos e ON e.id = t.equipo_id
            LEFT JOIN ambientes a ON a.id = e.ambiente_id
            JOIN tipos_falla f ON f.id = t.tipo_falla_id
            JOIN tipos_equipo te ON te.id = f.tipo_equipo_id
            JOIN sedes s ON s.id = t.sede_id
            {filtro}
            GROUP BY te.nombre, COALESCE(t.aula_reportada, a.nombre), s.nombre
            HAVING count(*) >= 2
            ORDER BY fallas DESC
            LIMIT 5
            """,
            params,
        )
        recurrentes = cur.fetchall()
    return {**resumen, "por_sede": por_sede, "fallas_recurrentes": recurrentes}


# ------------------------------------------------------------------
# Activos tecnológicos y sedes (técnicos: solo su sede; admin: todas)
# ------------------------------------------------------------------
ESTADOS_ACTIVO = ("operativo", "en_mantenimiento", "en_revision", "baja")
AMBIENTE_QR = "Código QR de la sede"      # ambiente interno donde viven los QR por sede


@app.get("/soporte/activos")
def listar_activos(cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred, roles=ROLES_INVENTARIO)
        sede = filtro_sede(usuario)
        sql = """
            SELECT e.id, e.codigo, e.nombre, te.nombre AS tipo, s.id AS sede_id, s.nombre AS sede,
                   a.nombre AS ambiente, a.piso, e.estado, e.ultimo_mantenimiento
            FROM equipos e
            JOIN tipos_equipo te ON te.id = e.tipo_equipo_id
            JOIN sedes s ON s.id = e.sede_id
            JOIN ambientes a ON a.id = e.ambiente_id
            WHERE e.activo AND NOT e.es_punto_qr
        """
        params = []
        if sede is not None:
            sql += " AND e.sede_id = %s"
            params.append(sede)
        sql += " ORDER BY s.nombre, a.nombre, e.nombre"
        cur.execute(sql, params)
        return {"activos": cur.fetchall()}

@app.get('/soporte/activos/resumen')
def resumen_activos(cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    with conexion() as conn,conn.cursor() as cur:
        usuario=autenticar(cur,cred,roles=ROLES_INVENTARIO);sede=filtro_sede(usuario)
        sql="SELECT count(*)::int AS total,count(*) FILTER (WHERE estado='operativo')::int AS operativos FROM equipos WHERE activo AND NOT es_punto_qr";params=[]
        if sede is not None:sql+=' AND sede_id=%s';params.append(sede)
        cur.execute(sql,params);return cur.fetchone()

@app.get('/soporte/activos/paginados')
def activos_paginados(pagina:int=1,tamano:int=25,q:str='',estado:str='todos',sede_nombre:str='',orden:str='nombre',cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    if pagina<1 or not 1<=tamano<=100 or orden not in {'nombre','codigo'} or estado not in {'todos','operativo','en_mantenimiento','en_revision','baja'}: raise HTTPException(400,'Filtro o paginación no válidos')
    with conexion() as conn,conn.cursor() as cur:
        usuario=autenticar(cur,cred,roles=ROLES_INVENTARIO);sede=filtro_sede(usuario);cond=['e.activo','NOT e.es_punto_qr'];params=[]
        if sede is not None: cond.append('e.sede_id=%s');params.append(sede)
        elif sede_nombre: cond.append('s.nombre=%s');params.append(sede_nombre)
        if estado!='todos': cond.append('e.estado=%s');params.append(estado)
        if q.strip():
            texto=q.strip()[:120].lower().replace('\\','\\\\').replace('%','\\%').replace('_','\\_');cond.append("lower(concat_ws(' ',e.nombre,e.codigo,a.nombre,s.nombre,te.nombre)) LIKE %s");params.append('%'+texto+'%')
        base=" FROM equipos e JOIN tipos_equipo te ON te.id=e.tipo_equipo_id JOIN sedes s ON s.id=e.sede_id JOIN ambientes a ON a.id=e.ambiente_id WHERE "+' AND '.join(cond)
        cur.execute('SELECT count(*)::int AS total'+base,params);total=cur.fetchone()['total']
        orden_sql='e.codigo NULLS LAST,e.id' if orden=='codigo' else 's.nombre,a.nombre,e.nombre,e.id'
        cur.execute('SELECT e.id,e.codigo,e.nombre,te.nombre AS tipo,s.id AS sede_id,s.nombre AS sede,a.nombre AS ambiente,a.piso,e.estado,e.ultimo_mantenimiento'+base+' ORDER BY '+orden_sql+' LIMIT %s OFFSET %s',params+[tamano,(pagina-1)*tamano])
        return {'activos':cur.fetchall(),'total':total,'pagina':pagina,'tamano':tamano}


class ActivoNuevo(BaseModel):
    sede_id: Optional[int] = None
    ambiente: str = Field(min_length=1, max_length=60)
    piso: Optional[int] = Field(default=None, ge=0, le=20)
    tipo_equipo_id: int
    nombre: str = Field(min_length=2, max_length=80)
    codigo: Optional[str] = Field(default=None, max_length=30)


@app.post("/soporte/activos", status_code=201)
def crear_activo(
    datos: ActivoNuevo, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)
):
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred, roles=ROLES_INVENTARIO)
        sede_id = filtro_sede(usuario)
        if sede_id is None:                      # el administrador elige la sede
            sede_id = datos.sede_id
            cur.execute("SELECT 1 FROM sedes WHERE id = %s AND activa", (sede_id,))
            if sede_id is None or not cur.fetchone():
                raise HTTPException(status_code=400, detail="Elige una sede válida")
        cur.execute("SELECT 1 FROM tipos_equipo WHERE id = %s", (datos.tipo_equipo_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=400, detail="Tipo de equipo no válido")

        nombre_amb = datos.ambiente.strip()
        if nombre_amb[:1].isdigit():
            nombre_amb = "Aula " + nombre_amb
        if nombre_amb == AMBIENTE_QR:
            raise HTTPException(status_code=400, detail="Nombre de ambiente no permitido")
        codigo = (datos.codigo or "").strip().upper() or None
        if codigo:
            cur.execute("SELECT 1 FROM equipos WHERE codigo = %s", (codigo,))
            if cur.fetchone():
                raise HTTPException(status_code=409, detail="Ya existe un activo con ese código")

        cur.execute(
            "SELECT id FROM ambientes WHERE sede_id = %s AND lower(nombre) = lower(%s)",
            (sede_id, nombre_amb),
        )
        amb = cur.fetchone()
        if not amb:
            cur.execute(
                "INSERT INTO ambientes (sede_id, nombre, piso) VALUES (%s, %s, %s) RETURNING id",
                (sede_id, nombre_amb, datos.piso),
            )
            amb = cur.fetchone()
        cur.execute(
            """
            INSERT INTO equipos (sede_id, ambiente_id, tipo_equipo_id, nombre, token_qr, codigo)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id
            """,
            (sede_id, amb["id"], datos.tipo_equipo_id, datos.nombre.strip(),
             "act-" + secrets.token_urlsafe(8), codigo),
        )
        nuevo = cur.fetchone()
        if not codigo:
            cur.execute(
                "UPDATE equipos SET codigo = %s WHERE id = %s",
                ("ACT-" + str(nuevo["id"]).zfill(4), nuevo["id"]),
            )
    return {"id": nuevo["id"]}


class CambioEstadoActivo(BaseModel):
    estado: Optional[str] = Field(default=None, max_length=20)
    mantenimiento_hoy: bool = False


@app.post("/soporte/activos/{activo_id}")
def actualizar_activo(
    activo_id: int,
    datos: CambioEstadoActivo,
    cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
):
    if datos.estado is not None and datos.estado not in ESTADOS_ACTIVO:
        raise HTTPException(status_code=400, detail="Estado no válido")
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred, roles=ROLES_INVENTARIO)
        sede = filtro_sede(usuario)
        sql = "SELECT id FROM equipos WHERE id = %s AND activo AND NOT es_punto_qr"
        params = [activo_id]
        if sede is not None:
            sql += " AND sede_id = %s"
            params.append(sede)
        cur.execute(sql, params)
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Activo no encontrado")
        if datos.estado is not None:
            cur.execute("UPDATE equipos SET estado = %s WHERE id = %s", (datos.estado, activo_id))
        if datos.mantenimiento_hoy:
            cur.execute("UPDATE equipos SET ultimo_mantenimiento = CURRENT_DATE WHERE id = %s", (activo_id,))
    return {"id": activo_id}


class AulaNueva(BaseModel):
    sede_id: int
    aula: str = Field(min_length=1, max_length=20)


@app.post("/admin/ambientes", status_code=201)
def crear_aula(datos: AulaNueva, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    """El administrador agrega un aula a una sede. El piso se detecta del número (305 -> piso 3)."""
    texto = re.sub(r"^aula\s*", "", datos.aula.strip(), flags=re.IGNORECASE)
    if not re.fullmatch(r"[1-9][0-9]{2}", texto):
        raise HTTPException(status_code=400, detail="El aula debe tener 3 cifras, del 100 al 999 (por ejemplo 305)")
    piso = int(texto[0])
    nombre = "Aula " + texto
    with conexion() as conn, conn.cursor() as cur:
        autenticar(cur, cred, roles=ROLES_INVENTARIO)
        cur.execute("SELECT 1 FROM sedes WHERE id = %s AND activa", (datos.sede_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=400, detail="Elige una sede válida")
        cur.execute(
            "SELECT 1 FROM ambientes WHERE sede_id = %s AND lower(nombre) = lower(%s)",
            (datos.sede_id, nombre),
        )
        if cur.fetchone():
            raise HTTPException(status_code=409, detail="Esa aula ya existe en la sede")
        cur.execute(
            "INSERT INTO ambientes (sede_id, nombre, piso) VALUES (%s, %s, %s) RETURNING id",
            (datos.sede_id, nombre, piso),
        )
        nuevo = cur.fetchone()
    return {"id": nuevo["id"], "nombre": nombre, "piso": piso}


@app.get("/soporte/sedes")
def listar_sedes(cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        usuario = autenticar(cur, cred)
        sede = filtro_sede(usuario)
        extra, params = ("AND s.id = %s", [sede]) if sede is not None else ("", [])
        cur.execute(
            f"""
            SELECT s.id, s.nombre,
              (SELECT count(*) FROM equipos e
                WHERE e.sede_id = s.id AND e.activo AND NOT e.es_punto_qr)::int AS activos,
              (SELECT count(*) FROM tickets t
                WHERE t.sede_id = s.id AND t.estado <> 'resuelto')::int AS tickets_abiertos,
              (SELECT count(*) FROM tickets t WHERE t.sede_id = s.id)::int AS tickets_total
            FROM sedes s WHERE s.activa {extra} ORDER BY s.nombre
            """,
            params,
        )
        sedes = cur.fetchall()
        cur.execute(
            """
            SELECT a.id, a.sede_id, a.nombre, a.piso,
                   count(e.id) FILTER (WHERE e.activo AND NOT e.es_punto_qr)::int AS activos
            FROM ambientes a LEFT JOIN equipos e ON e.ambiente_id = a.id
            WHERE a.nombre <> %s
            GROUP BY a.id ORDER BY a.piso NULLS LAST, a.nombre
            """,
            (AMBIENTE_QR,),
        )
        ambientes = cur.fetchall()
    for s_ in sedes:
        s_["ambientes"] = [a for a in ambientes if a["sede_id"] == s_["id"]]
    return {"sedes": sedes}


# ------------------------------------------------------------------
# Administración de usuarios (solo administrador)
# ------------------------------------------------------------------
class PrimerAdmin(BaseModel):
    nombre: str = Field(min_length=2, max_length=100)
    correo: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=8, max_length=200)


@app.post("/setup/primer-admin", status_code=201)
def primer_admin(datos: PrimerAdmin, x_setup_key: Optional[str] = Header(default=None)):
    """Crea el primer administrador. Solo funciona si no hay usuarios y se envía SETUP_KEY."""
    clave = os.environ.get("SETUP_KEY")
    if not clave:
        raise HTTPException(status_code=404, detail="No disponible")
    if not x_setup_key or not hmac.compare_digest(x_setup_key.encode(), clave.encode()):
        raise HTTPException(status_code=403, detail="Clave de instalación incorrecta")
    with conexion() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*)::int AS n FROM usuarios")
        if cur.fetchone()["n"] > 0:
            raise HTTPException(status_code=409, detail="Ya existe al menos un usuario")
        cur.execute(
            """
            INSERT INTO usuarios (sede_id, nombre, correo, password_hash, rol)
            VALUES (NULL, %s, lower(%s), %s, 'admin')
            RETURNING id
            """,
            (datos.nombre.strip(), datos.correo.strip(), seguridad.hashear_password(datos.password)),
        )
        nuevo = cur.fetchone()
    return {"id": nuevo["id"], "rol": "admin"}


class UsuarioNuevo(BaseModel):
    nombre: str = Field(min_length=2, max_length=100)
    correo: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    rol: Literal["tecnico", "admin"]
    sede_id: Optional[int] = None


@app.post("/admin/usuarios", status_code=201)
def crear_usuario(
    datos: UsuarioNuevo, cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)
):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur, cred))
        if datos.rol in ("tecnico", "tecnico_campo") and datos.sede_id is None:
            raise HTTPException(status_code=400, detail="Una cuenta de Soporte necesita una sede")
        if datos.sede_id is not None:
            cur.execute("SELECT 1 FROM sedes WHERE id = %s", (datos.sede_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=400, detail="La sede indicada no existe")
        cur.execute("SELECT 1 FROM usuarios WHERE lower(correo) = lower(%s)", (datos.correo.strip(),))
        if cur.fetchone():
            raise HTTPException(status_code=409, detail="Ya existe un usuario con ese correo")
        cur.execute(
            """
            INSERT INTO usuarios (sede_id, nombre, correo, password_hash, rol)
            VALUES (%s, %s, lower(%s), %s, %s)
            RETURNING id
            """,
            (
                datos.sede_id,
                datos.nombre.strip(),
                datos.correo.strip(),
                seguridad.hashear_password(datos.password),
                datos.rol,
            ),
        )
        nuevo = cur.fetchone()
    return {"id": nuevo["id"], "rol": datos.rol}


@app.get("/admin/usuarios")
def listar_usuarios(cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    with conexion() as conn, conn.cursor() as cur:
        exigir_admin(autenticar(cur, cred))
        cur.execute(
            """
            SELECT u.id, u.nombre, u.correo, u.rol, u.activo, s.nombre AS sede
            FROM usuarios u LEFT JOIN sedes s ON s.id = u.sede_id
            ORDER BY u.id
            """
        )
        usuarios = cur.fetchall()
    return {"usuarios": usuarios}

@app.get('/admin/usuarios/paginados')
def usuarios_paginados(pagina:int=1,tamano:int=25,q:str='',cred:Optional[HTTPAuthorizationCredentials]=Depends(bearer)):
    if pagina<1 or not 1<=tamano<=100: raise HTTPException(400,'Paginación no válida')
    with conexion() as conn,conn.cursor() as cur:
        exigir_admin(autenticar(cur,cred));texto=q.strip()[:120].lower().replace('\\','\\\\').replace('%','\\%').replace('_','\\_');where=" WHERE lower(concat_ws(' ',u.nombre,u.correo,u.rol,s.nombre)) LIKE %s";params=['%'+texto+'%'];base=' FROM usuarios u LEFT JOIN sedes s ON s.id=u.sede_id'
        cur.execute('SELECT count(*)::int AS total'+base+where,params);total=cur.fetchone()['total']
        cur.execute('SELECT u.id,u.nombre,u.correo,u.rol,u.activo,s.nombre AS sede'+base+where+' ORDER BY u.nombre,u.id LIMIT %s OFFSET %s',params+[tamano,(pagina-1)*tamano])
        return {'usuarios':cur.fetchall(),'total':total,'pagina':pagina,'tamano':tamano}


class CambioActivo(BaseModel):
    activo: bool


@app.post("/admin/usuarios/{usuario_id}/activo")
def activar_usuario(
    usuario_id: int,
    datos: CambioActivo,
    cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
):
    with conexion() as conn, conn.cursor() as cur:
        admin = autenticar(cur, cred)
        exigir_admin(admin)
        if usuario_id == admin["id"] and not datos.activo:
            raise HTTPException(status_code=400, detail="No puedes desactivarte a ti mismo")
        cur.execute(
            "UPDATE usuarios SET activo = %s WHERE id = %s RETURNING id",
            (datos.activo, usuario_id),
        )
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return {"id": usuario_id, "activo": datos.activo}
