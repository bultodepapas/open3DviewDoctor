"""Design tokens: anatomical colours, trust encodings and interface values.

``design/tokens.json`` at the top of the repository is the source of truth. The
copy in ``resources/`` ships with the package and is written by ``design/build.py``.
"""

from .palette import colour_for, load_tokens, system_of

__all__ = ["colour_for", "load_tokens", "system_of"]
