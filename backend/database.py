from tortoise import Tortoise
from loguru import logger
from config import settings


# All models registered here — Tortoise needs to know about them upfront
TORTOISE_ORM = {
    "connections": {
        "default": settings.database_url
    },
    "apps": {
        "models": {
            "models": [
                "models.project",
                "models.job",
                "models.page",
                "models.extracted_item",
                "models.workflow",
                "models.monitor",
                "models.alert",
                "aerich.models",  # aerich needs its own model registered
            ],
            "default_connection": "default",
        }
    },
}


async def init_db() -> None:
    logger.info("Connecting to database...")
    await Tortoise.init(config=TORTOISE_ORM)

    # Enable pgvector extension — must exist before any vector column is created
    conn = Tortoise.get_connection("default")
    await conn.execute_script("CREATE EXTENSION IF NOT EXISTS vector;")

    logger.info("Database connected and pgvector enabled")


async def close_db() -> None:
    logger.info("Closing database connections...")
    await Tortoise.close_connections()
    logger.info("Database connections closed")