from argus.backend.db import USED_MODELS
from argus.backend.plugins.loader import all_plugin_models
from argus.backend.service.staging_snapshot import TABLE_SCOPES, Scope

MODEL_TABLES = {model.table_name() for model in [*USED_MODELS, *all_plugin_models(True)]}


def test_every_model_table_has_a_scope():
    assert sorted(MODEL_TABLES - TABLE_SCOPES.keys()) == []


def test_every_scope_names_a_model_table():
    assert sorted(TABLE_SCOPES.keys() - MODEL_TABLES) == []


def test_keyed_scopes_name_their_key_column():
    unkeyed = {Scope.CATALOG, Scope.DERIVED, Scope.SKIP, Scope.SCT_EVENT, Scope.RESULT}
    assert [table for table, (scope, key) in TABLE_SCOPES.items() if scope not in unkeyed and not key] == []
