"""Pruebas de contrato: eventos vs JSON Schema; rutas OpenAPI vs Terraform vs Authorizer."""
import json
import re
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "aws" / "src"))
SCHEMA = json.loads((ROOT / "contracts/events/envelope.schema.json").read_text())


@pytest.mark.parametrize("example", sorted((ROOT / "contracts/examples").glob("*.json")), ids=lambda p: p.stem)
def test_examples_match_schema(example):
    jsonschema.validate(json.loads(example.read_text()), SCHEMA)


def test_code_generated_envelope_matches_schema():
    from nexo.common import events
    env = events.envelope("EnrollmentConfirmed", "gestion-matricula", "REQ-1", 8,
                          {"studentId": "NX-001", "registrationId": "RG-REQ-1", "term": "2027-I",
                           "sections": [{"sectionId": "SEC-102", "availableSeats": 4, "version": 2}]},
                          correlation_id="COR-1")
    jsonschema.validate(env, SCHEMA)


def test_schema_rejects_bytes_in_claim_check_and_tokens():
    bad = json.loads((ROOT / "contracts/examples/EvidenceCollected.json").read_text())
    bad["data"]["contentBase64"] = "AAAA"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, SCHEMA)


def _terraform_routes() -> set[tuple[str, str]]:
    tf = (ROOT / "infra/stacks/aws/api.tf").read_text()
    out = set()
    for path, body in re.findall(r'^\s+"(/[^"]+)"\s+=\s+\{(.+?)\}\s*$', tf, re.M):
        for method in re.findall(r'(get|post|put|x-amazon-apigateway-any-method)\s*=', body):
            out.add(("ANY" if method.startswith("x-") else method.upper(), path))
    return out


def test_openapi_contract_equals_deployed_routes():
    spec = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text())
    contract = {(m.upper(), p) for p, ops in spec["paths"].items() for m in ops if m in ("get", "post", "put")}
    deployed = {r for r in _terraform_routes() if r[0] != "ANY"}
    contract = {r for r in contract if not r[1].startswith("/mock")}
    assert contract == deployed, f"solo contrato: {contract - deployed} · solo terraform: {deployed - contract}"


def test_authorizer_covers_every_jwt_route():
    from nexo.handlers import authorizer
    tf = (ROOT / "infra/stacks/aws/api.tf").read_text()
    jwt_routes = set()
    for path, body in re.findall(r'^\s+"(/[^"]+)"\s+=\s+\{(.+?)\}\s*$', tf, re.M):
        for method, auth in re.findall(r'(get|post)\s*=\s*\["[^"]+",\s*"(\w+)"\]', body):
            if auth == "jwt":
                jwt_routes.add((method.upper(), path))
    missing = jwt_routes - set(authorizer.ROUTE_ROLES)
    assert not missing, f"rutas JWT sin roles en el authorizer: {missing}"


def test_state_machine_renders_and_graph_is_closed():
    """El ASL renderizado (como templatefile) es JSON válido, sin estados huérfanos ni destinos inexistentes."""
    raw = (ROOT / "aws/statemachine/enrollment_saga.asl.json").read_text()
    vals = {"reservations_fn": "arn:r", "payments_fn": "arn:p", "registration_fn": "arn:g",
            "payment_timeout_seconds": "180", "registration_timeout_seconds": "240"}
    asl = json.loads(re.sub(r"\$\{(\w+)\}", lambda m: vals[m.group(1)], raw))
    states = asl["States"]
    targets = {v.get("Next") for v in states.values()} | {v.get("Default") for v in states.values()}
    targets |= {c["Next"] for v in states.values() for c in v.get("Choices", []) + v.get("Catch", [])}
    targets.discard(None)
    assert targets <= set(states)
    assert set(states) - targets == {asl["StartAt"]}
    # Las esperas de callback tienen timeout y catch hacia compensación/revisión
    for name in ("CreatePaymentOrder", "RegisterEnrollment"):
        assert states[name]["Resource"].endswith("waitForTaskToken") and states[name]["TimeoutSeconds"] > 0
        assert states[name]["Catch"]
