from tortoise import fields
from tortoise.models import Model


class Alert(Model):
    id = fields.UUIDField(pk=True)
    monitor = fields.ForeignKeyField("models.Monitor", related_name="alerts")

    change_type = fields.CharField(
        max_length=30,
        # new_content | price_change | element_removed | text_changed
    )

    diff_summary = fields.TextField(null=True)    # human readable summary of change
    previous_value = fields.TextField(null=True)  # what it was before
    current_value = fields.TextField(null=True)   # what it is now

    triggered_at = fields.DatetimeField(auto_now_add=True)
    is_read = fields.BooleanField(default=False)

    class Meta:
        table = "alerts"

    def __str__(self) -> str:
        return f"{self.change_type} — {self.monitor_id}"