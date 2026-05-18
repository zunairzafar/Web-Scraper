from tortoise import fields
from tortoise.models import Model


class Monitor(Model):
    id = fields.UUIDField(pk=True)
    project = fields.ForeignKeyField("models.Project", related_name="monitors")

    name = fields.CharField(max_length=255)
    url = fields.TextField()
    schedule = fields.CharField(max_length=100)  # cron string e.g. "0 * * * *"

    last_snapshot_hash = fields.CharField(max_length=64, null=True)  # MD5 of last HTML
    last_checked_at = fields.DatetimeField(null=True)
    is_active = fields.BooleanField(default=True)
    alert_on = fields.JSONField(default=list)  # which change types trigger alerts

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "monitors"

    def __str__(self) -> str:
        return f"{self.name} — {self.url}"