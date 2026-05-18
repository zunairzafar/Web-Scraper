from tortoise import fields
from tortoise.models import Model


class Page(Model):
    id = fields.UUIDField(pk=True)
    job = fields.ForeignKeyField("models.Job", related_name="pages")

    url = fields.TextField()
    html_snapshot = fields.TextField(null=True)   # raw HTML stored for re-extraction
    screenshot_path = fields.TextField(null=True) # path to saved screenshot file

    status_code = fields.IntField(null=True)      # HTTP status the browser saw
    load_time_ms = fields.IntField(null=True)     # how long the page took to load
    crawled_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "pages"

    def __str__(self) -> str:
        return self.url