"""Регрессии серверной валидации дневника и дат аналитики."""

from datetime import UTC, datetime

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.diagnoses.models import DiagnosisMetric, DiaryEntry, DiaryEntryValue, PatientDiagnosis
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.mark.usefixtures("patient_diagnosis")
@pytest.mark.parametrize("method", ["post", "patch"])
@pytest.mark.parametrize("number", [None, -1, 11])
def test_rejects_empty_or_out_of_bounds_values(
    patient_client: APIClient,
    patient: User,
    dm_number: DiagnosisMetric,
    method: str,
    number: float | None,
) -> None:
    """Отклоняет пустой набор и выход за обе границы при создании и изменении."""
    url = reverse("diary-entries-list")
    if method == "patch":
        entry = DiaryEntry.objects.create(patient=patient)
        DiaryEntryValue.objects.create(entry=entry, metric=dm_number.metric, value_number=7.1)
        url = reverse("diary-entries-detail", args=[entry.pk])
    values = [] if number is None else [{"metricId": dm_number.metric.pk, "valueNumber": number}]
    response = getattr(patient_client, method)(url, {"values": values}, format="json")
    assert response.status_code == 400
    if method == "patch":
        assert DiaryEntryValue.objects.get(entry=entry).value_number == pytest.approx(7.1)
    else:
        assert not DiaryEntry.objects.exists()


def test_required_values_and_partial_update(
    patient_client: APIClient,
    patient_diagnosis: PatientDiagnosis,
    dm_number: DiagnosisMetric,
    dm_boolean: DiagnosisMetric,
) -> None:
    """При создании требует глюкозу, при PATCH учитывает уже сохранённую метрику."""
    payload = {"values": [{"metricId": dm_boolean.metric.pk, "valueBoolean": False}]}
    url = reverse("diary-entries-list")
    assert patient_client.post(url, payload, format="json").status_code == 400
    created = patient_client.post(
        url,
        {"values": [{"metricId": dm_number.metric.pk, "valueNumber": 7.1}]},
        format="json",
    )
    assert created.status_code == 201
    detail = reverse("diary-entries-detail", args=[created.data["id"]])
    updated = patient_client.patch(detail, payload, format="json")
    assert updated.status_code == 200
    assert len(updated.data["values"]) == 2


def test_analytics_uses_measurement_day_in_moscow(
    patient_client: APIClient,
    patient: User,
    patient_diagnosis: PatientDiagnosis,
    dm_number: DiagnosisMetric,
) -> None:
    """Использует время замера для графика и сохраняет время создания для истории."""
    created = datetime(2026, 12, 21, 5, 11, tzinfo=UTC)
    measured = datetime(2026, 12, 20, 5, 11, tzinfo=UTC)
    entry = DiaryEntry.objects.create(patient=patient, author=patient, measured_at=measured)
    DiaryEntry.objects.filter(pk=entry.pk).update(created_at=created)
    DiaryEntryValue.objects.create(entry=entry, metric=dm_number.metric, value_number=7.1)

    fallback = DiaryEntry.objects.create(patient=patient, author=patient)
    DiaryEntry.objects.filter(pk=fallback.pk).update(created_at=datetime(2026, 12, 20, 22, tzinfo=UTC))
    DiaryEntryValue.objects.create(entry=fallback, metric=dm_number.metric, value_number=5.0)

    def points(day: str) -> list[dict]:
        """Возвращает точки за указанный московский день."""
        response = patient_client.get(
            reverse("diagnoses-analytics"),
            {
                "date_from": day,
                "date_to": day,
                "metric_ids": dm_number.metric.pk,
            },
        )
        assert response.status_code == 200
        return response.data["data_points"]

    assert points("2026-12-20") == [
        {"date": "2026-12-20T08:11:00+03:00", "metric_id": dm_number.metric.pk, "value": 7.1},
    ]
    assert points("2026-12-21") == [
        {"date": "2026-12-21T01:00:00+03:00", "metric_id": dm_number.metric.pk, "value": 5.0},
    ]
    history = patient_client.get(reverse("diary-entries-list"))
    dates = next(row for row in history.data if row["id"] == entry.pk)
    assert dates["created_at"] == "2026-12-21T08:11:00+03:00"
    assert dates["measured_at"] == "2026-12-20T08:11:00+03:00"
