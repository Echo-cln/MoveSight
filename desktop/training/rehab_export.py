"""Convert REHAB26-ViewAngles recordings into frames the desktop counter can replay.

Usage: python rehab_export.py ROOT OUT [--fps 30|15] [--exercise 6|1|7] [--no-world]

ROOT holds Segmentation.csv and rehab/ex<exercise>_<person>_cam<1|2|3>_{2d|3d}.npy (see
training/README.md). Exercise 6 is the squat, 1 the arm abduction, 7 the shoulder extension.
OUT receives one .ndjson per recording. The first line is a header with the recording's
annotated repetitions; every following line is one frame:

  {"at":ms,"points":[[x,y,visibility,z]|null,...33],"world":[[x,y,z,visibility]|null,...33]}

World landmarks come from the 3-D file. Without one, the normalized-landmark depth is used
instead and the header says "world": "landmark_z". That approximation is only for replay
experiments; it is not what the application sees from MediaPipe.

The raw files stay where they are. Nothing here identifies a person beyond the dataset's own
first-name IDs, which the output keeps so participants can be split by person.
"""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

CAMERA_ANGLE = {1: 0, 2: 45, 3: 90}
SOURCE_FPS = 30
# The recordings are portrait phone video; normalised landmarks need the aspect of the frame.
DEFAULT_SIZE = (1080, 1920)


def find_sources(root, exercise):
    """The files may sit in ROOT/rehab (training/README.md) or one level deeper per exercise."""
    for folder in (root / "rehab", root, root / ("ex%s" % exercise)):
        found = sorted(folder.glob("ex%s_*_2d.npy" % exercise))
        if found:
            return folder, found
    raise SystemExit("no ex%s_*_2d.npy under %s" % (exercise, root))


def find_table(root, folder):
    for candidate in (root / "Segmentation.csv", folder / "Segmentation.csv", folder.parent / "Segmentation.csv"):
        if candidate.exists():
            return candidate
    raise SystemExit("Segmentation.csv not found near " + str(root))


def rows(segments, person):
    return [r for r in segments if r["person"] == person]


def compact(joints, keep):
    out = []
    for i, (x, y, z, visibility) in enumerate(joints):
        if not (np.isfinite([x, y, visibility]).all() and keep[i]):
            out.append(None)
        else:
            out.append([round(float(x), 5), round(float(y), 5), round(float(visibility), 3),
                        round(float(z), 5) if math.isfinite(float(z)) else 0.0])
    return out


def world_rows(joints):
    out = []
    for x, y, z, visibility in joints:
        if not np.isfinite([x, y, z, visibility]).all():
            out.append(None)
        else:
            out.append([round(float(v), 5) for v in (x, y, z, visibility)])
    return out


def hip_height(image):
    """Hip height above the ankle per frame, relative to the frame height; NaN where unseen."""
    heights = []
    for hip, ankle in ((23, 27), (24, 28)):
        seen = (image[:, hip, 3] > 0) & (image[:, ankle, 3] > 0)
        heights.append(np.where(seen, image[:, ankle, 1] - image[:, hip, 1], np.nan))
    both = np.isfinite(heights[0]) & np.isfinite(heights[1])
    return np.where(both, (heights[0] + heights[1]) / 2, np.nanmax(heights, axis=0))


# The annotation ends a repetition some time after the person is standing again. For a latency
# that means something to a user, the return to standing is also located from the hip height
# alone: the lowest point, and the first frame after it back within 5% of the standing height.
RETURN_TOLERANCE = .95
SURROUND_FRAMES = 45


def motion_marks(height, first, last):
    pre = height[max(0, first - SURROUND_FRAMES):first]
    post = height[last:min(len(height), last + SURROUND_FRAMES)]
    around = np.concatenate([pre, post])
    if np.isfinite(around).sum() < 5:
        return None, None
    stand = np.nanpercentile(around, 95)
    inside = height[first:last + 1]
    if not np.isfinite(stand) or stand <= 0 or np.isfinite(inside).sum() < 3:
        return None, None
    low = first + int(np.nanargmin(inside))
    after = height[low:min(len(height), last + SURROUND_FRAMES)]
    reached = np.where(np.isfinite(after) & (after >= RETURN_TOLERANCE * stand))[0]
    return low, (low + int(reached[0]) if len(reached) else None)


# The arm exercises move the right wrist (indices 16, 14, 12: wrist, elbow, shoulder).
ARMS = ((11, 15), (12, 16))


def arm_side(image):
    """The exercising arm: the one whose wrist travels furthest from where it usually is.

    The reach is the 90th percentile of the travel and not its highest values: a wrist hidden
    behind the trunk is guessed at where it is not seen, and on one recording of the arm's own
    camera those guesses travelled further than the moving arm did, which named the other arm.
    """
    best = None
    for side, (shoulder, wrist) in enumerate(ARMS):
        seen = (image[:, wrist, 3] > 0) & (image[:, shoulder, 3] > 0)
        offset = image[:, wrist, :2] - image[:, shoulder, :2]
        middle = np.nanmedian(np.where(seen[:, None], offset, np.nan), axis=0)
        travel = np.where(seen, np.hypot(*(offset - middle).T), np.nan)
        if np.isfinite(travel).sum() < 30:
            continue
        reach = float(np.nanpercentile(travel, 90))
        if best is None or reach > best[0]:
            best = (reach, side)
    return best[1] if best else 1


def arm_marks(image, first, last, exercise, side):
    """Arm abduction: how far the wrist hangs below the shoulder, which returns to its level.
    Shoulder extension: the distance of the wrist from where it rested before the repetition,
    which has to fall back to a tenth of its largest value."""
    shoulder, wrist = ARMS[side]
    seen = (image[:, wrist, 3] > 0) & (image[:, shoulder, 3] > 0)
    if exercise == "1":
        return motion_marks(np.where(seen, image[:, wrist, 1] - image[:, shoulder, 1], np.nan), first, last)
    offset = image[:, wrist, :2] - image[:, shoulder, :2]
    before = offset[max(0, first - 30):max(1, first)]
    before = before[np.isfinite(before).all(axis=1)]
    if not len(before):
        return None, None
    distance = np.where(seen, np.hypot(*(offset - before.mean(axis=0)).T), np.nan)
    inside = distance[first:last + 1]
    if np.isfinite(inside).sum() < 3:
        return None, None
    low = first + int(np.nanargmax(inside))
    after = distance[low:min(len(distance), last + SURROUND_FRAMES)]
    reached = np.where(np.isfinite(after) & (after <= .1 * inside.max()))[0]
    return low, (low + int(reached[0]) if len(reached) else None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("out")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--exercise", default="6")
    parser.add_argument("--width", type=int, default=DEFAULT_SIZE[0])
    parser.add_argument("--height", type=int, default=DEFAULT_SIZE[1])
    parser.add_argument("--no-world", action="store_true",
                        help="leave the world landmarks out even where the 3-D file is there")
    options = parser.parse_args()
    root, out = Path(options.root), Path(options.out)
    out.mkdir(parents=True, exist_ok=True)
    folder, sources = find_sources(root, options.exercise)
    with find_table(root, folder).open(encoding="utf-8-sig") as handle:
        segments = list(csv.DictReader(handle, delimiter=";"))
    segments = [r for r in segments if r["exercise_id"] == options.exercise]
    step = SOURCE_FPS // options.fps
    written = []
    lags, missing = [], 0
    for source in sources:
        parts = source.stem.split("_")
        person, camera = parts[1], int(parts[2].replace("cam", ""))
        image = np.load(source, allow_pickle=False)
        world_file = source.with_name(source.stem.replace("_2d", "_3d") + ".npy")
        world = np.load(world_file, allow_pickle=False) if world_file.exists() and not options.no_world else None
        pixels = float(np.nanmax(image[:, :, 0])) > 1.5
        # Normalised landmarks need the frame's aspect for isotropic geometry.
        width, height = (options.width, options.height) if pixels else (float(options.width) / options.height, 1.0)
        aspect = width / height
        squat = options.exercise == "6"
        height = hip_height(image) if squat else None
        side = None if squat else arm_side(image)
        truth = []
        for index, row in enumerate(rows(segments, person)):
            errors = [e for e in [row["error_description"]] + row["additional_errors"].split(",") if e]
            first, last = int(row["first_frame"]), int(row["last_frame"])
            low, returned = motion_marks(height, first, last) if squat else arm_marks(image, first, last, options.exercise, side)
            truth.append({
                "rep": index,
                "first_ms": round(first * 1000 / SOURCE_FPS),
                "last_ms": round(last * 1000 / SOURCE_FPS),
                "low_ms": None if low is None else round(low * 1000 / SOURCE_FPS),
                "return_ms": None if returned is None else round(returned * 1000 / SOURCE_FPS),
                "orientation": int(row["person_orientation"]),
                # Viewing angle of this camera: 0 frontal, 90 pure side.
                "view_angle": CAMERA_ANGLE[camera] - int(row["person_orientation"]),
                "correct": row["correctness_score"].strip() == "1",
                "errors": errors,
            })
        target = out / ("%s_%dfps.ndjson" % (source.stem, options.fps))
        lags.extend(r["last_ms"] - r["return_ms"] for r in truth if r["return_ms"] is not None)
        missing += sum(r["return_ms"] is None for r in truth)
        frames = 0
        with target.open("w", encoding="utf-8") as sink:
            sink.write(json.dumps({
                "person": person, "camera": camera, "fps": options.fps, "exercise": options.exercise, "arm": side,
                "aspect": round(aspect, 6), "coordinates": "pixels" if pixels else "normalized",
                "world": "world_landmarks" if world is not None else "landmark_z",
                "source_frames": int(image.shape[0]), "truth": truth,
            }, ensure_ascii=False) + "\n")
            for index in range(0, image.shape[0], step):
                joints = image[index]
                present = np.isfinite(joints[:, 3]) & (joints[:, 3] > 0)
                line = {"at": round(index * 1000 / SOURCE_FPS)}
                if pixels:
                    joints = joints.copy()
                    joints[:, 0] /= options.width
                    joints[:, 1] /= options.height
                line["points"] = compact(joints, present) if present.any() else None
                if world is not None and present.any():
                    line["world"] = world_rows(world[index])
                sink.write(json.dumps(line, separators=(",", ":")) + "\n")
                frames += 1
        written.append((target.name, frames, len(truth)))
    for name, frames, reps in written:
        print(name, "frames", frames, "repetitions", reps)
    print("wrote", len(written), "recordings to", out)
    # How long the annotation keeps running after the person is back on their feet.
    if lags:
        print("annotation end after the return to standing: median %d ms, 90%% %d ms; no return located for %d repetitions"
              % (np.median(lags), np.percentile(lags, 90), missing))


if __name__ == "__main__":
    main()
