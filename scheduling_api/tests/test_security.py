def test_missing_api_key_is_rejected(client):
    r = client.post(
        "/appointments",
        json={"exams": ["Hemograma"], "exam_codes": ["HEM001"]},
    )
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid or missing API key."


def test_wrong_api_key_is_rejected(client):
    r = client.post(
        "/appointments",
        json={"exams": ["Hemograma"], "exam_codes": ["HEM001"]},
        headers={"X-API-Key": "not-the-key"},
    )
    assert r.status_code == 401


def test_list_without_key_is_rejected(client):
    r = client.get("/appointments")
    assert r.status_code == 401
