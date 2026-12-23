"""Проверки доступа к экспорту измерений глюкозы."""

from datetime import UTC, datetime

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.diagnoses.models import DiaryEntry, DiaryEntryValue, Metric
from apps.users.models import User


@pytest.mark.django_db
def test_glucose_observation(auth_client: APIClient, user: User) -> None:
    """Возвращает значение BG и время замера из дневника владельца."""
    measured = datetime(2026, 12, 10, 8, 30, tzinfo=UTC)
    entry = DiaryEntry.objects.create(patient=user, author=user, measured_at=measured)
    glucose = Metric.objects.create(code="BG", name="Глюкоза", type="number", unit="ммоль/л")
    DiaryEntryValue.objects.create(entry=entry, metric=glucose, value_number=6.2)

    response = auth_client.get(reverse("diary-observation", args=[entry.pk]), HTTP_ACCEPT="application/fhir+json")

    assert response.status_code == 200
    assert response["Content-Type"] == "application/fhir+json"
    assert response.data["resourceType"] == "Observation"
    assert response.data["effectiveDateTime"] == measured.isoformat()
    assert {"system": "http://loinc.org", "code": "15074-8"} in response.data["code"]["coding"]
    quantity = response.data["valueQuantity"]
    assert quantity["value"] == pytest.approx(6.2)
    assert quantity["system"] == "http://unitsofmeasure.org"
    assert quantity["code"] == "mmol/L"
