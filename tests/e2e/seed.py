"""Carga datos de prueba (runId nuevo) y ejecuta Jobs GCP de ingesta y recolección."""
import sys
import time

from client import Client, HttpError


def main() -> int:
    admin = Client().login("admin.ops")
    r = admin.call("POST", "/v1/demo/reset")
    print(f"✔ fixtures restaurados: runId={r.get('runId')} secciones={r.get('sections')}")
    admin.call("POST", "/v1/demo/scenarios", {"scenario": "happy"})
    if "--no-gcp" in sys.argv:
        return 0
    for job in ("ingest", "evidence"):
        try:
            out = admin.call("POST", f"/v1/demo/jobs/{job}")
            print(f"✔ job {job}: {out.get('status')}")
        except HttpError as exc:
            print(f"⚠ job {job} no ejecutado ({exc.status}): {exc.body}")
    time.sleep(45)  # ingesta + push + custodia (arranque en frío Cloud Run)
    try:
        admin.call("POST", "/v1/demo/jobs/risk")
        print("✔ riesgo reevaluado")
    except HttpError as exc:
        print(f"⚠ riesgo: {exc.status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
