"""Тесты репозиториев системы уведомлений — прямые обращения к БД."""

from __future__ import annotations

from datetime import time
from typing import ClassVar

import pytest

from apps.notifications.models import (
    NotificationChannel,
    NotificationChannelConfig,
    NotificationRecord,
    NotificationSchedule,
    NotificationStatus,
)
from apps.notifications.repositories import ChannelConfigRepository, NotificationRecordRepository, ScheduleRepository
from apps.users.models import User


@pytest.mark.django_db
class TestScheduleRepositoryGetPatient:
    """Тесты получения пациента из базы данных."""

    def test_returns_user_with_patient_role(self, patient: User) -> None:
        """Возвращает пользователя с ролью пациента по корректному ID."""
        result = ScheduleRepository().get_patient(patient.pk)
        assert result == patient

    def test_raises_for_non_patient_role(self, doctor: User) -> None:
        """Бросает DoesNotExist, если пользователь не является пациентом."""
        with pytest.raises(User.DoesNotExist):
            ScheduleRepository().get_patient(doctor.pk)

    def test_raises_for_nonexistent_id(self) -> None:
        """Бросает DoesNotExist для несуществующего ID."""
        with pytest.raises(User.DoesNotExist):
            ScheduleRepository().get_patient(999999)


@pytest.mark.django_db
class TestScheduleRepositoryGetForPatient:
    """Тесты получения расписаний для пациента."""

    def test_returns_schedules_of_given_patient(self, schedule: NotificationSchedule, patient: User) -> None:
        """Возвращает расписания, привязанные к указанному пациенту."""
        assert schedule in list(ScheduleRepository().get_for_patient(patient))

    def test_excludes_other_patient_schedules(self, schedule: NotificationSchedule, other_patient: User) -> None:
        """Не возвращает расписания другого пациента."""
        assert schedule not in list(ScheduleRepository().get_for_patient(other_patient))


@pytest.mark.django_db
class TestScheduleRepositoryFilterForUser:
    """Тесты фильтрации расписаний по роли пользователя."""

    def test_patient_sees_own_schedule_only(
        self, schedule: NotificationSchedule, patient: User, caregiver: User
    ) -> None:
        """Пациент видит только своё расписание, не расписание опекуна."""
        caregiver_schedule = NotificationSchedule.objects.create(
            recipient=caregiver,
            patient=patient,
            days_of_week=[0],
            times=[time(10, 0)],
        )
        repo = ScheduleRepository()
        result = list(repo.filter_for_user(repo.get_for_patient(patient), patient, patient))
        assert schedule in result
        assert caregiver_schedule not in result

    def test_caregiver_sees_own_and_patient_schedules(
        self, schedule: NotificationSchedule, patient: User, caregiver: User
    ) -> None:
        """Опекун видит своё расписание и расписание самого пациента."""
        caregiver_schedule = NotificationSchedule.objects.create(
            recipient=caregiver,
            patient=patient,
            days_of_week=[0],
            times=[time(10, 0)],
        )
        repo = ScheduleRepository()
        result = list(repo.filter_for_user(repo.get_for_patient(patient), caregiver, patient))
        assert schedule in result
        assert caregiver_schedule in result

    def test_doctor_sees_all_schedules(
        self, schedule: NotificationSchedule, patient: User, caregiver: User, doctor: User
    ) -> None:
        """Доктор видит все расписания пациента, включая расписания опекунов."""
        caregiver_schedule = NotificationSchedule.objects.create(
            recipient=caregiver,
            patient=patient,
            days_of_week=[0],
            times=[time(10, 0)],
        )
        repo = ScheduleRepository()
        result = list(repo.filter_for_user(repo.get_for_patient(patient), doctor, patient))
        assert schedule in result
        assert caregiver_schedule in result


@pytest.mark.django_db
class TestScheduleRepositoryGetById:
    """Тесты получения расписания по ID."""

    def test_returns_schedule_by_id(self, schedule: NotificationSchedule) -> None:
        """Возвращает расписание по существующему ID."""
        result = ScheduleRepository().get_by_id(schedule.pk)
        assert result.pk == schedule.pk

    def test_raises_for_nonexistent_id(self) -> None:
        """Бросает DoesNotExist для несуществующего ID."""
        with pytest.raises(NotificationSchedule.DoesNotExist):
            ScheduleRepository().get_by_id(999999)


@pytest.mark.django_db
class TestScheduleRepositoryUpsert:
    """Тесты создания и обновления расписания через upsert."""

    def test_creates_new_schedule(self, patient: User) -> None:
        """Создаёт новое расписание, если запись для пары получатель-пациент не существует."""
        data = {"days_of_week": [0, 1], "times": [time(8, 0)], "is_enabled": True}
        result, created = ScheduleRepository().upsert(patient, patient, data)
        assert created is True
        assert result.recipient == patient
        assert result.days_of_week == [0, 1]

    def test_updates_existing_schedule(self, schedule: NotificationSchedule, patient: User) -> None:
        """Обновляет существующее расписание без создания дубликата."""
        data = {"days_of_week": [6], "times": [time(12, 0)], "is_enabled": False}
        result, created = ScheduleRepository().upsert(patient, patient, data)
        assert created is False
        assert result.pk == schedule.pk
        assert result.days_of_week == [6]
        assert result.is_enabled is False


@pytest.mark.django_db
class TestScheduleRepositorySave:
    """Тесты сохранения изменений расписания."""

    def test_persists_field_change(self, schedule: NotificationSchedule) -> None:
        """Изменение поля сохраняется в БД и видно при повторном чтении."""
        schedule.is_enabled = False
        ScheduleRepository().save(schedule)
        assert NotificationSchedule.objects.get(pk=schedule.pk).is_enabled is False


@pytest.mark.django_db
class TestScheduleRepositoryAccessChecks:
    """Тесты проверки связей опекун/доктор-пациент."""

    def test_has_caregiver_access_true_when_linked(
        self, caregiver: User, patient: User, caregiver_patient: object
    ) -> None:
        """Возвращает True для опекуна, привязанного к пациенту."""
        assert ScheduleRepository().has_caregiver_access(caregiver, patient.pk) is True

    def test_has_caregiver_access_false_when_not_linked(self, caregiver: User, patient: User) -> None:
        """Возвращает False для опекуна без связи с пациентом."""
        assert ScheduleRepository().has_caregiver_access(caregiver, patient.pk) is False

    def test_has_doctor_access_true_when_linked(self, doctor: User, patient: User, doctor_patient: object) -> None:
        """Возвращает True для доктора, привязанного к пациенту."""
        assert ScheduleRepository().has_doctor_access(doctor, patient.pk) is True

    def test_has_doctor_access_false_when_not_linked(self, doctor: User, patient: User) -> None:
        """Возвращает False для доктора без связи с пациентом."""
        assert ScheduleRepository().has_doctor_access(doctor, patient.pk) is False


@pytest.mark.django_db
class TestChannelConfigRepository:
    """Тесты репозитория конфигурации каналов уведомлений."""

    _SUB: ClassVar[dict] = {
        "endpoint": "https://push.example.com/sub123",
        "keys": {"p256dh": "key1", "auth": "auth1"},
    }

    def test_upsert_creates_new_subscription(self, patient: User) -> None:
        """Создаёт новую запись конфигурации при отсутствии существующей."""
        ChannelConfigRepository().upsert_push_subscription(patient, self._SUB)
        cfg = NotificationChannelConfig.objects.get(user=patient, channel=NotificationChannel.WEB_PUSH)
        assert cfg.is_active is True
        assert cfg.config == self._SUB

    def test_upsert_updates_existing_subscription(self, patient: User) -> None:
        """Обновляет endpoint существующей подписки без создания дубликата."""
        ChannelConfigRepository().upsert_push_subscription(patient, self._SUB)
        new_sub = {**self._SUB, "endpoint": "https://push.example.com/new"}
        ChannelConfigRepository().upsert_push_subscription(patient, new_sub)
        assert NotificationChannelConfig.objects.filter(user=patient, channel=NotificationChannel.WEB_PUSH).count() == 1
        assert (
            NotificationChannelConfig.objects.get(user=patient, channel=NotificationChannel.WEB_PUSH).config["endpoint"]
            == "https://push.example.com/new"
        )

    def test_upsert_reactivates_inactive_subscription(self, patient: User) -> None:
        """Повторная подписка реактивирует ранее деактивированную запись."""
        NotificationChannelConfig.objects.create(
            user=patient,
            channel=NotificationChannel.WEB_PUSH,
            config=self._SUB,
            is_active=False,
        )
        ChannelConfigRepository().upsert_push_subscription(patient, self._SUB)
        assert (
            NotificationChannelConfig.objects.get(user=patient, channel=NotificationChannel.WEB_PUSH).is_active is True
        )

    def test_deactivate_sets_is_active_false(self, patient: User) -> None:
        """Деактивация устанавливает is_active=False без удаления записи."""
        ChannelConfigRepository().upsert_push_subscription(patient, self._SUB)
        ChannelConfigRepository().deactivate_push_subscription(patient)
        assert (
            NotificationChannelConfig.objects.get(user=patient, channel=NotificationChannel.WEB_PUSH).is_active is False
        )

    def test_deactivate_is_noop_when_no_subscription(self, patient: User) -> None:
        """Деактивация при отсутствии подписки не вызывает исключений."""
        ChannelConfigRepository().deactivate_push_subscription(patient)


@pytest.mark.django_db
class TestChannelConfigRepositoryInApp:
    """Тесты репозитория для in-app канала уведомлений."""

    def test_is_in_app_active_true_when_no_config(self, patient: User) -> None:
        """Возвращает True, если конфигурация канала отсутствует (opt-out: активен по умолчанию)."""
        assert ChannelConfigRepository().is_in_app_active(patient) is True

    def test_is_in_app_active_true_when_config_is_active(self, patient: User) -> None:
        """Возвращает True, если конфигурация существует и is_active=True."""
        NotificationChannelConfig.objects.create(
            user=patient, channel=NotificationChannel.IN_APP, config={}, is_active=True
        )
        assert ChannelConfigRepository().is_in_app_active(patient) is True

    def test_is_in_app_active_false_when_config_is_disabled(self, patient: User) -> None:
        """Возвращает False, если конфигурация существует и is_active=False."""
        NotificationChannelConfig.objects.create(
            user=patient, channel=NotificationChannel.IN_APP, config={}, is_active=False
        )
        assert ChannelConfigRepository().is_in_app_active(patient) is False

    def test_enable_in_app_creates_active_config(self, patient: User) -> None:
        """Создаёт конфигурацию с is_active=True при первом включении."""
        ChannelConfigRepository().enable_in_app(patient)
        cfg = NotificationChannelConfig.objects.get(user=patient, channel=NotificationChannel.IN_APP)
        assert cfg.is_active is True

    def test_enable_in_app_reactivates_disabled_config(self, patient: User) -> None:
        """Повторное включение реактивирует ранее отключённый канал."""
        NotificationChannelConfig.objects.create(
            user=patient, channel=NotificationChannel.IN_APP, config={}, is_active=False
        )
        ChannelConfigRepository().enable_in_app(patient)
        assert NotificationChannelConfig.objects.get(user=patient, channel=NotificationChannel.IN_APP).is_active is True

    def test_disable_in_app_creates_disabled_config(self, patient: User) -> None:
        """Создаёт конфигурацию с is_active=False, если записи не было."""
        ChannelConfigRepository().disable_in_app(patient)
        cfg = NotificationChannelConfig.objects.get(user=patient, channel=NotificationChannel.IN_APP)
        assert cfg.is_active is False

    def test_disable_in_app_deactivates_active_config(self, patient: User) -> None:
        """Отключает уже существующий активный канал."""
        NotificationChannelConfig.objects.create(
            user=patient, channel=NotificationChannel.IN_APP, config={}, is_active=True
        )
        ChannelConfigRepository().disable_in_app(patient)
        cfg = NotificationChannelConfig.objects.get(user=patient, channel=NotificationChannel.IN_APP)
        assert cfg.is_active is False

    def test_enable_and_disable_do_not_create_duplicates(self, patient: User) -> None:
        """Многократные вызовы enable/disable не создают дублирующих записей."""
        ChannelConfigRepository().enable_in_app(patient)
        ChannelConfigRepository().disable_in_app(patient)
        ChannelConfigRepository().enable_in_app(patient)
        assert NotificationChannelConfig.objects.filter(user=patient, channel=NotificationChannel.IN_APP).count() == 1


@pytest.mark.django_db
class TestNotificationRecordRepositoryInApp:
    """Тесты репозитория in-app записей уведомлений."""

    def _make_record(
        self,
        schedule: NotificationSchedule,
        *,
        is_read: bool = False,
    ) -> NotificationRecord:
        """Создаёт in-app запись уведомления напрямую через ORM для подготовки теста."""
        return NotificationRecord.objects.create(
            schedule=schedule,
            recipient=schedule.recipient,
            patient=schedule.patient,
            channel=NotificationChannel.IN_APP,
            channel_target=str(schedule.recipient.pk),
            status=NotificationStatus.SENT,
            is_read=is_read,
            metadata={"title": "Тест", "body": "Тестовое тело"},
        )

    def test_create_in_app_record_saves_title_and_body_in_metadata(self, schedule: NotificationSchedule) -> None:
        """Созданная запись содержит переданные title и body в поле metadata."""
        record = NotificationRecordRepository().create_in_app_record(schedule, "Заголовок", "Текст")
        assert record.metadata["title"] == "Заголовок"
        assert record.metadata["body"] == "Текст"
        assert record.is_read is False
        assert record.channel == NotificationChannel.IN_APP

    def test_create_in_app_record_persists_to_db(self, schedule: NotificationSchedule) -> None:
        """Созданная запись сохраняется в БД и доступна при повторном чтении."""
        record = NotificationRecordRepository().create_in_app_record(schedule, "Заголовок", "Текст")
        assert NotificationRecord.objects.filter(pk=record.pk).exists()

    def test_get_in_app_for_user_returns_own_records(self, schedule: NotificationSchedule, patient: User) -> None:
        """Возвращает записи, принадлежащие указанному пользователю."""
        record = self._make_record(schedule)
        result = list(NotificationRecordRepository().get_in_app_for_user(patient.pk))
        assert record in result

    def test_get_in_app_for_user_excludes_other_user_records(
        self, schedule: NotificationSchedule, other_patient: User
    ) -> None:
        """Не возвращает записи другого пользователя."""
        self._make_record(schedule)
        result = list(NotificationRecordRepository().get_in_app_for_user(other_patient.pk))
        assert result == []

    def test_get_in_app_for_user_ordered_newest_first(self, schedule: NotificationSchedule, patient: User) -> None:
        """Возвращает записи в порядке убывания sent_at."""
        first = self._make_record(schedule)
        second = self._make_record(schedule)
        result = list(NotificationRecordRepository().get_in_app_for_user(patient.pk))
        assert result[0].pk == second.pk
        assert result[1].pk == first.pk

    def test_get_in_app_total_count(self, schedule: NotificationSchedule, patient: User) -> None:
        """Возвращает общее количество in-app записей пользователя."""
        self._make_record(schedule)
        self._make_record(schedule, is_read=True)
        assert NotificationRecordRepository().get_in_app_total_count(patient.pk) == 2

    def test_get_in_app_unread_count_counts_only_unread(self, schedule: NotificationSchedule, patient: User) -> None:
        """Возвращает только количество непрочитанных записей."""
        self._make_record(schedule, is_read=False)
        self._make_record(schedule, is_read=True)
        assert NotificationRecordRepository().get_in_app_unread_count(patient.pk) == 1

    def test_mark_in_app_read_returns_true_and_sets_is_read(
        self, schedule: NotificationSchedule, patient: User
    ) -> None:
        """Успешная пометка возвращает True и сохраняет is_read=True в БД."""
        record = self._make_record(schedule, is_read=False)
        result = NotificationRecordRepository().mark_in_app_read(record.pk, patient.pk)
        assert result is True
        assert NotificationRecord.objects.get(pk=record.pk).is_read is True
        assert NotificationRecord.objects.get(pk=record.pk).status == NotificationStatus.OPENED

    def test_mark_in_app_read_returns_false_for_other_user(
        self, schedule: NotificationSchedule, other_patient: User
    ) -> None:
        """Пометка чужой записи возвращает False и не изменяет запись."""
        record = self._make_record(schedule, is_read=False)
        result = NotificationRecordRepository().mark_in_app_read(record.pk, other_patient.pk)
        assert result is False
        assert NotificationRecord.objects.get(pk=record.pk).is_read is False

    def test_mark_all_in_app_read_marks_only_unread(self, schedule: NotificationSchedule, patient: User) -> None:
        """mark_all_in_app_read переводит в прочитанные только непрочитанные записи пользователя."""
        unread = self._make_record(schedule, is_read=False)
        already_read = self._make_record(schedule, is_read=True)
        NotificationRecordRepository().mark_all_in_app_read(patient.pk)
        assert NotificationRecord.objects.get(pk=unread.pk).is_read is True
        assert NotificationRecord.objects.get(pk=already_read.pk).status == NotificationStatus.SENT

    def test_mark_all_in_app_read_does_not_affect_other_users(
        self, schedule: NotificationSchedule, patient: User, other_patient: User
    ) -> None:
        """mark_all_in_app_read не трогает записи других пользователей."""
        own_record = self._make_record(schedule, is_read=False)
        # Запись другого пользователя создаётся через ORM напрямую
        other_schedule = NotificationSchedule.objects.create(
            recipient=other_patient, patient=schedule.patient, days_of_week=[0], times=[]
        )
        other_record = self._make_record(other_schedule, is_read=False)
        NotificationRecordRepository().mark_all_in_app_read(patient.pk)
        assert NotificationRecord.objects.get(pk=own_record.pk).is_read is True
        assert NotificationRecord.objects.get(pk=other_record.pk).is_read is False
