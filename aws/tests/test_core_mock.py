"""Core mock: reglas de negocio de I-01 (AC02, AC04, AC05, AC06, AC25) y horario V4."""
import pytest

from nexo.common.http import ApiError
from nexo.handlers import mocks


@pytest.fixture()
def run(aws_tables):
    mocks.reset("T1")
    return "T1"


def test_eligibility_rules(run):
    ok = mocks.eligibility(run, {"studentId": "NX-001", "sectionIds": ["SEC-101", "SEC-102"], "term": "2027-I"})
    assert ok["eligible"] and ok["totalCents"] == 60000  # multi-curso, un solo cobro
    assert ok["nonBlockingDebtCents"] == 15000           # deuda no bloqueante visible
    conflict = mocks.eligibility(run, {"studentId": "NX-001", "sectionIds": ["SEC-101", "SEC-104"], "term": "2027-I"})
    assert {"code": "SCHEDULE_CONFLICT", "sections": ["SEC-101", "SEC-104"]} in conflict["reasons"]
    prereq = mocks.eligibility(run, {"studentId": "NX-004", "sectionIds": ["SEC-101"], "term": "2027-I"})
    assert prereq["reasons"][0]["code"] == "PREREQUISITE_MISSING"
    debt = mocks.eligibility(run, {"studentId": "NX-003", "sectionIds": ["SEC-102"], "term": "2027-I"})
    assert any(r["code"] == "BLOCKING_DEBT" for r in debt["reasons"])  # AC25


def test_last_seat_race_never_negative(run):
    status, _ = mocks.reserve(run, {"reservationId": "R1", "studentId": "NX-001", "sectionIds": ["SEC-105"]})
    assert status == 201
    with pytest.raises(ApiError) as exc:
        mocks.reserve(run, {"reservationId": "R2", "studentId": "NX-002", "sectionIds": ["SEC-105"]})
    assert exc.value.status == 409
    assert mocks._get(run, "SECTION", "SEC-105")["seats"] == 0


def test_all_or_nothing_and_idempotent_release(run):
    mocks.reserve(run, {"reservationId": "R1", "studentId": "NX-001", "sectionIds": ["SEC-105"]})
    with pytest.raises(ApiError):
        mocks.reserve(run, {"reservationId": "R2", "studentId": "NX-002", "sectionIds": ["SEC-102", "SEC-105"]})
    assert mocks._get(run, "SECTION", "SEC-102")["seats"] == 5  # no se descontó parcialmente
    # idempotencia por reservationId
    assert mocks.reserve(run, {"reservationId": "R1", "studentId": "NX-001", "sectionIds": ["SEC-105"]})[0] == 200
    mocks.release(run, "R1")
    mocks.release(run, "R1")
    assert mocks._get(run, "SECTION", "SEC-105")["seats"] == 1


def _set(run, sc):
    mocks.tbl().put_item(Item={"PK": mocks.pk(run, "SCENARIO"), "SK": "ACTIVE", "scenario": sc})


def test_transient_then_recovers(run):
    _set(run, "transient")
    mocks.reserve(run, {"reservationId": "R1", "studentId": "NX-001", "sectionIds": ["SEC-101"]})
    body = {"registerId": "G1", "reservationId": "R1", "studentId": "NX-001", "sectionIds": ["SEC-101"]}
    for _ in range(2):
        with pytest.raises(ApiError) as exc:
            mocks.register(run, body, "COR-T")
        assert exc.value.status == 503
    status, reg = mocks.register(run, body, "COR-T")
    assert status == 201 and reg["status"] == "REGISTERED"
    assert mocks.register(run, body, "COR-T")[0] == 200  # idempotente


def test_lost_response_then_query_avoids_double(run):
    _set(run, "lost_response")
    body = {"registerId": "G2", "studentId": "NX-001", "sectionIds": ["SEC-102"]}
    with pytest.raises(ApiError):
        mocks.register(run, body, "COR-L")
    assert mocks.get_registration(run, "G2")[1]["status"] == "REGISTERED"  # AC05


def test_definitive_rejection(run):
    _set(run, "definitive")
    status, reg = mocks.register(run, {"registerId": "G3", "studentId": "NX-001", "sectionIds": ["SEC-102"]}, "C")
    assert status == 422 and reg["status"] == "REJECTED"


def test_core_down_blocks_core_but_counts(run):
    _set(run, "core_down")
    with pytest.raises(ApiError) as exc:
        mocks.eligibility(run, {"studentId": "NX-001", "sectionIds": ["SEC-101"], "term": "2027-I"})
    assert exc.value.status == 503
