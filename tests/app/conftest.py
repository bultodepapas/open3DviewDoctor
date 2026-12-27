"""The application on a port of this machine, with phantoms only."""

import os
import threading

import pytest
from app_helpers import PASSWORD, Page, stop

from trasluz.app import make_app
from trasluz.modeler import sandbox


@pytest.fixture
def start(tmp_path, monkeypatch):
    """Starts applications, by default on the same data directory, and stops them all."""
    for name in ("TRASLUZ_BLENDER", "TRASLUZ_GPU_RUN", "TRASLUZ_TOTALSEG_BIN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TRASLUZ_BLENDER", str(tmp_path / "there-is-no-blender"))
    for found in (sandbox.blender, sandbox.obstacle):
        found.cache_clear()
    before = os.umask(0o077)  # as the command does
    running = []

    def start(data=tmp_path / "data", *, worker=True, login=True, **options):
        app = make_app(data, **options)
        threading.Thread(target=app.serve_forever, daemon=True).start()
        running.append(app)
        if worker:
            app.start_worker()
        page = Page(app)
        if login and app.auth.setup_code:
            page.set_up()
        elif login:
            page.log_in(PASSWORD)
        return page

    yield start
    for app in running:
        stop(app)
    os.umask(before)
