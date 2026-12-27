"""The self-hosted application: upload, automatic job, results and chat in one page.

Everything it does with a study it does through the pipeline and ``trasluz.tools``. See
docs/app.md.
"""

from .server import AppServer, make_app, run_app, set_password

__all__ = ["AppServer", "make_app", "run_app", "set_password"]
