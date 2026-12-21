"""URL-маршруты приложения notifications."""

from __future__ import annotations

from django.urls import path

from apps.notifications.views import (
    email_subscription,
    in_app_notification_read,
    in_app_notifications_list,
    in_app_notifications_read_all,
    in_app_subscription,
    push_subscription,
    schedule_detail,
    schedules_list_create,
    vapid_public_key,
    vk_generate_link_token,
    vk_subscription,
)

urlpatterns = [
    path("schedules/", schedules_list_create, name="notification-schedules"),
    path("schedules/<int:schedule_id>/", schedule_detail, name="notification-schedule-detail"),
    path("vapid-public-key/", vapid_public_key, name="notification-vapid-public-key"),
    path("push-subscription/", push_subscription, name="notification-push-subscription"),
    path("email-subscription/", email_subscription, name="notification-email-subscription"),
    path("in-app-subscription/", in_app_subscription, name="notification-in-app-subscription"),
    path("in-app/", in_app_notifications_list, name="notification-in-app-list"),
    path("in-app/read-all/", in_app_notifications_read_all, name="notification-in-app-read-all"),
    path("in-app/<int:notification_id>/read/", in_app_notification_read, name="notification-in-app-read"),
    path("vk-subscription/", vk_subscription, name="notification-vk-subscription"),
    path("vk-subscription/generate-token/", vk_generate_link_token, name="notification-vk-generate-token"),
]
