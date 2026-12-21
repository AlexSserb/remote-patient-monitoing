"""Сервис бизнес-логики чатов и сообщений."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from rest_framework.exceptions import NotFound, PermissionDenied

from apps.chats.repositories import ChatRepository

if TYPE_CHECKING:
    from django.db.models import QuerySet

    from apps.chats.models import Chat, Message


class ChatService:
    """Сервис для управления чатами, сообщениями и формирования групп чатов."""

    def __init__(self, repo: ChatRepository | None = None) -> None:
        """Инициализирует сервис с переданным или дефолтным репозиторием.

        Args:
            repo: Репозиторий сервиса. При None используется стандартная реализация.

        """
        self._repo = repo or ChatRepository()

    def get_or_create_direct_chat(self, user_a: Any, user_b: Any, patient: Any) -> tuple[Chat, bool]:
        """Находит или создаёт приватный чат между двумя пользователями в контексте пациента.

        Args:
            user_a: Первый участник чата.
            user_b: Второй участник чата.
            patient: Пациент, к которому относится операция.

        Returns:
            Пара из чата и признака его создания.

        """
        existing = self._repo.find_direct_chat(user_a, user_b, patient)
        if existing:
            return existing, False
        chat = self._repo.create_chat(patient, user_a, user_b)
        return chat, True

    def send_message(self, chat: Chat, sender: Any, content: str) -> Message:
        """Создаёт сообщение и атомарно обновляет время последнего сообщения в чате.

        Args:
            chat: Чат, к которому относится операция.
            sender: Отправитель сообщения.
            content: Текст сообщения.

        Returns:
            Сохранённое сообщение чата.

        """
        message = self._repo.create_message(chat, sender, content)
        self._repo.update_last_message_at(chat.pk)
        return message

    def edit_message(self, message_id: int, chat: Chat, user_id: int, content: str) -> bool:
        """Редактирует текст сообщения; возвращает False если сообщение недоступно.

        Args:
            message_id: Идентификатор сообщения.
            chat: Чат, к которому относится операция.
            user_id: Идентификатор пользователя.
            content: Текст сообщения.

        Returns:
            True при успешном выполнении операции.

        """
        return self._repo.update_message(message_id, chat, user_id, content)

    def delete_message(self, message_id: int, chat: Chat, user_id: int) -> bool:
        """Помечает сообщение удалённым; возвращает False если сообщение не найдено.

        Args:
            message_id: Идентификатор сообщения.
            chat: Чат, к которому относится операция.
            user_id: Идентификатор пользователя.

        Returns:
            True при успешном выполнении операции.

        """
        return self._repo.delete_message(message_id, chat, user_id)

    def get_messages_page(self, chat: Chat, before_id: int | None) -> tuple[list[Message], bool]:
        """Возвращает страницу сообщений и флаг наличия более старых записей.

        Args:
            chat: Чат, к которому относится операция.
            before_id: Граница страницы по идентификатору сообщения.

        Returns:
            Страницу сообщений и флаг наличия более старых записей.

        """
        return self._repo.get_messages_page(chat, before_id)

    def get_chat_for_participant(self, chat_id: int, user: Any) -> Chat:
        """Возвращает чат, проверяя участие пользователя; бросает NotFound или PermissionDenied.

        Args:
            chat_id: Идентификатор чата.
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            Чат, проверяя участие пользователя.

        Raises:
            NotFound: Запрошенный объект отсутствует.
            PermissionDenied: У текущего пользователя нет доступа к запрошенному объекту или операции.

        """
        chat = self._repo.get_chat_by_id(chat_id)
        if chat is None:
            raise NotFound
        if not self._repo.is_participant(chat, user.pk):
            raise PermissionDenied
        return chat

    def get_chat_if_participant(self, chat_id: int, user_id: int) -> Chat | None:
        """Возвращает чат, если пользователь является его участником, иначе None.

        Args:
            chat_id: Идентификатор чата.
            user_id: Идентификатор пользователя.

        Returns:
            Чат, если пользователь является его участником, иначе None.

        """
        chat = self._repo.get_chat_by_id(chat_id)
        if chat is None or not self._repo.is_participant(chat, user_id):
            return None
        return chat

    def list_chats_for_patient(self, user: Any) -> QuerySet:
        """Возвращает аннотированный список чатов для пациента.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            Аннотированный список чатов для пациента.

        """
        return self._repo.get_chats_for_user(user)

    def delete_message_for_rest(self, chat_id: int, message_id: int, user: Any) -> None:
        """Удаляет сообщение через REST API с проверкой участия и прав отправителя.

        Args:
            chat_id: Идентификатор чата.
            message_id: Идентификатор сообщения.
            user: Пользователь, от имени которого выполняется операция.

        Raises:
            NotFound: Чат либо сообщение отсутствует.
            PermissionDenied: Пользователь не состоит в чате или не является автором сообщения.

        """
        chat = self.get_chat_for_participant(chat_id, user)
        message = self._repo.get_message_by_chat(message_id, chat.pk)
        if message is None:
            raise NotFound
        if message.sender_id != user.pk:  # ty: ignore[unresolved-attribute]
            raise PermissionDenied
        self._repo.mark_message_deleted(message_id)

    def edit_message_for_rest(self, chat_id: int, message_id: int, user: Any, content: str) -> Message:
        """Редактирует сообщение через REST API с проверкой участия и прав отправителя.

        Args:
            chat_id: Идентификатор чата.
            message_id: Идентификатор сообщения.
            user: Пользователь, от имени которого выполняется операция.
            content: Текст сообщения.

        Returns:
            Обновлённое сообщение с данными отправителя.

        Raises:
            NotFound: Чат либо сообщение отсутствует, или сообщение удалено.
            PermissionDenied: Пользователь не состоит в чате или не является автором сообщения.

        """
        chat = self.get_chat_for_participant(chat_id, user)
        message = self._repo.get_message_by_chat(message_id, chat.pk)
        if message is None or message.is_deleted:
            raise NotFound
        if message.sender_id != user.pk:  # ty: ignore[unresolved-attribute]
            raise PermissionDenied
        updated = self._repo.update_message(message_id, chat, user.pk, content)
        if not updated:
            raise NotFound
        message = self._repo.get_message_by_id(message_id)
        if message is None:
            raise NotFound
        return message

    @staticmethod
    def _last_message_dict(chat: Any) -> dict | None:
        """Извлекает превью последнего сообщения из аннотаций объекта чата."""
        content = getattr(chat, "_lm_content", None)
        if not content:
            return None
        first = getattr(chat, "_lm_sender_first", "") or ""
        last = getattr(chat, "_lm_sender_last", "") or ""
        return {"content": content, "sender_name": f"{first} {last}".strip()}

    @staticmethod
    def _member_dict(user: Any, chat: Any) -> dict:
        """Возвращает словарь с данными участника и привязанного чата."""
        return {
            "id": user.pk,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "chat_id": chat.pk if chat else None,
            "last_message_at": chat.last_message_at if chat else None,
            "last_message": ChatService._last_message_dict(chat) if chat else None,
        }

    def list_doctor_chat_groups(self, user: Any) -> list[dict]:
        """Формирует список групп чатов по пациентам для доктора.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            Список сгруппированных чатов пациента и его опекунов.

        """
        chat_lookup = self._repo.get_user_chat_lookup(user)
        patients = self._repo.get_doctor_patients(user)
        groups = []
        for patient in patients:
            patient = cast("Any", patient)
            patient_chat = chat_lookup.get((frozenset([user.pk, patient.pk]), patient.pk))
            caregivers = [
                self._member_dict(
                    cp.caregiver,
                    chat_lookup.get((frozenset([user.pk, cp.caregiver.pk]), patient.pk)),
                )
                for cp in patient.patient_caregivers.all()
            ]
            groups.append({"patient": self._member_dict(patient, patient_chat), "caregivers": caregivers})
        return groups

    def list_caregiver_chat_groups(self, user: Any) -> list[dict]:
        """Формирует список групп чатов по пациентам для опекуна.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            Список сгруппированных чатов пациента, его врачей и опекунов.

        """
        chat_lookup = self._repo.get_user_chat_lookup(user)
        patients = self._repo.get_caregiver_patients(user)
        groups = []
        for patient in patients:
            patient = cast("Any", patient)
            patient_chat = chat_lookup.get((frozenset([user.pk, patient.pk]), patient.pk))
            doctors = [
                self._member_dict(dp.doctor, chat_lookup.get((frozenset([user.pk, dp.doctor.pk]), patient.pk)))
                for dp in patient.patient_doctors.all()
            ]
            caregivers = [
                self._member_dict(cp.caregiver, chat_lookup.get((frozenset([user.pk, cp.caregiver.pk]), patient.pk)))
                for cp in patient.patient_caregivers.all()
                if cp.caregiver.pk != user.pk  # исключаем себя
            ]
            groups.append(
                {
                    "patient": self._member_dict(patient, patient_chat),
                    "doctors": doctors,
                    "caregivers": caregivers,
                }
            )
        return groups
