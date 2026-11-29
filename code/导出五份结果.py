"""将冻结主方案的重放轨迹写入题目给定的五份 Excel 模板。

Python 3.12；依赖 numpy、openpyxl。
示例：
python 导出五份结果.py --data-dir 原题附件目录 --replay-dir 主方案重放结果 --output-dir Excel输出目录

data-dir 中应有“附件5/result1.xlsx”至“附件5/result4-3.xlsx”；
replay-dir 应由 main.py 生成，包含 q1_solution.npz、q2/q3/q4_q2/q4_q3 的 JSON 与 NPZ。
"""
from __future__ import annotations

import argparse
import json
import shutil
from copy import copy
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import openpyxl


T = 144
START_DATE = date(2025, 2, 1)
CASES = [
    ("result2.xlsx", "q2", False),
    ("result3.xlsx", "q3", True),
    ("result4-2.xlsx", "q4_q2", False),
    ("result4-3.xlsx", "q4_q3", True),
]


def interval(t: int) -> str:
    return f"{t // 6:02d}:{t % 6 * 10:02d}-{(t + 1) // 6:02d}:{(t + 1) % 6 * 10:02d}"


def copy_style_row(ws, source_row: int, target_row: int, max_col: int) -> None:
    """模板行数不足时复制最近样式；正常官方模板一般不会触发。"""
    ws.row_dimensions[target_row].height = ws.row_dimensions[source_row].height
    for col in range(1, max_col + 1):
        src, dst = ws.cell(source_row, col), ws.cell(target_row, col)
        if src.has_style:
            dst._style = copy(src._style)
        if src.number_format:
            dst.number_format = src.number_format
        if src.alignment:
            dst.alignment = copy(src.alignment)
        if src.font:
            dst.font = copy(src.font)
        if src.fill:
            dst.fill = copy(src.fill)
        if src.border:
            dst.border = copy(src.border)


def ensure_rows(ws, n: int, max_col: int) -> None:
    if ws.max_row >= n:
        return
    source = max(2, ws.max_row)
    for row in range(ws.max_row + 1, n + 1):
        copy_style_row(ws, source, row, max_col)


def save_book(wb, path: Path) -> None:
    try:
        wb.calculation.fullCalcOnLoad = True
        wb.calculation.forceFullCalc = True
        wb.calculation.calcMode = "auto"
    except AttributeError:
        pass
    wb.save(path)
    wb.close()


def export_q1(template: Path, replay: Path, output: Path) -> None:
    shutil.copy2(template, output)
    z = np.load(replay / "q1_solution.npz")
    q, c, b, soc = z["q"], z["c"], z["b"], z["S"]
    cost = float(z["cost"])
    assert q.shape == c.shape == b.shape == (T,) and soc.shape == (T + 1,)
    wb = openpyxl.load_workbook(output)
    ws = wb["计划购电量"]
    for t in range(T):
        ws.cell(t + 2, 1, interval(t))
        ws.cell(t + 2, 2, float(q[t]))
        ws.cell(t + 2, 2).number_format = "0.0000"
    ws["D1"], ws["E1"] = "项目", "数值"
    ws["D2"], ws["E2"] = "全天购电量（kWh）", "=SUM(B2:B145)"
    ws["D3"], ws["E3"] = "全天购电费（元）", cost
    ws["E2"].number_format = ws["E3"].number_format = "0.0000"
    st = wb["充放电量"]
    ensure_rows(st, 7, 5)
    for j in range(6):
        row = j + 2
        st.cell(row, 1, f"{4*j}:00-{4*j+4}:00")
        st.cell(row, 2, float(c[j * 24:(j + 1) * 24].sum()))
        st.cell(row, 3, float(b[j * 24:(j + 1) * 24].sum()))
        st.cell(row, 4, "0:00" if j == 0 else "24:00" if j == 1 else None)
        st.cell(row, 5, float(soc[0]) if j == 0 else float(soc[-1]) if j == 1 else None)
        st.cell(row, 2).number_format = st.cell(row, 3).number_format = "0.0000"
    save_book(wb, output)


def emergency_rows(trace: np.ndarray):
    rows = []
    for i in range(trace.shape[0]):
        day = START_DATE + timedelta(days=i)
        e = trace[i, :, 5]
        flag = e > 1e-7
        edges = np.diff(np.r_[False, flag, False].astype(int))
        starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
        if not len(starts):
            rows.append([day, "无", 0.0])
            continue
        for j, (lo, hi) in enumerate(zip(starts, ends)):
            label = f"{lo // 6:02d}:{lo % 6 * 10:02d}-{hi // 6:02d}:{hi % 6 * 10:02d}"
            rows.append([day if j == 0 else None, label, float(e[lo:hi].sum())])
    return rows


def export_policy(template: Path, replay: Path, output: Path, key: str, adjusted: bool) -> None:
    shutil.copy2(template, output)
    trace = np.load(replay / f"{key}_trace.npz")["trace"].reshape(-1, T, 13)
    obj = json.loads((replay / f"{key}.json").read_text(encoding="utf-8"))
    assert trace.shape[0] == 334
    q, a, c, b, e = (trace[:, :, j] for j in range(1, 6))
    p = trace[:, :, 8]
    base = (p * q).sum(axis=1)
    adjust = (p * (1.5 * np.maximum(a - q, 0) + 0.5 * np.maximum(q - a, 0))).sum(axis=1)
    emergency_cost = (5 * p * e).sum(axis=1)
    total = base + adjust + emergency_cost
    assert abs(float(total.sum()) - float(obj["summary"]["cost"])) < 1e-6
    wb = openpyxl.load_workbook(output)
    sheets = [("计划购电量", q, base)]
    if adjusted:
        sheets.append(("调整购电量", a, adjust))
    for sheet_name, values, costs in sheets:
        ws = wb[sheet_name]
        ensure_rows(ws, 335, 147)
        for t in range(T):
            ws.cell(1, t + 2, interval(t))
        ws.cell(1, 146, "全天购电量（kWh）")
        ws.cell(1, 147, "全天基础计划费" if sheet_name == "计划购电量" else "全天调整相关费")
        for i in range(334):
            row = i + 2
            ws.cell(row, 1, START_DATE + timedelta(days=i))
            ws.cell(row, 1).number_format = "yyyy-mm-dd"
            for t in range(T):
                ws.cell(row, t + 2, float(values[i, t]))
                ws.cell(row, t + 2).number_format = "0.0000"
            ws.cell(row, 146, f"=SUM(B{row}:EO{row})")
            ws.cell(row, 147, float(costs[i]))
            ws.cell(row, 146).number_format = ws.cell(row, 147).number_format = "0.0000"
        ws.freeze_panes = "B2"
    st = wb["充放电量"]
    ensure_rows(st, 2005, 6)
    for row in st.iter_rows(min_row=2, max_row=st.max_row, min_col=1, max_col=6):
        for cell in row:
            cell.value = None
    for i in range(334):
        for j in range(6):
            row = 2 + i * 6 + j
            st.cell(row, 1, START_DATE + timedelta(days=i) if j == 0 else None)
            st.cell(row, 2, f"{4*j}:00-{4*j+4}:00")
            st.cell(row, 3, float(c[i, j * 24:(j + 1) * 24].sum()))
            st.cell(row, 4, float(b[i, j * 24:(j + 1) * 24].sum()))
            st.cell(row, 5, "0:00" if j == 0 else "24:00" if j == 1 else None)
            st.cell(row, 6, float(trace[i, 0, 6]) if j == 0 else float(trace[i, -1, 7]) if j == 1 else None)
            st.cell(row, 1).number_format = "yyyy-mm-dd"
            st.cell(row, 3).number_format = st.cell(row, 4).number_format = st.cell(row, 6).number_format = "0.0000"
    st.freeze_panes = "A2"
    erows = emergency_rows(trace)
    em = wb["紧急购电量"]
    ensure_rows(em, len(erows) + 1, 3)
    for row in em.iter_rows(min_row=2, max_row=em.max_row, min_col=1, max_col=3):
        for cell in row:
            cell.value = None
    for i, values in enumerate(erows, start=2):
        for j, value in enumerate(values, start=1):
            em.cell(i, j, value)
        em.cell(i, 1).number_format = "yyyy-mm-dd"
        em.cell(i, 3).number_format = "0.0000"
    em.freeze_panes = "A2"
    save_book(wb, output)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, required=True, help="包含附件1—5的原题附件目录")
    ap.add_argument("--replay-dir", type=Path, required=True, help="main.py 的输出目录")
    ap.add_argument("--output-dir", type=Path, required=True)
    args = ap.parse_args()
    templates = args.data_dir / "附件5"
    args.output_dir.mkdir(parents=True, exist_ok=True)
    required = [templates / "result1.xlsx"] + [templates / x[0] for x in CASES]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError("缺少题目结果模板：" + "；".join(missing))
    export_q1(templates / "result1.xlsx", args.replay_dir, args.output_dir / "result1.xlsx")
    for filename, key, adjusted in CASES:
        export_policy(templates / filename, args.replay_dir, args.output_dir / filename, key, adjusted)
    print(json.dumps({"status": "passed", "files": ["result1.xlsx"] + [x[0] for x in CASES]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
