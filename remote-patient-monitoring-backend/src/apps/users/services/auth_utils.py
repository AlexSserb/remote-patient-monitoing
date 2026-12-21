"""Сервисный слой: OTP, подписанные токены первого шага, JWT-блэклист, email."""

from __future__ import annotations

import logging
import secrets
from datetime import UTC, datetime
from typing import Any

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.core.mail import send_mail
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.tokens import RefreshToken, TokenError

logger = logging.getLogger(__name__)

# Соль для подписи pre_auth_token (уникальна для данного назначения)
_PRE_AUTH_SALT = "pre_auth_v1"
# Время жизни pre_auth_token и OTP в секундах
_PRE_AUTH_MAX_AGE = 300
_OTP_TTL = 300


def generate_and_store_otp(user_id: int) -> str:
    """Генерирует криптографически стойкий 6-значный OTP и сохраняет его в кэше.

    Args:
        user_id: Идентификатор пользователя.

    Returns:
        Строка с результатом операции.

    """
    code = f"{secrets.randbelow(1_000_000):06d}"
    cache.set(f"otp:{user_id}", code, timeout=_OTP_TTL)
    return code


def verify_and_consume_otp(user_id: int, code: str) -> bool:
    """Проверяет OTP по значению в кэше и удаляет его при успехе (одноразовое использование).

    Args:
        user_id: Идентификатор пользователя.
        code: Одноразовый код, полученный от пользователя.

    Returns:
        True при успешном выполнении операции.

    """
    key = f"otp:{user_id}"
    stored: str | None = cache.get(key)
    # secrets.compare_digest защищает от timing-атак при сравнении кодов
    if stored is not None and secrets.compare_digest(stored, code):
        cache.delete(key)
        return True
    return False


def create_pre_auth_token(user_id: int) -> str:
    """Создаёт подписанный Django-signing токен первого шага аутентификации.

    Args:
        user_id: Идентификатор пользователя.

    Returns:
        Строка с результатом операции.

    """
    return signing.dumps({"uid": user_id}, salt=_PRE_AUTH_SALT)


def decode_pre_auth_token(token: str) -> int:
    """Декодирует и верифицирует pre_auth_token, возвращает user_id или бросает ValueError.

    Args:
        token: Токен для проверки или привязки.

    Returns:
        Идентификатор пользователя из проверенного токена.

    Raises:
        ValueError: Входное значение не прошло проверку.

    """
    try:
        data: dict[str, Any] = signing.loads(
            token,
            salt=_PRE_AUTH_SALT,
            max_age=_PRE_AUTH_MAX_AGE,
        )
    except signing.SignatureExpired as exc:
        msg = "Pre-auth token has expired"
        raise ValueError(msg) from exc
    except signing.BadSignature as exc:
        msg = "Pre-auth token is invalid"
        raise ValueError(msg) from exc
    return int(data["uid"])


def blacklist_refresh_token(raw_refresh: str) -> None:
    """Добавляет JTI refresh-токена в кэш-блэклист с TTL равным оставшемуся времени жизни.

    Args:
        raw_refresh: Строковое представление токена обновления.

    Raises:
        ValueError: Входное значение не прошло проверку.

    """
    # SimpleJWT принимает исходную строку токена, хотя его аннотация описывает Token.
    try:
        token = RefreshToken(raw_refresh)  # ty: ignore[invalid-argument-type]
    except TokenError as exc:
        msg = "Invalid refresh token"
        raise ValueError(msg) from exc

    jti: str = token[jwt_settings.JTI_CLAIM]
    exp: int = token["exp"]
    # Рассчитываем оставшееся время жизни, чтобы кэш автоматически удалил запись
    ttl = max(0, exp - int(datetime.now(tz=UTC).timestamp()))
    if ttl > 0:
        cache.set(f"blacklist:jti:{jti}", "1", timeout=ttl)


def is_refresh_token_blacklisted(jti: str) -> bool:
    """Проверяет наличие JTI в кэш-блэклисте.

    Args:
        jti: Идентификатор токена обновления.

    Returns:
        Результат проверки в виде булева значения.

    """
    return cache.get(f"blacklist:jti:{jti}") is not None


def _build_token_pair(user_id: int) -> dict[str, str]:
    """Создаёт новую пару JWT-токенов с заданным user_id без обращения к базе данных."""
    refresh = RefreshToken()
    refresh[jwt_settings.USER_ID_CLAIM] = user_id
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def issue_token_pair(user: Any) -> dict[str, str]:
    """Выпускает пару JWT access/refresh для переданного объекта пользователя.

    Args:
        user: Пользователь, от имени которого выполняется операция.

    Returns:
        Словарь с токенами access и refresh.

    """
    return _build_token_pair(user.pk)


def rotate_refresh_token(raw_refresh: str) -> dict[str, str]:
    """Ротирует refresh-токен: проверяет блэклист, инвалидирует старый, выпускает новую пару.

    Args:
        raw_refresh: Строковое представление токена обновления.

    Returns:
        Словарь с новой парой токенов access и refresh.

    Raises:
        ValueError: Входное значение не прошло проверку.

    """
    try:
        old_token = RefreshToken(raw_refresh)  # ty: ignore[invalid-argument-type]
    except TokenError as exc:
        msg = "Invalid refresh token"
        raise ValueError(msg) from exc

    jti: str = old_token[jwt_settings.JTI_CLAIM]

    if is_refresh_token_blacklisted(jti):
        msg = "Refresh token has been revoked"
        raise ValueError(msg)

    user_id: int = old_token[jwt_settings.USER_ID_CLAIM]

    # Инвалидируем старый токен до выпуска нового для предотвращения параллельного использования
    exp: int = old_token["exp"]
    ttl = max(0, exp - int(datetime.now(tz=UTC).timestamp()))
    if ttl > 0:
        cache.set(f"blacklist:jti:{jti}", "1", timeout=ttl)

    return _build_token_pair(user_id)


def send_otp_email(email: str, otp: str) -> None:
    """Отправляет одноразовый код подтверждения входа на указанный email.

    Args:
        email: Адрес электронной почты.
        otp: Одноразовый код подтверждения.

    """
    send_mail(
        subject="Код подтверждения входа",
        message=f"Ваш код подтверждения: {otp}\n\nКод действителен 5 минут.",
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[email],
        fail_silently=False,
    )
    logger.info("OTP email sent to %s", email)


# Время жизни OTP и ожидающего адреса при смене email
_EMAIL_CHANGE_TTL = 300


def generate_and_store_email_change_otp(user_id: int, new_email: str) -> str:
    """Генерирует OTP для смены email и сохраняет код и новый адрес в кэше.

    Args:
        user_id: Идентификатор пользователя.
        new_email: Новый адрес электронной почты.

    Returns:
        Строка с результатом операции.

    """
    code = f"{secrets.randbelow(1_000_000):06d}"
    cache.set(f"email_change_otp:{user_id}", code, timeout=_EMAIL_CHANGE_TTL)
    cache.set(f"email_change_pending:{user_id}", new_email, timeout=_EMAIL_CHANGE_TTL)
    return code


def verify_and_consume_email_change_otp(user_id: int, code: str) -> str | None:
    """Проверяет OTP смены email и возвращает новый адрес при успехе, иначе None.

    Args:
        user_id: Идентификатор пользователя.
        code: Код для подтверждения нового адреса.

    Returns:
        Найденный объект либо None при отсутствии результата.

    """
    otp_key = f"email_change_otp:{user_id}"
    email_key = f"email_change_pending:{user_id}"
    stored_otp: str | None = cache.get(otp_key)
    stored_email: str | None = cache.get(email_key)
    if stored_otp is None or stored_email is None:
        return None
    # secrets.compare_digest защищает от timing-атак
    if not secrets.compare_digest(stored_otp, code):
        return None
    # Удаляем ключи одной командой — код одноразовый
    cache.delete_many([otp_key, email_key])
    return stored_email


def send_email_change_otp(new_email: str, otp: str) -> None:
    """Отправляет код подтверждения смены email на новый адрес.

    Args:
        new_email: Новый адрес электронной почты.
        otp: Одноразовый код подтверждения.

    """
    send_mail(
        subject="Подтверждение смены email",
        message=f"Ваш код подтверждения смены email: {otp}\n\nКод действителен 5 минут.",
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[new_email],
        fail_silently=False,
    )
    logger.info("Email change OTP sent to %s", new_email)


# Время жизни OTP при смене пароля
_PASSWORD_RESET_TTL = 300


def generate_and_store_password_reset_otp(user_id: int) -> str:
    """Генерирует OTP для смены пароля и сохраняет его в кэше.

    Args:
        user_id: Идентификатор пользователя.

    Returns:
        Строка с результатом операции.

    """
    code = f"{secrets.randbelow(1_000_000):06d}"
    cache.set(f"password_reset_otp:{user_id}", code, timeout=_PASSWORD_RESET_TTL)
    return code


def verify_and_consume_password_reset_otp(user_id: int, code: str) -> bool:
    """Проверяет OTP смены пароля и удаляет его при успехе.

    Args:
        user_id: Идентификатор пользователя.
        code: Код для подтверждения смены пароля.

    Returns:
        True при успешном выполнении операции.

    """
    key = f"password_reset_otp:{user_id}"
    stored: str | None = cache.get(key)
    # secrets.compare_digest защищает от timing-атак
    if stored is not None and secrets.compare_digest(stored, code):
        cache.delete(key)
        return True
    return False


def send_password_reset_otp(email: str, otp: str) -> None:
    """Отправляет код подтверждения смены пароля на email пользователя.

    Args:
        email: Адрес электронной почты.
        otp: Одноразовый код подтверждения.

    """
    send_mail(
        subject="Подтверждение смены пароля",
        message=f"Ваш код подтверждения смены пароля: {otp}\n\nКод действителен 5 минут.",
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[email],
        fail_silently=False,
    )
    logger.info("Password reset OTP sent to %s", email)
