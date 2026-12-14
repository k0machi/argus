from datetime import UTC, datetime
from time import time
from typing import Annotated, Optional
from uuid import UUID

from cassandra.util import uuid_from_time
from coodie import ClusteringKey, PrimaryKey, TimeUUID
from coodie.aio import Document
from pydantic import Field


class ArgusMonitoredTest(Document):
    test_id: Annotated[UUID, PrimaryKey()]
    added_by: Optional[UUID] = None
    added_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source: str = ""
    excluded: bool = False

    class Settings:
        name = "argus_monitored_test_v1"


class ArgusMonitoredGroup(Document):
    group_id: Annotated[UUID, PrimaryKey()]
    added_by: Optional[UUID] = None
    added_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source: str = ""

    class Settings:
        name = "argus_monitored_group_v1"


def queue_time_uuid() -> UUID:
    """Return a time UUID of the current wall-clock time, with a random node and clock sequence."""
    return uuid_from_time(time())


class ArgusInvestigationQueue(Document):
    day: Annotated[str, PrimaryKey()]
    queued_at: Annotated[UUID, TimeUUID(), ClusteringKey()] = Field(default_factory=queue_time_uuid)
    run_id: UUID
    run_type: str
    test_id: Optional[UUID] = None
    build_id: str
    build_url: str
    build_number: Optional[int] = None
    status: str
    end_time: Optional[datetime] = None

    class Settings:
        name = "argus_investigation_queue_v1"
