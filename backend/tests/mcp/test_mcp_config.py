"""SPEC-W-011 hito 3 · Configuración del servidor MCP (D-04): qué da `get_mcp_config` según el entorno."""

from typing import Any

import pytest

from cuadre.config import Settings
from cuadre.mcp.config import get_mcp_config
from cuadre.mcp.errors import McpConfigurationError

GOOD = "g" * 32
URL = "https://api.cuadre.test/mcp"


def settings(**env: Any) -> Settings:
    base = {
        "supabase_url": "http://localhost:54321",
        "database_url": "postgresql://x@localhost/db",
        "app_env": "production",
    }
    return Settings(_env_file=None, **{**base, **env})  # type: ignore[call-arg]


def test_without_a_public_url_there_is_no_mcp_whatever_the_secret() -> None:
    assert get_mcp_config(settings()) is None
    assert get_mcp_config(settings(mcp_token_secret=GOOD)) is None
    assert get_mcp_config(settings(mcp_token_secret="corto")) is None


def test_blank_values_mean_absent() -> None:
    assert get_mcp_config(settings(mcp_public_url="  ", mcp_token_secret="", mcp_token_secret_previous="")) is None


def test_with_a_url_and_a_secret_of_32_bytes_it_works_and_hides_the_secrets() -> None:
    config = get_mcp_config(settings(mcp_public_url=URL, mcp_token_secret=GOOD))
    assert config is not None
    assert (config.public_url, config.secrets) == (URL, (GOOD,))
    assert GOOD not in repr(config)


def test_the_previous_secret_joins_the_list_after_the_current_one() -> None:
    previous = "p" * 40
    config = get_mcp_config(settings(mcp_public_url=URL, mcp_token_secret=GOOD, mcp_token_secret_previous=previous))
    assert config is not None and config.secrets == (GOOD, previous)
    assert previous not in repr(config)


@pytest.mark.parametrize("secret", [None, "", "x" * 31, "<random-32-bytes>"])
def test_with_a_url_a_missing_or_short_secret_stops_the_app(secret: str | None) -> None:
    with pytest.raises(McpConfigurationError, match="MCP_TOKEN_SECRET"):
        get_mcp_config(settings(mcp_public_url=URL, mcp_token_secret=secret))


def test_the_length_is_counted_in_bytes_not_characters() -> None:
    assert get_mcp_config(settings(mcp_public_url=URL, mcp_token_secret="é" * 16)) is not None  # 32 bytes
    with pytest.raises(McpConfigurationError):
        get_mcp_config(settings(mcp_public_url=URL, mcp_token_secret="é" * 15))  # 30 bytes


def test_a_short_previous_secret_stops_the_app() -> None:
    with pytest.raises(McpConfigurationError, match="MCP_TOKEN_SECRET_PREVIOUS"):
        get_mcp_config(settings(mcp_public_url=URL, mcp_token_secret=GOOD, mcp_token_secret_previous="corto"))


@pytest.mark.parametrize(
    "url",
    [
        "http://api.cuadre.test/mcp",
        "ftp://api.cuadre.test/mcp",
        "api.cuadre.test/mcp",
        "https://user:pass@api.cuadre.test/mcp",
        "https://api.cuadre.test/mcp?x=1",
        "https://api.cuadre.test/mcp#f",
        "https://api.cuadre.test/",
        "https://api.cuadre.test",
        "https://api.cuadre.test/otra",
        "https://api.cuadre.test:abc/mcp",
        "https:///mcp",
    ],
)
def test_a_bad_url_stops_the_app_and_never_echoes_it(url: str) -> None:
    with pytest.raises(McpConfigurationError, match="MCP_PUBLIC_URL") as caught:
        get_mcp_config(settings(mcp_public_url=url, mcp_token_secret=GOOD))
    assert "pass" not in str(caught.value)


def test_plain_http_is_only_allowed_locally_and_the_url_is_normalised() -> None:
    config = get_mcp_config(
        settings(app_env="local", mcp_public_url="http://localhost:8000/mcp/", mcp_token_secret=GOOD)
    )
    assert config is not None and config.public_url == "http://localhost:8000/mcp"
    for env in ("staging", "production"):
        with pytest.raises(McpConfigurationError, match="https"):
            get_mcp_config(settings(app_env=env, mcp_public_url="http://localhost:8000/mcp", mcp_token_secret=GOOD))


def test_a_prefixed_path_is_accepted_when_it_ends_in_mcp() -> None:
    config = get_mcp_config(settings(mcp_public_url="https://cuadre.test/api/mcp", mcp_token_secret=GOOD))
    assert config is not None and config.public_url == "https://cuadre.test/api/mcp"


# --- La API --------------------------------------------------------------------------------------------------------------------


def test_the_app_keeps_the_mcp_config_in_its_state_and_does_not_start_with_a_bad_one() -> None:
    from cuadre.main import create_app
    from tests.agents.support import make_settings

    assert create_app(make_settings()).state.mcp_config is None
    app = create_app(make_settings(mcp_public_url="http://localhost:8000/mcp", mcp_token_secret=GOOD))
    assert app.state.mcp_config is not None and app.state.mcp_config.secrets == (GOOD,)
    with pytest.raises(McpConfigurationError):
        create_app(make_settings(mcp_public_url="http://localhost:8000/mcp", mcp_token_secret="corto"))
