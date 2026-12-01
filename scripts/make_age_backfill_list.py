"""生成「收治年龄待补录清单」工作簿，供电话核实使用。"""
from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / "data" / "analysis" / "supply"
OUT = ROOT / "data" / "processed" / "supply_v2026-11-19" / "收治年龄待补录清单_87家.xlsx"

RING_ORDER = {"核心": 0, "紧邻": 1, "周边": 2}


def load(name: str) -> tuple[list[str], list[list[str]]]:
    rows = list(csv.reader(open(ANALYSIS / name, encoding="utf-8-sig")))
    return rows[0], rows[1:]


def main() -> None:
    c_head, c_rows = load("clean__医院清洗表.csv")
    s_head, s_rows = load("sched__服务时间表.csv")
    ci = {n: i for i, n in enumerate(c_head)}
    si = {n: i for i, n in enumerate(s_head)}

    sched = {r[0]: r for r in s_rows}

    missing = [r for r in c_rows if r[ci["年龄标注状态"]] != "已标注"]
    missing.sort(
        key=lambda r: (
            RING_ORDER.get(r[ci["圈层"]], 9),
            r[ci["区划"]],
            r[ci["机构ID"]],
        )
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "待补录清单"

    head_fill = PatternFill("solid", fgColor="1F3864")
    head_font = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="微软雅黑", size=10)
    fill_cell = PatternFill("solid", fgColor="FFF2CC")
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    columns = [
        ("序号", 6),
        ("机构编号", 9),
        ("机构名称", 30),
        ("行政区", 10),
        ("圈层", 7),
        ("距边界(km)", 9),
        ("机构类别", 21),
        ("机构层级", 11),
        ("联系电话", 25),
        ("地址", 30),
        ("工作日门诊时段", 20),
        ("14:00\n门诊", 8),
        ("21:00\n门诊", 8),
        ("服务项目", 22),
        ("已知问题", 26),
        ("收治年龄\n下限(岁)", 12),
        ("收治年龄\n上限(岁)", 12),
        ("年龄限制说明", 14),
        ("核实来源", 14),
        ("核实人", 9),
        ("核实日期", 11),
    ]

    for col, (title, width) in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=col, value=title)
        cell.fill = head_fill
        cell.font = head_font
        cell.border = border
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.row_dimensions[1].height = 34

    fill_from = len(columns) - 5
    for idx, r in enumerate(missing, start=1):
        s = sched.get(r[ci["机构ID"]], [""] * len(s_head))
        values = [
            idx,
            r[ci["机构ID"]],
            r[ci["机构名称"]],
            r[ci["区划"]],
            r[ci["圈层"]],
            round(float(r[ci["距边界km"]]), 2) if r[ci["距边界km"]] else "",
            r[ci["机构类别"]],
            r[ci["机构层级"]],
            r[ci["联系电话"]].replace("\n", " / "),
            r[ci["地址_最终"]],
            s[si["工作日门诊时段"]] if s else "",
            s[si["工作日14:00\n普通儿科门诊"]] if s else "",
            s[si["工作日21:00\n普通儿科门诊"]] if s else "",
            r[ci["服务项目_标准"]],
            r[ci["核实原因"]],
            "",
            "",
            "",
            "",
            "",
            "",
        ]
        row = idx + 1
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font = body_font
            cell.border = border
            if col >= fill_from:
                cell.fill = fill_cell
            wrap = col in {3, 9, 10, 11, 14, 15}
            cell.alignment = Alignment(
                vertical="center",
                wrap_text=wrap,
                horizontal="center" if col in {1, 2, 4, 5, 6, 8, 12, 13, 16, 17, 20, 21} else "left",
            )

    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(missing) + 1}"

    note = wb.create_sheet("填写说明")
    note.column_dimensions["A"].width = 4
    note.column_dimensions["B"].width = 96

    lines = [
        ("h1", "收治年龄待补录清单（87 家）"),
        ("p", "用途：补齐普通儿科门诊的可收治年龄，供分龄可达性分析使用。填完请把本文件发回。"),
        ("h2", "一、为什么必须补"),
        ("p", "源表只有 60 家标注了收治年龄，其余 87 家为空。已标注的 60 家里，有 45 家收治下限大于 0"
              "（比如只收 3 岁以上）。也就是说“有儿科门诊”不等于“0–14 岁都能看”。不补齐这 87 家，"
              "就没法算出低龄儿童的真实覆盖情况。"),
        ("h2", "二、每通电话只问三件事"),
        ("p", "1. 普通儿科门诊最小收几岁？是否收 0–28 天新生儿？"),
        ("p", "2. 最大收几岁？14 岁、14 周岁，还是和成人同诊到 18 岁？"),
        ("p", "3. 有没有分段限制？比如只收 3 岁以上、6 岁以上，或新生儿单独走新生儿科？"),
        ("h2", "三、怎么填（黄色列）"),
        ("p", "上下限都填数字，单位是岁：全院儿科 0–14 岁就填 0 和 14；只收 3 岁以上填 3 和 14；"
              "没有上限写 18。确实问不出来就填“未知”，不要按经验猜——猜出来的数会污染分析结果。"),
        ("p", "“年龄限制说明”写原话摘要，例如“护士称 3 岁以下到新生儿科”“医生说只看 14 岁以下”。"),
        ("h2", "四、口径边界（很重要，别问错对象）"),
        ("p", "问的是普通儿科门急诊，不含新生儿科/NICU、不含成人门诊、不含儿童保健科和预防接种门诊。"),
        ("p", "如果对方说“我们 24 小时都有儿科”，那只回答时间，不回答年龄范围，需要追问年龄。"),
        ("h2", "五、可以直接照着念的开场"),
        ("p", "“您好，我们是做武昌区儿科医疗资源分布调研的学生，想跟您确认一下贵院普通儿科门诊"
              "收治的年龄范围——最小收几岁、最大收几岁，有没有只收某个年龄段的情况？"
              "数据只用于整体统计，不会公开单家机构的信息。”"),
        ("h2", "六、优先级建议"),
        ("p", "本表已按圈层排序（核心 27 家 → 紧邻 24 家 → 周边 36 家）。时间紧就从核心圈开始，"
              "尤其优先“21:00 门诊=是/临界”的那几家，它们直接影响夜间分龄结论。"),
    ]

    r = 2
    for kind, text in lines:
        cell = note.cell(row=r, column=2, value=text)
        if kind == "h1":
            cell.font = Font(name="微软雅黑", size=15, bold=True, color="1F3864")
            note.row_dimensions[r].height = 28
        elif kind == "h2":
            cell.font = Font(name="微软雅黑", size=11, bold=True, color="2F5597")
            note.row_dimensions[r].height = 22
        else:
            cell.font = Font(name="微软雅黑", size=10)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            note.row_dimensions[r].height = max(18, 15 * (len(text) // 46 + 1))
        r += 1

    wb.save(OUT)
    print(f"saved: {OUT}")
    print(f"rows: {len(missing)}")


if __name__ == "__main__":
    main()
