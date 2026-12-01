"""为未标注收治年龄的机构生成「推定值 + 不确定区间 + 依据 + 置信度」。

推定不是核实。本脚本产出三列性质完全不同的信息：
  1. 推定值    —— 供分析用的单一取值（缺省按同类别已核实机构的众数）
  2. 不确定区间 —— 该类机构的合理取值范围，做敏感性分析时取边界
  3. 依据/来源 —— 公开信息 > 同类别已核实机构 > 国家诊疗科目通则

用法：
    python scripts/infer_admitting_age.py \
        --clean data/analysis/supply/clean__医院清洗表.csv \
        --review data/processed/supply_v2026-11-19/supply_review_log.csv \
        --out data/processed/supply_v2026-11-19
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

#: 按机构类别的推定规则。值 = (推定下限, 推定上限, 下限区间, 上限区间, 规则编号, 置信度)
#: 置信度只用三档：高（有该机构官方原文）、中（有国家通则 + 同类实测支持）、低（仅同类参照）
CATEGORY_RULES: dict[str, tuple[int, int, int, int, str, str]] = {
    "综合医院": (0, 14, 0, 18, "R1", "中"),
    "中医医院": (0, 14, 0, 18, "R2", "中"),
    "中西医结合医院": (0, 14, 0, 18, "R2", "中"),
    "妇幼保健院": (0, 18, 0, 18, "R3", "低"),
    "其他专科医院": (3, 18, 0, 18, "R4", "低"),
    "社区卫生服务中心（站）": (6, 18, 3, 18, "R5", "低"),
    "街道（乡镇）卫生院": (3, 18, 0, 18, "R6", "低"),
}

#: 已查到该机构官方原文的，直接覆盖推定值。键为机构ID。
SOURCE_OVERRIDE: dict[str, tuple[int, int, str, str]] = {
    "WH085": (
        0,
        14,
        "武汉市武昌医院官网：儿科「五健」活动面向 0-14 岁儿童；儿科创科于 1952 年，设儿科门诊",
        "https://www.whwcyy.com/view_11562.html",
    ),
    "WH086": (
        0,
        14,
        "武汉市第三医院挂号须知：内科不接受 14 岁（含）以下儿童预约；儿科含新生儿科、儿童保健",
        "https://www.whsyy.net/list_47.html",
    ),
    "WH130": (
        0,
        14,
        "同上（武汉市第三医院光谷院区与首义院区共用挂号与分诊口径）",
        "https://www.whsyy.net/list_47.html",
    ),
    "WH087": (
        0,
        14,
        "中部战区总医院官方义诊公告：服务对象为「未满 18 周岁军人子女以及 14 周岁以下地方儿童」，"
        "故地方儿童上限为 14 岁",
        "http://mp.weixin.qq.com/s?__biz=MzIwNzM2ODA4OQ==&mid=2247737683&idx=4",
    ),
    "WH090": (
        0,
        14,
        "武汉市第七医院挂号须知：14 周岁以下儿童内科疾病请挂儿科就诊",
        "http://mp.weixin.qq.com/s?__biz=MzI5NzU5NTgzNw==&mid=2247827726&idx=1",
    ),
}

RULE_TEXT = {
    "R1": "《医疗机构诊疗科目名录》儿科服务对象为出生至 14 周岁；综合医院儿科多执行 14 岁上限。"
          "本项目已核实的 7 家综合医院中 4 家为 0-14、1 家 0-16、2 家下限 3/9 岁",
    "R2": "同上国家通则；已核实的中医医院 2 家、中西医结合医院 1 家全部为 0-14",
    "R3": "妇幼保健机构普遍将儿科服务延伸至 18 岁（儿童专科医院口径）；本项目无已核实的妇幼保健院可参照，故置信度低",
    "R4": "参照同类别已核实机构（武汉江南脑科医院 3-18）；专科医院下限常高于 0 岁",
    "R5": "已核实的 47 家社区卫生服务中心中，下限 6 岁 16 家、3 岁 14 家、12 岁 5 家、4 岁 5 家、0 岁 5 家，"
          "上限 18 岁 44 家；取众数 6-18。该类机构年龄下限分散，必须做敏感性分析",
    "R6": "已核实样本中无街道（乡镇）卫生院，参照基层社区与二级医院之间的常见口径 3-18",
}

HEADERS = [
    ("机构ID", 11),
    ("机构名称", 34),
    ("行政区", 10),
    ("圈层", 7),
    ("机构类别", 17),
    ("机构层级", 10),
    ("21:00门诊", 9),
    ("联系电话", 20),
    ("推定下限", 9),
    ("推定上限", 9),
    ("下限区间", 9),
    ("上限区间", 9),
    ("规则", 6),
    ("依据说明", 52),
    ("来源", 40),
    ("置信度", 8),
    ("待核实", 10),
]


def load_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def build_rows(clean: list[dict], review: dict[str, dict]) -> tuple[list[dict], dict]:
    pending = [row for row in clean if row["年龄标注状态"] != "已标注"]
    annotated = [row for row in clean if row["年龄标注状态"] == "已标注"]

    # 同类别已核实机构的实测分布，作为推定基准与置信度依据
    empirical: dict[str, Counter] = defaultdict(Counter)
    for row in annotated:
        empirical[row["机构类别"]][(row["收治年龄下限"], row["收治年龄上限"])] += 1

    out = []
    for row in pending:
        fid = row["机构ID"]
        category = row["机构类别"]
        rule = CATEGORY_RULES.get(category)
        if rule is None:
            low, high, low_rng, high_rng, code, conf = 0, 18, 0, 18, "R0", "低"
        else:
            low, high, low_rng, high_rng, code, conf = rule

        basis = RULE_TEXT.get(code, "无对应类别规则，按 0-18 兜底，须人工确认")
        source = ""
        if fid in SOURCE_OVERRIDE:
            low, high, basis, source = SOURCE_OVERRIDE[fid]
            code, conf = "S", "高"
            low_rng, high_rng = (0, 0) if low == 0 else (low, low)
            high_rng = high

        log = review.get(fid, {})
        out.append(
            {
                "机构ID": fid,
                "机构名称": row["机构名称"],
                "行政区": row["区划"],
                "圈层": log.get("ring", row["圈层"]),
                "机构类别": category,
                "机构层级": row["机构层级"],
                "21:00门诊": log.get("out21_status_raw", ""),
                "联系电话": row["联系电话"],
                "推定下限": low,
                "推定上限": high,
                "下限区间": low_rng,
                "上限区间": high_rng,
                "规则": code,
                "依据说明": basis,
                "来源": source,
                "置信度": conf,
                "待核实": "是",
            }
        )

    stats = {
        "pending": len(pending),
        "annotated": len(annotated),
        "empirical": empirical,
        "by_category": Counter(r["机构类别"] for r in out),
        "by_confidence": Counter(r["置信度"] for r in out),
    }
    return out, stats


def write_xlsx(rows: list[dict], stats: dict, path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "推定清单"

    head_fill = PatternFill("solid", fgColor="1F4E79")
    head_font = Font(color="FFFFFF", bold=True, size=10)
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    conf_fill = {
        "高": PatternFill("solid", fgColor="D6EFD8"),
        "中": PatternFill("solid", fgColor="FFF2CC"),
        "低": PatternFill("solid", fgColor="FCE4E4"),
    }
    pending_fill = PatternFill("solid", fgColor="FFF9E6")

    for col, (name, width) in enumerate(HEADERS, start=1):
        cell = ws.cell(row=1, column=col, value=name)
        cell.fill = head_fill
        cell.font = head_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.row_dimensions[1].height = 30

    order = {"核心": 0, "紧邻": 1, "周边": 2}
    rows_sorted = sorted(rows, key=lambda r: (order.get(r["圈层"], 9), r["机构ID"]))
    for idx, row in enumerate(rows_sorted, start=2):
        for col, (name, _width) in enumerate(HEADERS, start=1):
            cell = ws.cell(row=idx, column=col, value=row.get(name, ""))
            cell.border = border
            cell.alignment = Alignment(
                vertical="center",
                horizontal="center" if name in {"圈层", "21:00门诊", "推定下限", "推定上限", "下限区间", "上限区间", "规则", "置信度"} else "left",
                wrap_text=name in {"机构名称", "依据说明", "来源"},
            )
            cell.font = Font(size=9)
            if name in {"推定下限", "推定上限", "下限区间", "上限区间"}:
                cell.fill = pending_fill
                cell.font = Font(size=10, bold=True, color="9C0006")
            if name == "置信度":
                cell.fill = conf_fill.get(row["置信度"], PatternFill())
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{len(rows_sorted) + 1}"

    # 第二张表：规则说明
    ws2 = wb.create_sheet("推定规则")
    ws2.column_dimensions["A"].width = 7
    ws2.column_dimensions["B"].width = 20
    ws2.column_dimensions["C"].width = 78
    ws2.column_dimensions["D"].width = 9
    ws2["A1"], ws2["B1"], ws2["C1"], ws2["D1"] = "规则", "适用类别", "依据与说明", "默认置信度"
    for cell in ws2[1]:
        cell.fill = head_fill
        cell.font = head_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    cat_of_rule: dict[str, list[str]] = defaultdict(list)
    for cat, rule in CATEGORY_RULES.items():
        cat_of_rule[rule[4]].append(cat)
    cat_of_rule["S"] = ["（单家覆盖：官网/挂号须知有原文的机构）"]
    for r, (code, text) in enumerate(RULE_TEXT.items(), start=2):
        ws2.cell(row=r, column=1, value=code)
        ws2.cell(row=r, column=2, value="、".join(cat_of_rule.get(code, [])))
        ws2.cell(row=r, column=3, value=text)
        default_conf = CATEGORY_RULES[cat_of_rule[code][0]][5] if cat_of_rule.get(code) else "—"
        ws2.cell(row=r, column=4, value="高" if code == "S" else default_conf)
        for col in range(1, 5):
            ws2.cell(row=r, column=col).alignment = Alignment(vertical="top", wrap_text=(col == 3))
            ws2.cell(row=r, column=col).border = border
    note_row = len(RULE_TEXT) + 3
    ws2.cell(
        row=note_row,
        column=1,
        value=(
            "S 层单家覆盖依据（均已核对官网或官方公众号原文）：\n"
            + "\n".join(
                f"{fid}  {next((x['机构名称'] for x in rows if x['机构ID'] == fid), '')}  → {v[2]}  {v[3]}"
                for fid, v in SOURCE_OVERRIDE.items()
            )
        ),
    )
    ws2.cell(row=note_row, column=1).alignment = Alignment(vertical="top", wrap_text=True)
    ws2.merge_cells(start_row=note_row, start_column=1, end_row=note_row + 6, end_column=3)

    # 第三张表：汇总
    ws3 = wb.create_sheet("汇总")
    for col, width in zip("ABCD", (22, 10, 12, 46)):
        ws3.column_dimensions[col].width = width
    lines = [
        ("未标注机构总数", stats["pending"], ""),
        ("其中 21:00 仍在诊（是/临界）", sum(1 for r in rows if r["21:00门诊"] in {"是", "临界"}), ""),
        ("", "", ""),
        ("置信度 高（有官方原文）", stats["by_confidence"].get("高", 0), f"共 {len(SOURCE_OVERRIDE)} 家已找到官网或官方公众号原文"),
        ("置信度 中（国家通则+同类实测）", stats["by_confidence"].get("中", 0), "综合医院 / 中医类，参照同类已核实机构"),
        ("置信度 低（仅同类参照）", stats["by_confidence"].get("低", 0), "妇幼保健院、社区卫生服务中心、卫生院；下限分散，须做敏感性分析"),
        ("", "", ""),
    ]
    for r, (a, b, c) in enumerate(lines, start=1):
        ws3.cell(row=r, column=1, value=a).font = Font(bold=bool(a) and not b)
        ws3.cell(row=r, column=2, value=b).font = Font(size=11, bold=True)
        ws3.cell(row=r, column=3, value=c).alignment = Alignment(wrap_text=True)
    start = len(lines) + 1
    ws3.cell(row=start, column=1, value="按类别").font = Font(bold=True)
    ws3.cell(row=start, column=2, value="推定 下限-上限").font = Font(bold=True)
    ws3.cell(row=start, column=3, value="家数").font = Font(bold=True)
    ws3.cell(row=start, column=4, value="已核实同类的实测分布").font = Font(bold=True)
    for i, (cat, cnt) in enumerate(stats["by_category"].most_common(), start=start + 1):
        rule = CATEGORY_RULES.get(cat)
        ws3.cell(row=i, column=1, value=cat)
        ws3.cell(row=i, column=2, value=f"{rule[0]}-{rule[1]}" if rule else "0-18")
        ws3.cell(row=i, column=3, value=cnt)
        dist = stats["empirical"].get(cat)
        ws3.cell(
            row=i,
            column=4,
            value=("；".join(f"{a}-{b} 岁 {n} 家" for (a, b), n in dist.most_common(5)) if dist else "无已核实样本"),
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def write_csv(rows: list[dict], path: Path) -> None:
    order = {"核心": 0, "紧邻": 1, "周边": 2}
    rows_sorted = sorted(rows, key=lambda r: (order.get(r["圈层"], 9), r["机构ID"]))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[name for name, _ in HEADERS])
        writer.writeheader()
        writer.writerows(rows_sorted)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    clean = load_csv(args.clean)
    review = {row["facility_id"]: row for row in load_csv(args.review)}
    rows, stats = build_rows(clean, review)

    xlsx = args.out / "收治年龄推定表_87家.xlsx"
    csv_path = args.out / "age_inference.csv"
    write_xlsx(rows, stats, xlsx)
    write_csv(rows, csv_path)

    print(f"未标注 {stats['pending']} 家 → {xlsx.name} / {csv_path.name}")
    print("置信度:", dict(stats["by_confidence"]))
    print("按类别:", dict(stats["by_category"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
