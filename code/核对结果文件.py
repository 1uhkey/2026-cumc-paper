"""逐单元格核对支撑包中的五份 Excel 与冻结模型轨迹。"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import openpyxl


T = 144
START_DATE = date(2025, 2, 1)
CASES = [
    ("result2.xlsx", "fixed_q2_a0.8_none", False),
    ("result3.xlsx", "fixed_q3_k17_selective", True),
    ("result4-2.xlsx", "variable_q2_a0.8_none", False),
    ("result4-3.xlsx", "variable_q3_k17_selective", True),
]


def numeric_matrix(ws, r1: int, c1: int, r2: int, c2: int) -> np.ndarray:
    return np.array(list(ws.iter_rows(min_row=r1, max_row=r2, min_col=c1, max_col=c2, values_only=True)), dtype=float)


def as_date(v):
    return v.date() if isinstance(v, datetime) else v


def close(a, b, tol=1e-6):
    aa, bb = np.asarray(a, float), np.asarray(b, float)
    assert aa.shape == bb.shape
    gap = float(np.max(np.abs(aa - bb))) if aa.size else 0.0
    assert np.all(np.isfinite(aa)) and gap < tol, gap
    return gap


def check_q1(root: Path):
    z = np.load(root / "数据/结果数据/第一问_确定性LP解.npz")
    wb = openpyxl.load_workbook(root / "结果文件/result1.xlsx", data_only=False, read_only=True)
    close(numeric_matrix(wb["计划购电量"], 2, 2, 145, 2).ravel(), z["q"])
    ws = wb["充放电量"]
    close(numeric_matrix(ws, 2, 2, 7, 3), np.c_[z["c"].reshape(6, 24).sum(1), z["b"].reshape(6, 24).sum(1)])
    wb.close()
    return {"file": "result1.xlsx", "cost": float(z["cost"])}


def check_policy(root: Path, filename: str, policy: str, adjusted: bool):
    tr = np.load(root / f"数据/结果数据/{policy}_trace.npz")["trace"].reshape(334, T, 13)
    obj = json.loads((root / f"数据/结果数据/{policy}.json").read_text(encoding="utf-8"))
    wb = openpyxl.load_workbook(root / "结果文件" / filename, data_only=True, read_only=True)
    q, a, e = tr[:, :, 1], tr[:, :, 2], tr[:, :, 5]
    close(numeric_matrix(wb["计划购电量"], 2, 2, 335, 145), q)
    if adjusted:
        close(numeric_matrix(wb["调整购电量"], 2, 2, 335, 145), a)
    dates = [START_DATE + timedelta(days=i) for i in range(334)]
    plan_dates = [as_date(row[0]) for row in wb["计划购电量"].iter_rows(min_row=2, max_row=335, min_col=1, max_col=1, values_only=True)]
    assert plan_dates == dates
    st = wb["充放电量"]
    storage = numeric_matrix(st, 2, 3, 2005, 4).reshape(334, 6, 2)
    expected_storage = np.stack([tr[:, :, 3].reshape(334, 6, 24).sum(2), tr[:, :, 4].reshape(334, 6, 24).sum(2)], axis=2)
    close(storage, expected_storage)
    em = wb["紧急购电量"]
    restored = np.zeros((334, T)); current = None
    for row in em.iter_rows(min_row=2, values_only=True):
        if not any(v is not None for v in row[:3]):
            continue
        d, period, amount = row[:3]
        if d is not None:
            current = as_date(d)
        assert current in dates
        i = (current - START_DATE).days
        if period == "无":
            assert abs(float(amount or 0)) < 1e-8 and not np.any(e[i] > 1e-7)
            continue
        one, two = str(period).split("-")
        sh, sm = map(int, one.split(":")); eh, mm = map(int, two.split(":"))
        lo, hi = sh * 6 + sm // 10, eh * 6 + mm // 10
        restored[i, lo:hi] = e[i, lo:hi]
        close([amount], [e[i, lo:hi].sum()])
    close(restored, e)
    wb.close()
    cost = float(obj["summary"]["cost"])
    close([tr[:, :, 9].sum()], [cost])
    return {"file": filename, "policy": policy, "cost": cost, "emergency_kWh": float(e.sum())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--package-dir", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--report", type=Path)
    args = ap.parse_args()
    root = args.package_dir.resolve()
    reports = [check_q1(root)] + [check_policy(root, *case) for case in CASES]
    result = {"status": "passed", "tolerance_abs": 1e-6, "workbooks": reports}
    output = args.report or root / "核验记录/五份Excel逐项核验_本包.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
