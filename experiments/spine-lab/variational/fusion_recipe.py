"""Reusable final pass on verified v15 inputs. No implicit data or output paths."""

from dataclasses import dataclass

import companion
import fusion
import margins
import numpy as np
import twin


@dataclass(frozen=True)
class Result:
    edit: margins.Decision
    fields: dict[str, np.ndarray]


def fit(refs, views, fixed, rule):
    """Compose the readers and geometric proposal. Callers enforce contact and label checks."""
    if rule not in fusion.RULES:
        raise ValueError("Unknown fusion rule")
    profiles, dual, extra = companion.sample(refs, views, fixed)
    test = twin.inspect_sites(refs, views, fixed, profiles, dual, extra)
    samples, axes = fusion.sample(refs, views, profiles, dual, extra, test, fixed)
    model = fusion.Model(refs, profiles, dual, extra, test, fixed, samples, axes)
    edit = model.edit(rule)
    margins.verify(refs, edit, edit.step)
    if np.any(edit.allowed & ~model.prior.support) or np.any(edit.allowed & fixed):
        raise ValueError("Motion outside trusted profile support")
    return Result(
        edit,
        {
            "profiles": profiles,
            "dual": dual,
            "extra": extra,
            "test": test,
            "axes": axes,
            "chart": samples,
            "context": model.context,
            "auxiliary": model.auxiliary,
            "geometric": model.geometric,
        },
    )
