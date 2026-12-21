"""Юнит-тесты сервисов системы уведомлений — репозитории замещены моками."""

from __future__ import annotations

from datetime import time
from unittest.mock import MagicMock, patch

import pytest
from django.core.exceptions import ObjectDoesNotExist
from django.http import Http404
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.notifications.services import (
    InAppSubscriptionService,
    NotificationDispatchService,
    PushSubscriptionService,
    ScheduleService,
    VkSubscriptionService,
)
from apps.users.models import Role


def _user(pk: int = 1, role: str = Role.PATIENT) -> MagicMock:
    """Возвращает мок пользователя с заданным pk и ролью."""
    return MagicMock(pk=pk, role=role)


def _schedule(recipient_id: int = 1, patient_id: int = 1) -> MagicMock:
    """Возвращает мок расписания с заданными recipient_id и patient_id."""
    return MagicMock(recipient_id=recipient_id, patient_id=patient_id)


def _data(**kwargs: object) -> dict:
    """Возвращает минимальный набор данных для создания расписания."""
    return {"patient_id": 1, "days_of_week": [0], "times": [time(9, 0)], "is_enabled": True, **kwargs}


class TestScheduleServiceListSchedules:
    """Тесты получения расписаний с проверкой прав доступа."""

    def test_raises_http404_when_patient_not_found(self) -> None:
        """Бросает Http404, если пациент с указанным ID не существует."""
        repo = MagicMock()
        repo.get_patient.side_effect = ObjectDoesNotExist
        with pytest.raises(Http404):
            ScheduleService(repo=repo).list_schedules(_user(), patient_id=999)

    def test_patient_denied_for_other_patient(self) -> None:
        """Пациент не может просматривать расписания другого пациента."""
        repo = MagicMock()
        repo.get_patient.return_value = _user(pk=2, role=Role.PATIENT)
        with pytest.raises(PermissionDenied):
            ScheduleService(repo=repo).list_schedules(_user(pk=1, role=Role.PATIENT), patient_id=2)

    def test_caregiver_denied_without_link(self) -> None:
        """Опекун без связи с пациентом получает PermissionDenied."""
        repo = MagicMock()
        repo.get_patient.return_value = _user(pk=2, role=Role.PATIENT)
        repo.has_caregiver_access.return_value = False
        with pytest.raises(PermissionDenied):
            ScheduleService(repo=repo).list_schedules(_user(pk=1, role=Role.CAREGIVER), patient_id=2)

    def test_doctor_denied_without_link(self) -> None:
        """Доктор без связи с пациентом получает PermissionDenied."""
        repo = MagicMock()
        repo.get_patient.return_value = _user(pk=2, role=Role.PATIENT)
        repo.has_doctor_access.return_value = False
        with pytest.raises(PermissionDenied):
            ScheduleService(repo=repo).list_schedules(_user(pk=1, role=Role.DOCTOR), patient_id=2)

    def test_returns_filter_for_user_result(self) -> None:
        """При наличии доступа возвращает результат filter_for_user из репозитория."""
        repo = MagicMock()
        patient = _user(pk=1, role=Role.PATIENT)
        repo.get_patient.return_value = patient
        expected = MagicMock()
        repo.filter_for_user.return_value = expected
        result = ScheduleService(repo=repo).list_schedules(patient, patient_id=1)
        assert result is expected


class TestScheduleServiceUpsert:
    """Тесты создания и обновления расписания."""

    def test_raises_http404_when_patient_not_found(self) -> None:
        """Бросает Http404, если пациент с указанным ID не существует."""
        repo = MagicMock()
        repo.get_patient.side_effect = ObjectDoesNotExist
        with pytest.raises(Http404):
            ScheduleService(repo=repo).upsert_schedule(_user(), _data())

    def test_raises_validation_error_when_doctor_omits_recipient_id(self) -> None:
        """Доктор без recipient_id получает ValidationError."""
        repo = MagicMock()
        repo.get_patient.return_value = _user(pk=2, role=Role.PATIENT)
        repo.has_doctor_access.return_value = True
        with pytest.raises(ValidationError):
            ScheduleService(repo=repo).upsert_schedule(_user(pk=1, role=Role.DOCTOR), _data(patient_id=2))

    def test_raises_validation_error_when_recipient_id_is_not_patient_or_self(self) -> None:
        """recipient_id, не совпадающий ни с пациентом, ни с самим пользователем, вызывает ValidationError."""
        repo = MagicMock()
        repo.get_patient.return_value = _user(pk=2, role=Role.PATIENT)
        repo.has_doctor_access.return_value = True
        with pytest.raises(ValidationError):
            ScheduleService(repo=repo).upsert_schedule(
                _user(pk=1, role=Role.DOCTOR), _data(patient_id=2, recipient_id=99)
            )

    def test_patient_cannot_set_other_as_recipient(self) -> None:
        """Пациент не может назначить другого получателя и получает PermissionDenied."""
        repo = MagicMock()
        patient = _user(pk=2, role=Role.PATIENT)
        repo.get_patient.return_value = patient
        with pytest.raises(PermissionDenied):
            ScheduleService(repo=repo).upsert_schedule(
                _user(pk=1, role=Role.PATIENT), _data(patient_id=2, recipient_id=2)
            )

    def test_caregiver_creates_own_schedule(self) -> None:
        """Опекун успешно создаёт расписание для себя; repo.upsert вызывается с опекуном как recipient."""
        repo = MagicMock()
        patient = _user(pk=2, role=Role.PATIENT)
        caregiver = _user(pk=1, role=Role.CAREGIVER)
        repo.get_patient.return_value = patient
        repo.has_caregiver_access.return_value = True
        repo.upsert.return_value = (MagicMock(), True)
        ScheduleService(repo=repo).upsert_schedule(caregiver, _data(patient_id=2))
        recipient_arg = repo.upsert.call_args.args[0]
        assert recipient_arg is caregiver

    def test_caregiver_creates_schedule_for_patient(self) -> None:
        """Опекун успешно создаёт расписание для пациента; repo.upsert вызывается с пациентом как recipient."""
        repo = MagicMock()
        patient = _user(pk=2, role=Role.PATIENT)
        caregiver = _user(pk=1, role=Role.CAREGIVER)
        repo.get_patient.return_value = patient
        repo.has_caregiver_access.return_value = True
        repo.upsert.return_value = (MagicMock(), True)
        ScheduleService(repo=repo).upsert_schedule(caregiver, _data(patient_id=2, recipient_id=2))
        recipient_arg = repo.upsert.call_args.args[0]
        assert recipient_arg is patient


class TestScheduleServicePatch:
    """Тесты частичного обновления расписания."""

    def test_raises_http404_when_schedule_not_found(self) -> None:
        """Бросает Http404, если расписание с указанным ID не существует."""
        repo = MagicMock()
        repo.get_by_id.side_effect = ObjectDoesNotExist
        with pytest.raises(Http404):
            ScheduleService(repo=repo).patch_schedule(_user(), schedule_id=999, data={})

    def test_raises_permission_denied_when_not_allowed(self) -> None:
        """Бросает PermissionDenied, если пациент не является владельцем расписания."""
        repo = MagicMock()
        repo.get_by_id.return_value = _schedule(recipient_id=2, patient_id=3)
        with pytest.raises(PermissionDenied):
            ScheduleService(repo=repo).patch_schedule(_user(pk=1, role=Role.PATIENT), schedule_id=1, data={})

    def test_applies_patch_data_and_saves(self) -> None:
        """Применяет переданные поля к объекту и вызывает repo.save."""
        repo = MagicMock()
        user = _user(pk=1, role=Role.PATIENT)
        schedule = _schedule(recipient_id=1, patient_id=1)
        repo.get_by_id.return_value = schedule
        ScheduleService(repo=repo).patch_schedule(user, schedule_id=1, data={"is_enabled": False})
        assert schedule.is_enabled is False
        repo.save.assert_called_once_with(schedule)


class TestInAppSubscriptionService:
    """Тесты сервиса управления in-app уведомлениями."""

    def test_get_status_delegates_to_repo(self) -> None:
        """get_status передаёт пользователя в репозиторий и возвращает его ответ."""
        repo = MagicMock()
        repo.is_in_app_active.return_value = True
        user = _user()
        result = InAppSubscriptionService(repo=repo).get_status(user)
        repo.is_in_app_active.assert_called_once_with(user)
        assert result is True

    def test_enable_delegates_to_repo(self) -> None:
        """Enable передаёт пользователя в репозиторий для активации канала."""
        repo = MagicMock()
        user = _user()
        InAppSubscriptionService(repo=repo).enable(user)
        repo.enable_in_app.assert_called_once_with(user)

    def test_disable_delegates_to_repo(self) -> None:
        """Disable передаёт пользователя в репозиторий для деактивации канала."""
        repo = MagicMock()
        user = _user()
        InAppSubscriptionService(repo=repo).disable(user)
        repo.disable_in_app.assert_called_once_with(user)

    def test_resolve_target_returns_requester_when_no_target_id(self) -> None:
        """resolve_target возвращает самого запрашивающего, если target_user_id не передан."""
        user = _user()
        result = InAppSubscriptionService(repo=MagicMock(), schedule_repo=MagicMock()).resolve_target(user, None)
        assert result is user

    def test_resolve_target_returns_requester_when_target_is_self(self) -> None:
        """resolve_target возвращает самого запрашивающего, если target_user_id совпадает с его pk."""
        user = _user(pk=5)
        result = InAppSubscriptionService(repo=MagicMock(), schedule_repo=MagicMock()).resolve_target(user, 5)
        assert result is user

    def test_resolve_target_raises_http404_when_patient_not_found(self) -> None:
        """resolve_target бросает Http404, если пациент с указанным ID не существует."""
        schedule_repo = MagicMock()
        schedule_repo.get_patient.side_effect = ObjectDoesNotExist
        with pytest.raises(Http404):
            InAppSubscriptionService(repo=MagicMock(), schedule_repo=schedule_repo).resolve_target(_user(pk=1), 999)

    def test_resolve_target_raises_permission_denied_without_access(self) -> None:
        """resolve_target бросает PermissionDenied, если запрашивающий не связан с пациентом."""
        schedule_repo = MagicMock()
        schedule_repo.get_patient.return_value = _user(pk=2)
        schedule_repo.has_caregiver_access.return_value = False
        schedule_repo.has_doctor_access.return_value = False
        with pytest.raises(PermissionDenied):
            InAppSubscriptionService(repo=MagicMock(), schedule_repo=schedule_repo).resolve_target(_user(pk=1), 2)

    def test_resolve_target_returns_patient_when_caregiver_has_access(self) -> None:
        """resolve_target возвращает пациента, если у опекуна есть доступ."""
        schedule_repo = MagicMock()
        patient = _user(pk=2)
        schedule_repo.get_patient.return_value = patient
        schedule_repo.has_caregiver_access.return_value = True
        result = InAppSubscriptionService(repo=MagicMock(), schedule_repo=schedule_repo).resolve_target(_user(pk=1), 2)
        assert result is patient

    def test_resolve_target_returns_patient_when_doctor_has_access(self) -> None:
        """resolve_target возвращает пациента, если у доктора есть доступ."""
        schedule_repo = MagicMock()
        patient = _user(pk=2)
        schedule_repo.get_patient.return_value = patient
        schedule_repo.has_caregiver_access.return_value = False
        schedule_repo.has_doctor_access.return_value = True
        result = InAppSubscriptionService(repo=MagicMock(), schedule_repo=schedule_repo).resolve_target(_user(pk=1), 2)
        assert result is patient


class TestPushSubscriptionService:
    """Тесты сервиса web push подписок."""

    def test_save_subscription_delegates_to_repo(self) -> None:
        """save_subscription передаёт пользователя и конфиг в репозиторий."""
        repo = MagicMock()
        user = _user()
        config = {"endpoint": "https://example.com", "keys": {}}
        PushSubscriptionService(repo=repo).save_subscription(user, config)
        repo.upsert_push_subscription.assert_called_once_with(user, config)

    def test_remove_subscription_delegates_to_repo(self) -> None:
        """remove_subscription передаёт пользователя в репозиторий для деактивации."""
        repo = MagicMock()
        user = _user()
        PushSubscriptionService(repo=repo).remove_subscription(user)
        repo.deactivate_push_subscription.assert_called_once_with(user)


class TestVkSubscriptionServiceResolveTarget:
    """Тесты разрешения целевого пользователя при управлении VK-подпиской."""

    def test_returns_requester_when_no_target_id(self) -> None:
        """resolve_target возвращает самого запрашивающего, если target_user_id не передан."""
        user = _user()
        result = VkSubscriptionService(repo=MagicMock(), schedule_repo=MagicMock()).resolve_target(user, None)
        assert result is user

    def test_returns_requester_when_target_is_self(self) -> None:
        """resolve_target возвращает самого запрашивающего, если target_user_id совпадает с его pk."""
        user = _user(pk=5)
        result = VkSubscriptionService(repo=MagicMock(), schedule_repo=MagicMock()).resolve_target(user, 5)
        assert result is user

    def test_raises_http404_when_patient_not_found(self) -> None:
        """resolve_target бросает Http404, если пациент с указанным ID не существует."""
        schedule_repo = MagicMock()
        schedule_repo.get_patient.side_effect = ObjectDoesNotExist
        with pytest.raises(Http404):
            VkSubscriptionService(repo=MagicMock(), schedule_repo=schedule_repo).resolve_target(_user(pk=1), 999)

    def test_raises_permission_denied_without_access(self) -> None:
        """resolve_target бросает PermissionDenied, если запрашивающий не связан с пациентом."""
        schedule_repo = MagicMock()
        schedule_repo.get_patient.return_value = _user(pk=2)
        schedule_repo.has_caregiver_access.return_value = False
        schedule_repo.has_doctor_access.return_value = False
        with pytest.raises(PermissionDenied):
            VkSubscriptionService(repo=MagicMock(), schedule_repo=schedule_repo).resolve_target(_user(pk=1), 2)

    def test_returns_patient_when_caregiver_has_access(self) -> None:
        """resolve_target возвращает пациента, если у опекуна есть доступ."""
        schedule_repo = MagicMock()
        patient = _user(pk=2)
        schedule_repo.get_patient.return_value = patient
        schedule_repo.has_caregiver_access.return_value = True
        result = VkSubscriptionService(repo=MagicMock(), schedule_repo=schedule_repo).resolve_target(_user(pk=1), 2)
        assert result is patient

    def test_returns_patient_when_doctor_has_access(self) -> None:
        """resolve_target возвращает пациента, если у доктора есть доступ."""
        schedule_repo = MagicMock()
        patient = _user(pk=2)
        schedule_repo.get_patient.return_value = patient
        schedule_repo.has_caregiver_access.return_value = False
        schedule_repo.has_doctor_access.return_value = True
        result = VkSubscriptionService(repo=MagicMock(), schedule_repo=schedule_repo).resolve_target(_user(pk=1), 2)
        assert result is patient


class TestVkSubscriptionServiceGetStatusAndDisable:
    """Тесты получения статуса и отключения VK-уведомлений."""

    def test_get_status_delegates_to_repo(self) -> None:
        """get_status передаёт пользователя в репозиторий и возвращает его ответ."""
        repo = MagicMock()
        repo.is_vk_active.return_value = True
        user = _user()
        result = VkSubscriptionService(repo=repo).get_status(user)
        repo.is_vk_active.assert_called_once_with(user)
        assert result is True

    def test_disable_delegates_to_repo(self) -> None:
        """Disable передаёт пользователя в репозиторий для деактивации VK-канала."""
        repo = MagicMock()
        user = _user()
        VkSubscriptionService(repo=repo).disable(user)
        repo.deactivate_vk_subscription.assert_called_once_with(user)


class TestVkSubscriptionServiceGenerateToken:
    """Тесты генерации одноразового токена привязки VK."""

    @patch("apps.notifications.services.vk_subscription_service.secrets.token_hex", return_value="abcdef12")
    @patch("apps.notifications.services.vk_subscription_service.VkLinkToken")
    def test_returns_uppercase_token_and_ttl(self, mock_token: MagicMock, mock_hex: MagicMock) -> None:
        """generate_link_token возвращает токен в верхнем регистре и TTL в секундах."""
        user = _user()
        token, ttl = VkSubscriptionService(repo=MagicMock(), schedule_repo=MagicMock()).generate_link_token(user)
        assert token == "ABCDEF12"
        assert ttl == 900

    @patch("apps.notifications.services.vk_subscription_service.secrets.token_hex", return_value="abcdef12")
    @patch("apps.notifications.services.vk_subscription_service.VkLinkToken")
    def test_invalidates_previous_unused_tokens(self, mock_token: MagicMock, mock_hex: MagicMock) -> None:
        """generate_link_token отмечает ранее выданные неиспользованные токены как использованные."""
        user = _user()
        VkSubscriptionService(repo=MagicMock(), schedule_repo=MagicMock()).generate_link_token(user)
        mock_token.objects.filter.assert_called_once_with(user=user, is_used=False)
        mock_token.objects.filter.return_value.update.assert_called_once_with(is_used=True)


class TestVkSubscriptionServiceLinkVkUser:
    """Тесты привязки VK-аккаунта к пользователю системы."""

    @patch("apps.notifications.services.vk_subscription_service.VkLinkToken")
    def test_returns_false_when_no_valid_token(self, mock_token: MagicMock) -> None:
        """link_vk_user возвращает False, если активный токен не найден или просрочен."""
        mock_token.objects.filter.return_value.select_related.return_value.first.return_value = None
        result = VkSubscriptionService(repo=MagicMock(), schedule_repo=MagicMock()).link_vk_user("ABCDEF12", 123)
        assert result is False

    @patch("apps.notifications.services.vk_subscription_service.VkLinkToken")
    def test_links_vk_user_and_returns_true(self, mock_token: MagicMock) -> None:
        """link_vk_user сохраняет vk_user_id, помечает токен использованным и возвращает True."""
        repo = MagicMock()
        link = MagicMock()
        mock_token.objects.filter.return_value.select_related.return_value.first.return_value = link
        result = VkSubscriptionService(repo=repo, schedule_repo=MagicMock()).link_vk_user("ABCDEF12", 123)
        assert result is True
        repo.upsert_vk_subscription.assert_called_once_with(link.user, 123)
        assert link.is_used is True
        link.save.assert_called_once()


class TestNotificationDispatchServiceBuildMessageBody:
    """Тесты формирования текста уведомления в зависимости от получателя."""

    def test_personal_message_when_is_self(self) -> None:
        """Пациент получает личное сообщение без упоминания своего имени."""
        body = NotificationDispatchService._build_message_body("Мария Иванова", is_self=True)  # noqa: SLF001
        assert body == "Заполните свой дневник здоровья."

    def test_patient_name_in_message_when_not_self(self) -> None:
        """Опекун получает сообщение с именем пациента."""
        body = NotificationDispatchService._build_message_body("Мария Иванова", is_self=False)  # noqa: SLF001
        assert "Мария Иванова" in body
        assert "свой" not in body


class TestNotificationDispatchServiceSendForScheduleMessageBody:
    """Тесты выбора текста уведомления в зависимости от того, является ли получатель пациентом."""

    def _make_service(self, schedule: MagicMock) -> NotificationDispatchService:
        """Возвращает экземпляр сервиса с моками репозиториев и заданным расписанием."""
        schedule_repo = MagicMock()
        schedule_repo.get_enabled_by_id.return_value = schedule
        config_repo = MagicMock()
        config_repo.get_active_configs_for_user.return_value = []
        config_repo.is_in_app_active.return_value = False
        return NotificationDispatchService(schedule_repo, config_repo, MagicMock())

    def _make_schedule(self, recipient_id: int, patient_id: int) -> MagicMock:
        """Возвращает мок расписания с заданными recipient_id и patient_id."""
        schedule = MagicMock()
        schedule.recipient_id = recipient_id
        schedule.patient_id = patient_id
        schedule.patient.get_full_name.return_value = "Мария Иванова"
        return schedule

    def test_is_self_true_when_recipient_is_patient(self) -> None:
        """send_for_schedule передаёт is_self=True в _build_message_body, когда получатель — сам пациент."""
        schedule = self._make_schedule(recipient_id=1, patient_id=1)
        service = self._make_service(schedule)
        with patch.object(
            NotificationDispatchService, "_build_message_body", wraps=NotificationDispatchService._build_message_body  # noqa: SLF001
        ) as mock_build:
            service.send_for_schedule(1)
        mock_build.assert_called_once_with("Мария Иванова", is_self=True)

    def test_is_self_false_when_recipient_is_caregiver(self) -> None:
        """send_for_schedule передаёт is_self=False в _build_message_body, когда получатель — опекун."""
        schedule = self._make_schedule(recipient_id=2, patient_id=1)
        service = self._make_service(schedule)
        with patch.object(
            NotificationDispatchService, "_build_message_body", wraps=NotificationDispatchService._build_message_body  # noqa: SLF001
        ) as mock_build:
            service.send_for_schedule(1)
        mock_build.assert_called_once_with("Мария Иванова", is_self=False)
