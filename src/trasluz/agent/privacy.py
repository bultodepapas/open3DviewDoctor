"""The last look at the bytes that are about to leave.

What a request holds is decided by how it is built (``messages.UserTurn``: results of the
registry, and typed text). This is a second barrier behind that and behind the registry's own.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Iterable

from trasluz.tools import Workspace

from .chatgpt_account import AccountFile
from .config import ProviderConfig

#: Shorter strings ("/" as a home folder) are in every text.
_MIN_LENGTH = 5


def without_pictures(body: bytes, pictures: Iterable[bytes]) -> bytes:
    """The body with the pictures that were put into it taken out again: the rest is text. A few
    letters of a path can stand in a million letters of base64 by chance."""
    for png in pictures:
        body = body.replace(base64.b64encode(png), b"")
    return body


def holds_private_text(body: bytes, workspace: Workspace, config: ProviderConfig) -> bool:
    """Whether the API key or a token, or a folder of the workspace or of its studies, is in the
    body."""
    text = body.decode("utf-8", errors="replace")
    private = [*workspace.private_strings(), *filter(None, [config.api_key])]
    if config.account_file is not None:
        private += AccountFile(config.account_file).secrets()
    # As they are, and as they look inside JSON text and inside JSON text within JSON text.
    for value in private:
        if len(value) < _MIN_LENGTH:
            continue
        once = json.dumps(value, ensure_ascii=False)[1:-1]
        twice = json.dumps(once, ensure_ascii=False)[1:-1]
        if any(form in text for form in {value, once, twice}):
            return True
    return False


def personal_study_offered(workspace: Workspace) -> bool:
    return any(entry.data_class == "personal" for entry in workspace.studies().values())
