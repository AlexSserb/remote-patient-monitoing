"""Тесты репозитория чатов — прямые обращения к БД через ChatRepository."""

from __future__ import annotations

import pytest

from apps.chats.models import Chat, Message
from apps.chats.repositories import ChatRepository
from apps.users.models import CaregiverPatient, DoctorPatient, User


@pytest.mark.django_db
class TestChatRepositoryGetChatById:
    """Тесты получения чата по идентификатору."""

    def test_returns_chat_by_existing_id(self, doctor_patient_chat: Chat) -> None:
        """Возвращает объект чата по существующему pk."""
        result = ChatRepository().get_chat_by_id(doctor_patient_chat.pk)
        assert result is not None
        assert result.pk == doctor_patient_chat.pk

    def test_returns_none_for_missing_id(self) -> None:
        """Возвращает None для несуществующего pk."""
        result = ChatRepository().get_chat_by_id(999_999)
        assert result is None


@pytest.mark.django_db
class TestChatRepositoryIsParticipant:
    """Тесты проверки членства пользователя в чате."""

    def test_returns_true_for_participant(self, doctor: User, doctor_patient_chat: Chat) -> None:
        """Возвращает True для пользователя, являющегося участником чата."""
        assert ChatRepository().is_participant(doctor_patient_chat, doctor.pk) is True

    def test_returns_false_for_non_participant(self, doctor2: User, doctor_patient_chat: Chat) -> None:
        """Возвращает False для пользователя, не являющегося участником чата."""
        assert ChatRepository().is_participant(doctor_patient_chat, doctor2.pk) is False


@pytest.mark.django_db
class TestChatRepositoryFindDirectChat:
    """Тесты поиска прямого чата между двумя пользователями."""

    def test_finds_existing_chat(self, doctor: User, patient: User, doctor_patient_chat: Chat) -> None:
        """Находит существующий чат между двумя пользователями."""
        result = ChatRepository().find_direct_chat(doctor, patient, patient)
        assert result is not None
        assert result.pk == doctor_patient_chat.pk

    def test_returns_none_when_no_chat(self, doctor: User, patient: User) -> None:
        """Возвращает None, если чат между пользователями не существует."""
        result = ChatRepository().find_direct_chat(doctor, patient, patient)
        assert result is None

    def test_symmetric_search(self, doctor: User, patient: User, doctor_patient_chat: Chat) -> None:
        """Находит один и тот же чат независимо от порядка передачи участников."""
        result = ChatRepository().find_direct_chat(patient, doctor, patient)
        assert result is not None
        assert result.pk == doctor_patient_chat.pk


@pytest.mark.django_db
class TestChatRepositoryCreateChat:
    """Тесты создания нового чата."""

    def test_creates_chat_with_two_participants(self, doctor: User, patient: User) -> None:
        """Создаёт чат с двумя участниками и корректным patient."""
        chat = ChatRepository().create_chat(patient, doctor, patient)
        assert chat.pk is not None
        assert chat.patient == patient
        assert chat.participants.count() == 2

    def test_chat_has_no_last_message_at(self, doctor: User, patient: User) -> None:
        """Новый чат создаётся без метки времени последнего сообщения."""
        chat = ChatRepository().create_chat(patient, doctor, patient)
        assert chat.last_message_at is None


@pytest.mark.django_db
class TestChatRepositoryGetChatsForUser:
    """Тесты получения списка чатов пользователя."""

    def test_returns_chats_for_participant(self, doctor: User, doctor_patient_chat: Chat) -> None:
        """Возвращает чаты, в которых пользователь является участником."""
        chats = list(ChatRepository().get_chats_for_user(doctor))
        assert any(c.pk == doctor_patient_chat.pk for c in chats)

    def test_excludes_chats_without_user(self, doctor2: User, doctor_patient_chat: Chat) -> None:
        """Не возвращает чаты, в которых пользователь не участвует."""
        chats = list(ChatRepository().get_chats_for_user(doctor2))
        assert not any(c.pk == doctor_patient_chat.pk for c in chats)


@pytest.mark.django_db
class TestChatRepositoryUpdateLastMessageAt:
    """Тесты обновления метки времени последнего сообщения."""

    def test_sets_last_message_at(self, doctor_patient_chat: Chat) -> None:
        """После вызова last_message_at становится непустым."""
        assert doctor_patient_chat.last_message_at is None
        ChatRepository().update_last_message_at(doctor_patient_chat.pk)
        doctor_patient_chat.refresh_from_db()
        assert doctor_patient_chat.last_message_at is not None


@pytest.mark.django_db
class TestChatRepositoryCreateMessage:
    """Тесты создания сообщения."""

    def test_creates_message_with_correct_fields(self, doctor: User, doctor_patient_chat: Chat) -> None:
        """Создаёт сообщение с корректными chat, sender и content."""
        message = ChatRepository().create_message(doctor_patient_chat, doctor, "Привет")
        assert message.pk is not None
        assert message.chat == doctor_patient_chat
        assert message.sender == doctor
        assert message.content == "Привет"
        assert message.is_deleted is False
        assert message.is_edited is False


@pytest.mark.django_db
class TestChatRepositoryUpdateMessage:
    """Тесты обновления текста сообщения."""

    def test_updates_content_and_sets_flag(
        self, doctor: User, doctor_patient_chat: Chat, doctor_message: Message
    ) -> None:
        """Обновляет content и устанавливает is_edited=True, возвращает True."""
        result = ChatRepository().update_message(doctor_message.pk, doctor_patient_chat, doctor.pk, "Изменено")
        assert result is True
        doctor_message.refresh_from_db()
        assert doctor_message.content == "Изменено"
        assert doctor_message.is_edited is True

    def test_returns_false_for_wrong_sender(
        self, patient: User, doctor_patient_chat: Chat, doctor_message: Message
    ) -> None:
        """Возвращает False при несовпадении отправителя."""
        result = ChatRepository().update_message(doctor_message.pk, doctor_patient_chat, patient.pk, "Попытка")
        assert result is False

    def test_returns_false_for_deleted_message(
        self, doctor: User, doctor_patient_chat: Chat, doctor_message: Message
    ) -> None:
        """Возвращает False для мягко удалённого сообщения."""
        doctor_message.is_deleted = True
        doctor_message.save(update_fields=["is_deleted"])
        result = ChatRepository().update_message(doctor_message.pk, doctor_patient_chat, doctor.pk, "Попытка")
        assert result is False

    def test_returns_false_for_nonexistent_message(self, doctor: User, doctor_patient_chat: Chat) -> None:
        """Возвращает False для несуществующего message_id."""
        result = ChatRepository().update_message(999_999, doctor_patient_chat, doctor.pk, "Попытка")
        assert result is False


@pytest.mark.django_db
class TestChatRepositoryDeleteMessage:
    """Тесты мягкого удаления сообщения."""

    def test_marks_message_deleted(self, doctor: User, doctor_patient_chat: Chat, doctor_message: Message) -> None:
        """Устанавливает is_deleted=True и возвращает True при успехе."""
        result = ChatRepository().delete_message(doctor_message.pk, doctor_patient_chat, doctor.pk)
        assert result is True
        doctor_message.refresh_from_db()
        assert doctor_message.is_deleted is True

    def test_returns_false_for_wrong_sender(
        self, patient: User, doctor_patient_chat: Chat, doctor_message: Message
    ) -> None:
        """Возвращает False при несовпадении отправителя."""
        result = ChatRepository().delete_message(doctor_message.pk, doctor_patient_chat, patient.pk)
        assert result is False

    def test_returns_false_for_nonexistent_message(self, doctor: User, doctor_patient_chat: Chat) -> None:
        """Возвращает False для несуществующего message_id."""
        result = ChatRepository().delete_message(999_999, doctor_patient_chat, doctor.pk)
        assert result is False


@pytest.mark.django_db
class TestChatRepositoryGetMessagesPage:
    """Тесты постраничной загрузки сообщений."""

    def test_returns_empty_for_chat_without_messages(self, doctor_patient_chat: Chat) -> None:
        """Возвращает пустой список и has_more=False для пустого чата."""
        messages, has_more = ChatRepository().get_messages_page(doctor_patient_chat, None)
        assert messages == []
        assert has_more is False

    def test_returns_message(self, doctor_patient_chat: Chat, doctor_message: Message) -> None:
        """Возвращает существующее сообщение."""
        messages, has_more = ChatRepository().get_messages_page(doctor_patient_chat, None)
        assert len(messages) == 1
        assert messages[0].pk == doctor_message.pk
        assert has_more is False

    def test_before_id_excludes_newer_messages(
        self, doctor: User, doctor_patient_chat: Chat, doctor_message: Message
    ) -> None:
        """Возвращает только сообщения с id < before_id."""
        newer = Message.objects.create(chat=doctor_patient_chat, sender=doctor, content="Новее")
        messages, _ = ChatRepository().get_messages_page(doctor_patient_chat, newer.pk)
        ids = [m.pk for m in messages]
        assert doctor_message.pk in ids
        assert newer.pk not in ids


@pytest.mark.django_db
class TestChatRepositoryGetMessageById:
    """Тесты получения сообщения по идентификатору."""

    def test_returns_message_by_id(self, doctor_patient_chat: Chat, doctor_message: Message) -> None:
        """Возвращает сообщение по существующему pk."""
        result = ChatRepository().get_message_by_id(doctor_message.pk)
        assert result is not None
        assert result.pk == doctor_message.pk

    def test_returns_none_for_missing_id(self) -> None:
        """Возвращает None для несуществующего pk."""
        result = ChatRepository().get_message_by_id(999_999)
        assert result is None


@pytest.mark.django_db
class TestChatRepositoryGetMessageByChat:
    """Тесты получения сообщения в контексте конкретного чата."""

    def test_returns_message_in_chat(self, doctor_patient_chat: Chat, doctor_message: Message) -> None:
        """Возвращает сообщение, принадлежащее указанному чату."""
        result = ChatRepository().get_message_by_chat(doctor_message.pk, doctor_patient_chat.pk)
        assert result is not None
        assert result.pk == doctor_message.pk

    def test_returns_none_for_wrong_chat(self, doctor2: User, patient: User, doctor_message: Message) -> None:
        """Возвращает None, если сообщение принадлежит другому чату."""
        other_chat = ChatRepository().create_chat(patient, doctor2, patient)
        result = ChatRepository().get_message_by_chat(doctor_message.pk, other_chat.pk)
        assert result is None


@pytest.mark.django_db
class TestChatRepositoryMarkMessageDeleted:
    """Тесты пометки сообщения удалённым по идентификатору."""

    def test_marks_message_deleted(self, doctor_patient_chat: Chat, doctor_message: Message) -> None:
        """Устанавливает is_deleted=True по message_id без проверки отправителя."""
        ChatRepository().mark_message_deleted(doctor_message.pk)
        doctor_message.refresh_from_db()
        assert doctor_message.is_deleted is True


@pytest.mark.django_db
class TestChatRepositoryGetDoctorPatients:
    """Тесты получения пациентов доктора."""

    def test_returns_linked_patients(self, doctor: User, patient: User, doctor_patient_link: DoctorPatient) -> None:
        """Возвращает пациентов, привязанных к доктору."""
        patients = list(ChatRepository().get_doctor_patients(doctor))
        assert any(p.pk == patient.pk for p in patients)

    def test_excludes_unlinked_patients(self, doctor: User, patient2: User) -> None:
        """Не возвращает пациентов без связи с доктором."""
        patients = list(ChatRepository().get_doctor_patients(doctor))
        assert not any(p.pk == patient2.pk for p in patients)


@pytest.mark.django_db
class TestChatRepositoryGetCaregiverPatients:
    """Тесты получения пациентов опекуна."""

    def test_returns_linked_patients(
        self, caregiver: User, patient: User, caregiver_patient_link: CaregiverPatient
    ) -> None:
        """Возвращает пациентов, привязанных к опекуну."""
        patients = list(ChatRepository().get_caregiver_patients(caregiver))
        assert any(p.pk == patient.pk for p in patients)

    def test_excludes_unlinked_patients(self, caregiver: User, patient2: User) -> None:
        """Не возвращает пациентов без связи с опекуном."""
        patients = list(ChatRepository().get_caregiver_patients(caregiver))
        assert not any(p.pk == patient2.pk for p in patients)
