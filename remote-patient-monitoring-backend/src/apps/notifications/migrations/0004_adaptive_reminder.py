"""Добавляет журнал решений об адаптивной отправке."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notifications", "0003_add_vk_channel_and_link_token")]
    operations = [
        migrations.AddField(
            model_name="notificationschedule", name="strategy",
            field=models.CharField(choices=[("static", "По расписанию"), ("heuristic", "Эвристический"), ("discounted_ucb", "Адаптивный (D-UCB)")], default="static", max_length=20),
        ),
        migrations.CreateModel(
            name="AdaptiveReminder",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("local_date", models.DateField()),
                ("hour", models.PositiveSmallIntegerField()),
                ("strategy", models.CharField(choices=[("static", "По расписанию"), ("heuristic", "Эвристический"), ("discounted_ucb", "Адаптивный (D-UCB)")], max_length=20)),
                ("dispatched_at", models.DateTimeField(auto_now_add=True)),
                ("sent", models.BooleanField(default=False)),
                (
                    "schedule",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="notifications.notificationschedule"),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("schedule", "local_date"), name="unique_adaptive_reminder_day"),
                ],
            },
        ),
    ]
