# SPDX-License-Identifier: GPL-3.0-or-later
"""The whole model turned once around the head-foot axis: numbered PNG frames, and a video.

Run by Blender as a subprocess:
    blender -b --offline-mode --factory-startup --python-exit-code 1 -P turntable.py -- job.json

The camera moves and the model does not. The projection is orthographic and the scale is the
same in every frame, so one scale bar holds for all of them. "R" and "L" stay with the
patient's sides: they are placed again in each frame from the camera's direction.
"""

import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit import scene as kit
from mathutils import Matrix


def main():
    job = kit.read_job("turntable")
    out_dir = Path(job["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    studio = kit.Studio(job)
    studio.need_grid_for(studio.shown)

    points = studio.points(studio.shown)
    low, high = points.min(axis=0), points.max(axis=0)
    centre = (low + high) / 2
    # The cylinder around the axis that the model never leaves while it turns.
    radius = float(np.hypot(*(points[:, :2] - centre[:2]).T).max())
    studio.frame(centre, 2 * radius, float(high[2] - low[2]), radius)

    start, _ = kit.VIEWS[job["start"]]
    pictures = []
    for number in range(job["frames"]):
        # Counter-clockwise seen from above the head: from the front, the patient's left is next.
        angle = 360.0 * number / job["frames"]
        toward = Matrix.Rotation(math.radians(angle), 3, "Z") @ start
        facts = studio.look(toward, kit.HEAD)
        studio.legend(studio.shown, marked=True)
        layers = studio.draw(studio.shown, overlay=True)
        picture, cut = studio.mark(studio.picture(layers), layers, studio.shown)
        name = f"frame-{number:04d}.png"
        studio.save(picture, name)
        pictures.append(
            {"file": name, "angle_deg": round(angle, 3), **facts, "cut_face_pixels": cut}
        )
    extra = {"axis": "head-foot", "start": job["start"]}
    if job["fps"]:
        write_video(job, out_dir, [p["file"] for p in pictures])
        extra |= {"video": "turntable.mp4", "fps": job["fps"]}
    studio.finish(pictures, dict.fromkeys(studio.shown, "shown"), extra)


def write_video(job, out_dir, frames):
    """Join the finished frames. The PNG files stay the exact record; the video is lossy."""
    scene = bpy.data.scenes.new("video")
    strips = scene.sequence_editor_create().strips
    strip = strips.new_image("frames", str(out_dir / frames[0]), 1, 1)
    for name in frames[1:]:
        strip.elements.append(name)
    strip.frame_final_duration = len(frames)
    scene.frame_start, scene.frame_end = 1, len(frames)
    scene.view_settings.view_transform = "Standard"
    render = scene.render
    render.resolution_x, render.resolution_y = job["width"], job["height"]
    render.resolution_percentage = 100
    render.fps = job["fps"]
    render.use_stamp = False
    render.image_settings.media_type = "VIDEO"
    video = render.ffmpeg
    video.format, video.codec, video.constant_rate_factor = "MPEG4", "H264", "HIGH"
    video.audio_codec = "NONE"
    render.filepath = str(out_dir / "turntable.mp4")
    render.use_file_extension = False
    bpy.ops.render.render(animation=True, scene=scene.name)


main()
