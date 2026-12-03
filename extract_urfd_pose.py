import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

import mediapipe as mp
from mediapipe.tasks.python import vision
import numpy as np
from PIL import Image, ImageDraw

from download_urfd import SEQUENCES
from prepare_urfd import ROOT, RAW, SOURCES, load_labels


POSE = ROOT / "pose"
PREVIEW = ROOT / "preview"
MODEL = ROOT / "models" / "pose_landmarker_full.task"
CONNECTIONS = [(11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
               (11, 23), (12, 24), (23, 24), (23, 25), (25, 27),
               (24, 26), (26, 28), (27, 29), (29, 31), (28, 30), (30, 32),
               (15, 17), (15, 19), (15, 21), (16, 18), (16, 20), (16, 22),
               (8, 6), (6, 5), (5, 4), (4, 0), (0, 1), (1, 2), (2, 3), (3, 7), (9, 10)]


def metrics(points):
    visible = points[:, 3] >= .5
    xy = points[:, :2] * [640, 480]
    width, height = np.ptp(xy[visible], axis=0) if visible.sum() >= 2 else (0, 0)
    ratio = width / height if height else np.nan
    angle = np.nan
    if visible[[11, 12, 23, 24]].all():
        dx, dy = xy[[11, 12]].mean(axis=0) - xy[[23, 24]].mean(axis=0)
        if dx or dy:
            angle = np.degrees(np.arctan2(abs(dx), abs(dy)))
    return ratio, angle, points[:, 3].mean()


def draw_frame(image, points, path):
    draw = ImageDraw.Draw(image)
    xy = [tuple(point[:2] * [640, 480]) for point in points]
    if np.isfinite(points).all():
        for a, b in CONNECTIONS:
            if min(points[a, 3], points[b, 3]) >= .5:
                draw.line([xy[a], xy[b]], fill="#67ebff", width=3)
        for (x, y), point in zip(xy, points):
            if point[3] >= .5:
                draw.ellipse((x-3, y-3, x+3, y+3), fill="#ffda62")
    image.save(path, quality=88)


def extract(sequence, labels):
    archive = RAW / f"{sequence}-cam0-rgb.zip"
    output = POSE / f"{sequence}.npz"
    if output.exists() and output.stat().st_mtime >= max(archive.stat().st_mtime, MODEL.stat().st_mtime,
                                                         Path(__file__).stat().st_mtime):
        return sequence
    options = vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=MODEL.read_bytes()),
        running_mode=vision.RunningMode.IMAGE)
    with ZipFile(archive) as source, vision.PoseLandmarker.create_from_options(options) as model:
        members = {}
        for name in source.namelist():
            match = re.fullmatch(rf"{sequence}-cam0-rgb-(\d+)\.png", Path(name).name)
            if match:
                number = int(match[1])
                if number in members:
                    raise ValueError(f"{sequence}: repeated frame {number}")
                members[number] = name
        frames = sorted(members)
        if not frames:
            raise ValueError(f"{sequence}: no RGB frames")
        landmarks = np.full((len(frames), 33, 5), np.nan, dtype=np.float32)
        features = np.full((len(frames), 3), np.nan, dtype=np.float32)
        raw = [labels.get((sequence, number), "") for number in frames]
        previews = {next(i for i, label in enumerate(raw) if label == value)
                    for value in ("0", "1") if value in raw}
        previews.add(len(frames) // 2)
        for index, number in enumerate(frames):
            with Image.open(BytesIO(source.read(members[number]))) as png:
                if png.size != (640, 480):
                    raise ValueError(f"{sequence}: unexpected size at frame {number}")
                image = png.convert("RGB")
            result = model.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.asarray(image)))
            if result.pose_landmarks:
                landmarks[index] = [(p.x, p.y, p.z, p.visibility, p.presence)
                                    for p in result.pose_landmarks[0]]
                features[index] = metrics(landmarks[index])
            if index in previews:
                draw_frame(image, landmarks[index], PREVIEW / f"{sequence}_{number:03d}.jpg")
    partial = output.with_suffix(".partial.npz")
    np.savez_compressed(partial, frames=frames, landmarks=landmarks, features=features,
                        members=np.array([members[number] for number in frames]))
    partial.replace(output)
    print(f"{sequence}: {np.isfinite(landmarks[:, 0, 0]).sum()}/{len(frames)} poses", flush=True)
    return sequence


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    labels = {event: load_labels(name) for event, name in SOURCES.items()}
    POSE.mkdir(exist_ok=True)
    PREVIEW.mkdir(exist_ok=True)
    sequences = ["fall-01", "adl-01", "adl-40"] if args.pilot else SEQUENCES
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(lambda seq: extract(seq, labels[seq.split("-")[0]]), sequences))
