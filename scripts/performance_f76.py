"""Carga breve local F7.6. Solo loopback y trilce_f75_validacion."""
import argparse
import base64
import concurrent.futures
import hashlib
import hmac
import json
import math
import os
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.getcwd())
import local_dev
import psycopg2


def token(data, secret):
    body = base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).rstrip(b"=").decode()
    signature = hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()
    return body + "." + base64.urlsafe_b64encode(signature).rstrip(b"=").decode()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8005")
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    parser.add_argument("--duration", type=float, default=4)
    args = parser.parse_args()
    base = urllib.parse.urlsplit(args.base_url)
    if base.scheme != "http" or base.hostname not in ("127.0.0.1", "localhost") or base.port not in (8004, 8005):
        raise SystemExit("Solo se permite API local en 127.0.0.1:8004/8005")
    secret = os.environ.get("F76_TEST_TOKEN_SECRET")
    if not secret:
        raise SystemExit("F76_TEST_TOKEN_SECRET local requerido")

    u = urllib.parse.urlsplit(local_dev.main.DATABASE_URL)
    if u.hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit("La fuente de datos no es local")
    dsn = urllib.parse.urlunsplit((u.scheme, u.netloc, "/trilce_f75_validacion", u.query, u.fragment))
    with psycopg2.connect(dsn) as db, db.cursor() as cur:
        cur.execute("SELECT current_database(), inet_server_addr()")
        name, address = cur.fetchone()
        if name != "trilce_f75_validacion" or not address:
            raise SystemExit("Base no aislada")
        cur.execute("SELECT id FROM docentes WHERE correo='f76-load@trilce.invalid'")
        row = cur.fetchone()
        if row:
            docente_id = row[0]
        else:
            cur.execute(
                "INSERT INTO docentes(correo,nombre,apellido) VALUES(%s,%s,%s) RETURNING id",
                ("f76-load@trilce.invalid", "Docente", "Carga F76"),
            )
            docente_id = cur.fetchone()[0]
        cur.execute(
            """SELECT f.id,s.id FROM tipos_falla f JOIN tipos_equipo t ON t.id=f.tipo_equipo_id
               JOIN sedes s ON s.activa WHERE f.activo AND t.activo AND lower(t.nombre)='monitor'
               ORDER BY f.id LIMIT 1"""
        )
        falla_id, sede_id = cur.fetchone()

    admin = "Bearer " + token({"uid": 1, "exp": int(time.time()) + 3600}, secret)
    docente = "Bearer " + token({"did": docente_id, "rol": "docente", "exp": int(time.time()) + 3600}, secret)

    def request(path, auth=None, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        headers = {"Authorization": auth} if auth else {}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            args.base_url + path, data=data, headers=headers,
            method="POST" if data is not None else "GET",
        )
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                response.read()
                return (time.perf_counter() - start) * 1000, response.status
        except urllib.error.HTTPError as error:
            error.read()
            return (time.perf_counter() - start) * 1000, error.code
        except Exception:
            return (time.perf_counter() - start) * 1000, 0

    def phase(vus, label):
        barrier, lock = threading.Barrier(vus), threading.Lock()
        samples = []
        started = time.perf_counter()

        def worker(number):
            local = []
            barrier.wait()
            payload = {
                "sede_id": sede_id, "tipo_falla_id": falla_id, "aula": "101",
                "en_clase": True, "clave_idempotencia": f"f76-load-vu-{number}",
            }
            local.append(("write",) + request("/tickets", docente, payload))
            end = time.perf_counter() + args.duration
            while time.perf_counter() < end:
                local.append(("catalog",) + request("/catalogo"))
                local.append(("tickets",) + request(
                    "/soporte/tickets/paginados?pagina=1&tamano=25&estado=todos", admin
                ))
            with lock:
                samples.extend(local)

        with concurrent.futures.ThreadPoolExecutor(max_workers=vus) as pool:
            list(pool.map(worker, range(vus)))
        elapsed = time.perf_counter() - started
        for kind in ("write", "catalog", "tickets", "all"):
            group = samples if kind == "all" else [item for item in samples if item[0] == kind]
            values = sorted(item[1] for item in group)
            count = len(values)
            if not count:
                continue
            errors = sum(item[2] < 200 or item[2] >= 400 for item in group)
            print(json.dumps({
                "phase": args.phase, "scenario": label, "vus": vus, "endpoint": kind,
                "requests": count, "errors": errors,
                "avg_ms": round(statistics.fmean(values), 2),
                "p95_ms": round(values[min(count - 1, math.ceil(count * .95) - 1)], 2),
                "p99_ms": round(values[min(count - 1, math.ceil(count * .99) - 1)], 2),
                "throughput_rps": round(count / elapsed, 2),
            }), flush=True)

    for count in (1, 10, 25, 50):
        phase(count, f"stable-{count}")
    phase(50, "spike-50")


if __name__ == "__main__":
    main()
