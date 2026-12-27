"""The modeller's bench: what an agent that models can choose, and how a script weighs each choice.

An agent surveys the study, builds one structure in several ways (a *recipe* each), has every
result compared with the images, also with series that had no part in it, and keeps one. Nothing
here says that a shape is measured: the bench makes candidates and numbers, the checks of
``trasluz.modeler`` decide. See docs/bench.md.
"""

from .build import Built, build
from .case import Case, View
from .recipe import Recipe
from .score import Scores, score
from .survey import Survey, survey

__all__ = ["Built", "Case", "Recipe", "Scores", "Survey", "View", "build", "score", "survey"]
