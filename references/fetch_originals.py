#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载参考文献中可合法公开获取的原文 PDF（作者机构库 / 开放出版社 / 预印本）。"""
import ssl
import urllib.request
from pathlib import Path

OUT = Path(__file__).parent / "originals"
OUT.mkdir(parents=True, exist_ok=True)
CTX = ssl._create_unverified_context()
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"}

PDFS = {
    "yang_shi_chen_2020_ceq.pdf": "https://www.nsd.pku.edu.cn/docs/20201025171420381774.pdf",
    "burke_hsiang_miguel_2015_nature.pdf": "https://escholarship.org/content/qt3g72r0zv/qt3g72r0zv_noSplash_6bf563a1151c169d95c26fd3d8eaee64.pdf",
    "dell_jones_olken_2014_jel.pdf": "https://economics.mit.edu/sites/default/files/publications/JEL%20climate%20published.pdf",
    "deschenes_greenstone_2007_aer_wp.pdf": "https://ceepr.mit.edu/wp-content/uploads/2023/02/2006-001.pdf",
    "graffzivin_neidell_2014_jle.pdf": "https://gps.ucsd.edu/_files/faculty/graff-zivin/graff-zivin_publications_2014.pdf",
    "somanathan_etal_2021_jpe_wp.pdf": "https://www.rwi-essen.de/fileadmin/user_upload/RWI/Publikationen/Ruhr_Economic_Papers/rep_21_912.pdf",
    "addoum_ng_ortizbobea_2020_rfs.pdf": "http://addoum.dyson.cornell.edu/docs/hhz126.pdf",
    "chen_yang_2019_jeem.pdf": "https://www.efdinitiative.org/sites/default/files/publications/temperature_and_industrial_output.pdf",
}

for name, url in PDFS.items():
    dst = OUT / name
    if dst.exists() and dst.stat().st_size > 20000 and dst.read_bytes()[:4] == b"%PDF":
        print("SKIP", name)
        continue
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=45, context=CTX) as r:
            data = r.read()
        if data[:4] != b"%PDF":
            print("NOT_PDF", name, len(data), data[:30])
            continue
        dst.write_bytes(data)
        print("OK", name, len(data))
    except Exception as e:
        print("FAIL", name, type(e).__name__, str(e)[:100])
