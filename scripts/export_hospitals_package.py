"""把供给分析成果整理成可直接发给队友的交付包。

来源是 `data/processed/supply_v2026-11-19/`（脚本产物，版本固定），
输出 `data/handoff/supply_v2026-12-02/`，按用途分目录并附清单。

为什么单独打包而不是直接让人去 data/processed 里翻：那个目录里混着中间件
（年龄推定表、待补录清单、xlsx 草稿），下游很容易拿错版本或拿错文件。
交付包只保留契约表、统计表、图层、成图与核验证据，且每个文件有 sha256。

用法：
    python scripts/export_hospitals_package.py
    python scripts/export_hospitals_package.py --src data/processed/supply_v2026-11-19 \\
        --out data/handoff/supply_v2026-12-02
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path

#: 目标子目录 -> (源目录相对路径, [文件名])
LAYOUT = {
    "01_tables": (
        ".",
        [
            "hospitals.csv",
            "hospital_schedule.csv",
            "extension_candidates.csv",
            "supply_review_log.csv",
        ],
    ),
    "03_layers": (
        "layers",
        [
            "map01_hospital_category.geojson",
            "map02_daynight_open.geojson",
            "map03_extension_candidates.geojson",
        ],
    ),
    "04_figures": (
        "figures",
        [
            "fig01_hospital_category.png",
            "fig02_daynight_open.png",
            "fig03_extension_candidates.png",
        ],
    ),
    "05_reference": (
        ".",
        [
            "metadata.json",
            "validation_report.json",
            "age_inference.csv",
            "收治年龄推定表_87家.xlsx",
            "收治年龄待补录清单_87家.xlsx",
        ],
    ),
}

#: 统计表整目录搬
STATS_DIR = "tables"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def count_rows(path: Path) -> int | None:
    if path.suffix.lower() != ".csv":
        return None
    with path.open(encoding="utf-8-sig") as handle:
        return max(sum(1 for _ in handle) - 1, 0)


def count_features(path: Path) -> int | None:
    if path.suffix.lower() != ".geojson":
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return len(payload.get("features", []))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, default=Path("data/processed/supply_v2026-11-19"))
    parser.add_argument("--out", type=Path, default=Path("data/handoff/supply_v2026-12-02"))
    parser.add_argument("--readme", type=Path, default=Path("docs/HANDOFF_HOSPITALS.md"))
    args = parser.parse_args()

    src, out = args.src, args.out
    if not (src / "hospitals.csv").is_file():
        raise SystemExit(f"源目录缺 hospitals.csv：{src}")

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    # ---------------------------------------------------------- 拷贝
    copied: list[Path] = []
    for folder, (source_subdir, names) in LAYOUT.items():
        target_dir = out / folder
        target_dir.mkdir(parents=True)
        for name in names:
            source = src / source_subdir / name
            if not source.is_file():
                print(f"！缺少 {name}，跳过")
                continue
            shutil.copy2(source, target_dir / name)
            copied.append(target_dir / name)

    stats_out = out / "02_statistics"
    stats_out.mkdir(parents=True)
    for source in sorted((src / STATS_DIR).glob("*.csv")):
        shutil.copy2(source, stats_out / source.name)
        copied.append(stats_out / source.name)

    if args.readme.is_file():
        shutil.copy2(args.readme, out / "00_READ_ME_FIRST.md")
        copied.append(out / "00_READ_ME_FIRST.md")

    # ---------------------------------------------------------- 清单
    files = []
    for path in sorted(copied):
        record = {
            "file": str(path.relative_to(out)).replace("\\", "/"),
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
        }
        rows = count_rows(path)
        if rows is not None:
            record["rows"] = rows
        features = count_features(path)
        if features is not None:
            record["features"] = features
        files.append(record)

    hospitals = list(csv.DictReader((src / "hospitals.csv").open(encoding="utf-8-sig")))
    candidates = list(csv.DictReader((src / "extension_candidates.csv").open(encoding="utf-8-sig")))
    schedule = list(csv.DictReader((src / "hospital_schedule.csv").open(encoding="utf-8-sig")))
    review = list(csv.DictReader((src / "supply_review_log.csv").open(encoding="utf-8-sig")))
    report = json.loads((src / "validation_report.json").read_text(encoding="utf-8"))

    manifest = {
        "package": "supply_v2026-12-02",
        "dataset_version": "supply_2026-11-19",
        "owner": "A01 张文煊",
        "data_label": "REAL_SOURCE_SCENARIO",
        "summary": {
            "facilities": len(hospitals),
            "out14_open": sum(1 for r in hospitals if r["out14"] == "1"),
            "out14_partial_excluded": sum(1 for r in review if r["out14_status_raw"] == "部分"),
            "out21_open": sum(1 for r in hospitals if r["out21"] == "1"),
            "out21_original_critical": sum(1 for r in review if r["out21_source"] == "临界"),
            "age_status": dict(Counter(r["age_status"] for r in hospitals)),
            "age_confidence": dict(Counter(r["age_confidence"] for r in hospitals if r["age_confidence"])),
            "schedule_rows": len(schedule),
            "candidates": len(candidates),
            "candidate_tier": dict(Counter(r["tier"] for r in candidates)),
            # 圈层口径：全量 147 家（hospitals.csv 无 ring 列，取自核验台账）；
            # 候选 107 家另给一份，两者不是同一分母，别混用。
            "rings": dict(Counter(r["ring"] for r in review)),
            "candidate_rings": dict(Counter(r["ring"] for r in candidates)),
            "enclave_facilities": sum(1 for r in review if r["ring_in_enclave"] == "是"),
            "validation": {"checks": len(report["checks"]), **report["summary"]},
        },
        "files": files,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"输出目录：{out}")
    print(f"文件 {len(files)} 个，合计 {sum(f['bytes'] for f in files) / 1024:.0f} KB")
    s = manifest["summary"]
    print(
        f"机构 {s['facilities']} 家；14:00 开放 {s['out14_open']}（另 {s['out14_partial_excluded']} 家部分工作日不计）；"
        f"21:00 开放 {s['out21_open']}（含原判临界 {s['out21_original_critical']}）"
    )
    print(f"年龄：{s['age_status']}，置信度 {s['age_confidence']}")
    print(f"候选 {s['candidates']} 家 {s['candidate_tier']}；校验 {s['validation']['checks']} 项、错误 {s['validation']['errors']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
