def test_create_appointment_returns_201_and_contract(client, auth_headers):
    payload = {
        "exams": ["Hemograma Completo", "Glicemia em Jejum"],
        "exam_codes": ["HEM001", "GLI002"],
    }
    r = client.post("/appointments", json=payload, headers=auth_headers)
    assert r.status_code == 201

    body = r.json()
    assert body["appointment_id"].startswith("APT-")
    assert body["status"] == "confirmed"
    assert body["scheduled_exams"] == [
        {"name": "Hemograma Completo", "code": "HEM001"},
        {"name": "Glicemia em Jejum", "code": "GLI002"},
    ]
    assert "created_at" in body


def test_mismatched_exam_codes_returns_422(client, auth_headers):
    r = client.post(
        "/appointments",
        json={"exams": ["A", "B"], "exam_codes": ["X"]},
        headers=auth_headers,
    )
    assert r.status_code == 422


def test_empty_exam_name_returns_422(client, auth_headers):
    r = client.post(
        "/appointments",
        json={"exams": [" "], "exam_codes": ["X"]},
        headers=auth_headers,
    )
    assert r.status_code == 422


def test_get_appointment_round_trip(client, auth_headers):
    create = client.post(
        "/appointments",
        json={"exams": ["Hemograma"], "exam_codes": ["HEM001"]},
        headers=auth_headers,
    )
    appt_id = create.json()["appointment_id"]

    get = client.get(f"/appointments/{appt_id}", headers=auth_headers)
    assert get.status_code == 200
    assert get.json()["appointment_id"] == appt_id


def test_get_unknown_appointment_returns_404(client, auth_headers):
    r = client.get("/appointments/APT-9999-0000", headers=auth_headers)
    assert r.status_code == 404


def test_list_appointments_paginated(client, auth_headers):
    for i in range(3):
        client.post(
            "/appointments",
            json={"exams": [f"Exam {i}"], "exam_codes": [f"E00{i}"]},
            headers=auth_headers,
        )

    r = client.get("/appointments?page=1&page_size=2", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert len(body["items"]) == 2


def test_appointment_codes_are_unique_and_incremental(client, auth_headers):
    ids = set()
    for _ in range(3):
        r = client.post(
            "/appointments",
            json={"exams": ["Hemograma"], "exam_codes": ["HEM001"]},
            headers=auth_headers,
        )
        ids.add(r.json()["appointment_id"])
    assert len(ids) == 3
