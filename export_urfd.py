import csv
from collections import Counter
from itertools import groupby
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from download_urfd import SEQUENCES
from extract_urfd_pose import POSE, PREVIEW
from prepare_urfd import ROOT, RAW, POSTURES, SOURCES, load_labels


FIELDS = ["dataset", "sequence_id", "subject_id", "camera", "fps", "start_frame",
          "end_frame", "event_category", "action_subtype", "posture_state", "should_alarm",
          "raw_label", "annotation_source", "annotator", "notes"]
ENUMS = {
    "event_category": ["fall", "prolonged_inactivity", "help_gesture", "dangerous_gesture", "adl", "unknown"],
    "action_subtype": ["forward_fall", "backward_fall", "side_fall", "seated_fall", "seated_slide", "post_fall_still",
                       "intentional_lying", "bend_pickup", "squat", "quick_sit", "walking_standing",
                       "help_gesture", "dangerous_gesture", "unknown"],
    "posture_state": list(POSTURES.values()),
    "should_alarm": ["true", "false"],
    "raw_label": ["-1", "0", "1"],
    "annotation_source": ["urfd_official", "manual", "mixed"],
}
NOTES = ["数据集名称", "原始序列 ID", "来源提供的参与者编号，未知留空", "原始机位",
         "确认的采样帧率，未知留空", "片段首帧，包含", "片段末帧，包含",
         "整段事件类别", "观察到的细粒度动作", "本片段的姿态", "项目告警候选，待判留空",
         "原始标签，缺标留空", "标签或人工判断的来源", "人工标注者", "证据、边界或补充说明"]
REPRESENTATIVES = ["fall-01", "fall-08", "fall-15", "fall-29", "adl-01", "adl-10", "adl-21", "adl-40"]
REVIEWED = {
    "fall-08": ("seated_fall", "画面显示从椅子坐姿向前落地"),
    "fall-15": ("forward_fall", "画面显示躯干向前、手部先伸向地面"),
    "fall-29": ("forward_fall", "画面显示行走中向前扑倒"),
    "adl-10": ("intentional_lying", "画面显示坐上沙发后主动躺卧"),
    "adl-40": ("intentional_lying", "画面显示主动屈膝、手撑后躺地"),
}


def write_csv(output, name, headers, rows):
    with (output / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows(rows)


def workbook(output, name, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "标注表"
    sheet.append(FIELDS)
    for row in rows:
        sheet.append(row)
    dictionary = book.create_sheet("字段字典")
    dictionary.append(["字段", "填写说明", "可选值"])
    for field, description in zip(FIELDS, NOTES):
        dictionary.append([field, description, "、".join(ENUMS.get(field, []))])
    for tab, widths in [(sheet, [13, 15, 15, 12, 9, 15, 15, 25, 24, 20, 17, 14, 24, 17, 54]),
                        (dictionary, [26, 43, 90])]:
        tab.freeze_panes = "A2"
        tab.row_dimensions[1].height = 25
        for i, width in enumerate(widths, 1):
            tab.column_dimensions[get_column_letter(i)].width = width
        for cell in tab[1]:
            cell.fill = PatternFill("solid", fgColor="24465D")
            cell.font = Font(name="Microsoft YaHei", color="FFFFFF", bold=True, size=10)
            cell.alignment = Alignment(vertical="center")
        tab.auto_filter.ref = tab.dimensions
    for field, values in ENUMS.items():
        column = get_column_letter(FIELDS.index(field) + 1)
        validation = DataValidation(type="list", formula1='"' + ",".join(values) + '"',
                                    allow_blank=True, showErrorMessage=True, errorStyle="stop")
        validation.error = "请从下拉列表选择，或按规范留空。"
        sheet.add_data_validation(validation)
        validation.add(f"{column}2:{column}{max(2000, len(rows) + 1)}")
    target = output / f"{name}.xlsx"
    book.save(target)
    saved = load_workbook(target)
    assert saved["标注表"].freeze_panes == "A2"
    assert len(saved["标注表"].data_validations.dataValidation) == len(ENUMS)
    assert saved["标注表"].max_row == len(rows) + 1
    saved.close()


def curve(sequence, frames, features, raw, output):
    figure, axes = plt.subplots(2, 1, figsize=(8, 3.4), sharex=True)
    for ax, column, title in zip(axes, (0, 1), ("Box width / height", "Torso tilt (degrees)")):
        ax.plot(frames, features[:, column], color="#21678a", linewidth=1)
        for label, color in [("0", "#e69f00"), ("1", "#56b4e9")]:
            start = next((i for i, value in enumerate(raw) if value == label), None)
            if start is not None:
                ax.axvline(frames[start], color=color, linestyle="--", label=f"First label {label}")
        ax.set_ylabel(title, fontsize=9)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(loc="upper left", fontsize=7)
    axes[-1].set_xlabel("Source frame")
    figure.tight_layout()
    figure.savefig(output / f"{sequence}-curve.png", dpi=125)
    plt.close(figure)


def export(output, sequences):
    output.mkdir(exist_ok=True)
    charts = output / "charts"
    charts.mkdir(exist_ok=True)
    labels_by_event = {event: load_labels(name) for event, name in SOURCES.items()}
    frame_rows, examples, stats, panels = [], [], [], []
    for sequence in sequences:
        event = sequence.split("-")[0]
        table = labels_by_event[event]
        archive = RAW / f"{sequence}-cam0-rgb.zip"
        with np.load(POSE / f"{sequence}.npz") as result:
            numbers = result["frames"].tolist()
            members, features = result["members"], result["features"]
            detected = np.isfinite(result["landmarks"][:, 0, 0])
        raw = [table.get((sequence, number), "") for number in numbers]
        counts = Counter(raw)
        missing_image = len({number for seq, number in table if seq == sequence}.difference(numbers))
        assert len(numbers) == len(set(numbers)) and len(numbers) == sum(counts.values())
        stats.append([sequence, event, len(numbers), len(numbers)-counts[""], counts[""], missing_image,
                      counts["-1"], counts["0"], counts["1"], int(detected.sum()),
                      round(float(detected.mean()), 6), archive.stat().st_size])
        for number, member, label, ok, feature in zip(numbers, members, raw, detected, features):
            frame_rows.append([sequence, "cam0", number, event, label, POSTURES[label],
                               f"raw/{archive.name}", member, int(ok),
                               *[round(float(value), 6) if np.isfinite(value) else "" for value in feature]])
        for (label, _), group in groupby(enumerate(zip(numbers, raw)),
                                        lambda item: (item[1][1], item[1][0]-item[0])):
            group_numbers = [item[1][0] for item in group]
            subtype, review_note = REVIEWED.get(sequence, ("unknown", "")) if label in {"0", "1"} else ("unknown", "")
            alarm = "false" if event == "adl" else "true" if label == "1" else ""
            source = "mixed" if subtype != "unknown" else "urfd_official"
            note = review_note or ("该帧段没有官方姿态标签" if not label else "")
            examples.append(["URFD", sequence, "", "cam0", "", group_numbers[0], group_numbers[-1],
                             event, subtype, POSTURES[label], alarm, label, source, "", note])
        if sequence in REPRESENTATIVES:
            curve(sequence, numbers, features, raw, charts)
            stills = "".join(f'<figure><img src="../preview/{image.name}"><figcaption>帧 '
                             f'{int(image.stem.split("_")[-1])} · 官方标签 '
                             f'{table.get((sequence, int(image.stem.split("_")[-1])), "缺标")}'
                             f'</figcaption></figure>' for image in sorted(PREVIEW.glob(f"{sequence}_*.jpg")))
            review_note = REVIEWED.get(sequence, ("", ""))[1]
            captions = {"adl-01": "日常活动，含弯腰和下蹲", "adl-21": "弱光下的沙发活动"}
            panels.append(f'<section><h2>{sequence}</h2><p>{review_note or captions.get(sequence, "")}</p><div>{stills}</div>'
                          f'<img class="curve" src="charts/{sequence}-curve.png"></section>')
    write_csv(output, "alignment_summary", ["sequence_id", "event_class", "rgb_frames", "matched",
              "unlabeled", "labels_without_rgb", "minus_1", "zero", "one", "pose_detected",
              "pose_rate", "archive_bytes"], stats)
    write_csv(output, "frame_index", ["sequence_id", "camera", "frame", "event_class", "raw_label",
              "posture", "archive", "zip_member", "pose_detected", "width_height_ratio",
              "torso_tilt_degrees", "mean_visibility"], frame_rows)
    for name, rows in [("annotation_template", []), ("annotation_examples", examples)]:
        write_csv(output, name, FIELDS, rows)
        workbook(output, name, rows)
    (output / "preview.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>URFD 姿态抽检</title>'
        '<style>body{font:16px system-ui;max-width:1080px;margin:auto;padding:24px}'
        'div{display:flex;flex-wrap:wrap;gap:12px}figure{margin:0}figure img{width:320px}'
        '.curve{max-width:100%;width:820px}section{padding-bottom:20px}</style>'
        '<h1>URFD 骨架与时序特征</h1><p>虚线标示首次出现的官方标签，折线空白表示特征缺失。</p>'
        + "".join(panels), encoding="utf-8")
    print(f"{len(stats)} sequences | {len(frame_rows)} RGB | {sum(r[3] for r in stats)} matched | "
          f"{sum(r[4] for r in stats)} unlabeled | {sum(r[9] for r in stats)} detected | "
          f"{len(examples)} segments | {sum(r[-1] for r in stats)} bytes")


if __name__ == "__main__":
    pilot = "--pilot" in sys.argv
    export(ROOT / ("pilot" if pilot else "full"), ["fall-01", "adl-01", "adl-40"] if pilot else SEQUENCES)
