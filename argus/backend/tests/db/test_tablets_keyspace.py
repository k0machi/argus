from typing import Annotated
from uuid import UUID

from coodie import PrimaryKey
from coodie.aio import Document

from argus.backend.db import map_tablets_keyspace
from argus.backend.models.keyspaces import TABLETS_KEYSPACE


class PinnedRow(Document):
    id: Annotated[UUID, PrimaryKey()]

    class Settings:
        name = "pinned_row"
        keyspace = TABLETS_KEYSPACE


class MainRow(Document):
    id: Annotated[UUID, PrimaryKey()]

    class Settings:
        name = "main_row"
        keyspace = "argus_main"


def test_moves_the_models_pinned_to_the_tablets_keyspace():
    map_tablets_keyspace([PinnedRow, MainRow], "argus_staging")

    assert PinnedRow._get_keyspace() == "argus_staging"
    assert MainRow._get_keyspace() == "argus_main"


def test_keeps_the_tablets_keyspace_by_default():
    class DefaultRow(Document):
        id: Annotated[UUID, PrimaryKey()]

        class Settings:
            name = "default_row"
            keyspace = TABLETS_KEYSPACE

    map_tablets_keyspace([DefaultRow], TABLETS_KEYSPACE)

    assert DefaultRow._get_keyspace() == TABLETS_KEYSPACE
