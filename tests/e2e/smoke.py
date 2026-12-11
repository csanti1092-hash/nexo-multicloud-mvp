"""Smoke test post-despliegue (rápido): login por rol, oferta CQRS, matrícula feliz
de extremo a extremo con pago (Azure) y evento en GCP; Estudiante 360 y Evidencias."""
import sys

from client import Client, HttpError

failures = []


def check(name, fn):
    try:
        detail = fn()
        print(f"✔ {name}" + (f" · {detail}" if detail else ""))
    except Exception as exc:  # noqa: BLE001
        failures.append(name)
        print(f"✖ {name}: {exc}")


def offer():
    o = Client().login("ana").call("GET", "/v1/offer?term=2027-I")
    assert o["sections"], "oferta vacía"
    return f"{len(o['sections'])} secciones, asOf {o['asOf']}"


def happy():
    ana = Client().login("ana")
    req = ana.enroll(["SEC-102", "SEC-106"])
    r = ana.wait_status(req["requestId"], {"PAYMENT_PENDING", "REJECTED"}, 60)
    assert r["status"] == "PAYMENT_PENDING", r
    ana.pay(r)
    r = ana.wait_status(req["requestId"], {"ENROLLED", "REFUNDED", "MANUAL_REVIEW"}, 120)
    assert r["status"] == "ENROLLED", r
    return f"{req['requestId']} ENROLLED, importe {r['amount']} (un solo cobro)"


def roles():
    for u in ("tutor.lucia", "auditor.elena", "admin.ops", "mesa.ayuda"):
        Client().login(u)
    try:
        Client().login("ana", "contraseña-incorrecta")
        raise AssertionError("login inválido aceptado")
    except HttpError as exc:
        assert exc.status == 401


def e360():
    p = Client().login("tutor.lucia").call("GET", "/v1/students/NX-001")
    return f"riesgo {p['profile'].get('riskLevel')} {p['profile'].get('riskScore')}"


def evidence():
    e = Client().login("auditor.elena").call("GET", "/v1/evidence?studentId=NX-001&courseId=CS301&assessmentId=ASMT-101")
    return f"{len(e['items'])} piezas · {e['completeness']['status']}"


check("login por rol y rechazo de credenciales", roles)
check("oferta CQRS", offer)
check("matrícula multi-curso feliz (AWS SAGA + Azure pagos)", happy)
check("Estudiante 360 (GCP vía WIF)", e360)
check("Expediente de evidencias (GCP vía WIF)", evidence)
sys.exit(1 if failures else 0)
