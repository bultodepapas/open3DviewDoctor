---
name: kind-other
description: What to say and do with images that the pipeline does not use, such as ultrasound, mammography, PET and other nuclear medicine, fluoroscopy and angiography, screenshots, and photos or scans of film. Use it when a study holds none or only some CT or MR series.
license: Apache-2.0
---

# Images the software does not use, whatever they show

Only original CT and MR series are used for a 3D model. Everything else is left out, with a reason. That is a correct result. Say it plainly, without an apology and without blaming the images.

> EN: The software uses CT and MRI series only. These images are of another kind, so there is no 3D model of them.
>
> ES: El programa solo usa series de TC y RM. Estas imágenes son de otro tipo, así que no hay un modelo 3D de ellas.

## What the tools do

- A DICOM series of another kind appears in `list_series` with the role `rejected` and the reason `not_ct_or_mr`. The `text` of `modality` names the kind, such as `US`, `MG`, `PT`, `NM`, `XA`, `RF` or `SC`. For `OT` and `other` the kind is not known: do not guess it.
- If nothing else is there, `chosen_stack_id` is absent and `build_model` returns `refused`. Do not call it with a `task` to get past this.
- If the study holds a usable CT or MR series as well, the rules choose it. Go on with it, and mention once that the other images were left out.
- `study_unreadable` means that no DICOM or NIfTI file was found, as with a folder of photos, a PDF or a video.

## By kind

| Kind | Why there is no model | What you can offer |
| --- | --- | --- |
| Ultrasound | Flat pictures without a known position in space | Nothing. Say so |
| Mammography, tomosynthesis | A projection, or a stack with poor depth | Nothing. Say so |
| PET, nuclear medicine | It shows activity and has no sharp surfaces | In a PET/CT the CT part can be used, without the activity |
| Fluoroscopy, angiography | Projections, often moving | Nothing. A CT or MR of the vessels is a different study and can be tried if it exists |
| X-ray | See `kind-xray` | See there |
| Screenshots inside a DICOM file | Position and scale are often lost | The original series, if the person has the full set of files |
| JPEG or PNG images of slices | No position, no scale, no calibrated brightness | Not supported yet. The original DICOM files |
| Photos or scans of film | The same, and distorted | Not supported yet. The original DICOM files |
| A report, or a few pictures in a PDF | No volume | Nothing. Do not read the report |

Reading image files with a scale confirmed by the person is planned (docs/roadmap.md, phase 7) and not built.

## The one useful suggestion

For photos, screenshots and single pictures of a CT or MR, the original files help more than any program:

> EN: You can ask the place that made the scan for the original files, called DICOM. The software can read those if they are CT or MRI.
>
> ES: Puede pedir los archivos originales, llamados DICOM, en el lugar donde se hizo el estudio. El programa puede leerlos si son de TC o RM.

This is about files. Never extend it to "have another scan made".

## Traps

- **An approximate scale is no scale.** Do not ask the person for a guess of the slice distance to get a model going. No tool takes one.
- **Name the kind only from `modality`.** `not_stated` belongs to a file that may well be CT or MR; see `read-series`.
- **PET/CT**: say clearly that the model comes from the CT part and that the activity was not used.
- **You cannot view an image that is pasted into the conversation as part of this work.** If someone shares one, do not describe it, even if you are able to see it. No tool result supports what you would say.
- **Do not send images to another service**, and do not recommend one.

## Never say

- What an ultrasound, a mammogram, a PET scan or a photo shows, or that it shows nothing.
- That bright areas in a PET scan mean cancer, or that dark ones do not.
- That the examination was the wrong one, or that a CT or MRI should be done.
- That a model from a photo would be "roughly right".
