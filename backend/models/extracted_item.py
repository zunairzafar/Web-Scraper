from tortoise import fields
from tortoise.models import Model


class ExtractedItem(Model):
    id = fields.UUIDField(pk=True)
    page = fields.ForeignKeyField("models.Page", related_name="extracted_items")

    item_type = fields.CharField(
        max_length=20,
        default="other"
        # product | profile | job | article | review | other
    )

    raw_data = fields.TextField()           # raw text before AI processing
    structured_json = fields.JSONField(null=True)  # clean AI output as JSON
    confidence_score = fields.FloatField(null=True)  # how confident the AI was

    # 384-dim vector stored as JSON array for now
    # Phase 3 will upgrade this to a proper pgvector column
    embedding = fields.JSONField(null=True)

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "extracted_items"

    def __str__(self) -> str:
        return f"{self.item_type} — {self.id}"