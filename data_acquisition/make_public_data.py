#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为公开仓库生成轻量、可直接复现实证的聚合数据文件。

逐日 NASA 原始网格文件（656 个 CSV，约 314MB）可通过
`python3 data_acquisition/fetch_raw.py --stage nasa` 从公开接口完整重下；
本脚本从其聚合出 grid×year 气象暴露表，供无需重下逐日文件时核验与复现。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harness_a"))
import run_harness_a as A  # noqa: E402  仅复用聚合函数，不参与两套 Harness 的结果生成

OUT = ROOT / "data" / "processed"
OUT.mkdir(parents=True, exist_ok=True)


def main():
    gy = A.build_grid_year()
    keep = ["grid_id", "year", "heat35", "heat37", "heat_gdd", "wet_heat",
            "tmean", "rh_mean", "precip", "base_heat35", "base_heat37",
            "base_heat_gdd", "base_wet_heat", "base_precip", "base_tmean",
            "base_rh_mean", "grid_heat_sd", "heat_anom", "heat_anom10",
            "heat35_10", "heat37_10", "wet_heat_10", "gdd_anom100",
            "precip_anom", "national_anom", "iv_heat"] + [f"bin_{j}" for j in range(5)]
    cols = [c for c in keep if c in gy.columns]
    gy[cols].to_csv(OUT / "grid_year_weather.csv", index=False, float_format="%.6f")
    print("wrote", OUT / "grid_year_weather.csv", "rows", len(gy), "cols", len(cols))


if __name__ == "__main__":
    main()
