#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Raw data acquisition for:
"极端高温冲击与企业经营韧性——基于中国A股上市公司注册地逐日气象匹配数据的实证研究"

All sources are public and GitHub-safe:
  1. Eastmoney public financial data API (datacenter-web.eastmoney.com)
  2. China county/city coordinate table (sfyc23/China-zip-code-latitude-and-longitude, GitHub)
  3. NASA POWER daily meteorology API (power.larc.nasa.gov)

This script ONLY downloads/parses raw data. Two independent harnesses start from data/raw/.
"""
import os
import sys
import json
import time
import logging
import urllib.parse
import urllib.request
import concurrent.futures as cf
from pathlib import Path

import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
EMDIR = RAW / "em_annual"
NASA_DIR = RAW / "nasa_daily"
LOGDIR = ROOT / "outputs" / "logs"
for d in (RAW, EMDIR, NASA_DIR, LOGDIR):
    d.mkdir(parents=True, exist_ok=True)

LOG = logging.getLogger("fetch_raw")
LOG.setLevel(logging.INFO)
_fh = logging.FileHandler(LOGDIR / "fetch_raw.log", mode="w", encoding="utf-8")
_ch = logging.StreamHandler(sys.stdout)
_fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
_fh.setFormatter(_fmt)
_ch.setFormatter(_fmt)
LOG.addHandler(_fh)
LOG.addHandler(_ch)

UA = {"User-Agent": "Mozilla/5.0 (compatible; academic-research/1.0)",
      "Referer": "https://data.eastmoney.com/"}
EM_BASE = "https://datacenter-web.eastmoney.com/api/data/v1/get?"
YEARS = list(range(2010, 2025))
STATEMENTS = {
    "income": ("RPT_DMSK_FN_INCOME",
               ["SECUCODE", "SECURITY_CODE", "REPORT_DATE", "REPORT_TYPE_CODE",
                "SECURITY_NAME_ABBR", "INDUSTRY_CODE", "INDUSTRY_NAME",
                "TOTAL_OPERATE_INCOME", "OPERATE_COST", "TOTAL_OPERATE_COST",
                "SALE_EXPENSE", "MANAGE_EXPENSE", "FINANCE_EXPENSE",
                "OPERATE_PROFIT", "TOTAL_PROFIT", "PARENT_NETPROFIT",
                "DEDUCT_PARENT_NETPROFIT", "INVEST_INCOME"]),
    "balance": ("RPT_DMSK_FN_BALANCE",
                ["SECUCODE", "SECURITY_CODE", "REPORT_DATE", "REPORT_TYPE_CODE",
                 "TOTAL_ASSETS", "TOTAL_LIABILITIES", "TOTAL_EQUITY",
                 "FIXED_ASSET", "INVENTORY", "MONETARYFUNDS", "ACCOUNTS_RECE",
                 "DEBT_ASSET_RATIO"]),
    "cashflow": ("RPT_DMSK_FN_CASHFLOW",
                 ["SECUCODE", "SECURITY_CODE", "REPORT_DATE", "REPORT_TYPE_CODE",
                  "NETCASH_OPERATE", "SALES_SERVICES", "PAY_STAFF_CASH",
                  "CONSTRUCT_LONG_ASSET", "NETCASH_INVEST", "NETCASH_FINANCE"]),
}


def http_json(url, headers=UA, retries=6, timeout=40):
    import urllib.error
    last = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            last = e
            wait = 12 * attempt if e.code == 429 else min(2 ** attempt, 8)
            LOG.warning("HTTP %s retry %d/%d for %s: %s (sleep %ds)",
                        e.code, attempt, retries, url[:100], str(e)[:80], wait)
            time.sleep(wait)
        except Exception as e:
            last = e
            LOG.warning("HTTP retry %d/%d for %s: %s", attempt, retries,
                        url[:100], str(e)[:80])
            time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"HTTP failed after {retries} attempts: {last}")


def fetch_em_page(args):
    stmt, year, page = args
    rn, cols = STATEMENTS[stmt]
    filt = urllib.parse.quote(f"(REPORT_DATE='{year}-12-31')")
    url = (EM_BASE + f"reportName={rn}&columns={','.join(cols)}"
           f"&pageSize=500&pageNumber={page}&filter={filt}"
           "&sortColumns=SECUCODE&sortTypes=1")
    d = http_json(url)
    res = d.get("result") or {}
    rows = res.get("data") or []
    return stmt, year, page, res.get("pages", 1), rows


def fetch_org_info():
    out = RAW / "em_org_info.csv"
    if out.exists() and out.stat().st_size > 100000:
        LOG.info("org info already exists: %s", out)
        return pd.read_csv(out, dtype=str)
    LOG.info("Fetching company basic info ...")
    all_rows = []
    page = 1
    while True:
        url = (EM_BASE + "reportName=RPT_F10_BASIC_ORGINFO&columns=ALL"
               f"&pageSize=500&pageNumber={page}&sortColumns=SECUCODE&sortTypes=1")
        d = http_json(url)
        if not d.get("success"):
            raise RuntimeError(f"org info API error: {d.get('message')}")
        res = d.get("result") or {}
        rows = res.get("data") or []
        if not rows:
            break
        all_rows.extend(rows)
        pages = res.get("pages", 1)
        if page % 10 == 0 or page >= pages:
            LOG.info("org info page %d/%d, rows=%d", page, pages, len(all_rows))
        if page >= pages:
            break
        page += 1
    df = pd.DataFrame(all_rows)
    cols = ["SECUCODE", "SECURITY_CODE", "SECURITY_NAME_ABBR", "ORG_NAME",
            "PROVINCE", "REG_ADDRESS", "ADDRESS", "EMP_NUM", "INDUSTRYCSRC1",
            "LISTING_DATE", "TRADE_MARKET", "SECURITY_TYPE", "ACTUAL_HOLDER"]
    df = df[[c for c in cols if c in df.columns]]
    df.to_csv(out, index=False, encoding="utf-8-sig")
    LOG.info("Saved %s: %d rows", out, len(df))
    return df


def fetch_annual_statements():
    jobs = []
    for stmt in STATEMENTS:
        for year in YEARS:
            # discover page count from page 1
            rn, cols = STATEMENTS[stmt]
            filt = urllib.parse.quote(f"(REPORT_DATE='{year}-12-31')")
            url = (EM_BASE + f"reportName={rn}&columns={','.join(cols)}"
                   f"&pageSize=500&pageNumber=1&filter={filt}")
            d = http_json(url)
            pages = (d.get("result") or {}).get("pages", 1)
            LOG.info("discover %s %d: %d pages, %s rows", stmt, year, pages,
                     (d.get("result") or {}).get("count"))
            for p in range(1, pages + 1):
                jobs.append((stmt, year, p))
    results = {stmt: [] for stmt in STATEMENTS}
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(fetch_em_page, j) for j in jobs]
        for i, fut in enumerate(cf.as_completed(futs), 1):
            stmt, year, page, pages, rows = fut.result()
            results[stmt].extend(rows)
            if i % 60 == 0:
                LOG.info("financial pages done %d/%d", i, len(jobs))
    for stmt, rows in results.items():
        df = pd.DataFrame(rows).drop_duplicates(subset=["SECUCODE", "REPORT_DATE"])
        out = EMDIR / f"em_{stmt}_annual.csv"
        df.to_csv(out, index=False, encoding="utf-8-sig")
        LOG.info("Saved %s: %d rows, %d firms, years %s-%s", out, len(df),
                 df["SECUCODE"].nunique(),
                 df["REPORT_DATE"].min()[:4] if len(df) else "-",
                 df["REPORT_DATE"].max()[:4] if len(df) else "-")


def download_coords():
    out = RAW / "china_region_coords.csv"
    if out.exists() and out.stat().st_size > 100000:
        LOG.info("coord table already exists: %s", out)
        return
    url = ("https://raw.githubusercontent.com/sfyc23/"
           "China-zip-code-latitude-and-longitude/master/china_region/region.csv")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    out.write_bytes(data)
    LOG.info("Saved %s: %d bytes", out, len(data))


def build_location_table():
    """Geocode registered address to county/city centroid from raw address + coord tables."""
    import cpca
    download_coords()
    org = pd.read_csv(RAW / "em_org_info.csv", dtype=str)
    coords = pd.read_csv(RAW / "china_region_coords.csv", dtype={"zipCode": str})
    coords.columns = ["province", "city", "county", "lon", "lat", "zipcode"]
    coords["lon"] = pd.to_numeric(coords["lon"], errors="coerce")
    coords["lat"] = pd.to_numeric(coords["lat"], errors="coerce")
    coords = coords.dropna(subset=["lon", "lat"])

    LOG.info("Parsing %d registered addresses with cpca ...", len(org))
    parsed = cpca.transform(org["REG_ADDRESS"].fillna("").tolist())
    org["p_std"] = parsed["省"].values
    org["c_std"] = parsed["市"].values
    org["d_std"] = parsed["区"].values
    org["EMP_NUM"] = pd.to_numeric(org["EMP_NUM"], errors="coerce")

    # county-level exact match
    county_map = (coords.groupby(["province", "city", "county"], as_index=False)[["lon", "lat"]]
                  .mean())
    m = org.merge(county_map, left_on=["p_std", "c_std", "d_std"],
                  right_on=["province", "city", "county"], how="left")
    # fallback 1: city-level centroid where county name matches city name
    city_self = coords[coords["county"] == coords["city"]][["province", "city", "county", "lon", "lat"]]
    city_map = (coords.groupby(["province", "city"], as_index=False)[["lon", "lat"]].mean())
    idx = m["lon"].isna()
    if idx.any():
        tmp = m.loc[idx, ["p_std", "c_std", "d_std"]].merge(
            city_self, left_on=["p_std", "c_std", "d_std"],
            right_on=["province", "city", "county"], how="left")
        m.loc[idx, "lon"] = tmp["lon"].values
        m.loc[idx, "lat"] = tmp["lat"].values
    # fallback 2: city centroid
    idx = m["lon"].isna()
    if idx.any():
        tmp = m.loc[idx, ["p_std", "c_std"]].merge(
            city_map, left_on=["p_std", "c_std"],
            right_on=["province", "city"], how="left")
        m.loc[idx, "lon"] = tmp["lon"].values
        m.loc[idx, "lat"] = tmp["lat"].values
    # fallback 3: province centroid
    idx = m["lon"].isna()
    if idx.any():
        prov_map = coords.groupby("province", as_index=False)[["lon", "lat"]].mean()
        tmp = m.loc[idx, ["p_std"]].merge(prov_map, left_on="p_std",
                                          right_on="province", how="left")
        m.loc[idx, "lon"] = tmp["lon"].values
        m.loc[idx, "lat"] = tmp["lat"].values

    m["geo_level"] = np.where(m["lon"].notna(), "county/city", "unmatched")
    # NASA POWER native grid ~0.5 x 0.625 degree; snap to 0.5 degree grid center
    m["grid_lon"] = (np.floor(m["lon"] / 0.5) * 0.5 + 0.25).round(4)
    m["grid_lat"] = (np.floor(m["lat"] / 0.5) * 0.5 + 0.25).round(4)
    m["grid_id"] = ("G" + m["grid_lon"].map(lambda x: f"{x:07.2f}") + "_"
                    + m["grid_lat"].map(lambda x: f"{x:07.2f}"))
    keep = ["SECUCODE", "SECURITY_CODE", "SECURITY_NAME_ABBR", "PROVINCE",
            "REG_ADDRESS", "p_std", "c_std", "d_std", "EMP_NUM",
            "INDUSTRYCSRC1", "LISTING_DATE", "TRADE_MARKET", "ACTUAL_HOLDER",
            "lon", "lat", "grid_lon", "grid_lat", "grid_id", "geo_level"]
    out = RAW / "firm_geo_raw.csv"
    m[keep].to_csv(out, index=False, encoding="utf-8-sig")
    grids = m.dropna(subset=["grid_id"])[["grid_id", "grid_lon", "grid_lat"]].drop_duplicates()
    grids.to_csv(RAW / "nasa_grid_points.csv", index=False, encoding="utf-8-sig")
    LOG.info("Saved %s: %d firms, matched=%d, unique grids=%d", out, len(m),
             (m["lon"].notna()).sum(), len(grids))
    return grids


def fetch_nasa_grid(args):
    gid, lon, lat = args
    out = NASA_DIR / f"{gid}.csv"
    if out.exists() and out.stat().st_size > 10000:
        return gid, "cached", out.stat().st_size
    url = ("https://power.larc.nasa.gov/api/temporal/daily/point"
           "?parameters=T2M_MAX,T2M,RH2M,PRECTOTCORR&community=RE"
           f"&longitude={lon}&latitude={lat}&start=20000101&end=20241231&format=JSON")
    d = http_json(url, headers=UA, retries=4, timeout=60)
    par = d.get("properties", {}).get("parameter", {})
    if "T2M_MAX" not in par:
        return gid, "no_data", 0
    dates = sorted(par["T2M_MAX"].keys())
    df = pd.DataFrame({
        "date": pd.to_datetime(dates, format="%Y%m%d"),
        "t2m_max": [par["T2M_MAX"][k] for k in dates],
        "t2m": [par["T2M"].get(k, np.nan) for k in dates],
        "rh2m": [par["RH2M"].get(k, np.nan) for k in dates],
        "precip": [par["PRECTOTCORR"].get(k, np.nan) for k in dates],
    })
    df.insert(0, "grid_id", gid)
    df = df.replace(-999, np.nan)
    tmp = out.with_suffix(".csv.tmp")
    df.to_csv(tmp, index=False, float_format="%.3f")
    tmp.replace(out)
    return gid, "ok", len(df)


def fetch_nasa_daily(grids, workers=8):
    jobs = list(grids.itertuples(index=False, name=None))
    LOG.info("Fetching NASA POWER daily data for %d grid points (2000-2024), workers=%d ...",
             len(jobs), workers)
    stats = {"ok": 0, "cached": 0, "no_data": 0, "error": 0}
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(fetch_nasa_grid, j) for j in jobs]
        for i, fut in enumerate(cf.as_completed(futs), 1):
            try:
                gid, status, val = fut.result()
                stats[status] = stats.get(status, 0) + 1
            except Exception as e:
                stats["error"] += 1
                LOG.error("NASA grid error: %s", str(e)[:160])
            if i % 50 == 0 or i == len(jobs):
                LOG.info("NASA progress %d/%d | %s", i, len(jobs), stats)
    LOG.info("NASA done: %s", stats)
    return stats


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="all",
                    choices=["all", "org", "financial", "geo", "nasa"])
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    t0 = time.time()
    LOG.info("=== RAW DATA ACQUISITION START (stage=%s) ===", args.stage)
    if args.stage in ("all", "org"):
        fetch_org_info()
    if args.stage in ("all", "financial"):
        fetch_annual_statements()
    if args.stage in ("all", "geo"):
        build_location_table()
    if args.stage in ("all", "nasa"):
        grids = pd.read_csv(RAW / "nasa_grid_points.csv")
        fetch_nasa_daily(grids, workers=args.workers)
    LOG.info("=== RAW DATA ACQUISITION DONE in %.1fs ===", time.time() - t0)


if __name__ == "__main__":
    main()
