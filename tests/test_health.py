from flask.testing import FlaskClient


def test_healthz_ok(client: FlaskClient) -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


def test_healthz_get_only(client: FlaskClient) -> None:
    assert client.post("/healthz").status_code == 405
