#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出完整会话记录（内部交付用）：原始 JSONL 副本 + 可读纯文本记录。"""
import json
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path("/Users/cheapseek/.workbuddy/projects/"
           "Users-cheapseek-WorkBuddy-2026-12-27-23-50-14/"
           "61078fb0-5405-45e6-9cb8-7420f8511f02.jsonl")
OUT = ROOT / "docs" / "conversation_record.txt"
RAW = ROOT / "docs" / "conversation_record.jsonl"


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(x.get("text", x)) for x in content if isinstance(x, dict))
    return json.dumps(content, ensure_ascii=False)


def main():
    shutil.copyfile(SRC, RAW)
    lines = []
    for i, line in enumerate(SRC.read_text(encoding="utf-8").splitlines(), 1):
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        ts = r.get("timestamp")
        try:
            t = datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d %H:%M:%S")
        except (TypeError, ValueError, OSError):
            t = ""
        typ = r.get("type", "")
        role = r.get("role", "")
        head = f"[{i:04d}] {t} {typ}" + (f" ({role})" if role else "")
        if typ == "message":
            lines.append(f"{head}\n{text_of(r.get('content'))}")
        elif typ == "reasoning":
            lines.append(f"{head}\n{text_of(r.get('content') or r.get('summary') or '')}")
        elif typ == "function_call":
            name = r.get("name") or r.get("function_call", {}).get("name", "")
            args = r.get("arguments") or r.get("function_call", {}).get("arguments", "")
            lines.append(f"{head} {name}\nARGS: {text_of(args)}")
        elif typ == "function_call_result":
            lines.append(f"{head}\nRESULT: {text_of(r.get('content') or r.get('result') or '')}")
        elif typ in ("session-meta", "ai-title", "file-history-snapshot"):
            lines.append(f"{head} {json.dumps(r.get('meta') or r.get('title') or {}, ensure_ascii=False)[:300]}")
        lines.append("-" * 78)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("wrote", OUT, OUT.stat().st_size, "and", RAW, RAW.stat().st_size)


if __name__ == "__main__":
    main()
