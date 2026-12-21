"""Представления для получения списка чатов, групп чатов и работы с сообщениями."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.chats.serializers import (
    CaregiverChatGroupSerializer,
    ChatItemSerializer,
    DoctorChatGroupSerializer,
    MessagePageSerializer,
    MessageSerializer,
)
from apps.chats.services import ChatService
from config.permissions import IsCaregiver, IsDoctor, IsPatient

if TYPE_CHECKING:
    from rest_framework.request import Request

    from apps.users.models import User


@extend_schema(
    responses={
        200: ChatItemSerializer(many=True),
        403: OpenApiResponse(description="Доступ запрещён — только для пациентов"),
    },
    summary="Список чатов пациента",
    tags=["chats"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated, IsPatient])
def list_chats(request: Request) -> Response:
    """Возвращает плоский список чатов — только для пациентов.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 со списком чатов пациента.

    """
    chats = ChatService().list_chats_for_patient(cast("User", request.user))
    return Response(ChatItemSerializer(chats, many=True, context={"request": request}).data, status=status.HTTP_200_OK)


@extend_schema(
    responses={
        200: DoctorChatGroupSerializer(many=True),
        403: OpenApiResponse(description="Доступ запрещён — только для докторов"),
    },
    summary="Группы чатов доктора",
    tags=["chats"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated, IsDoctor])
def list_doctor_chat_groups(request: Request) -> Response:
    """Возвращает группы чатов по пациентам — только для докторов.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 с чатами, сгруппированными по пациентам врача.

    """
    groups = ChatService().list_doctor_chat_groups(cast("User", request.user))
    return Response(DoctorChatGroupSerializer(groups, many=True).data, status=status.HTTP_200_OK)


@extend_schema(
    responses={
        200: CaregiverChatGroupSerializer(many=True),
        403: OpenApiResponse(description="Доступ запрещён — только для опекунов"),
    },
    summary="Группы чатов опекуна",
    tags=["chats"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated, IsCaregiver])
def list_caregiver_chat_groups(request: Request) -> Response:
    """Возвращает группы чатов по пациентам — только для опекунов.

    Args:
        request: HTTP-запрос с данными текущего пользователя.

    Returns:
        HTTP 200 с чатами, сгруппированными по пациентам опекуна.

    """
    groups = ChatService().list_caregiver_chat_groups(cast("User", request.user))
    return Response(CaregiverChatGroupSerializer(groups, many=True).data, status=status.HTTP_200_OK)


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="before_id",
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            required=False,
            description="Загрузить сообщения старее указанного id (для скроллинга вверх)",
        )
    ],
    responses={
        200: MessagePageSerializer,
        403: OpenApiResponse(description="Пользователь не является участником чата"),
        404: OpenApiResponse(description="Чат не найден"),
    },
    summary="Список сообщений чата",
    tags=["chats"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_messages(request: Request, chat_id: int) -> Response:
    """Возвращает страницу из 100 сообщений чата в порядке убывания id.

    Args:
        request: HTTP-запрос с данными текущего пользователя.
        chat_id: Идентификатор чата.

    Returns:
        HTTP 200 со страницей сообщений и признаком доступности более ранних сообщений.

    Raises:
        ValidationError: Получены некорректные данные или нарушены правила операции.

    """
    service = ChatService()
    chat = service.get_chat_for_participant(chat_id, cast("User", request.user))

    before_id: int | None = None
    raw = request.query_params.get("before_id")
    if raw is not None:
        try:
            before_id = int(raw)
        except ValueError:
            raise ValidationError({"before_id": "Должно быть целым числом."}) from None

    messages, has_more = service.get_messages_page(chat, before_id)
    return Response(MessagePageSerializer({"results": messages, "has_more": has_more}).data, status=status.HTTP_200_OK)


@extend_schema(
    responses={
        204: OpenApiResponse(description="Сообщение удалено"),
        403: OpenApiResponse(description="Нельзя удалить чужое сообщение или нет доступа к чату"),
        404: OpenApiResponse(description="Сообщение не найдено"),
    },
    summary="Удаление сообщения",
    tags=["chats"],
)
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_message(request: Request, chat_id: int, message_id: int) -> Response:
    """Помечает сообщение удалённым — только отправитель может удалить своё сообщение.

    Args:
        request: HTTP-запрос с данными текущего пользователя.
        chat_id: Идентификатор чата.
        message_id: Идентификатор сообщения.

    Returns:
        HTTP 204 после удаления сообщения.

    """
    ChatService().delete_message_for_rest(chat_id, message_id, cast("User", request.user))
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    request={
        "application/json": {
            "type": "object",
            "properties": {"content": {"type": "string"}},
            "required": ["content"],
        }
    },
    responses={
        200: MessageSerializer,
        403: OpenApiResponse(description="Нельзя редактировать чужое сообщение или нет доступа к чату"),
        404: OpenApiResponse(description="Сообщение не найдено или удалено"),
    },
    summary="Редактирование сообщения",
    tags=["chats"],
)
@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def edit_message_view(request: Request, chat_id: int, message_id: int) -> Response:
    """Обновляет текст сообщения — только отправитель может редактировать своё сообщение.

    Args:
        request: HTTP-запрос с данными текущего пользователя.
        chat_id: Идентификатор чата.
        message_id: Идентификатор сообщения.

    Returns:
        HTTP 200 с изменённым сообщением.

    Raises:
        ValidationError: Получены некорректные данные или нарушены правила операции.

    """
    content: str = (request.data.get("content") or "").strip()
    if not content:
        raise ValidationError({"content": "Текст сообщения не может быть пустым."})

    message = ChatService().edit_message_for_rest(chat_id, message_id, cast("User", request.user), content)
    return Response(MessageSerializer(message).data)
