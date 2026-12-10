"""SPEC-W-011 hito 3 · El token MCP derivado: emisión y verificación estricta (D-02, D-03, AC-02 y AC-03). Puro: reloj y secretos inyectados."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from cuadre.mcp.errors import InvalidMcpToken
from cuadre.mcp.token import AUDIENCE, ISSUER, LEEWAY_SECONDS, SCOPE, TOKEN_TTL_SECONDS, issue_token, verify_token

SECRET = "s" * 40
OTHER = "o" * 40
NOW = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
USER = uuid.UUID("11111111-1111-4111-8111-111111111111")
CONV = uuid.UUID("22222222-2222-4222-8222-222222222222")


def claims(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "iss": ISSUER, "aud": AUDIENCE, "scope": SCOPE, "sub": str(USER), "conv": str(CONV),
        "iat": int(NOW.timestamp()), "exp": int(NOW.timestamp()) + TOKEN_TTL_SECONDS,
    }  # fmt: skip
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def sign(payload: dict[str, Any], key: Any = SECRET, algorithm: str = "HS256") -> str:
    return jwt.encode(payload, key, algorithm=algorithm)


def reason(token: str, secrets: tuple[str, ...] = (SECRET,), now: datetime = NOW) -> str:
    with pytest.raises(InvalidMcpToken) as caught:
        verify_token(token, secrets, now)
    return caught.value.reason


def test_a_token_round_trips_with_exactly_the_agreed_claims() -> None:
    token = issue_token(SECRET, USER, CONV, NOW)
    assert (
        jwt.decode(
            token, SECRET, algorithms=["HS256"], audience=AUDIENCE, options={"verify_exp": False, "verify_iat": False}
        )
        == claims()
    )
    assert jwt.get_unverified_header(token)["alg"] == "HS256"
    got = verify_token(token, (SECRET,), NOW)
    assert (got.user_id, got.conversation_id) == (USER, CONV)
    assert got.expires_at - got.issued_at == timedelta(seconds=300)


def test_the_token_never_carries_the_role_nor_anything_else() -> None:
    payload = jwt.decode(issue_token(SECRET, USER, CONV, NOW), options={"verify_signature": False})
    assert set(payload) == {"iss", "aud", "scope", "sub", "conv", "iat", "exp"}


def test_a_naive_instant_or_a_short_secret_cannot_issue() -> None:
    with pytest.raises(ValueError):
        issue_token(SECRET, USER, CONV, datetime(2026, 12, 9, 10, 0, 0))  # noqa: DTZ001
    with pytest.raises(ValueError):
        issue_token("x" * 31, USER, CONV, NOW)


@pytest.mark.parametrize(
    ("seconds", "valid"), [(0, True), (299, True), (300, True), (303, True), (305, True), (306, False), (600, False)]
)
def test_the_token_expires_five_minutes_after_issue_with_five_seconds_of_leeway(seconds: int, valid: bool) -> None:
    token = issue_token(SECRET, USER, CONV, NOW)
    later = NOW + timedelta(seconds=seconds)
    if valid:
        assert verify_token(token, (SECRET,), later).user_id == USER
    else:
        assert reason(token, now=later) == "expired"


def test_a_token_expired_three_seconds_ago_still_works_and_one_expired_six_seconds_ago_does_not() -> None:
    token = issue_token(SECRET, USER, CONV, NOW)
    assert verify_token(token, (SECRET,), NOW + timedelta(seconds=TOKEN_TTL_SECONDS + 3)).user_id == USER
    assert reason(token, now=NOW + timedelta(seconds=TOKEN_TTL_SECONDS + LEEWAY_SECONDS + 1)) == "expired"


def test_a_token_issued_in_the_future_is_rejected_beyond_the_leeway() -> None:
    token = issue_token(SECRET, USER, CONV, NOW + timedelta(seconds=30))
    assert reason(token) == "not_yet_valid"
    assert verify_token(issue_token(SECRET, USER, CONV, NOW + timedelta(seconds=4)), (SECRET,), NOW).user_id == USER


@pytest.mark.parametrize(
    ("over", "why"),
    [
        ({"iss": "otro"}, "issuer"),
        ({"iss": None}, "malformed"),
        ({"aud": "authenticated"}, "audience"),
        ({"aud": ["cuadre-mcp", "otra"]}, "audience"),
        ({"aud": None}, "malformed"),
        ({"scope": "mcp:write"}, "scope"),
        ({"scope": "mcp:read extra"}, "scope"),
        ({"scope": None}, "malformed"),
        ({"sub": None}, "malformed"),
        ({"sub": "no-es-uuid"}, "subject"),
        ({"sub": 123}, "subject"),
        ({"sub": "{" + str(USER) + "}"}, "subject"),
        ({"conv": None}, "malformed"),
        ({"conv": "x"}, "conversation"),
        ({"iat": None}, "malformed"),
        ({"exp": None}, "malformed"),
        ({"iat": "1", "exp": "2"}, "time"),
        ({"iat": True}, "time"),
        ({"exp": int(NOW.timestamp()) + TOKEN_TTL_SECONDS + 1}, "lifetime"),
        ({"exp": int(NOW.timestamp())}, "lifetime"),
        ({"exp": int(NOW.timestamp()) + 3600}, "lifetime"),
    ],
)
def test_a_token_with_a_wrong_or_missing_claim_is_rejected(over: dict[str, Any], why: str) -> None:
    assert reason(sign(claims(**over))) == why


def test_a_token_signed_with_another_secret_is_rejected() -> None:
    assert reason(sign(claims(), OTHER)) == "signature"


def test_a_tampered_token_is_rejected() -> None:
    header, body, signature = issue_token(SECRET, USER, CONV, NOW).split(".")
    forged = jwt.encode(claims(sub=str(uuid.uuid4())), OTHER, algorithm="HS256").split(".")[1]
    assert reason(f"{header}.{forged}.{signature}") == "signature"
    assert reason(f"{header}.{body}.{signature[:-2]}AA") == "signature"


def test_the_algorithm_none_is_rejected() -> None:
    token = jwt.encode(claims(), key=None, algorithm="none")
    assert reason(token) == "algorithm"
    assert reason(token + "x") in {"algorithm", "malformed"}


@pytest.mark.parametrize("algorithm", ["HS384", "HS512"])
def test_other_hmac_algorithms_are_rejected(algorithm: str) -> None:
    assert reason(sign(claims(), "k" * 64, algorithm)) == "algorithm"


def test_es256_and_rs256_tokens_are_rejected_including_a_supabase_style_jwt() -> None:
    ec_key = ec.generate_private_key(ec.SECP256R1())
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert reason(sign(claims(), ec_key, "ES256")) == "algorithm"
    assert reason(sign(claims(), rsa_key, "RS256")) == "algorithm"
    supabase = sign(
        {"aud": "authenticated", "role": "authenticated", "sub": str(USER), "iat": 1, "exp": 2**31}, ec_key, "ES256"
    )
    assert reason(supabase) == "algorithm"
    assert reason(sign({"aud": "authenticated", "role": "authenticated", "sub": str(USER)}, SECRET)) == "malformed"


@pytest.mark.parametrize("junk", ["", "x", "a.b", "a.b.c", "Bearer abc", " ", "x" * 5000, "....", "é.é.é"])
def test_garbage_is_rejected_without_raising_anything_else(junk: str) -> None:
    assert reason(junk) in {"malformed"}


def test_without_any_secret_nothing_verifies() -> None:
    assert reason(issue_token(SECRET, USER, CONV, NOW), secrets=()) == "no_secret"


def test_rotation_the_previous_secret_is_accepted_only_while_it_is_listed() -> None:
    old = issue_token(OTHER, USER, CONV, NOW)
    assert verify_token(old, (SECRET, OTHER), NOW).user_id == USER
    assert reason(old, secrets=(SECRET,)) == "signature"
    assert reason(old, secrets=(SECRET, "z" * 40)) == "signature"
    assert verify_token(issue_token(SECRET, USER, CONV, NOW), (SECRET, OTHER), NOW).user_id == USER


def test_the_error_never_carries_the_token_or_the_secret() -> None:
    token = issue_token(OTHER, USER, CONV, NOW)
    with pytest.raises(InvalidMcpToken) as caught:
        verify_token(token, (SECRET,), NOW)
    text = f"{caught.value!s} {caught.value!r}"
    assert token not in text and SECRET not in text and OTHER not in text


def test_a_validly_signed_but_oversized_token_is_rejected() -> None:
    assert verify_token(sign(claims(pad="x" * 100)), (SECRET,), NOW).user_id == USER
    assert reason(sign(claims(pad="x" * 3000))) == "malformed"
