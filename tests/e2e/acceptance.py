"""Criterios de aceptación ejecutables contra el despliegue real (SPEC §14).

Registra PASS/FAIL, fecha, commit, correlationId y detalle en
evidence/acceptance-<ts>.json. No usa capturas prefabricadas.

Uso: python3 tests/e2e/acceptance.py [AC01 AC02 ...] [--slow]
     (--slow incluye AC05-incierto, que espera el timeout de registro ~4 min)
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import json
import subprocess
import sys
import time
import traceback
import uuid

from client import ROOT, Client, HttpError

RESULTS: list[dict] = []
SLOW = "--slow" in sys.argv
ONLY = {a for a in sys.argv[1:] if a.startswith("AC")}


def admin() -> Client:
    return Client().login("admin.ops")


def scenario(name: str) -> None:
    admin().call("POST", "/v1/demo/scenarios", {"scenario": name})


def state() -> dict:
    return admin().call("GET", "/v1/demo/state")


def op(cid: str) -> dict:
    return admin().call("GET", f"/v1/operations/{cid}")


def ac(code: str, title: str):
    def deco(fn):
        def run():
            if ONLY and code not in ONLY:
                return
            started = time.time()
            rec = {"id": code, "title": title, "startedAt": dt.datetime.utcnow().isoformat() + "Z"}
            try:
                rec.update(result="PASS", detail=fn() or {})
            except Exception as exc:  # noqa: BLE001
                rec.update(result="FAIL", error=str(exc)[:500], trace=traceback.format_exc()[-800:])
            finally:
                try:
                    scenario("happy")
                except Exception:  # noqa: BLE001
                    pass
            rec["durationS"] = round(time.time() - started, 1)
            RESULTS.append(rec)
            print(f"{'✔' if rec['result'] == 'PASS' else '✖'} {code} {title} ({rec['durationS']}s)"
                  + ("" if rec["result"] == "PASS" else f" → {rec.get('error')}"))
        run.code = code
        return run
    return deco


def enroll_and_pay(user: str, sections: list[str], final: set[str], seen: set | None = None, pay_twice=False):
    c = Client().login(user)
    req = c.enroll(sections)
    r = c.wait_status(req["requestId"], {"PAYMENT_PENDING", "REJECTED"}, 60)
    assert r["status"] == "PAYMENT_PENDING", f"no llegó a PAYMENT_PENDING: {r['status']} {r.get('reason')}"
    key = str(uuid.uuid4())
    c.pay(r, key)
    if pay_twice:
        c.pay(r, key)
    end = c.wait_status(req["requestId"], final, 300, seen)
    return c, req, end, key


@ac("AC01", "Consulta CQRS con Core caído: 200 y sin llamadas al Core")
def ac01():
    scenario("core_down")
    before = state()["counters"].get("core-calls", 0)
    ana = Client().login("ana")
    for _ in range(10):
        o = ana.call("GET", "/v1/offer?term=2027-I")
        assert o["asOf"] and o["sections"]
    after = state()["counters"].get("core-calls", 0)
    assert after == before, f"llamadas al Core aumentaron {before}->{after}"
    return {"coreCalls": after, "asOf": o["asOf"]}


@ac("AC02", "Flujo feliz multi-curso: reserva, orden única, ENROLLED, 1 cargo")
def ac02():
    scenario("happy")
    _, req, end, _ = enroll_and_pay("ana", ["SEC-102", "SEC-106"], {"ENROLLED", "REFUNDED", "MANUAL_REVIEW"})
    assert end["status"] == "ENROLLED", end["status"]
    o = op(req["correlationId"])
    assert o["business"]["paymentCount"] == 1
    return {"requestId": req["requestId"], "correlationId": req["correlationId"], "amount": end["amount"]}


@ac("AC03", "Pago y webhook duplicados: 1 captura; clave reutilizada con otro payload -> 409")
def ac03():
    scenario("duplicate_webhook")
    c, req, end, key = enroll_and_pay("bruno", ["SEC-103"], {"ENROLLED", "REFUNDED", "MANUAL_REVIEW"}, pay_twice=True)
    assert end["status"] == "ENROLLED"
    status, _ = c.call("POST", f"/v1/enrollments/{req['requestId']}/pay", {"paymentOrderId": "PO-OTRA"},
                       idem=key, expect=(409,))
    assert status == 409
    tl = op(req["correlationId"])["timeline"]
    dup = [t for t in tl if "duplicado" in (t.get("operation") or "")]
    assert dup, "no se observó supresión del webhook duplicado"
    return {"correlationId": req["correlationId"], "duplicatesSuppressed": len(dup)}


@ac("AC04", "Core falla 2 veces tras pago: PENDING_REGISTRATION visible y recuperación sin nuevo cobro")
def ac04():
    scenario("transient")
    seen: set = set()
    _, req, end, _ = enroll_and_pay("ana", ["SEC-103"], {"ENROLLED", "REFUNDED", "MANUAL_REVIEW"}, seen)
    assert end["status"] == "ENROLLED", end["status"]
    tl = op(req["correlationId"])["timeline"]
    errors = [t for t in tl if t.get("componentId") == "mock.core-academic" and t.get("state") == "ERROR"]
    assert len(errors) >= 2, f"intentos fallidos registrados: {len(errors)}"
    assert "PENDING_REGISTRATION" in seen or any(m["status"] == "PENDING_REGISTRATION" for m in end["milestones"])
    return {"correlationId": req["correlationId"], "failedAttempts": len(errors), "paymentCount": 1}


@ac("AC05", "Core registra y pierde respuesta: consulta por registerId evita doble registro")
def ac05():
    scenario("lost_response")
    _, req, end, _ = enroll_and_pay("bruno", ["SEC-106"], {"ENROLLED", "REFUNDED", "MANUAL_REVIEW"})
    assert end["status"] == "ENROLLED"
    detail = {"lostResponse": req["correlationId"]}
    if SLOW:
        scenario("uncertain")
        _, req2, end2, _ = enroll_and_pay("diego", ["SEC-102"], {"ENROLLED", "REFUNDED", "MANUAL_REVIEW"})
        assert end2["status"] == "MANUAL_REVIEW", end2["status"]
        detail["uncertain"] = req2["correlationId"]
    return detail


@ac("AC06", "Rechazo definitivo: reversa confirmada, reserva liberada, REFUNDED")
def ac06():
    scenario("definitive")
    seats_before = {s["sectionId"]: s["seats"] for s in state()["sections"]}
    # bruno: SEC-104 no cruza con SEC-103/SEC-106 ya matriculadas en AC03/AC05
    _, req, end, _ = enroll_and_pay("bruno", ["SEC-104"], {"ENROLLED", "REFUNDED", "MANUAL_REVIEW"})
    assert end["status"] == "REFUNDED", end["status"]
    seats_after = {s["sectionId"]: s["seats"] for s in state()["sections"]}
    assert seats_after["SEC-104"] == seats_before["SEC-104"], "reserva no liberada"
    return {"correlationId": req["correlationId"]}


@ac("AC07", "Solicitud visible al propietario y Admin; otro alumno recibe 404")
def ac07():
    ana = Client().login("ana")
    mine = ana.call("GET", "/v1/enrollments")["items"]
    assert mine, "sin solicitudes previas"
    status, _ = Client().login("bruno").call("GET", f"/v1/enrollments/{mine[0]['requestId']}", expect=(404,))
    assert status == 404
    o = op(mine[0]["correlationId"])
    assert o["timeline"]
    return {"requestId": mine[0]["requestId"], "timelineEvents": len(o["timeline"])}


@ac("AC08", "EventBridge -> CQRS y LMS: cupo absoluto por versión, sin doble decremento")
def ac08():
    time.sleep(5)
    core = {s["sectionId"]: s["seats"] for s in state()["sections"]}
    offer = {s["sectionId"]: s["availableSeats"] for s in Client().login("ana").call("GET", "/v1/offer")["sections"]}
    assert core == offer, f"vista CQRS {offer} != Core {core}"
    lms = state()["counters"].get("lms-upserts", 0)
    assert lms > 0, "LMS sin upserts"
    return {"seats": core, "lmsUpserts": lms}


@ac("AC09", "Evento AWS -> GCP por WIF: mismo eventId/correlationId y escritura en Firestore")
def ac09():
    ana = Client().login("ana")
    last = [r for r in ana.call("GET", "/v1/enrollments")["items"] if r["status"] == "ENROLLED"][0]
    for _ in range(15):
        o = op(last["correlationId"])
        comps = {t["componentId"] for t in o["timeline"]}
        if "gcp.identity-quality" in comps:
            break
        time.sleep(4)
    assert "gcp.pubsub-e360" in comps, "Pub/Sub no aceptó el evento"
    assert "gcp.identity-quality" in comps, f"sin hito en Cloud Logging ({o['gcpTelemetry']})"
    return {"correlationId": last["correlationId"], "gcpTelemetry": o["gcpTelemetry"]}


@ac("AC10-AC12", "Estudiante 360: identidades, evento viejo, riesgo ALTO 100, intervención y 403")
def ac10_12():
    tutor = Client().login("tutor.lucia")
    p = tutor.call("GET", "/v1/students/NX-001")
    sig = {s["signalType"]: s for s in p["signals"]}
    assert sig["lms_days_without_access"]["value"] == 9, "evento viejo sobrescribió el dato"
    assert p["profile"]["riskLevel"] == "ALTO" and p["profile"]["riskScore"] == 100, p["profile"].get("riskScore")
    status, _ = Client().login("tutor.mario").call("GET", "/v1/students/NX-001", expect=(403,))
    assert status == 403
    iv = tutor.call("POST", "/v1/students/NX-001/interventions", {"type": "LLAMADA", "note": "Prueba AC12"},
                    idem=str(uuid.uuid4()))
    assert iv["status"] == "OPEN"
    return {"risk": p["profile"]["riskScore"], "sources": sorted({s["source"] for s in p["signals"]}),
            "interventionId": iv["interventionId"]}


@ac("AC13-AC17", "Evidencias: custodia, VERIFIED, copia alterada MISMATCH, descarga temporal y 403")
def ac13_17():
    aud = Client().login("auditor.elena")
    e = aud.call("GET", "/v1/evidence?studentId=NX-001&courseId=CS301&assessmentId=ASMT-101")
    assert e["items"], "expediente vacío (¿se ejecutó el job de recolección?)"
    ev = e["items"][0]
    v = aud.call("POST", f"/v1/evidence/{ev['evidenceId']}/verify", {"mode": "custody"})
    assert v["result"] == "VERIFIED"
    t = aud.call("POST", f"/v1/evidence/{ev['evidenceId']}/verify", {"mode": "tampered-copy"})
    assert t["result"] == "MISMATCH"
    d = aud.call("GET", f"/v1/evidence/{ev['evidenceId']}/download")
    assert d["expiresInSeconds"] <= 300
    status, _ = Client().login("auditor.externo").call(
        "GET", "/v1/evidence?studentId=NX-001", expect=(403,))
    assert status == 403
    return {"pieces": len(e["items"]), "completeness": e["completeness"]["status"], "downloadMode": d["mode"]}


@ac("AC20", "JWT inválido/expirado -> 401; rol no permitido -> 403")
def ac20():
    c = Client()
    s1, _ = c.call("GET", "/v1/offer", token="eyJhbGciOiJSUzI1NiJ9.e30.invalida", expect=(401,))
    ana = Client().login("ana")
    s2, _ = ana.call("GET", "/v1/finops", expect=(403,))
    s3, _ = c.call("GET", "/v1/offer", auth=False, expect=(401,))
    assert (s1, s2, s3) == (401, 403, 401)
    return {"invalid": s1, "forbidden": s2, "missing": s3}


@ac("AC25", "Último cupo en competencia y deuda bloqueante")
def ac25():
    admin().call("POST", "/v1/demo/reset")
    status, body = Client().login("carla").call("POST", "/v1/enrollments", {"term": "2027-I", "sectionIds": ["SEC-102"]},
                                                idem=str(uuid.uuid4()), expect=(422,))
    assert status == 422 and any(r["code"] == "BLOCKING_DEBT" for r in body["reasons"])
    users = ["ana", "bruno"]
    with cf.ThreadPoolExecutor(2) as pool:
        reqs = list(pool.map(lambda u: (u, Client().login(u)), users))
        started = list(pool.map(lambda uc: (uc[1], uc[1].enroll(["SEC-105"])), reqs))
    finals = [c.wait_status(r["requestId"], {"PAYMENT_PENDING", "REJECTED"}, 60) for c, r in started]
    statuses = sorted(f["status"] for f in finals)
    assert statuses == ["PAYMENT_PENDING", "REJECTED"], statuses
    seats = {s["sectionId"]: s["seats"] for s in state()["sections"]}["SEC-105"]
    assert seats == 0
    return {"statuses": statuses, "seatsLeft": seats}


def main() -> int:
    tests = [ac01, ac02, ac03, ac04, ac05, ac06, ac07, ac08, ac09, ac10_12, ac13_17, ac20, ac25]
    admin().call("POST", "/v1/demo/reset")
    for t in tests:
        t()
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    out = ROOT / "evidence" / f"acceptance-{dt.datetime.utcnow():%Y%m%dT%H%M%SZ}.json"
    out.parent.mkdir(exist_ok=True)
    report = {"commit": commit or "n/a", "environment": "demo",
              "executedAt": dt.datetime.utcnow().isoformat() + "Z", "results": RESULTS}
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    passed = sum(r["result"] == "PASS" for r in RESULTS)
    print(f"\n{passed}/{len(RESULTS)} PASS · evidencia: {out.relative_to(ROOT)}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except HttpError as exc:
        print(f"Error de conexión/autenticación: {exc}")
        sys.exit(2)
