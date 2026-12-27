#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Harness B: 独立实现的稀疏虚拟变量法 / csv 原生解析管线。
从 data/raw/ 原始数据独立出发，不导入 harness_a 任何模块，输出 outputs/tables_b/。

架构特征（与 Harness A 完全不同）：
  - 使用 Python 标准库 csv 逐行解析原始文件，字典手工完成三表与地理/气象连接
  - 双向固定效应通过稀疏虚拟变量矩阵 D 的法方程 (D'D)Λ = D'M 一次性精确求解
    （scipy.sparse.linalg.spsolve），而非迭代投影
  - 聚类稳健协方差与 2SLS 均独立实现；随机安慰剂使用独立抽取流程
"""
import csv
import sys
import json
import time
import logging
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "outputs" / "tables_b"
LOGDIR = ROOT / "outputs" / "logs"
OUT.mkdir(parents=True, exist_ok=True)
LOGDIR.mkdir(parents=True, exist_ok=True)

CFG = json.loads((ROOT / "harness_a" / "config.json").read_text(encoding="utf-8"))
# 注：仅复用配置文件中的公开数值契约（SPEC.md），不复用任何代码/模块

LOG = logging.getLogger("harness_b")
LOG.setLevel(logging.INFO)
LOG.handlers.clear()
LOG.addHandler(logging.FileHandler(LOGDIR / "harness_b.log", mode="w", encoding="utf-8"))
LOG.addHandler(logging.StreamHandler(sys.stdout))
LOG.handlers[0].setFormatter(logging.Formatter("%(asctime)s | B | %(levelname)s | %(message)s"))
LOG.handlers[1].setFormatter(logging.Formatter("%(asctime)s | B | %(levelname)s | %(message)s"))

CTRL = ["size", "lev", "cash_ratio", "firm_age", "precip_anom"]


def read_csv_rows(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def fnum(v):
    try:
        x = float(v)
        return x if np.isfinite(x) else np.nan
    except (TypeError, ValueError):
        return np.nan


def build_grid_year_b():
    """逐行扫描 NASA CSV，用字典聚合同一 grid×year。"""
    files = sorted((RAW / "nasa_daily").glob("G*.csv"))
    LOG.info("B: scanning %d NASA daily files", len(files))
    bins = [25, 30, 33, 35, 37, 100]
    # key: (grid_id, year) -> dict of accumulators
    acc = {}

    def slot(gid, yr):
        k = (gid, yr)
        if k not in acc:
            acc[k] = dict(n=0, heat35=0., heat37=0., gdd=0., wet=0.,
                          tmean=0., rh=0., prec=0., bins=[0.] * 5)
        return acc[k]

    for fp in files:
        gid = fp.stem
        with open(fp, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                yr = int(row["date"][:4])
                s = slot(gid, yr)
                tmax = fnum(row["t2m_max"])
                rh = fnum(row["rh2m"])
                tm = fnum(row["t2m"])
                pr = fnum(row["precip"])
                if not np.isfinite(tmax):
                    continue
                s["n"] += 1
                s["heat35"] += 1.0 if tmax >= 35.0 else 0.0
                s["heat37"] += 1.0 if tmax >= 37.0 else 0.0
                s["gdd"] += max(tmax - 35.0, 0.0)
                if np.isfinite(rh):
                    s["wet"] += 1.0 if (tmax >= 33.0 and rh >= 60.0) else 0.0
                    s["rh"] += rh
                if np.isfinite(tm):
                    s["tmean"] += tm
                if np.isfinite(pr):
                    s["prec"] += pr
                for j in range(5):
                    if bins[j] <= tmax < bins[j + 1]:
                        s["bins"][j] += 1.0
    keys = sorted(acc.keys())
    base = {}
    y0, y1 = CFG["baseline_years"]
    for gid, yr in keys:
        if y0 <= yr <= y1:
            base.setdefault(gid, []).append((yr, acc[(gid, yr)]))
    base_mean = {}
    base_sd = {}
    for gid, lst in base.items():
        a35 = np.array([x[1]["heat35"] for x in lst], dtype=float)
        base_mean[gid] = {
            "heat35": a35.mean(),
            "heat_gdd": np.mean([x[1]["gdd"] for x in lst]),
            "precip": np.mean([x[1]["prec"] for x in lst]),
        }
        base_sd[gid] = a35.std(ddof=1)
    nat = {}
    for _, yr in keys:
        vals = [acc[(g, yr)]["heat35"] - base_mean[g]["heat35"]
                for g in base_mean if (g, yr) in acc]
        nat[yr] = float(np.mean(vals)) if vals else 0.0

    out = {}
    for gid, yr in keys:
        s = acc[(gid, yr)]
        if s["n"] < 300 or gid not in base_mean:
            continue
        b = base_mean[gid]
        d = {
            "heat35": s["heat35"], "heat37": s["heat37"], "heat_gdd": s["gdd"],
            "wet_heat": s["wet"], "tmean": s["tmean"] / s["n"],
            "rh_mean": s["rh"] / s["n"], "precip": s["prec"],
            "base_heat35": b["heat35"], "grid_heat_sd": base_sd[gid],
        }
        d["heat_anom"] = d["heat35"] - b["heat35"]
        d["heat_anom10"] = d["heat_anom"] / CFG["scale_days"]
        d["heat35_10"] = d["heat35"] / CFG["scale_days"]
        d["heat37_10"] = d["heat37"] / CFG["scale_days"]
        d["wet_heat_10"] = d["wet_heat"] / CFG["scale_days"]
        d["gdd_anom100"] = (d["heat_gdd"] - b["heat_gdd"]) / CFG["scale_gdd"]
        d["precip_anom"] = d["precip"] - b["precip"]
        d["iv_heat"] = d["grid_heat_sd"] * nat[yr] / CFG["scale_days"]
        for j in range(5):
            d[f"bin_{j}"] = s["bins"][j]
        out[(gid, yr)] = d
    LOG.info("B: grid-year built: %d records, %d grids", len(out), len({k[0] for k in out}))
    return out


def build_panel_b():
    gy = build_grid_year_b()
    # 手工读取三表并建立 (SECUCODE, REPORT_DATE) -> row 字典
    def index_by_key(fname):
        idx = {}
        for r in read_csv_rows(RAW / "em_annual" / fname):
            idx[(r["SECUCODE"], r["REPORT_DATE"])] = r
        return idx

    inc = index_by_key("em_income_annual.csv")
    bal = index_by_key("em_balance_annual.csv")
    cf = index_by_key("em_cashflow_annual.csv")
    geo = {r["SECUCODE"]: r for r in read_csv_rows(RAW / "firm_geo_raw.csv")}
    LOG.info("B: indexed income=%d balance=%d cashflow=%d geo=%d",
             len(inc), len(bal), len(cf), len(geo))

    y0, y1 = CFG["year_min"], CFG["year_max"]
    raw_records = []
    for key, ri in inc.items():
        if key not in bal or key not in cf:
            continue
        yr = int(ri["REPORT_DATE"][:4])
        if not (y0 <= yr <= y1) or ri["REPORT_DATE"][5:7] != "12":
            continue
        g = geo.get(key[0])
        if g is None or not g.get("p_std") or not g.get("c_std") or not g.get("grid_id"):
            continue
        ind = g.get("INDUSTRYCSRC1") or ""
        if ind.startswith("金融业"):
            continue
        rb, rc = bal[key], cf[key]
        v = {}
        pairs = [
            ("TOTAL_OPERATE_INCOME", ri), ("OPERATE_COST", ri),
            ("PARENT_NETPROFIT", ri), ("TOTAL_ASSETS", rb),
            ("TOTAL_LIABILITIES", rb), ("MONETARYFUNDS", rb),
            ("FIXED_ASSET", rb), ("PAY_STAFF_CASH", rc),
            ("NETCASH_OPERATE", rc), ("CONSTRUCT_LONG_ASSET", rc),
            ("EMP_NUM", g),
        ]
        for name, src in pairs:
            v[name] = fnum(src.get(name))
        if not all(np.isfinite(v[k]) and v[k] > 0 for k in
                   ["TOTAL_OPERATE_INCOME", "TOTAL_ASSETS", "PAY_STAFF_CASH", "EMP_NUM"]):
            continue
        wx = gy.get((g["grid_id"], yr))
        if wx is None:
            continue
        v.update(wx)
        v["year"] = yr
        v["firm_id"] = key[0]
        v["city"] = g["c_std"]
        v["p_std"] = g["p_std"]
        v["prov_year"] = f"{g['p_std']}_{yr}"
        v["year_fe"] = str(yr)
        v["industry"] = ind.split("-")[0]
        holder = g.get("ACTUAL_HOLDER") or ""
        v["soe"] = 1 if any(t in holder for t in ("国有", "国资委", "中央", "国营")) else 0
        ly = fnum((g.get("LISTING_DATE") or "")[:4])
        v["firm_age"] = np.log(max(yr - ly + 1.0, 1.0)) if np.isfinite(ly) else np.nan
        v["labor_eff"] = np.log(v["TOTAL_OPERATE_INCOME"] / v["PAY_STAFF_CASH"])
        v["ln_rev"] = np.log(v["TOTAL_OPERATE_INCOME"])
        v["ln_emp_rev"] = np.log(v["TOTAL_OPERATE_INCOME"] / v["EMP_NUM"])
        v["roa100"] = 100.0 * v["PARENT_NETPROFIT"] / v["TOTAL_ASSETS"]
        v["cost_ratio"] = v["OPERATE_COST"] / v["TOTAL_OPERATE_INCOME"]
        v["ocf_ratio"] = v["NETCASH_OPERATE"] / v["TOTAL_OPERATE_INCOME"]
        v["invest_ratio"] = v["CONSTRUCT_LONG_ASSET"] / v["TOTAL_ASSETS"]
        v["size"] = np.log(v["TOTAL_ASSETS"])
        v["lev"] = v["TOTAL_LIABILITIES"] / v["TOTAL_ASSETS"]
        v["cash_ratio"] = v["MONETARYFUNDS"] / v["TOTAL_ASSETS"]
        v["cap_intensity"] = v["FIXED_ASSET"] / v["TOTAL_ASSETS"]
        v["wage_share"] = v["PAY_STAFF_CASH"] / v["TOTAL_OPERATE_INCOME"]
        raw_records.append(v)

    LOG.info("B: initial matched records=%d", len(raw_records))
    # 企业均值分组在缩尾之前构造（与 Harness A 的 groupby.transform('mean') 位置一致）
    wage_by_firm = {}
    for r in raw_records:
        wage_by_firm.setdefault(r["firm_id"], []).append(r["wage_share"])
    wage_bar = [float(np.mean(wage_by_firm[r["firm_id"]])) for r in raw_records]
    wage_med = float(np.median(wage_bar))
    # 按年度缩尾（独立实现：np.percentile 线性插值）
    wcols = ["labor_eff", "ln_rev", "ln_emp_rev", "roa100", "cost_ratio", "ocf_ratio",
             "invest_ratio", "size", "lev", "cash_ratio", "cap_intensity", "wage_share",
             "heat_anom10", "heat35_10", "heat37_10", "wet_heat_10", "gdd_anom100",
             "precip_anom", "iv_heat"]
    p = CFG["winsor_p"] * 100
    by_year = {}
    for r in raw_records:
        by_year.setdefault(r["year"], []).append(r)
    for yr, rows in by_year.items():
        for c in wcols:
            arr = np.array([r[c] for r in rows], dtype=float)
            # 缺失值不参与分位数计算，也不得传播到同年其他观测（与 pandas quantile 一致）
            ok = np.isfinite(arr)
            if not ok.any():
                continue
            lo, hi = np.percentile(arr[ok], [p, 100 - p])
            clipped = np.clip(arr[ok], lo, hi)
            arr[ok] = clipped
            for r, val in zip(rows, arr):
                r[c] = float(val)
    # 中位数取「企业—年度观测层面的企业均值」的中位数（按观测数加权）
    heat_med = np.median([r["base_heat35"] for r in raw_records])
    for i, r in enumerate(raw_records):
        r["labor_intensive"] = 1 if wage_bar[i] > wage_med else 0
        r["hot_region"] = 1 if r["base_heat35"] > heat_med else 0
    # 最终完整案例筛选（与 Harness A / SPEC 完全一致）
    complete = (CTRL
                + ["labor_eff", "ln_rev", "ln_emp_rev", "roa100", "cost_ratio",
                   "ocf_ratio", "invest_ratio"]
                + ["heat_anom10", "heat35_10", "heat37_10", "gdd_anom100",
                   "wet_heat_10", "iv_heat"]
                + [f"bin_{j}" for j in range(5)])
    rows = [r for r in raw_records if all(np.isfinite(r[c]) for c in complete)]
    LOG.info("B: final panel=%d rows, %d firms, %d cities",
             len(rows), len({r["firm_id"] for r in rows}), len({r["city"] for r in rows}))
    return rows


# ------------------------------------------------------------------ 稀疏 FE 引擎
def make_codes(rows, key):
    uniq = sorted({r[key] for r in rows})
    mp = {v: i for i, v in enumerate(uniq)}
    return np.array([mp[r[key]] for r in rows], dtype=np.int64), len(uniq)


class SparseAB:
    """缓存稀疏固定效应投影算子 M_D = I - D(D'D)^-1 D'。

    D 为两组固定效应虚拟变量拼接。企业×(省×年) 二分图并不连通（不同省份的
    企业集合彼此不相通），每个连通分量各自贡献一个共线方向，因此必须按分量
    各丢弃一个虚拟变量，否则 (D'D) 恰好奇异、splu 报错。
    rank(D) = Σ n_g − C，C 为连通分量数，由并查集独立求得。
    """
    def __init__(self, rows, fe_cols):
        self.fe_cols = fe_cols
        self.code_map = {}
        n = len(rows)
        coded = []
        total_cols = 0
        for col in fe_cols:
            cd, ng = make_codes(rows, col)
            self.code_map[col] = cd
            coded.append((cd, ng, total_cols))
            total_cols += ng
        # 并查集：每条观测把该观测所属的各维 FE 节点连成同一分量
        par = list(range(total_cols))

        def find(x):
            while par[x] != x:
                par[x] = par[par[x]]
                x = par[x]
            return x

        for i in range(n):
            r0 = find(int(coded[0][0][i]) + coded[0][2])
            for cd, ng, off in coded[1:]:
                rj = find(int(cd[i]) + off)
                if rj != r0:
                    par[rj] = r0
        used = set()
        for cd, ng, off in coded:
            used.update((cd.astype(np.int64) + off).tolist())
        # 每个分量丢弃一个列（取该分量中编号最小的实际出现列）
        rep = {}
        for c in sorted(used):
            rep.setdefault(find(c), c)
        drop = set(rep.values())
        self.rank_d = total_cols - len(drop)
        self.n_components = len(drop)
        rr_all, cc_all = [], []
        colmap = {}
        for cd, ng, off in coded:
            for c in range(off, off + ng):
                if c not in drop:
                    colmap[c] = len(colmap)
        for i in range(n):
            for cd, ng, off in coded:
                c = int(cd[i]) + off
                if c in colmap:
                    rr_all.append(i)
                    cc_all.append(colmap[c])
        self.D = sparse.coo_matrix((np.ones(len(rr_all)), (rr_all, cc_all)),
                                   shape=(n, self.rank_d)).tocsc()
        self.DtD = (self.D.T @ self.D).tocsc()
        # 一次分解，多次复用
        self.lu = sparse.linalg.splu(self.DtD)
        self.n = n

    def resid(self, M):
        M = np.asarray(M, dtype=float)
        if M.ndim == 1:
            M = M.reshape(-1, 1)
        DM = self.D.T @ M
        lam = np.column_stack([self.lu.solve(DM[:, j]) for j in range(M.shape[1])])
        return M - self.D @ lam


def cluster_vcov(Xt, e, rows, cluster_col, rank_d):
    codes, ngrp = make_codes(rows, cluster_col)
    N, k = Xt.shape
    G = ngrp
    XtX_inv = np.linalg.inv(Xt.T @ Xt)
    we = Xt * e[:, None]
    score = np.vstack([np.bincount(codes, weights=we[:, j], minlength=G) for j in range(k)]).T
    corr = (G / (G - 1.0)) * ((N - 1.0) / (N - rank_d - k))
    return XtX_inv @ (score.T @ score) @ XtX_inv * corr


def ols_b(rows, ab, ycol, xcols, cluster="city", controls=True):
    cols = list(xcols) + (CTRL if controls else [])
    Y = np.array([r[ycol] for r in rows], dtype=float)
    X = np.array([[r[c] for c in cols] for r in rows], dtype=float)
    Yt = ab.resid(Y)[:, 0]
    Xt = ab.resid(X)
    beta = np.linalg.solve(Xt.T @ Xt, Xt.T @ Yt)
    e = Yt - Xt @ beta
    cc = "city" if cluster == "city" else "prov_year"
    V = cluster_vcov(Xt, e, rows, cc, ab.rank_d)
    se = np.sqrt(np.diag(V))
    return {"beta": float(beta[0]), "se": float(se[0]), "t": float(beta[0] / se[0]),
            "n": len(rows), "clusters": len({r[cc] for r in rows}), "rank_d": ab.rank_d}


def iv_b(rows, ab, ycol, xcol, zcol, controls=True, cluster="city"):
    cols = [xcol] + CTRL
    Y = np.array([r[ycol] for r in rows], dtype=float)
    X = np.array([[r[c] for c in cols] for r in rows], dtype=float)
    Z = np.array([[r[c] for c in [zcol] + CTRL] for r in rows], dtype=float)
    Yt = ab.resid(Y)[:, 0]
    Xt = ab.resid(X)
    Zt = ab.resid(Z)
    ZtZ_inv = np.linalg.inv(Zt.T @ Zt)
    ZtX = Zt.T @ Xt
    A = ZtX.T @ ZtZ_inv @ ZtX
    beta = np.linalg.solve(A, ZtX.T @ ZtZ_inv @ (Zt.T @ Yt))
    xi = Yt - Xt @ beta
    pi = ZtZ_inv @ (Zt.T @ Xt[:, 0])
    e1 = Xt[:, 0] - Zt[:, 0] * pi[0]
    se1 = np.sqrt(cluster_vcov(Zt[:, [0]], e1, rows, "city", ab.rank_d)[0, 0])
    ccodes, G = make_codes(rows, "city")
    score = np.zeros((G, X.shape[1]))
    for j in range(X.shape[1]):
        w = (Zt[:, 0] * xi) * ZtZ_inv[0, 0] * ZtX[0, j]
        score[:, j] = np.bincount(ccodes, weights=w, minlength=G)
    corr = (G / (G - 1.0)) * ((len(rows) - 1.0) / (len(rows) - ab.rank_d - X.shape[1]))
    Ainv = np.linalg.inv(A)
    V = Ainv @ (score.T @ score) @ Ainv * corr
    return {"beta": float(beta[0]), "se": float(np.sqrt(V[0, 0])),
            "t": float(beta[0] / np.sqrt(V[0, 0])),
            "first_pi": float(pi[0]), "first_se": float(se1),
            "first_f": float((pi[0] / se1) ** 2),
            "n": len(rows), "clusters": G}


def save_b(name, rows, columns):
    import pandas as pd
    pd.DataFrame(rows, columns=columns).to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8-sig")
    (OUT / f"{name}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    LOG.info("B: saved %s (%d rows)", name, len(rows))


def main():
    import pandas as pd
    t0 = time.time()
    LOG.info("=== HARNESS B START ===")
    rows = build_panel_b()
    # 统一观测排序（企业、年份），保证随机安慰剂的年份分组顺序与 Harness A 相同
    rows.sort(key=lambda r: (r["firm_id"], r["year"]))
    fe_fy = ["firm_id", "year_fe"]
    fe_fpy = ["firm_id", "prov_year"]
    AB_FY = SparseAB(rows, fe_fy)
    AB_FPY = SparseAB(rows, fe_fpy)
    LOG.info("B: sparse design rank FY=%d FPY=%d", AB_FY.rank_d, AB_FPY.rank_d)

    # T1
    rows_t1 = []
    for v in ["labor_eff", "heat_anom10", "heat35", "heat37", "wet_heat", "ln_rev",
              "roa100", "cost_ratio", "ocf_ratio", "invest_ratio", "size", "lev"]:
        a = np.array([r[v] for r in rows], dtype=float)
        rows_t1.append({"var": v, "N": int(len(a)), "mean": float(a.mean()),
                        "sd": float(a.std(ddof=1)), "p1": float(np.percentile(a, 1)),
                        "p50": float(np.percentile(a, 50)), "p99": float(np.percentile(a, 99))})
    save_b("T1_descriptive", rows_t1, ["var", "N", "mean", "sd", "p1", "p50", "p99"])

    # T2
    specs = [
        ("(1) FE+年FE,无控制", "heat_anom10", AB_FY, False, "city"),
        ("(2) FE+年FE,含控制", "heat_anom10", AB_FY, True, "city"),
        ("(3) FE+省×年FE,主规格", "heat_anom10", AB_FPY, True, "city"),
        ("(4) 高温日水平值", "heat35_10", AB_FPY, True, "city"),
        ("(5) 主规格,省×年聚类", "heat_anom10", AB_FPY, True, "prov_year"),
    ]
    out = []
    for label, x, ab, ctrl, cl in specs:
        r = ols_b(rows, ab, "labor_eff", [x], cluster=cl, controls=ctrl)
        out.append({"spec": label, "x": x, "beta": r["beta"], "se": r["se"], "t": r["t"],
                    "N": r["n"], "clusters": r["clusters"],
                    "fe": "+".join(ab.fe_cols), "cluster": cl, "controls": ctrl})
    save_b("T2_baseline", out,
           ["spec", "x", "beta", "se", "t", "N", "clusters", "fe", "cluster", "controls"])

    # T3
    out = []
    for y in ["labor_eff", "ln_rev", "ln_emp_rev", "roa100", "cost_ratio", "ocf_ratio", "invest_ratio"]:
        r = ols_b(rows, AB_FPY, y, ["heat_anom10"], controls=True)
        out.append({"y": y, "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    save_b("T3_outcomes", out, ["y", "beta", "se", "t", "N"])

    # T4
    out = []
    for x in ["heat_anom10", "heat35_10", "heat37_10", "gdd_anom100", "wet_heat_10"]:
        r = ols_b(rows, AB_FPY, "labor_eff", [x], controls=True)
        out.append({"spec": x, "x": x, "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    bins = [f"bin_{j}" for j in range(1, 5)]
    Y = np.array([r["labor_eff"] for r in rows], dtype=float)
    X = np.array([[r[c] for c in bins + CTRL] for r in rows], dtype=float)
    Yt = AB_FPY.resid(Y)[:, 0]
    Xt = AB_FPY.resid(X)
    beta = np.linalg.solve(Xt.T @ Xt, Xt.T @ Yt)
    se = np.sqrt(np.diag(cluster_vcov(Xt, Yt - Xt @ beta, rows, "city", AB_FPY.rank_d)))
    for j, b in enumerate(bins):
        out.append({"spec": "temperature_bins", "x": b, "beta": float(beta[j]),
                    "se": float(se[j]), "t": float(beta[j] / se[j]), "N": len(rows)})
    save_b("T4_intensity", out, ["spec", "x", "beta", "se", "t", "N"])

    # T5
    groups = [
        ("劳动密集型", lambda r: r["labor_intensive"] == 1),
        ("资本/低劳动密集", lambda r: r["labor_intensive"] == 0),
        ("高历史高温地区", lambda r: r["hot_region"] == 1),
        ("低历史高温地区", lambda r: r["hot_region"] == 0),
        ("制造业", lambda r: r["industry"] == "制造业"),
        ("非制造业", lambda r: r["industry"] != "制造业"),
        ("国有企业", lambda r: r["soe"] == 1),
        ("非国有企业", lambda r: r["soe"] == 0),
    ]
    out = []
    for label, pred in groups:
        sub = [r for r in rows if pred(r)]
        ab = SparseAB(sub, fe_fpy)
        r = ols_b(sub, ab, "labor_eff", ["heat_anom10"], controls=True)
        out.append({"group": label, "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    save_b("T5_heterogeneity", out, ["group", "beta", "se", "t", "N"])

    # T6
    r = iv_b(rows, AB_FPY, "labor_eff", "heat_anom10", "iv_heat", controls=True)
    save_b("T6_iv", [{"spec": "2SLS: heat_anom10 ~ iv_heat", "beta": r["beta"],
                      "se": r["se"], "t": r["t"], "first_pi": r["first_pi"],
                      "first_se": r["first_se"], "first_f": r["first_f"],
                      "N": r["n"], "clusters": r["clusters"]}],
           ["spec", "beta", "se", "t", "first_pi", "first_se", "first_f", "N", "clusters"])

    # T7
    by_firm = {}
    for i, r in enumerate(rows):
        by_firm.setdefault(r["firm_id"], []).append((r["year"], i))
    for lst in by_firm.values():
        lst.sort()
    lead1 = np.full(len(rows), np.nan)
    lag1 = np.full(len(rows), np.nan)
    for lst in by_firm.values():
        for p, (yr, idx) in enumerate(lst):
            if p + 1 < len(lst):
                lead1[idx] = rows[lst[p + 1][1]]["heat_anom10"]
            if p - 1 >= 0:
                lag1[idx] = rows[lst[p - 1][1]]["heat_anom10"]
    out = []
    for name, arr in [("heat_lead1", lead1), ("heat_lag1", lag1)]:
        sub = [dict(r, **{name: arr[i]}) for i, r in enumerate(rows) if np.isfinite(arr[i])]
        ab = SparseAB(sub, fe_fpy)
        r = ols_b(sub, ab, "labor_eff", [name], controls=True)
        out.append({"spec": name, "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    sub = [r for r in rows if r["year"] != 2020]
    ab = SparseAB(sub, fe_fpy)
    r = ols_b(sub, ab, "labor_eff", ["heat_anom10"], controls=True)
    out.append({"spec": "剔除2020年", "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})
    ycount = {}
    for r in rows:
        ycount[r["firm_id"]] = ycount.get(r["firm_id"], 0) + 1
    ymax = max(ycount.values())
    sub = [r for r in rows if ycount[r["firm_id"]] == ymax]
    ab = SparseAB(sub, fe_fpy)
    r = ols_b(sub, ab, "labor_eff", ["heat_anom10"], controls=True)
    out.append({"spec": "平衡面板", "beta": r["beta"], "se": r["se"], "t": r["t"], "N": r["n"]})

    # 安慰剂：与 A 使用同一随机流（year 分组顺序一致）
    rng = np.random.default_rng(CFG["seed"])
    h0 = np.array([r["heat_anom10"] for r in rows], dtype=float)
    year_groups = {}
    for i, r in enumerate(rows):
        year_groups.setdefault(r["year"], []).append(i)
    ykeys = sorted(year_groups.keys())
    placebos = []
    for _ in range(CFG["placebo_reps"]):
        perm = h0.copy()
        for yr in ykeys:
            ii = np.array(year_groups[yr], dtype=int)
            perm[ii] = rng.permutation(h0[ii])
        sub = [dict(r, heat_perm=perm[i]) for i, r in enumerate(rows)]
        r = ols_b(sub, AB_FPY, "labor_eff", ["heat_perm"], controls=True)
        placebos.append(r["beta"])
    placebos = np.array(placebos)
    main_beta = ols_b(rows, AB_FPY, "labor_eff", ["heat_anom10"], controls=True)["beta"]
    out.append({"spec": "安慰剂均值(500次)", "beta": float(placebos.mean()),
                "se": float(placebos.std(ddof=1)),
                "t": float(np.mean(np.abs(placebos) >= abs(main_beta))), "N": len(rows)})
    save_b("T7_robustness", out, ["spec", "beta", "se", "t", "N"])
    (OUT / "placebo_betas.json").write_text(json.dumps(placebos.tolist()), encoding="utf-8")
    LOG.info("=== HARNESS B DONE in %.1fs ===", time.time() - t0)


if __name__ == "__main__":
    main()
