#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Harness A: 配置驱动 / pandas 数据管线 + 交替去均值（iterative demeaning）固定效应估计。
从 data/raw/ 原始数据独立出发，输出 outputs/tables_a/ 与 outputs/logs/harness_a.log。

架构特征：
  - JSON 配置控制样本、缩尾、阈值、随机种子、收敛容差
  - pandas groupby / merge 完成清洗与合并
  - 双向固定效应通过 np.bincount 交替投影精确吸收
  - 聚类稳健协方差按 SPEC.md 公式手工构造（与完整虚拟变量 OLS 一致）
"""
import os
import sys
import json
import time
import logging
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "outputs" / "tables_a"
LOGDIR = ROOT / "outputs" / "logs"
OUT.mkdir(parents=True, exist_ok=True)
LOGDIR.mkdir(parents=True, exist_ok=True)

CFG = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8"))

LOG = logging.getLogger("harness_a")
LOG.setLevel(logging.INFO)
LOG.handlers.clear()
LOG.addHandler(logging.FileHandler(LOGDIR / "harness_a.log", mode="w", encoding="utf-8"))
LOG.addHandler(logging.StreamHandler(sys.stdout))
LOG.handlers[0].setFormatter(logging.Formatter("%(asctime)s | A | %(levelname)s | %(message)s"))
LOG.handlers[1].setFormatter(logging.Formatter("%(asctime)s | A | %(levelname)s | %(message)s"))


# ------------------------------------------------------------------ 数据构建
def build_grid_year():
    """从逐日 NASA CSV 聚合 grid_id × year 气象暴露与历史常态。"""
    files = sorted((RAW / "nasa_daily").glob("G*.csv"))
    LOG.info("A: reading %d NASA daily grid files", len(files))
    bins = [25, 30, 33, 35, 37, 100]
    frames = []
    for f in files:
        d = pd.read_csv(f)
        if len(d) < 100:
            LOG.warning("A: short grid file %s (%d rows)", f.name, len(d))
            continue
        d["date"] = pd.to_datetime(d["date"])
        d["year"] = d["date"].dt.year
        tmax = d["t2m_max"].to_numpy()
        rh = d["rh2m"].to_numpy()
        tmean = d["t2m"].to_numpy()
        prec = d["precip"].to_numpy()
        d["heat35"] = (tmax >= 35.0).astype(float)
        d["heat37"] = (tmax >= 37.0).astype(float)
        d["heat_gdd"] = np.maximum(tmax - 35.0, 0.0)
        d["wet_heat"] = ((tmax >= 33.0) & (rh >= 60.0)).astype(float)
        d["tmean_d"] = tmean
        d["rh_d"] = rh
        d["prec_d"] = prec
        for j in range(len(bins) - 1):
            d[f"bin_{j}"] = ((tmax >= bins[j]) & (tmax < bins[j + 1])).astype(float)
        agg = d.groupby("year").agg(
            heat35=("heat35", "sum"), heat37=("heat37", "sum"),
            heat_gdd=("heat_gdd", "sum"), wet_heat=("wet_heat", "sum"),
            tmean=("tmean_d", "mean"), rh_mean=("rh_d", "mean"),
            precip=("prec_d", "sum"),
            **{f"bin_{j}": (f"bin_{j}", "sum") for j in range(len(bins) - 1)}
        ).reset_index()
        agg["grid_id"] = f.stem
        frames.append(agg)
    gy = pd.concat(frames, ignore_index=True)
    y0, y1 = CFG["baseline_years"]
    base_cols = ["heat35", "heat37", "heat_gdd", "wet_heat", "precip", "tmean", "rh_mean"]
    base = (gy[(gy["year"] >= y0) & (gy["year"] <= y1)]
            .groupby("grid_id")[base_cols].mean()
            .add_prefix("base_").reset_index())
    base["grid_heat_sd"] = (gy[(gy["year"] >= y0) & (gy["year"] <= y1)]
                           .groupby("grid_id")["heat35"].std().values)
    gy = gy.merge(base, on="grid_id", how="left")
    gy["heat_anom"] = gy["heat35"] - gy["base_heat35"]
    gy["heat_anom10"] = gy["heat_anom"] / CFG["scale_days"]
    gy["heat35_10"] = gy["heat35"] / CFG["scale_days"]
    gy["heat37_10"] = gy["heat37"] / CFG["scale_days"]
    gy["wet_heat_10"] = gy["wet_heat"] / CFG["scale_days"]
    gy["gdd_anom100"] = (gy["heat_gdd"] - gy["base_heat_gdd"]) / CFG["scale_gdd"]
    gy["precip_anom"] = gy["precip"] - gy["base_precip"]
    nat = gy.groupby("year")["heat_anom"].mean().rename("national_anom")
    gy = gy.merge(nat, on="year", how="left")
    gy["iv_heat"] = gy["grid_heat_sd"] * gy["national_anom"] / CFG["scale_days"]
    LOG.info("A: grid-year rows=%d, grids=%d", len(gy), gy["grid_id"].nunique())
    return gy


def winsorize_by_year(df, cols, p):
    out = df.copy()
    for c in cols:
        q1 = out.groupby("year")[c].transform(lambda s: s.quantile(p))
        q9 = out.groupby("year")[c].transform(lambda s: s.quantile(1 - p))
        out[c] = out[c].clip(lower=q1, upper=q9)
    return out


def build_panel():
    inc = pd.read_csv(RAW / "em_annual" / "em_income_annual.csv")
    bal = pd.read_csv(RAW / "em_annual" / "em_balance_annual.csv")
    cf = pd.read_csv(RAW / "em_annual" / "em_cashflow_annual.csv")
    geo = pd.read_csv(RAW / "firm_geo_raw.csv")
    gy = build_grid_year()
    LOG.info("A: raw rows income=%d balance=%d cashflow=%d geo=%d",
             len(inc), len(bal), len(cf), len(geo))

    df = inc.merge(bal, on=["SECUCODE", "REPORT_DATE"], how="inner", suffixes=("", "_b"))
    df = df.merge(cf, on=["SECUCODE", "REPORT_DATE"], how="inner", suffixes=("", "_c"))
    df["year"] = pd.to_datetime(df["REPORT_DATE"]).dt.year
    df = df[(df["year"] >= CFG["year_min"]) & (df["year"] <= CFG["year_max"])].copy()
    # 仅保留年报（报告日期为 12-31）
    df = df[pd.to_datetime(df["REPORT_DATE"]).dt.month == 12].copy()
    df = df.merge(geo, on="SECUCODE", how="left", suffixes=("", "_g"))
    df = df.merge(gy, on=["grid_id", "year"], how="left")

    num_cols = ["TOTAL_OPERATE_INCOME", "OPERATE_COST", "PARENT_NETPROFIT",
                "TOTAL_ASSETS", "TOTAL_LIABILITIES", "MONETARYFUNDS",
                "FIXED_ASSET", "PAY_STAFF_CASH", "NETCASH_OPERATE",
                "CONSTRUCT_LONG_ASSET", "EMP_NUM"]
    for c in num_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    n0 = len(df)
    df = df[~df["p_std"].isna() & ~df["c_std"].isna() & ~df["grid_id"].isna()]
    df = df[~df["INDUSTRYCSRC1"].fillna("").str.startswith("金融业")]
    df = df[(df["TOTAL_OPERATE_INCOME"] > 0) & (df["TOTAL_ASSETS"] > 0)
            & (df["PAY_STAFF_CASH"] > 0) & (df["EMP_NUM"] > 0)]
    df = df[~df["heat_anom10"].isna()].copy()
    LOG.info("A: sample after filters %d -> %d firms=%d years=%d-%d",
             n0, len(df), df["SECUCODE"].nunique(), df["year"].min(), df["year"].max())

    df["listing_year"] = pd.to_datetime(df["LISTING_DATE"], errors="coerce").dt.year
    df["firm_age"] = np.log(np.maximum(df["year"] - df["listing_year"] + 1.0, 1.0))
    df["labor_eff"] = np.log(df["TOTAL_OPERATE_INCOME"] / df["PAY_STAFF_CASH"])
    df["ln_rev"] = np.log(df["TOTAL_OPERATE_INCOME"])
    df["ln_emp_rev"] = np.log(df["TOTAL_OPERATE_INCOME"] / df["EMP_NUM"])
    df["roa100"] = 100.0 * df["PARENT_NETPROFIT"] / df["TOTAL_ASSETS"]
    df["cost_ratio"] = df["OPERATE_COST"] / df["TOTAL_OPERATE_INCOME"]
    df["ocf_ratio"] = df["NETCASH_OPERATE"] / df["TOTAL_OPERATE_INCOME"]
    df["invest_ratio"] = df["CONSTRUCT_LONG_ASSET"] / df["TOTAL_ASSETS"]
    df["size"] = np.log(df["TOTAL_ASSETS"])
    df["lev"] = df["TOTAL_LIABILITIES"] / df["TOTAL_ASSETS"]
    df["cash_ratio"] = df["MONETARYFUNDS"] / df["TOTAL_ASSETS"]
    df["cap_intensity"] = df["FIXED_ASSET"] / df["TOTAL_ASSETS"]
    df["wage_share"] = df["PAY_STAFF_CASH"] / df["TOTAL_OPERATE_INCOME"]
    df["prov_year"] = df["p_std"].astype(str) + "_" + df["year"].astype(str)
    df["year_fe"] = df["year"].astype(str)
    df["firm_id"] = df["SECUCODE"]
    df["city"] = df["c_std"]
    df["industry"] = df["INDUSTRYCSRC1"].fillna("").str.split("-").str[0]
    holder = df["ACTUAL_HOLDER"].fillna("")
    df["soe"] = holder.str.contains("国有|国资委|中央|国营", regex=True).astype(int)

    # 企业层面时间不变分组特征（全样本均值）
    df["wage_share_bar"] = df.groupby("SECUCODE")["wage_share"].transform("mean")
    df["labor_intensive"] = (df["wage_share_bar"] > df["wage_share_bar"].median()).astype(int)
    df["hot_region"] = (df["base_heat35"] > df["base_heat35"].median()).astype(int)

    wcols = ["labor_eff", "ln_rev", "ln_emp_rev", "roa100", "cost_ratio", "ocf_ratio",
             "invest_ratio", "size", "lev", "cash_ratio", "cap_intensity", "wage_share",
             "heat_anom10", "heat35_10", "heat37_10", "wet_heat_10", "gdd_anom100",
             "precip_anom", "iv_heat"]
    df = winsorize_by_year(df, wcols, CFG["winsor_p"])
    for j in range(5):
        df[f"bin_{j}"] = df[f"bin_{j}"].fillna(0.0)
    # 完整案例分析样本：控制变量 + 全部被解释变量 + 全部解释变量（两套 Harness 同一契约）
    complete = (["size", "lev", "cash_ratio", "firm_age", "precip_anom"]
                + ["labor_eff", "ln_rev", "ln_emp_rev", "roa100", "cost_ratio",
                   "ocf_ratio", "invest_ratio"]
                + ["heat_anom10", "heat35_10", "heat37_10", "gdd_anom100",
                   "wet_heat_10", "iv_heat"]
                + [f"bin_{j}" for j in range(5)])
    df = df.dropna(subset=complete).copy()
    df = df.reset_index(drop=True)
    df.to_csv(ROOT / "data" / "processed" / "panel_harness_a.csv", index=False)
    LOG.info("A: final panel %d rows, %d firms, %d cities, %d prov-year",
             len(df), df.firm_id.nunique(), df.city.nunique(), df.prov_year.nunique())
    return df


# ------------------------------------------------------------------ 估计引擎
def codes(df, col):
    c = pd.Categorical(df[col])
    return c.codes.astype(np.int64), len(c.categories)


def absorb(arr, code, ngrp):
    """对单一分组去均值；arr 为 1D 或 2D。"""
    if arr.ndim == 1:
        cnt = np.bincount(code, minlength=ngrp)
        s = np.bincount(code, weights=arr, minlength=ngrp)
        ok = cnt > 0
        mu = np.zeros(ngrp)
        mu[ok] = s[ok] / cnt[ok]
        return arr - mu[code]
    out = np.empty_like(arr)
    for j in range(arr.shape[1]):
        out[:, j] = absorb(arr[:, j], code, ngrp)
    return out


def fe_rank_d(df, fe_cols):
    """双向固定效应虚拟变量矩阵的真实秩 = Σ n_g − C，C 为 FE 二分图连通分量数。

    企业×(省×年) 固定效应下，不同省份的企业集合互不相通，C 约等于省份数；
    若误用 Σn_g − 1 会高估秩，导致聚类稳健标准误的有限样本校正偏大。
    """
    groups = [codes(df, c) for c in fe_cols]
    offs = np.cumsum([0] + [ng for _, ng in groups[:-1]])
    total = sum(ng for _, ng in groups)
    par = list(range(total))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for i in range(len(df)):
        r0 = find(int(groups[0][0][i]) + int(offs[0]))
        for j in range(1, len(groups)):
            rj = find(int(groups[j][0][i]) + int(offs[j]))
            if rj != r0:
                par[rj] = r0
    used = set()
    for j, (cd, ng) in enumerate(groups):
        used.update((cd.astype(np.int64) + int(offs[j])).tolist())
    ncomp = len({find(x) for x in used})
    return total - ncomp


def residualize(Y, X, df, fe_cols, tol=None, max_iter=None):
    tol = CFG["tol"] if tol is None else tol
    max_iter = CFG["max_iter"] if max_iter is None else max_iter
    Y = np.asarray(Y, dtype=float).reshape(-1, 1) if np.ndim(Y) == 1 else np.asarray(Y, dtype=float)
    X = np.asarray(X, dtype=float).reshape(-1, 1) if np.ndim(X) == 1 else np.asarray(X, dtype=float)
    Yt, Xt = Y.copy(), X.copy()
    groups = [codes(df, c) for c in fe_cols]
    for it in range(max_iter):
        old = Yt.copy()
        for cd, ng in groups:
            Yt = absorb(Yt, cd, ng)
            Xt = absorb(Xt, cd, ng)
        diff = np.max(np.abs(Yt - old))
        if diff < tol:
            break
    rank_d = fe_rank_d(df, fe_cols)
    return Yt, Xt, rank_d, it + 1


def cluster_se(Xt, e, df, cluster_col, rank_d):
    N, k = Xt.shape
    gcode, ngrp = codes(df, cluster_col)
    G = ngrp
    XtX_inv = np.linalg.inv(Xt.T @ Xt)
    score = np.column_stack([
        np.bincount(gcode, weights=Xt[:, j] * e, minlength=ngrp)
        for j in range(k)
    ])
    meat = score.T @ score
    corr = (G / (G - 1.0)) * ((N - 1.0) / (N - rank_d - k))
    V = XtX_inv @ meat @ XtX_inv * corr
    return np.sqrt(np.diag(V))


def fe_ols(df, ycol, xcols, fe_cols, cluster="city", controls=True):
    ctrl = ["size", "lev", "cash_ratio", "firm_age", "precip_anom"] if controls else []
    cols = list(xcols) + ctrl
    Y = df[ycol].to_numpy(dtype=float)
    X = df[cols].to_numpy(dtype=float)
    Yt, Xt, rank_d, iters = residualize(Y, X, df, fe_cols)
    beta = np.linalg.solve(Xt.T @ Xt, Xt.T @ Yt[:, 0]).flatten()
    e = Yt[:, 0] - Xt @ beta
    se = cluster_se(Xt, e, df, "city" if cluster == "city" else "prov_year", rank_d)
    t = beta / se
    return {"beta": beta[0], "se": se[0], "t": t[0],
            "n": len(df), "clusters": df["city" if cluster == "city" else "prov_year"].nunique(),
            "fe": "+".join(fe_cols), "controls": controls, "cluster": cluster,
            "rank_d": rank_d, "iters": iters, "all_beta": beta, "all_se": se, "cols": cols}


def iv_2sls(df, ycol, xcol, zcol, fe_cols, controls=True, cluster="city"):
    ctrl = ["size", "lev", "cash_ratio", "firm_age", "precip_anom"] if controls else []
    cols = [xcol] + ctrl
    Y = df[ycol].to_numpy(dtype=float)
    X = df[cols].to_numpy(dtype=float)
    Z = df[[zcol] + ctrl].to_numpy(dtype=float)
    Yt, Xt, rank_d, _ = residualize(Y, X, df, fe_cols)
    _, Zt, _, _ = residualize(Z, Z, df, fe_cols)
    ZtX = Zt.T @ Xt
    ZtY = Zt.T @ Yt[:, 0]
    ZtZ_inv = np.linalg.inv(Zt.T @ Zt)
    A = ZtX.T @ ZtZ_inv @ ZtX
    beta = np.linalg.solve(A, ZtX.T @ ZtZ_inv @ ZtY)
    xi = Yt[:, 0] - Xt @ beta
    # 一阶段
    pi = ZtZ_inv @ (Zt.T @ Xt[:, 0])
    e1 = Xt[:, 0] - Zt[:, 0] * pi[0]
    se1 = cluster_se(Zt[:, 0].reshape(-1, 1), e1, df, "city", rank_d)[0]
    fstat = (pi[0] / se1) ** 2
    # 2SLS 聚类稳健 SE（单工具变量）
    gcode, ngrp = codes(df, "city")
    G = ngrp
    Ainv = np.linalg.inv(A)
    proj = (Zt @ ZtZ_inv @ ZtX)  # N x k
    a_i = (Zt[:, 0] * xi) * pi[0]  # 标量简化：X̃'Z̃(Z̃'Z̃)^-1 Z̃_i ξ_i
    # 通用构造：score_g = Σ_{i in g} (ZtZ_inv @ Zt_i * xi_i) * (Zt_i' Xt)
    s = np.zeros((ngrp, X.shape[1]))
    for j in range(X.shape[1]):
        w = (Zt[:, 0] * xi) * ZtZ_inv[0, 0] * ZtX[0, j]
        s[:, j] = np.bincount(gcode, weights=w, minlength=ngrp)
    corr = (G / (G - 1.0)) * ((len(df) - 1.0) / (len(df) - rank_d - X.shape[1]))
    V = Ainv @ (s.T @ s) @ Ainv * corr
    return {"beta": beta[0], "se": np.sqrt(V[0, 0]), "t": beta[0] / np.sqrt(V[0, 0]),
            "first_pi": pi[0], "first_se": se1, "first_f": fstat,
            "n": len(df), "clusters": G, "rank_d": rank_d}


# ------------------------------------------------------------------ 表格输出
def save_table(name, rows, columns):
    d = pd.DataFrame(rows, columns=columns)
    d.to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8-sig")
    (OUT / f"{name}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    LOG.info("A: saved %s (%d rows)", name, len(rows))


def run_all(df):
    fe_fy = ["firm_id", "year_fe"]
    fe_fpy = ["firm_id", "prov_year"]
    ctrl = ["size", "lev", "cash_ratio", "firm_age", "precip_anom"]

    # T1 descriptive
    vlist = ["labor_eff", "heat_anom10", "heat35", "heat37", "wet_heat", "ln_rev",
             "roa100", "cost_ratio", "ocf_ratio", "invest_ratio", "size", "lev"]
    rows = []
    for v in vlist:
        s = df[v].dropna()
        rows.append({"var": v, "N": int(len(s)), "mean": s.mean(), "sd": s.std(ddof=1),
                     "p1": s.quantile(0.01), "p50": s.quantile(0.50), "p99": s.quantile(0.99)})
    save_table("T1_descriptive", rows, ["var", "N", "mean", "sd", "p1", "p50", "p99"])

    # T2 baseline
    specs = [
        ("(1) FE+年FE,无控制", ["heat_anom10"], fe_fy, False, "city"),
        ("(2) FE+年FE,含控制", ["heat_anom10"], fe_fy, True, "city"),
        ("(3) FE+省×年FE,主规格", ["heat_anom10"], fe_fpy, True, "city"),
        ("(4) 高温日水平值", ["heat35_10"], fe_fpy, True, "city"),
        ("(5) 主规格,省×年聚类", ["heat_anom10"], fe_fpy, True, "prov_year"),
    ]
    rows = []
    for label, x, fe, c, cl in specs:
        r = fe_ols(df, "labor_eff", x, fe, cluster=cl, controls=c)
        rows.append({"spec": label, "x": x[0], "beta": r["beta"], "se": r["se"], "t": r["t"],
                     "N": r["n"], "clusters": r["clusters"], "fe": r["fe"],
                     "cluster": r["cluster"], "controls": r["controls"]})
    save_table("T2_baseline", rows,
               ["spec", "x", "beta", "se", "t", "N", "clusters", "fe", "cluster", "controls"])

    # T3 outcomes
    rows = []
    for y in ["labor_eff", "ln_rev", "ln_emp_rev", "roa100", "cost_ratio", "ocf_ratio", "invest_ratio"]:
        r = fe_ols(df, y, ["heat_anom10"], fe_fpy, cluster="city", controls=True)
        rows.append({"y": y, "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    save_table("T3_outcomes", rows, ["y", "beta", "se", "t", "N"])

    # T4 intensity / bins / wet heat
    rows = []
    for x in ["heat_anom10", "heat35_10", "heat37_10", "gdd_anom100", "wet_heat_10"]:
        r = fe_ols(df, "labor_eff", [x], fe_fpy, cluster="city", controls=True)
        rows.append({"spec": x, "x": x, "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    bins = [f"bin_{j}" for j in range(1, 5)]  # 省略 bin_0 ([25,30)) 为基准
    Y = df["labor_eff"].to_numpy()
    X = df[bins + ctrl].to_numpy()
    Yt, Xt, rank_d, _ = residualize(Y, X, df, fe_fpy)
    beta = np.linalg.solve(Xt.T @ Xt, Xt.T @ Yt[:, 0]).flatten()
    e = Yt[:, 0] - Xt @ beta
    se = cluster_se(Xt, e, df, "city", rank_d)
    for j, b in enumerate(bins):
        rows.append({"spec": "temperature_bins", "x": b, "beta": beta[j],
                     "se": se[j], "t": beta[j] / se[j], "N": len(df)})
    save_table("T4_intensity", rows, ["spec", "x", "beta", "se", "t", "N"])

    # T5 heterogeneity
    groups = [
        ("劳动密集型", df[df["labor_intensive"] == 1]),
        ("资本/低劳动密集", df[df["labor_intensive"] == 0]),
        ("高历史高温地区", df[df["hot_region"] == 1]),
        ("低历史高温地区", df[df["hot_region"] == 0]),
        ("制造业", df[df["industry"] == "制造业"]),
        ("非制造业", df[df["industry"] != "制造业"]),
        ("国有企业", df[df["soe"] == 1]),
        ("非国有企业", df[df["soe"] == 0]),
    ]
    rows = []
    for label, sub in groups:
        r = fe_ols(sub, "labor_eff", ["heat_anom10"], fe_fpy, cluster="city", controls=True)
        rows.append({"group": label, "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    save_table("T5_heterogeneity", rows, ["group", "beta", "se", "t", "N"])

    # T6 IV
    r = iv_2sls(df, "labor_eff", "heat_anom10", "iv_heat", fe_fpy, controls=True)
    save_table("T6_iv", [{"spec": "2SLS: heat_anom10 ~ iv_heat", "beta": r["beta"],
                          "se": r["se"], "t": r["t"], "first_pi": r["first_pi"],
                          "first_se": r["first_se"], "first_f": r["first_f"],
                          "N": r["n"], "clusters": r["clusters"]}],
               ["spec", "beta", "se", "t", "first_pi", "first_se", "first_f", "N", "clusters"])

    # T7 robustness
    rows = []
    # lead & lag
    df = df.sort_values(["firm_id", "year"]).copy()
    df["heat_lead1"] = df.groupby("firm_id")["heat_anom10"].shift(-1)
    df["heat_lag1"] = df.groupby("firm_id")["heat_anom10"].shift(1)
    for x in ["heat_lead1", "heat_lag1"]:
        sub = df.dropna(subset=[x])
        r = fe_ols(sub, "labor_eff", [x], fe_fpy, cluster="city", controls=True)
        rows.append({"spec": x, "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    # drop 2020
    sub = df[df["year"] != 2020]
    r = fe_ols(sub, "labor_eff", ["heat_anom10"], fe_fpy, cluster="city", controls=True)
    rows.append({"spec": "剔除2020年", "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    # balanced panel
    cnt = df.groupby("firm_id")["year"].nunique()
    keep = cnt[cnt == cnt.max()].index
    sub = df[df["firm_id"].isin(keep)]
    r = fe_ols(sub, "labor_eff", ["heat_anom10"], fe_fpy, cluster="city", controls=True)
    rows.append({"spec": "平衡面板", "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    # placebo: within-year permutation of heat_anom10
    rng = np.random.default_rng(CFG["seed"])
    h = df["heat_anom10"].to_numpy().copy()
    placebos = []
    yr_vec = df["year"].to_numpy()
    for rep in range(CFG["placebo_reps"]):
        perm = h.copy()
        for y in sorted(df["year"].unique()):
            ii = np.flatnonzero(yr_vec == y)
            perm[ii] = rng.permutation(h[ii])
        tmp = df.copy()
        tmp["heat_perm"] = perm
        r = fe_ols(tmp, "labor_eff", ["heat_perm"], fe_fpy, cluster="city", controls=True)
        placebos.append(r["beta"])
    placebos = np.array(placebos)
    rows.append({"spec": "安慰剂均值(500次)", "beta": float(placebos.mean()),
                 "se": float(placebos.std(ddof=1)), "t": float(np.mean(np.abs(placebos) >= abs(fe_ols(df, "labor_eff", ["heat_anom10"], fe_fpy, controls=True)["beta"]))),
                 "N": len(df)})
    save_table("T7_robustness", rows, ["spec", "beta", "se", "t", "N"])
    (OUT / "placebo_betas.json").write_text(json.dumps(placebos.tolist()), encoding="utf-8")


def main():
    t0 = time.time()
    LOG.info("=== HARNESS A START ===")
    df = build_panel()
    run_all(df)
    LOG.info("=== HARNESS A DONE in %.1fs ===", time.time() - t0)


if __name__ == "__main__":
    main()
