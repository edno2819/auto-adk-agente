def test_health_is_public(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["service"]
    assert body["version"]


def test_health_sets_request_id_header(client):
    r = client.get("/health")
    assert "X-Request-ID" in r.headers
    assert "X-Response-Time-Ms" in r.headers
