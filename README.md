# URFD 跌倒数据跑通与标注模板

全量版已跑完正面机位 `cam0` 的 70 条 RGB 序列（30 条跌倒、40 条日常活动）。11,936 帧全部解码，11,544 帧对上官方标签，392 帧保留为未标注。MediaPipe 在 8,815 帧输出 33 点骨架，占 73.9%。这是关键点输出率。70 个原始 RGB ZIP 共 4.49 GB，逐帧直接读取压缩包。

## 全量版交付

- [标注空模板 XLSX](full/annotation_template.xlsx) · [CSV](full/annotation_template.csv)
- [192 段标注示例 XLSX](full/annotation_examples.xlsx) · [CSV](full/annotation_examples.csv)
- [三级类别映射与标注规范](标注规范.md)
- [对齐统计](full/alignment_summary.csv) · [逐帧索引及特征](full/frame_index.csv)

示例覆盖全部 70 条序列。抽检确认的动作子类记录在示例备注列，其他细类保留为 `unknown`。告警列是供后续实验使用的离线候选标签。Excel 模板提供下拉选项、冻结首行和字段字典。

## 全量版复现

从本目录执行。以下命令适用于 Windows Git Bash，需要 Python 3.13、`curl` 和约 6 GB 可用磁盘空间。已有虚拟环境可从准备标签和模型开始。

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

从原发布方获取标签 CSV 和模型。

```bash
mkdir -p raw models
base=https://fenix.ur.edu.pl/mkepski/ds/data
curl -fsSL --retry 2 "$base/urfall-cam0-falls.csv" -o raw/urfall-cam0-falls.csv
curl -fsSL --retry 2 "$base/urfall-cam0-adls.csv" -o raw/urfall-cam0-adls.csv
model=https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task
curl -fsSL --retry 2 "$model" -o models/pose_landmarker_full.task
.venv/Scripts/python.exe -m zipfile -t models/pose_landmarker_full.task
```

下载 70 个正面机位 ZIP，再执行提取和导出。下载中断后可以重跑第一条命令。提取脚本按序列保存结果，重跑时会复用仍有效的结果。

```bash
.venv/Scripts/python.exe download_urfd.py
.venv/Scripts/python.exe extract_urfd_pose.py
.venv/Scripts/python.exe export_urfd.py
```

原始 ZIP 在 `raw/`，33 点数组在 `pose/`，标注表和统计在 `full/`。生成后可在浏览器本地打开 `full/preview.html` 查看骨架叠画和特征曲线。模型大小为 9,398,198 字节，MD5 为 `83879689d373d143be094c972355e48e`。 [MediaPipe Full 官方模型](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task)

## 数据来源与许可

URFD 原作者为 Bogdan Kwolek 和 Michał Kępski。使用数据及本项目中基于官方标签、画面生成的结果时，请保留署名并遵守 URFD 的 CC BY-NC-SA 4.0 许可。标注示例沿用原始帧号和标签，附加事件类别、少量人工复核的动作子类和离线告警候选字段。代码与模板保留在项目中。 [URFD 原始发布页与引用](https://fenix.ur.edu.pl/mkepski/ds/uf.html) · [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

## 原始三条样本验证

已跑通正面机位 `cam0` 的 3 条 RGB 序列，覆盖模拟跌倒、普通日常活动和主动躺地。官方标签 CSV 覆盖全部 70 条序列。

## 类别表

整段事件用 `fall`（跌倒）和 `adl`（日常活动）。帧级保留官方标签和对应姿态。

| 官方值 | 模板姿态 | 含义 | 跌倒序列帧数 | 日常活动帧数 |
|---|---|---|---:|---:|
| -1 | not_lying | 未躺卧 | 1,192 | 6,260 |
| 0 | transition | 过渡姿态 | 900 | 819 |
| 1 | lying | 躺地 | 903 | 1,470 |
| 空 | unlabeled | RGB 帧缺少对应标签 | — | — |

`fall-01` 的第 113 帧进入躺地状态，`adl-40` 的第 260 帧也进入躺地状态。两段事件类别分别为 `fall` 和 `adl`。表中的帧数来自两份官方 CSV，包含 30 条跌倒、40 条日常活动。 [URFD 原站与许可](https://fenix.ur.edu.pl/mkepski/ds/uf.html#)

## 样本验证

| 样本 | RGB 帧 | 对齐 | 未标注 | ZIP 大小 |
|---|---:|---:|---:|---:|
| fall-01 | 160 | 160 | 0 | 57.7 MB |
| adl-01 | 150 | 144 | 6 | 69.1 MB |
| adl-40 | 330 | 286 | 44 | 99.7 MB |

3 个 ZIP 和 2 份 CSV 共 227.4 MB。640 张 RGB PNG 已实际解码，均为 640 × 480。按序列名与整数帧号匹配，共 590 帧有官方标签。抽看画面确认 `fall-01` 的跌倒过程和 `adl-40` 的主动躺地，标签 1 在两段都出现。

模板每行一个连续片段，起止帧均包含。新录素材可将官方标签留空，人工填写姿态和标注来源。
