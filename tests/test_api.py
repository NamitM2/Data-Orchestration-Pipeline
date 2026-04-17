import csv
import io

from fastapi.testclient import TestClient

from app.main import app


def test_token_endpoint_returns_bearer_token():
    client = TestClient(app)
    response = client.post(
        "/token",
        json={"username": "admin", "password": "changeme"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["token_type"] == "bearer"
    assert payload["access_token"]


def test_processing_endpoint_requires_authentication():
    client = TestClient(app)
    response = client.post("/process/json-records", json=[])
    assert response.status_code == 401


def test_json_records_endpoint_processes_mixed_batch():
    with TestClient(app) as client:
        token_response = client.post(
            "/token",
            json={"username": "admin", "password": "changeme"},
        )
        headers = {"Authorization": f"Bearer {token_response.json()['access_token']}"}

        response = client.post(
            "/process/json-records",
            json=[
                {
                    "first_name": "Alice",
                    "last_name": "Brown",
                    "email": "alice@example.com",
                },
                {
                    "first_name": "J0hn",
                    "last_name": "Stone",
                    "email": "john@example.com",
                },
                {
                    "first_name": "Bob",
                    "last_name": "Smith",
                    "email": "not-an-email",
                },
            ],
            headers=headers,
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["manifest"] == {
        "total_records": 3,
        "processed_records": 2,
        "dead_letter_records": 1,
        "manual_review_records": 1,
    }
    statuses = {record["status"] for record in payload["records"]}
    assert statuses == {"processed", "pending_review", "dead_letter"}


def test_upload_csv_endpoint_streams_csv_output_with_manifest_headers():
    csv_content = "\n".join(
        [
            "first_name,last_name,email",
            "Alice,Brown,alice@example.com",
            "Grace,Hopper,grace@example.com",
            "An4,Jones,an4@example.com",
            "Bob,Smith,not-an-email",
        ]
    )

    with TestClient(app) as client:
        token_response = client.post(
            "/token",
            json={"username": "admin", "password": "changeme"},
        )
        headers = {"Authorization": f"Bearer {token_response.json()['access_token']}"}

        response = client.post(
            "/process/upload?output_format=csv",
            files={"file": ("profiles.csv", csv_content, "text/csv")},
            headers=headers,
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["x-manifest-total-records"] == "4"
    assert response.headers["x-manifest-processed-records"] == "3"
    assert response.headers["x-manifest-dead-letter-records"] == "1"
    assert response.headers["x-manifest-manual-review-records"] == "1"

    parsed = list(csv.DictReader(io.StringIO(response.text)))
    assert len(parsed) == 4
    assert any(row["occupation"] == "Doctor" for row in parsed)
    assert any(row["occupation"] == "Scientist" for row in parsed)
    assert any(row["status"] == "pending_review" for row in parsed)
    assert any(row["status"] == "dead_letter" for row in parsed)


def test_upload_json_endpoint_defaults_to_json_output():
    json_content = """
    [
      {"first_name": "Grace", "last_name": "Hopper", "email": "grace@example.com"}
    ]
    """

    with TestClient(app) as client:
        token_response = client.post(
            "/token",
            json={"username": "admin", "password": "changeme"},
        )
        headers = {"Authorization": f"Bearer {token_response.json()['access_token']}"}

        response = client.post(
            "/process/upload",
            files={"file": ("profiles.json", json_content, "application/json")},
            headers=headers,
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    assert payload["manifest"]["total_records"] == 1
    assert payload["records"][0]["career_track"] == "advanced_analytics"


def test_upload_rejects_unsupported_extensions():
    with TestClient(app) as client:
        token_response = client.post(
            "/token",
            json={"username": "admin", "password": "changeme"},
        )
        headers = {"Authorization": f"Bearer {token_response.json()['access_token']}"}

        response = client.post(
            "/process/upload",
            files={"file": ("profiles.txt", "plain text", "text/plain")},
            headers=headers,
        )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Unsupported file type. Upload a .csv or .json file."
    )
