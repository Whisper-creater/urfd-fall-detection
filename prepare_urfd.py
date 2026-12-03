import csv
from collections import Counter
from itertools import groupby
from pathlib import Path
import re
import struct
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw"
FIELDS = ["sequence_id", "camera", "start_frame", "end_frame",
          "event_class", "raw_label", "posture", "annotation_source"]
POSTURES = {"-1": "not_lying", "0": "transition", "1": "lying", "": "unlabeled"}
SOURCES = {"fall": "urfall-cam0-falls.csv", "adl": "urfall-cam0-adls.csv"}


def write_csv(name, fields, rows):
    with (ROOT / name).open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(fields)
        writer.writerows(rows)


def load_labels(filename):
    labels = {}
    with (RAW / filename).open(encoding="utf-8-sig", newline="") as source:
        for sequence, frame, label, *_ in csv.reader(source):
            key = (sequence, int(frame))
            if key in labels or label not in {"-1", "0", "1"}:
                raise ValueError(f"Invalid or duplicate label: {key}, {label}")
            labels[key] = label
    return labels


def read_frames(archive, sequence):
    frames = {}
    with ZipFile(archive) as source:
        for member in source.infolist():
            name = Path(member.filename).name
            match = re.fullmatch(rf"{sequence}-cam0-rgb-(\d+)\.png", name)
            if not match:
                continue
            frame = int(match[1])
            payload = source.read(member)
            if (frame in frames or payload[:8] != b"\x89PNG\r\n\x1a\n"
                    or struct.unpack(">II", payload[16:24]) != (640, 480)):
                raise ValueError(f"Invalid or duplicate RGB frame: {name}")
            target = ROOT / "frames" / sequence / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
            frames[frame] = target.relative_to(ROOT).as_posix()
    if not frames:
        raise ValueError(f"No RGB frames in {archive.name}")
    return frames


def main():
    labels_by_event = {event: load_labels(name) for event, name in SOURCES.items()}
    frame_rows, segment_rows, stats, previews = [], [], [], []
    archives = sorted(RAW.glob("*-cam0-rgb.zip"))
    if not archives:
        raise ValueError("No cam0 RGB archives in raw/")
    for archive in archives:
        sequence = archive.name.removesuffix("-cam0-rgb.zip")
        event = sequence.split("-")[0]
        labels = labels_by_event[event]
        frames = read_frames(archive, sequence)
        ordered = [(number, labels.get((sequence, number), "")) for number in sorted(frames)]
        counts = Counter(label for _, label in ordered)
        label_only = sum(seq == sequence and frame not in frames for seq, frame in labels)
        stats.append([sequence, event, len(frames), len(frames) - counts[""], counts[""],
                      label_only, counts["-1"], counts["0"], counts["1"], archive.stat().st_size])
        for number, label in ordered:
            frame_rows.append([sequence, "cam0", number, event, label, POSTURES[label], frames[number]])
        for (label, _), group in groupby(enumerate(ordered), lambda item: (item[1][1], item[1][0] - item[0])):
            numbers = [item[1][0] for item in group]
            segment_rows.append([sequence, "cam0", numbers[0], numbers[-1], event, label,
                                 POSTURES[label], SOURCES[event] if label else ""])
            if label:
                number = numbers[len(numbers) // 2]
                previews.append(f'<figure><img src="{frames[number]}" width="320">'
                                f'<figcaption>{sequence} | frame {number} | {label} '
                                f'| {POSTURES[label]}</figcaption></figure>')
    write_csv("annotation_template.csv", FIELDS, [])
    write_csv("annotation_examples.csv", FIELDS, segment_rows)
    write_csv("frame_index.csv", ["sequence_id", "camera", "frame", "event_class",
                                "raw_label", "posture", "rgb_path"], frame_rows)
    write_csv("alignment_summary.csv", ["sequence_id", "event_class", "rgb_frames", "matched",
              "unlabeled", "labels_without_rgb", "minus_1", "zero", "one", "archive_bytes"], stats)
    (ROOT / "preview.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>URFD 表标核对</title>'
        '<style>body{font:16px system-ui}main{display:flex;flex-wrap:wrap}figure{margin:12px}</style>'
        '<h1>URFD 样本与官方标签</h1><main>' + "".join(previews) + '</main>', encoding="utf-8")
    for row in stats:
        print(f"{row[0]}: RGB={row[2]} matched={row[3]} unlabeled={row[4]} label-only={row[5]}")


if __name__ == "__main__":
    main()
