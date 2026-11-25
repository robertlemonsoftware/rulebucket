import pytest

from app import create_app
from app.config import REQUIRED_VARS, ConfigError


def test_required_vars_match_env_example() -> None:
    assert set(REQUIRED_VARS) == {
        "PORTAL_URL",
        "SSO_CLIENT_ID",
        "SSO_CLIENT_SECRET",
        "SSO_REDIRECT_URI",
        "SECRET_KEY",
        "DATABASE_PATH",
    }


def test_valid_config_is_loaded(valid_env: dict[str, str]) -> None:
    app = create_app(valid_env)
    for name, value in valid_env.items():
        assert app.config[name] == value


def test_reads_process_environment_when_no_mapping_given(
    valid_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in valid_env.items():
        monkeypatch.setenv(name, value)
    app = create_app()
    assert app.config["SSO_CLIENT_ID"] == "testapp"


def test_extra_keys_pass_through(valid_env: dict[str, str]) -> None:
    app = create_app({**valid_env, "TESTING": True})
    assert app.config["TESTING"] is True


@pytest.mark.parametrize("missing", REQUIRED_VARS)
def test_missing_var_fails_fast_with_its_name(valid_env: dict[str, str], missing: str) -> None:
    del valid_env[missing]
    with pytest.raises(ConfigError, match=missing):
        create_app(valid_env)


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_value_counts_as_missing(valid_env: dict[str, str], blank: str) -> None:
    valid_env["SECRET_KEY"] = blank
    with pytest.raises(ConfigError, match="SECRET_KEY"):
        create_app(valid_env)


def test_all_missing_vars_reported_at_once(valid_env: dict[str, str]) -> None:
    del valid_env["PORTAL_URL"]
    del valid_env["DATABASE_PATH"]
    with pytest.raises(ConfigError) as exc:
        create_app(valid_env)
    msg = str(exc.value)
    assert "DATABASE_PATH, PORTAL_URL" in msg
    assert ".env.example" in msg


def test_error_message_never_contains_secret_values(valid_env: dict[str, str]) -> None:
    del valid_env["PORTAL_URL"]
    with pytest.raises(ConfigError) as exc:
        create_app(valid_env)
    msg = str(exc.value)
    assert valid_env["SECRET_KEY"] not in msg
    assert valid_env["SSO_CLIENT_SECRET"] not in msg


def test_empty_environment_fails() -> None:
    with pytest.raises(ConfigError):
        create_app()
