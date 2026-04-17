import asyncio

from app.persistence import NoOpDeadLetterRepository
from app.services.enrichment import ProfileEnrichmentService


def test_routes_af_initials_to_clinical_research():
    service = ProfileEnrichmentService(NoOpDeadLetterRepository())

    result = asyncio.run(
        service.enrich(
            [
                {
                    "first_name": "Alice",
                    "last_name": "Brown",
                    "email": "alice@example.com",
                }
            ]
        )
    )

    record = result.records[0]
    assert record.career_track == "clinical_research"
    assert record.occupation == "Doctor"
    assert record.specialty_code == (len("Brown") * 7) % 10


def test_routes_gz_initials_to_advanced_analytics():
    service = ProfileEnrichmentService(NoOpDeadLetterRepository())

    result = asyncio.run(
        service.enrich(
            [
                {
                    "first_name": "Grace",
                    "last_name": "Hopper",
                    "email": "grace@example.com",
                }
            ]
        )
    )

    record = result.records[0]
    assert record.career_track == "advanced_analytics"
    assert record.occupation == "Scientist"
    assert record.uuid is not None
    assert record.specialty_code is None


def test_routes_non_alphabetic_names_to_manual_review():
    service = ProfileEnrichmentService(NoOpDeadLetterRepository())

    result = asyncio.run(
        service.enrich(
            [
                {
                    "first_name": "An4",
                    "last_name": "Jones",
                    "email": "an4@example.com",
                }
            ]
        )
    )

    record = result.records[0]
    assert record.career_track == "manual_review"
    assert record.status == "pending_review"
    assert record.occupation == "Unknown"


def test_invalid_email_goes_to_dead_letter_without_stopping_batch():
    service = ProfileEnrichmentService(NoOpDeadLetterRepository())

    result = asyncio.run(
        service.enrich(
            [
                {
                    "first_name": "Alice",
                    "last_name": "Brown",
                    "email": "alice@example.com",
                },
                {
                    "first_name": "Bob",
                    "last_name": "Smith",
                    "email": "not-an-email",
                },
            ]
        )
    )

    assert result.manifest.total_records == 2
    assert result.manifest.dead_letter_records == 1
    assert any(record.status == "dead_letter" for record in result.records)
    assert any(record.status == "processed" for record in result.records)
