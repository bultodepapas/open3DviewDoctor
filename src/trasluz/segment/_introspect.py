"""Runs inside the model environment: prints, as one JSON line, what is installed there.

Called as ``python _introspect.py <task>``. Uses only the standard library and the
packages of that environment. It must never be imported by the pipeline.
"""

import importlib.metadata
import json
import platform
import sys


def version(package):
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def snomed_codes():
    from totalsegmentator.dicom_utils import load_snomed_mapping

    codes = {}
    for key, entry in load_snomed_mapping().items():
        kind = entry["property_type"]
        if kind["scheme"] == "SCT" and kind["value"]:
            codes[key] = kind["value"]
    return codes


def weight_sets(task):
    """Which weight folders each way of running ``task`` needs, and the classes of each part."""
    from totalsegmentator import map_to_binary as m
    from totalsegmentator.map_tasks_config import TASK_CONFIGS, TASK_ID_WEIGHTS_CONFIGS

    def folder(task_id):
        info = TASK_ID_WEIGHTS_CONFIGS[task_id]
        rel = info.get("rel_path")
        return (str(rel) + "/" if rel else "") + info["foldername"]

    if "sub_modes" not in TASK_CONFIGS[task]:  # one network, no low-resolution twin
        config = TASK_CONFIGS[task]
        classes = sorted(m.class_map[task].values())
        return {
            "full": [{"folder": folder(config["task_id"]), "classes": classes}],
            "fast": None,
            "region": None,
            "body": None,
            "full_mm": config["resample"],
            "fast_mm": None,
        }
    modes = TASK_CONFIGS[task]["sub_modes"]
    is_mr = task.endswith("_mr")
    names = m.map_taskid_to_partname_mr if is_mr else m.map_taskid_to_partname_ct
    parts = m.class_map_parts_mr if is_mr else m.class_map_5_parts
    ids = modes["default"]["task_id"]
    return {
        "full": [{"folder": folder(i), "classes": sorted(parts[names[i]].values())} for i in ids],
        "fast": folder(modes["fast"]["task_id"]),
        # Model that finds the region when only some classes are requested.
        "region": folder(852 if is_mr else 298),
        "body": None if is_mr else folder(300),
        "full_mm": modes["default"]["resample"],
        "fast_mm": modes["fast"]["resample"],
    }


def gpu():
    try:
        import pynvml
    except ImportError:
        return None
    try:
        pynvml.nvmlInit()
        h = pynvml.nvmlDeviceGetHandleByIndex(0)
        name, driver = pynvml.nvmlDeviceGetName(h), pynvml.nvmlSystemGetDriverVersion()
        text = [x.decode() if isinstance(x, bytes) else x for x in (name, driver)]
        total = pynvml.nvmlDeviceGetMemoryInfo(h).total
        return {"name": text[0], "driver": text[1], "total_mb": round(total / 2**20)}
    except pynvml.NVMLError:  # no card or no driver
        return None


def main():
    task = sys.argv[1]

    import torch
    from totalsegmentator.config import get_weights_dir
    from totalsegmentator.registry import (
        get_task_classes,
        list_tasks,
        requires_license,
        task_modality,
    )

    print(
        json.dumps(
            {
                "versions": {
                    "TotalSegmentator": version("TotalSegmentator"),
                    "torch": torch.__version__,
                    "nnunetv2": version("nnunetv2"),
                    "cuda": torch.version.cuda,
                    "python": platform.python_version(),
                },
                "gpu": gpu(),
                "task": task,
                "modality": task_modality(task),
                "licence_required": requires_license(task),
                "licensed_tasks": [t["name"] for t in list_tasks() if t["license_required"]],
                "classes": {str(k): v for k, v in get_task_classes(task).items()},
                "snomed": snomed_codes(),
                "weights_dir": str(get_weights_dir()),
                "weights": weight_sets(task),
            }
        )
    )


if __name__ == "__main__":
    main()
