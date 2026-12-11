"""JWT RS256 sin dependencias externas (firma y verificación).

Se usa en el IdP mock (AUTH_MODE=mock) y en el Lambda Authorizer. Implementa
RSASSA-PKCS1-v1_5 con SHA-256 sobre enteros de Python, lo que evita empaquetar
librerías nativas en Lambda. La clave privada la genera Terraform
(``tls_private_key``) y vive solo en Secrets Manager.

SPEC §9: RS256, issuer/audience propios, exp corta, JWKS público, sin aceptar
``alg`` distinto al configurado.
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import dataclass

# DigestInfo DER prefix para SHA-256 (RFC 8017 §9.2, nota 1)
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


class JwtError(Exception):
    """Token inválido. ``reason`` es apto para logs (sin datos del token)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def _int_to_b64url(value: int) -> str:
    length = (value.bit_length() + 7) // 8
    return b64url_encode(value.to_bytes(length, "big"))


def _b64url_to_int(value: str) -> int:
    return int.from_bytes(b64url_decode(value), "big")


# ---------------------------------------------------------------- DER / PEM
def _der_read(buf: bytes, pos: int) -> tuple[int, bytes, int]:
    tag = buf[pos]
    pos += 1
    length = buf[pos]
    pos += 1
    if length & 0x80:
        n = length & 0x7F
        length = int.from_bytes(buf[pos:pos + n], "big")
        pos += n
    return tag, buf[pos:pos + length], pos + length


def _der_sequence_items(body: bytes) -> list[tuple[int, bytes]]:
    items, pos = [], 0
    while pos < len(body):
        tag, value, pos = _der_read(body, pos)
        items.append((tag, value))
    return items


def _pem_to_der(pem: str) -> tuple[str, bytes]:
    lines = [ln.strip() for ln in pem.strip().splitlines()]
    label = lines[0].replace("-----BEGIN ", "").replace("-----", "")
    der = base64.b64decode("".join(ln for ln in lines if not ln.startswith("-----")))
    return label, der


@dataclass(frozen=True)
class RsaPrivateKey:
    n: int
    e: int
    d: int

    @classmethod
    def from_pem(cls, pem: str) -> RsaPrivateKey:
        label, der = _pem_to_der(pem)
        _, body, _ = _der_read(der, 0)
        items = _der_sequence_items(body)
        if label == "PRIVATE KEY":  # PKCS#8 -> extraer PKCS#1 interno
            _, inner, _ = _der_read(items[2][1], 0)
            items = _der_sequence_items(inner)
        ints = [int.from_bytes(v, "big") for t, v in items if t == 0x02]
        # version, n, e, d, p, q, dp, dq, qinv
        return cls(n=ints[1], e=ints[2], d=ints[3])

    @property
    def public(self) -> RsaPublicKey:
        return RsaPublicKey(n=self.n, e=self.e)


@dataclass(frozen=True)
class RsaPublicKey:
    n: int
    e: int

    @property
    def kid(self) -> str:
        # RFC 7638 thumbprint
        canonical = json.dumps(
            {"e": _int_to_b64url(self.e), "kty": "RSA", "n": _int_to_b64url(self.n)},
            separators=(",", ":"), sort_keys=True,
        )
        return b64url_encode(hashlib.sha256(canonical.encode()).digest())

    def to_jwk(self) -> dict:
        return {"kty": "RSA", "use": "sig", "alg": "RS256", "kid": self.kid,
                "n": _int_to_b64url(self.n), "e": _int_to_b64url(self.e)}

    @classmethod
    def from_pem(cls, pem: str) -> RsaPublicKey:
        """Acepta SPKI ("PUBLIC KEY", salida de tls_private_key) o PKCS#1 ("RSA PUBLIC KEY")."""
        label, der = _pem_to_der(pem)
        _, body, _ = _der_read(der, 0)
        items = _der_sequence_items(body)
        if label == "PUBLIC KEY":
            bitstring = items[1][1]          # BIT STRING: primer byte = bits sin usar
            _, inner, _ = _der_read(bitstring[1:], 0)
            items = _der_sequence_items(inner)
        ints = [int.from_bytes(v, "big") for t, v in items if t == 0x02]
        return cls(n=ints[0], e=ints[1])

    @classmethod
    def from_jwk(cls, jwk: dict) -> RsaPublicKey:
        if jwk.get("kty") != "RSA":
            raise JwtError("jwk_not_rsa")
        return cls(n=_b64url_to_int(jwk["n"]), e=_b64url_to_int(jwk["e"]))


def _emsa_pkcs1(message: bytes, k: int) -> int:
    digest_info = _SHA256_PREFIX + hashlib.sha256(message).digest()
    ps = b"\xff" * (k - len(digest_info) - 3)
    return int.from_bytes(b"\x00\x01" + ps + b"\x00" + digest_info, "big")


def sign(claims: dict, key: RsaPrivateKey) -> str:
    header = {"alg": "RS256", "typ": "JWT", "kid": key.public.kid}
    signing_input = (b64url_encode(json.dumps(header, separators=(",", ":")).encode()) + "." +
                     b64url_encode(json.dumps(claims, separators=(",", ":")).encode()))
    k = (key.n.bit_length() + 7) // 8
    sig = pow(_emsa_pkcs1(signing_input.encode(), k), key.d, key.n)
    return signing_input + "." + b64url_encode(sig.to_bytes(k, "big"))


def verify(token: str, jwks: dict, *, issuer: str, audience: str,
           leeway: int = 30, now: int | None = None) -> dict:
    """Verifica firma, alg, kid, iss, aud, exp, nbf. Devuelve claims."""
    try:
        h64, p64, s64 = token.split(".")
        header = json.loads(b64url_decode(h64))
        claims = json.loads(b64url_decode(p64))
        signature = b64url_decode(s64)
    except Exception as exc:  # noqa: BLE001 - cualquier error de formato
        raise JwtError("malformed") from exc
    if header.get("alg") != "RS256":
        raise JwtError("alg_not_allowed")
    keys = {k.get("kid"): k for k in jwks.get("keys", [])}
    jwk = keys.get(header.get("kid"))
    if jwk is None:
        raise JwtError("unknown_kid")
    pub = RsaPublicKey.from_jwk(jwk)
    k = (pub.n.bit_length() + 7) // 8
    if len(signature) != k:
        raise JwtError("bad_signature")
    expected = _emsa_pkcs1(f"{h64}.{p64}".encode(), k)
    if pow(int.from_bytes(signature, "big"), pub.e, pub.n) != expected:
        raise JwtError("bad_signature")
    now = int(time.time()) if now is None else now
    if claims.get("iss") != issuer:
        raise JwtError("bad_issuer")
    aud = claims.get("aud")
    if audience not in (aud if isinstance(aud, list) else [aud]):
        raise JwtError("bad_audience")
    if not isinstance(claims.get("exp"), int) or now > claims["exp"] + leeway:
        raise JwtError("expired")
    if isinstance(claims.get("nbf"), int) and now + leeway < claims["nbf"]:
        raise JwtError("not_yet_valid")
    return claims
