"""Сервис бизнес-логики диагнозов и дневника пациентов."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.http import Http404
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.diagnoses.models import DiaryEntryValue
from apps.diagnoses.repositories import DiagnosisRepository
from apps.users.models import Role
from core.diary import FieldRule, diary_errors

if TYPE_CHECKING:
    import datetime

    from django.db.models import QuerySet

    from apps.diagnoses.models import DiaryEntry


class DiagnosisService:
    """Сервис для работы с диагнозами, полями дневника, записями дневника и аналитикой."""

    def __init__(self, repo: DiagnosisRepository | None = None) -> None:
        """Инициализирует сервис с переданным или дефолтным репозиторием.

        Args:
            repo: Репозиторий сервиса. При None используется стандартная реализация.

        """
        self._repo = repo or DiagnosisRepository()

    def list_diagnoses(self) -> QuerySet:
        """Возвращает все диагнозы системы.

        Returns:
            Все диагнозы системы.

        """
        return self._repo.list_diagnoses()

    # ------------------------------------------------------------------
    # Вспомогательные методы разрешения пациента по роли
    # ------------------------------------------------------------------

    def _resolve_diary_patient(self, user: Any, patient_id_raw: str | None) -> Any:
        """Определяет пациента для операций с дневником; доктор обязан передать patient_id."""
        if user.role == Role.PATIENT:
            return user
        if user.role == Role.CAREGIVER:
            return self._resolve_patient_with_caregiver_check(user, patient_id_raw)
        if user.role == Role.DOCTOR:
            patient_id = self._parse_patient_id(patient_id_raw)
            if not self._repo.has_doctor_access(user, patient_id):
                raise PermissionDenied
            return self._repo.get_patient_by_id(patient_id)
        raise PermissionDenied

    def _resolve_analytics_patient(self, user: Any, patient_id: int | None) -> Any:
        """Определяет пациента для аналитики; доктор и опекун обязаны передать patient_id."""
        if user.role == Role.PATIENT:
            return user
        if patient_id is None:
            raise ValidationError({"patient_id": "patient_id is required"})
        if user.role == Role.CAREGIVER:
            if not self._repo.has_caregiver_access(user, patient_id):
                raise PermissionDenied
            return self._repo.get_patient_by_id(patient_id)
        if user.role == Role.DOCTOR:
            if not self._repo.has_doctor_access(user, patient_id):
                raise PermissionDenied
            return self._repo.get_patient_by_id(patient_id)
        raise PermissionDenied

    def _resolve_patient_with_caregiver_check(self, caregiver: Any, patient_id_raw: str | None) -> Any:
        """Парсит patient_id и проверяет доступ опекуна к пациенту."""
        patient_id = self._parse_patient_id(patient_id_raw)
        if not self._repo.has_caregiver_access(caregiver, patient_id):
            raise PermissionDenied
        return self._repo.get_patient_by_id(patient_id)

    @staticmethod
    def _parse_patient_id(patient_id_raw: str | None) -> int:
        """Проверяет наличие и формат patient_id; бросает ValidationError при ошибке."""
        if not patient_id_raw:
            raise ValidationError({"patient_id": "patient_id is required"})
        try:
            return int(patient_id_raw)
        except ValueError:
            raise ValidationError({"patient_id": "patient_id must be an integer"}) from None

    # ------------------------------------------------------------------
    # Поля дневника
    # ------------------------------------------------------------------

    def get_diary_fields(self, user: Any, patient_id_raw: str | None) -> QuerySet:
        """Возвращает метрики дневника для пациента, подопечного опекуна или пациента врача.

        Args:
            user: Пользователь, от имени которого выполняется операция.
            patient_id_raw: Идентификатор пациента из строки запроса, если он задан.

        Returns:
            Метрики дневника для пациента, подопечного опекуна или пациента врача.

        """
        patient = self._resolve_diary_patient(user, patient_id_raw)
        return self._repo.get_diary_fields(patient)

    # ------------------------------------------------------------------
    # Записи дневника
    # ------------------------------------------------------------------

    def list_diary_entries(self, user: Any, patient_id_raw: str | None) -> QuerySet:
        """Возвращает все записи дневника пациента в обратном хронологическом порядке.

        Args:
            user: Пользователь, от имени которого выполняется операция.
            patient_id_raw: Идентификатор пациента из строки запроса, если он задан.

        Returns:
            Все записи дневника пациента в обратном хронологическом порядке.

        """
        patient = self._resolve_diary_patient(user, patient_id_raw)
        return self._repo.get_diary_entries(patient)

    def create_diary_entry(self, user: Any, patient_id_raw: str | None, data: dict) -> Any:
        """Создаёт новую запись дневника с переданным набором значений метрик.

        Args:
            user: Пользователь, от имени которого выполняется операция.
            patient_id_raw: Идентификатор пациента из строки запроса, если он задан.
            data: Проверенные поля записи, включая значения метрик и время замера.

        Returns:
            Созданная запись дневника с автором и значениями.

        """
        patient = self._resolve_diary_patient(user, patient_id_raw)
        self._validate_values(patient, data["values"])
        entry = self._repo.create_diary_entry(patient, author=user)
        if "measured_at" in data:
            entry.measured_at = data["measured_at"]
            entry.save(update_fields=["measured_at"])
        self._repo.bulk_create_values(entry, data["values"])
        return self._repo.get_entry_with_values(entry.pk)

    def update_diary_entry(self, user: Any, patient_id_raw: str | None, entry_pk: int, data: dict) -> Any:
        """Обновляет значения метрик в существующей записи дневника через upsert.

        Args:
            user: Пользователь, от имени которого выполняется операция.
            patient_id_raw: Идентификатор пациента из строки запроса, если он задан.
            entry_pk: Первичный ключ записи дневника.
            data: Проверенные поля для частичного обновления записи.

        Returns:
            Изменённая запись дневника с автором и значениями.

        """
        patient = self._resolve_diary_patient(user, patient_id_raw)
        entry = self._repo.get_entry_for_patient(entry_pk, patient, for_update=True)
        stored = {value["metric_id"]: value for value in self._repo.get_entry_values(entry)}
        self._validate_values(patient, data["values"], stored)
        if "measured_at" in data:
            entry.measured_at = data["measured_at"]
            entry.save(update_fields=["measured_at"])
        for v in data["values"]:
            self._repo.upsert_entry_value(
                entry,
                v["metric_id"],
                {
                    "value_number": v.get("value_number"),
                    "value_text": v.get("value_text", ""),
                    "value_boolean": v.get("value_boolean"),
                },
            )
        return self._repo.get_entry_with_values(entry.pk)

    def _validate_values(self, patient: Any, values: list[dict], stored: dict[int, dict] | None = None) -> None:
        """Применяет те же ограничения метрик, что используются в форме дневника."""
        fields = self._repo.get_diary_fields(patient).values_list("pk", "type", "is_required", "min_value", "max_value")
        rules = {
            metric_id: FieldRule(kind, required, minimum, maximum)
            for metric_id, kind, required, minimum, maximum in fields
        }
        if errors := diary_errors(rules, values, stored or {}):
            raise ValidationError({"values": errors})

    def get_glucose_observation(
        self,
        user: Any,
        patient_id_raw: str | None,
        entry_pk: int,
    ) -> dict[str, Any]:
        """Экспортирует числовую метрику BG из доступной записи в FHIR Observation.

        Args:
            user: Пользователь, от имени которого выполняется операция.
            patient_id_raw: Идентификатор пациента из строки запроса, если он задан.
            entry_pk: Первичный ключ записи дневника.

        Returns:
            Словарь полей ресурса FHIR Observation.

        Raises:
            Http404: Запрошенный объект недоступен или отсутствует.

        """
        patient = self._resolve_diary_patient(user, patient_id_raw)
        entry: DiaryEntry = self._repo.get_entry_for_patient(entry_pk, patient)
        value = DiaryEntryValue.objects.filter(entry=entry, metric__code="BG", value_number__isnull=False).first()
        if value is None:
            raise Http404
        observation = {
            "resourceType": "Observation",
            "status": "final",
            "code": {"coding": [{"system": "http://loinc.org", "code": "15074-8"}], "text": "Глюкоза крови"},
            "subject": {"identifier": {"system": "urn:remote-patient-monitoring:patient", "value": str(patient.pk)}},
            "valueQuantity": {"value": value.value_number, "system": "http://unitsofmeasure.org", "code": "mmol/L"},
        }
        if entry.measured_at is not None:
            observation["effectiveDateTime"] = entry.measured_at.isoformat()
        return observation

    def delete_diary_entry(self, user: Any, patient_id_raw: str | None, entry_pk: int) -> None:
        """Удаляет запись дневника, проверяя принадлежность пациенту.

        Args:
            user: Пользователь, от имени которого выполняется операция.
            patient_id_raw: Идентификатор пациента из строки запроса, если он задан.
            entry_pk: Первичный ключ записи дневника.

        """
        patient = self._resolve_diary_patient(user, patient_id_raw)
        entry = self._repo.get_entry_for_patient(entry_pk, patient)
        self._repo.delete_entry(entry)

    # ------------------------------------------------------------------
    # Аналитика
    # ------------------------------------------------------------------

    def get_analytics(
        self,
        user: Any,
        patient_id: int | None,
        date_from: datetime.date,
        date_to: datetime.date,
        metric_ids: list[int],
    ) -> tuple[Any, Any]:
        """Возвращает доступные метрики и точки данных пациента за указанный период.

        Args:
            user: Пользователь, от имени которого выполняется операция.
            patient_id: Идентификатор пациента.
            date_from: Начальная дата периода включительно.
            date_to: Конечная дата периода включительно.
            metric_ids: Идентификаторы метрик для выборки.

        Returns:
            Доступные метрики и точки данных пациента за указанный период.

        """
        patient = self._resolve_analytics_patient(user, patient_id)
        available_metrics = self._repo.get_analytics_metrics(patient)
        data_points = (
            self._repo.get_analytics_data_points(patient, date_from, date_to, metric_ids) if metric_ids else []
        )
        return available_metrics, data_points
