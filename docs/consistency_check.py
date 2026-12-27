#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐格比对两套 Harness 的输出表，生成一致性报告（JSON + Markdown）。

比对规则：
  - 数值单元格：|a-b| <= max(atol, rtol*max(|a|,|b|))，默认 atol=1e-8, rtol=1e-6
  - 文本/布尔单元格：完全相同
  - 安慰剂系数分布：逐元素比对（同一随机种子/同一置换流程应完全一致）
"""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
A = ROOT / "outputs" / "tables_a"
B = ROOT / "outputs" / "tables_b"
DOCS = ROOT / "docs"
ATOL, RTOL = 1e-8, 1e-6

TABLES = ["T1_descriptive", "T2_baseline", "T3_outcomes", "T4_intensity",
          "T5_heterogeneity", "T6_iv", "T7_robustness"]


def close(x, y):
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        if isinstance(x, bool) or isinstance(y, bool):
            return x == y
        if math.isnan(x) and math.isnan(y):
            return True
        return abs(x - y) <= max(ATOL, RTOL * max(abs(x), abs(y)))
    return x == y


def compare(name):
    pa, pb = A / f"{name}.json", B / f"{name}.json"
    if not (pa.exists() and pb.exists()):
        return {"table": name, "status": "MISSING", "cells": 0, "mismatches": []}
    ra, rb = json.loads(pa.read_text(encoding="utf-8")), json.loads(pb.read_text(encoding="utf-8"))
    bad, ncell = [], 0
    if len(ra) != len(rb):
        bad.append({"row": "length", "msg": f"row count {len(ra)} vs {len(rb)}"})
    for i, (x, y) in enumerate(zip(ra, rb)):
        if set(x) != set(y):
            bad.append({"row": i, "msg": f"columns {sorted(x)} vs {sorted(y)}"})
            continue
        for k in x:
            ncell += 1
            if not close(x[k], y[k]):
                bad.append({"row": i, "col": k, "a": x[k], "b": y[k],
                            "absdiff": abs(x[k] - y[k]) if isinstance(x[k], (int, float))
                            and isinstance(y[k], (int, float)) else None})
    return {"table": name, "status": "PASS" if not bad else "FAIL",
            "rows": len(ra), "cells": ncell, "mismatches": bad[:50]}


def main():
    res = [compare(t) for t in TABLES]
    # 安慰剂分布
    pa, pb = A / "placebo_betas.json", B / "placebo_betas.json"
    pdiff = None
    if pa.exists() and pb.exists():
        xa, xb = json.loads(pa.read_text()), json.loads(pb.read_text())
        pdiff = {"n_a": len(xa), "n_b": len(xb),
                 "max_abs_diff": max(abs(u - v) for u, v in zip(xa, xb)),
                 "mean_a": sum(xa) / len(xa), "mean_b": sum(xb) / len(xb)}
    summary = {"atol": ATOL, "rtol": RTOL, "tables": res, "placebo": pdiff,
               "all_pass": all(r["status"] == "PASS" for r in res)
               and (pdiff is None or pdiff["max_abs_diff"] <= ATOL)}
    (DOCS / "consistency_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# 两套 Harness 一致性核查报告", "",
             f"容差：绝对误差 ≤ {ATOL}，相对误差 ≤ {RTOL}。", "",
             "| 表格 | 行数 | 单元格数 | 状态 | 不一致格数 |", "|---|---|---|---|---|"]
    for r in res:
        lines.append(f"| {r['table']} | {r.get('rows','-')} | {r['cells']} | "
                     f"{r['status']} | {len(r['mismatches'])} |")
    lines += ["", f"安慰剂系数分布逐元素比对：最大绝对差 = "
              f"{pdiff['max_abs_diff'] if pdiff else 'N/A'}。", "",
              f"**总体结论：{'全部一致 (PASS)' if summary['all_pass'] else '存在不一致 (FAIL)，须重做'}**", ""]
    if any(r["mismatches"] for r in res):
        lines += ["## 不一致明细（前 50 条）", ""]
        for r in res:
            for m in r["mismatches"]:
                lines.append(f"- {r['table']}: {m}")
    (DOCS / "consistency_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"all_pass": summary["all_pass"],
                      "tables": {r["table"]: r["status"] for r in res},
                      "placebo_max_diff": pdiff["max_abs_diff"] if pdiff else None},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
