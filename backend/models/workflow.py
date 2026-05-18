from tortoise import fields
from tortoise.models import Model


class Workflow(Model):
    id = fields.UUIDField(pk=True)
    project = fields.ForeignKeyField("models.Project", related_name="workflows")

    name = fields.CharField(max_length=255)
    description = fields.TextField(null=True)
    steps_json = fields.JSONField(null=True)  # full React Flow graph saved here

    created_at = fields.DatetimeField(auto_now_add=True)
    last_run_at = fields.DatetimeField(null=True)

    class Meta:
        table = "workflows"

    def __str__(self) -> str:
        return self.name


class WorkflowRun(Model):
    id = fields.UUIDField(pk=True)
    workflow = fields.ForeignKeyField("models.Workflow", related_name="runs")

    status = fields.CharField(max_length=20, default="pending")
    started_at = fields.DatetimeField(null=True)
    completed_at = fields.DatetimeField(null=True)
    items_extracted = fields.IntField(default=0)
    error_message = fields.TextField(null=True)

    class Meta:
        table = "workflow_runs"