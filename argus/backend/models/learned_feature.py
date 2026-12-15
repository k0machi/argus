from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from coodie import ClusteringKey, PrimaryKey
from coodie.aio import Document
from pydantic import Field


class UserLearnedFeature(Document):
    user_id: Annotated[UUID, PrimaryKey()]
    feature_id: Annotated[str, ClusteringKey()]
    learned_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    class Settings:
        name = "user_learned_feature_v1"
