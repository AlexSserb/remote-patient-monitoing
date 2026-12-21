"""Тесты сервисных методов ChatService: создание чатов, сообщений, проверка доступа."""

from __future__ import annotations

import pytest
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.chats.models import Chat, Message
from apps.chats.services import ChatService
from apps.users.models import CaregiverPatient, DoctorPatient, User

pytestmark = pytest.mark.django_db


class TestGetOrCreateDirectChat:
    """Тесты метода ChatService.get_or_create_direct_chat."""

    def test_creates_new_chat(self, doctor: User, patient: User) -> None:
        """Создаёт новый чат между двумя пользователями, которые раньше не общались."""
        chat, created = ChatService().get_or_create_direct_chat(doctor, patient, patient)
        assert created is True
        assert chat.pk is not None
        assert chat.participants.count() == 2

    def test_returns_existing_chat(self, doctor: User, patient: User) -> None:
        """Возвращает существующий чат при повторном вызове без создания дубликата."""
        chat1, _ = ChatService().get_or_create_direct_chat(doctor, patient, patient)
        chat2, created = ChatService().get_or_create_direct_chat(doctor, patient, patient)
        assert created is False
        assert chat1.pk == chat2.pk
        assert Chat.objects.count() == 1

    def test_symmetric_lookup(self, doctor: User, patient: User) -> None:
        """Находит один и тот же чат независимо от порядка передачи участников."""
        chat1, _ = ChatService().get_or_create_direct_chat(doctor, patient, patient)
        chat2, created = ChatService().get_or_create_direct_chat(patient, doctor, patient)
        assert created is False
        assert chat1.pk == chat2.pk

    def test_different_pairs_create_different_chats(self, doctor: User, patient: User, caregiver: User) -> None:
        """Создаёт отдельные чаты для разных пар пользователей в контексте одного пациента."""
        chat_dp, _ = ChatService().get_or_create_direct_chat(doctor, patient, patient)
        chat_dc, _ = ChatService().get_or_create_direct_chat(doctor, caregiver, patient)
        assert chat_dp.pk != chat_dc.pk
        assert Chat.objects.count() == 2

    def test_chat_has_no_last_message_at_by_default(self, doctor: User, patient: User) -> None:
        """Новый чат создаётся без даты последнего сообщения."""
        chat, _ = ChatService().get_or_create_direct_chat(doctor, patient, patient)
        assert chat.last_message_at is None


class TestSendMessage:
    """Тесты метода ChatService.send_message."""

    def test_creates_message_with_correct_fields(self, doctor: User, doctor_patient_link: DoctorPatient) -> None:
        """Создаёт сообщение с правильными значениями chat, sender и content."""
        chat = Chat.objects.filter(participants=doctor).first()
        assert chat is not None
        message = ChatService().send_message(chat, doctor, "Тест")
        assert message.pk is not None
        assert message.chat == chat
        assert message.sender == doctor
        assert message.content == "Тест"
        assert message.is_deleted is False
        assert message.is_edited is False

    def test_updates_last_message_at(self, doctor: User, doctor_patient_link: DoctorPatient) -> None:
        """Обновляет last_message_at чата после отправки первого сообщения."""
        chat = Chat.objects.filter(participants=doctor).first()
        assert chat is not None
        assert chat.last_message_at is None
        ChatService().send_message(chat, doctor, "Тест")
        chat.refresh_from_db()
        assert chat.last_message_at is not None

    def test_returns_message_instance(self, doctor: User, doctor_patient_link: DoctorPatient) -> None:
        """Возвращает объект Message, а не None или другой тип."""
        chat = Chat.objects.filter(participants=doctor).first()
        assert chat is not None
        result = ChatService().send_message(chat, doctor, "Тест")
        assert isinstance(result, Message)


class TestEditMessage:
    """Тесты метода ChatService.edit_message."""

    @pytest.fixture
    def chat_and_message(self, doctor: User, doctor_patient_link: DoctorPatient) -> tuple[Chat, Message]:
        """Возвращает чат доктора с пациентом и исходное сообщение от доктора."""
        chat = Chat.objects.filter(participants=doctor).first()
        assert chat is not None
        message = ChatService().send_message(chat, doctor, "Оригинал")
        return chat, message

    def test_updates_content_and_sets_flag(self, doctor: User, chat_and_message: tuple[Chat, Message]) -> None:
        """Обновляет текст сообщения и выставляет флаг is_edited=True, возвращает True."""
        chat, message = chat_and_message
        result = ChatService().edit_message(message.pk, chat, doctor.pk, "Новый текст")
        assert result is True
        message.refresh_from_db()
        assert message.content == "Новый текст"
        assert message.is_edited is True

    def test_returns_false_for_wrong_sender(self, patient: User, chat_and_message: tuple[Chat, Message]) -> None:
        """Возвращает False и не меняет сообщение при попытке редактирования чужого сообщения."""
        chat, message = chat_and_message
        result = ChatService().edit_message(message.pk, chat, patient.pk, "Попытка")
        assert result is False
        message.refresh_from_db()
        assert message.content == "Оригинал"

    def test_returns_false_for_wrong_chat(
        self,
        doctor: User,
        caregiver: User,
        caregiver_patient_link: CaregiverPatient,
        chat_and_message: tuple[Chat, Message],
    ) -> None:
        """Возвращает False при передаче чата, которому сообщение не принадлежит."""
        _, message = chat_and_message
        other_chat = Chat.objects.filter(participants=caregiver).first()
        assert other_chat is not None
        result = ChatService().edit_message(message.pk, other_chat, doctor.pk, "Попытка")
        assert result is False

    def test_returns_false_for_deleted_message(self, doctor: User, chat_and_message: tuple[Chat, Message]) -> None:
        """Возвращает False при попытке редактирования мягко удалённого сообщения."""
        chat, message = chat_and_message
        message.is_deleted = True
        message.save(update_fields=["is_deleted"])
        result = ChatService().edit_message(message.pk, chat, doctor.pk, "Попытка")
        assert result is False

    def test_returns_false_for_nonexistent_message(self, doctor: User, chat_and_message: tuple[Chat, Message]) -> None:
        """Возвращает False при указании несуществующего message_id."""
        chat, _ = chat_and_message
        result = ChatService().edit_message(999_999, chat, doctor.pk, "Попытка")
        assert result is False


class TestGetChatForParticipant:
    """Тесты метода ChatService.get_chat_for_participant."""

    def test_returns_chat_for_participant(self, doctor: User, doctor_patient_chat: Chat) -> None:
        """Возвращает чат, если пользователь является его участником."""
        chat = ChatService().get_chat_for_participant(doctor_patient_chat.pk, doctor)
        assert chat.pk == doctor_patient_chat.pk

    def test_raises_not_found_for_missing_chat(self, doctor: User) -> None:
        """Бросает NotFound для несуществующего chat_id."""
        with pytest.raises(NotFound):
            ChatService().get_chat_for_participant(999_999, doctor)

    def test_raises_permission_denied_for_non_participant(self, doctor2: User, doctor_patient_chat: Chat) -> None:
        """Бросает PermissionDenied, если пользователь не является участником чата."""
        with pytest.raises(PermissionDenied):
            ChatService().get_chat_for_participant(doctor_patient_chat.pk, doctor2)


class TestGetChatIfParticipant:
    """Тесты метода ChatService.get_chat_if_participant."""

    def test_returns_chat_for_participant(self, doctor: User, doctor_patient_chat: Chat) -> None:
        """Возвращает чат, если пользователь является его участником."""
        result = ChatService().get_chat_if_participant(doctor_patient_chat.pk, doctor.pk)
        assert result is not None
        assert result.pk == doctor_patient_chat.pk

    def test_returns_none_for_missing_chat(self, doctor: User) -> None:
        """Возвращает None для несуществующего chat_id."""
        result = ChatService().get_chat_if_participant(999_999, doctor.pk)
        assert result is None

    def test_returns_none_for_non_participant(self, doctor2: User, doctor_patient_chat: Chat) -> None:
        """Возвращает None, если пользователь не является участником чата."""
        result = ChatService().get_chat_if_participant(doctor_patient_chat.pk, doctor2.pk)
        assert result is None


class TestDeleteMessageForRest:
    """Тесты метода ChatService.delete_message_for_rest."""

    def test_deletes_own_message(self, doctor: User, doctor_patient_chat: Chat, doctor_message: Message) -> None:
        """Успешно помечает сообщение удалённым, если запрашивает отправитель."""
        ChatService().delete_message_for_rest(doctor_patient_chat.pk, doctor_message.pk, doctor)
        doctor_message.refresh_from_db()
        assert doctor_message.is_deleted is True

    def test_raises_permission_denied_for_wrong_sender(
        self, patient: User, doctor_patient_chat: Chat, doctor_message: Message
    ) -> None:
        """Бросает PermissionDenied при попытке удалить чужое сообщение."""
        with pytest.raises(PermissionDenied):
            ChatService().delete_message_for_rest(doctor_patient_chat.pk, doctor_message.pk, patient)

    def test_raises_not_found_for_missing_message(self, doctor: User, doctor_patient_chat: Chat) -> None:
        """Бросает NotFound для несуществующего message_id."""
        with pytest.raises(NotFound):
            ChatService().delete_message_for_rest(doctor_patient_chat.pk, 999_999, doctor)

    def test_raises_permission_denied_for_non_participant(
        self, doctor2: User, doctor_patient_chat: Chat, doctor_message: Message
    ) -> None:
        """Бросает PermissionDenied, если пользователь не является участником чата."""
        with pytest.raises(PermissionDenied):
            ChatService().delete_message_for_rest(doctor_patient_chat.pk, doctor_message.pk, doctor2)


class TestEditMessageForRest:
    """Тесты метода ChatService.edit_message_for_rest."""

    def test_edits_own_message(self, doctor: User, doctor_patient_chat: Chat, doctor_message: Message) -> None:
        """Успешно редактирует сообщение и возвращает обновлённый объект."""
        result = ChatService().edit_message_for_rest(doctor_patient_chat.pk, doctor_message.pk, doctor, "Новый текст")
        assert isinstance(result, Message)
        doctor_message.refresh_from_db()
        assert doctor_message.content == "Новый текст"
        assert doctor_message.is_edited is True

    def test_raises_permission_denied_for_wrong_sender(
        self, patient: User, doctor_patient_chat: Chat, doctor_message: Message
    ) -> None:
        """Бросает PermissionDenied при попытке редактировать чужое сообщение."""
        with pytest.raises(PermissionDenied):
            ChatService().edit_message_for_rest(doctor_patient_chat.pk, doctor_message.pk, patient, "Попытка")

    def test_raises_not_found_for_missing_message(self, doctor: User, doctor_patient_chat: Chat) -> None:
        """Бросает NotFound для несуществующего message_id."""
        with pytest.raises(NotFound):
            ChatService().edit_message_for_rest(doctor_patient_chat.pk, 999_999, doctor, "Попытка")

    def test_raises_permission_denied_for_non_participant(
        self, doctor2: User, doctor_patient_chat: Chat, doctor_message: Message
    ) -> None:
        """Бросает PermissionDenied, если пользователь не является участником чата."""
        with pytest.raises(PermissionDenied):
            ChatService().edit_message_for_rest(doctor_patient_chat.pk, doctor_message.pk, doctor2, "Попытка")


class TestGetMessagesPage:
    """Тесты метода ChatService.get_messages_page."""

    def test_returns_empty_for_chat_without_messages(self, doctor_patient_chat: Chat) -> None:
        """Возвращает пустой список и has_more=False для чата без сообщений."""
        messages, has_more = ChatService().get_messages_page(doctor_patient_chat, None)
        assert messages == []
        assert has_more is False

    def test_returns_existing_message(self, doctor_patient_chat: Chat, doctor_message: Message) -> None:
        """Возвращает список с существующим сообщением."""
        messages, has_more = ChatService().get_messages_page(doctor_patient_chat, None)
        assert len(messages) == 1
        assert messages[0].pk == doctor_message.pk
        assert has_more is False

    def test_before_id_excludes_newer_messages(
        self, doctor: User, doctor_patient_chat: Chat, doctor_message: Message
    ) -> None:
        """Возвращает только сообщения с id меньше before_id."""
        newer = Message.objects.create(chat=doctor_patient_chat, sender=doctor, content="Новее")
        messages, _ = ChatService().get_messages_page(doctor_patient_chat, newer.pk)
        ids = [m.pk for m in messages]
        assert doctor_message.pk in ids
        assert newer.pk not in ids
