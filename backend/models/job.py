from enum import StrEnum
from tortoise import fields
from tortoise.models import Model


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class Job(Model):
    id = fields.UUIDField(pk=True)
    project = fields.ForeignKeyField("models.Project", related_name="jobs")

    url = fields.TextField()
    goal = fields.TextField()

    status = fields.CharEnumField(JobStatus, default=JobStatus.PENDING)

    agent_plan = fields.JSONField(null=True)
    pages_crawled = fields.IntField(default=0)
    items_extracted = fields.IntField(default=0)

    started_at = fields.DatetimeField(null=True)
    completed_at = fields.DatetimeField(null=True)
    error_message = fields.TextField(null=True)

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "jobs"

    def __str__(self) -> str:
        return f"{self.goal[:50]} — {self.status}"