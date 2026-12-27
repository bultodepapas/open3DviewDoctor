"""Workspaces with synthetic studies only. The phantom's own labels stand in for a model."""

import pytest
from tools_helpers import OPEN, make_workspace, ok

from trasluz.phantoms import chiral_block
from trasluz.tools import Registry
from trasluz.tools.admin import add_phantom, swapped_trunk


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Study 1 is complete, study 2 is stopped by gate 2. Shared by tests that only read."""
    root = tmp_path_factory.mktemp("ws")
    entries = [add_phantom(root, "a", chiral_block()), add_phantom(root, "b", swapped_trunk())]
    workspace = make_workspace(
        root, entries, OPEN.model_copy(update={"max_calls": 10_000, "max_frames": 10_000})
    )
    registry = Registry(workspace, caller="fixture")
    results = [
        ok(registry.call("build_model", {"study_id": s["study_id"]}))
        for s in ok(registry.call("list_studies"))["studies"]
    ]
    return registry, results


@pytest.fixture
def one_study(tmp_path):
    """A workspace factory: one phantom that has not been built, under any policy."""

    def make(policy=OPEN, **registry_options):
        workspace = make_workspace(tmp_path, [add_phantom(tmp_path, "a", chiral_block())], policy)
        return Registry(workspace, **registry_options)

    return make
