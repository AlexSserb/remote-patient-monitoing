"""Репозиторий операций с чатами и сообщениями."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib.auth import get_user_model
from django.db.models import Count, F, OuterRef, Subquery
from django.utils import timezone

from apps.chats.models import Chat, Message

if TYPE_CHECKING:
    from django.db.models import QuerySet

UserModel = get_user_model()


class ChatRepository:
    """Репозиторий для всех операций с чатами и сообщениями."""

    MESSAGE_PAGE_SIZE = 100

    def get_chat_by_id(self, chat_id: int) -> Chat | None:
        """Возвращает чат по первичному ключу или None, если не найден.

        Args:
            chat_id: Идентификатор чата.

        Returns:
            Чат по первичному ключу или None, если не найден.

        """
        return Chat.objects.filter(pk=chat_id).first()

    def is_participant(self, chat: Chat, user_pk: int) -> bool:
        """Проверяет, является ли пользователь участником чата.

        Args:
            chat: Чат, к которому относится операция.
            user_pk: Первичный ключ проверяемого пользователя.

        Returns:
            Результат проверки в виде булева значения.

        """
        return chat.participants.filter(pk=user_pk).exists()

    def find_direct_chat(self, user_a: Any, user_b: Any, patient: Any) -> Chat | None:
        """Ищет прямой чат ровно между двумя пользователями в контексте пациента.

        Args:
            user_a: Первый участник чата.
            user_b: Второй участник чата.
            patient: Пациент, к которому относится операция.

        Returns:
            Найденный объект либо None при отсутствии результата.

        """
        # id__in вместо filter(participants=) — иначе ORM переиспользует JOIN для Count
        ids_with_a = Chat.objects.filter(participants=user_a).values("id")
        ids_with_b = Chat.objects.filter(participants=user_b).values("id")
        return (
            Chat.objects.filter(id__in=ids_with_a)
            .filter(id__in=ids_with_b)
            .filter(patient=patient)
            .annotate(participant_count=Count("participants", distinct=True))
            .filter(participant_count=2)
            .first()
        )

    def create_chat(self, patient: Any, user_a: Any, user_b: Any) -> Chat:
        """Создаёт чат между двумя участниками в контексте пациента.

        Args:
            patient: Пациент, к которому относится операция.
            user_a: Первый участник чата.
            user_b: Второй участник чата.

        Returns:
            Созданный чат с двумя участниками.

        """
        chat = Chat.objects.create(patient=patient)
        chat.participants.add(user_a, user_b)
        return chat

    def annotate_last_message(self, qs: QuerySet) -> QuerySet:
        """Добавляет аннотации с данными последнего сообщения чата через подзапрос.

        Args:
            qs: Исходная выборка для фильтрации или дополнения.

        Returns:
            Выборка объектов, соответствующих условиям запроса.

        """
        last_msg = Message.objects.filter(chat=OuterRef("pk")).order_by("-id")
        return qs.annotate(
            _lm_content=Subquery(last_msg.values("content")[:1]),
            _lm_sender_first=Subquery(last_msg.values("sender__first_name")[:1]),
            _lm_sender_last=Subquery(last_msg.values("sender__last_name")[:1]),
        )

    def get_chats_for_user(self, user: Any) -> QuerySet:
        """Возвращает чаты пользователя с аннотациями последнего сообщения, отсортированные по активности.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            Чаты пользователя с аннотациями последнего сообщения, отсортированные по активности.

        """
        qs = Chat.objects.filter(participants=user).prefetch_related("participants")
        return self.annotate_last_message(qs).order_by(F("last_message_at").desc(nulls_last=True), "-created_at")

    def update_last_message_at(self, chat_pk: int) -> None:
        """Атомарно обновляет метку времени последнего сообщения в чате.

        Args:
            chat_pk: Первичный ключ чата.

        """
        Chat.objects.filter(pk=chat_pk).update(last_message_at=timezone.now())

    def get_doctor_patients(self, doctor: Any) -> QuerySet:
        """Возвращает пациентов доктора с предзагрузкой их опекунов.

        Args:
            doctor: Врач.

        Returns:
            Пациентов доктора с предзагрузкой их опекунов.

        """
        return (
            UserModel.objects.filter(patient_doctors__doctor=doctor)
            .prefetch_related("patient_caregivers__caregiver")
            .order_by("last_name", "first_name")
        )

    def get_caregiver_patients(self, caregiver: Any) -> QuerySet:
        """Возвращает пациентов опекуна с предзагрузкой докторов и других опекунов.

        Args:
            caregiver: Опекун.

        Returns:
            Пациентов опекуна с предзагрузкой докторов и других опекунов.

        """
        return (
            UserModel.objects.filter(patient_caregivers__caregiver=caregiver)
            .prefetch_related("patient_doctors__doctor", "patient_caregivers__caregiver")
            .order_by("last_name", "first_name")
        )

    def get_user_chat_lookup(self, user: Any) -> dict:
        """Строит словарь {(frozenset участников, patient_id)} → чат для всех чатов пользователя.

        Args:
            user: Пользователь, от имени которого выполняется операция.

        Returns:
            Словарь с результатом операции.

        """
        qs = self.annotate_last_message(Chat.objects.filter(participants=user).prefetch_related("participants"))
        return {(frozenset(p.pk for p in chat.participants.all()), chat.patient_id): chat for chat in qs}

    def create_message(self, chat: Chat, sender: Any, content: str) -> Message:
        """Создаёт новое сообщение в указанном чате.

        Args:
            chat: Чат, к которому относится операция.
            sender: Отправитель сообщения.
            content: Текст сообщения.

        Returns:
            Созданное сообщение.

        """
        return Message.objects.create(chat=chat, sender=sender, content=content)

    def update_message(self, message_id: int, chat: Chat, user_id: int, content: str) -> bool:
        """Обновляет текст сообщения с флагом редактирования; возвращает True при успехе.

        Args:
            message_id: Идентификатор сообщения.
            chat: Чат, к которому относится операция.
            user_id: Идентификатор пользователя.
            content: Текст сообщения.

        Returns:
            True при успешном выполнении операции.

        """
        updated = Message.objects.filter(pk=message_id, chat=chat, sender_id=user_id, is_deleted=False).update(
            content=content, is_edited=True
        )
        return updated > 0

    def delete_message(self, message_id: int, chat: Chat, user_id: int) -> bool:
        """Помечает сообщение удалённым атомарно; возвращает True при успехе.

        Args:
            message_id: Идентификатор сообщения.
            chat: Чат, к которому относится операция.
            user_id: Идентификатор пользователя.

        Returns:
            True при успешном выполнении операции.

        """
        updated = Message.objects.filter(pk=message_id, chat=chat, sender_id=user_id).update(is_deleted=True)
        return updated > 0

    def get_messages_page(self, chat: Chat, before_id: int | None) -> tuple[list[Message], bool]:
        """Возвращает страницу сообщений и флаг наличия более старых записей.

        Args:
            chat: Чат, к которому относится операция.
            before_id: Граница страницы по идентификатору сообщения.

        Returns:
            Страницу сообщений и флаг наличия более старых записей.

        """
        qs = Message.objects.filter(chat=chat).select_related("sender")
        if before_id is not None:
            qs = qs.filter(id__lt=before_id)
        # запрашиваем на одну запись больше, чтобы понять, есть ли ещё страницы
        rows = list(qs[: self.MESSAGE_PAGE_SIZE + 1])
        has_more = len(rows) > self.MESSAGE_PAGE_SIZE
        return rows[: self.MESSAGE_PAGE_SIZE], has_more

    def get_message_by_id(self, message_id: int) -> Message | None:
        """Возвращает сообщение с данными отправителя или None, если не найдено.

        Args:
            message_id: Идентификатор сообщения.

        Returns:
            Сообщение с данными отправителя или None, если не найдено.

        """
        return Message.objects.select_related("sender").filter(pk=message_id).first()

    def get_message_by_chat(self, message_id: int, chat_id: int) -> Message | None:
        """Возвращает сообщение из указанного чата или None, если не найдено.

        Args:
            message_id: Идентификатор сообщения.
            chat_id: Идентификатор чата.

        Returns:
            Сообщение из указанного чата или None, если не найдено.

        """
        return Message.objects.filter(pk=message_id, chat_id=chat_id).first()

    def mark_message_deleted(self, message_id: int) -> None:
        """Помечает сообщение удалённым по его идентификатору.

        Args:
            message_id: Идентификатор сообщения.

        """
        Message.objects.filter(pk=message_id).update(is_deleted=True)
