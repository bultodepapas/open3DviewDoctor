# Lumbar MRI agent kit

Open `guide.html` locally. Search for a landmark or guide ID, then choose **Use in prompt** and a role. **Full guide** restores the complete reference. This kit contains general instructions and source links. It contains no study, biomedical measurements, credentials or runnable Blender instructions.

## Build a prompt

The scripts use the Python 3.11+ standard library. Run them from the extracted folder.

```bash
python3 context8.py reader S02 S03 B03 B04
python3 context8.py mapper M02 M03 M06 M07
python3 context8.py operator B07 B08 B09 N05
python3 context8.py auditor N03 N04 N08 N09
python3 context8.py reader S B M N
python3 guide8.py updated-guide.html
```

The first command argument selects a role. Supply guide prefixes for whole chapters or IDs for individual topics. Omitting the topic list includes all four guides. Each focused prompt also includes acquisition, presentation, spatial correspondence, mixed tissue and unit checks. Keep the source links in the field guides for verification. The generated prompt removes the external URLs to keep the text short.

## Recommended sequence

1. Ask the reader for the native sequence, an anatomical landmark and an alternative explanation.
2. Ask the mapper to separate supported boundaries from uncertain or inferred segments.
3. Have the operator propose an inspection using only verified geometry and measurements.
4. Ask an independent auditor what would invalidate the proposed interpretation. Preserve the original whenever support is incomplete.

A sample operator question is “Which two features distinguish the inner seam of the extensor group from its medial border, and which adjacent plane would settle the uncertainty?” An example audit question is “Can this color bar support the requested quantity? Identify the missing units or calibration and state what can still be described.”

Use a separate, constrained tool contract for any deployment. An agent answer is advisory. It cannot authorize a mesh mutation, measurement, diagnosis, level or side. Teaching examples describe general relationships. Never transfer the example's coordinates to a new model or send private images to a reference website.
