#!/usr/bin/env python3
"""
Convert CSV data sources into a single JS data file for compare.html
"""
import csv
import json
import os
import re
import sys
from pathlib import Path

# Fix Windows console encoding
sys.stdout.reconfigure(encoding='utf-8')

SRC_DIR = Path(r"D:\VScode\Coding\大模型对比\output")
CSV_ENCODING = "utf-8-sig"  # UTF-8 with BOM
OUT_FILE = Path(__file__).parent / "compare-data.js"

def read_csv(filename):
    """Read CSV file and return list of dicts."""
    path = SRC_DIR / filename
    rows = []
    with open(path, "r", encoding=CSV_ENCODING) as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return rows

def safe_float(val):
    """Convert to float or None."""
    if not val or val.strip() == "" or val.strip() == "-":
        return None
    try:
        return float(val.strip())
    except ValueError:
        return None

def safe_int(val):
    """Convert to int or 0."""
    if not val or val.strip() == "" or val.strip() == "-":
        return 0
    try:
        return int(val.strip().replace(",", ""))
    except ValueError:
        return 0

def format_date(iso_str):
    """Extract YYYY-MM-DD from ISO datetime."""
    if not iso_str:
        return ""
    return iso_str[:10]

def build_vendor_summary():
    """Build vendor summary data."""
    rows = read_csv("各厂商模型数量汇总.csv")
    result = []
    for r in rows:
        if not r.get("厂商"):
            continue
        result.append({
            "name": r["厂商"],
            "org": r["组织"],
            "count": safe_int(r["模型数"])
        })
    return result

def classify_license(license_str):
    """Classify license into open/custom/unknown."""
    if not license_str:
        return "unknown"
    ls = license_str.lower().strip()
    if ls in ("apache-2.0", "mit", "mit license", "cc-by-4.0"):
        return "open"
    if ls in ("未知", "未声明"):
        return "unknown"
    return "custom"

def get_type_key(type_str):
    """Get short type key for CSS class."""
    if not type_str:
        return "base"
    t = type_str.strip()
    if "多模态" in t or "VL" in t:
        return "vl"
    if "指令微调" in t or "Instruct" in t:
        return "instruct"
    if "代码" in t or "Code" in t:
        return "code"
    if "推理" in t or "Thinking" in t:
        return "thinking"
    if "OCR" in t:
        return "ocr"
    return "base"

def build_mainstream():
    """Build mainstream model data from 主流 LLM 详细表.csv"""
    rows = read_csv("主流 LLM 详细表.csv")
    result = []
    for r in rows:
        if not r.get("厂商"):
            continue
        params = safe_float(r.get("参数量(B)", ""))
        result.append({
            "v": r["厂商"],                          # vendor
            "n": r["模型全称"].split("/")[-1] if "/" in r.get("模型全称","") else r.get("模型全称",""),  # display name
            "id": r.get("模型全称", ""),               # full model id
            "t": r.get("模型类型", ""),                # type
            "tk": get_type_key(r.get("模型类型", "")), # type key
            "p": params,                             # params (B)
            "pd": format_params(params),             # params display
            "task": r.get("任务类型", ""),             # task type
            "l": r.get("许可协议", ""),                # license
            "lk": classify_license(r.get("许可协议", "")),  # license key
            "fw": r.get("框架", ""),                   # framework
            "q": r.get("精度/量化", ""),                # precision
            "dl": safe_int(r.get("下载量", "")),        # downloads
            "lk2": safe_int(r.get("点赞数", "")),       # likes
            "u": format_date(r.get("更新时间", "")),     # updated
            "url": r.get("魔搭地址", "")               # url
        })
    return result

def format_params(params):
    """Format parameter count for display."""
    if params is None:
        return "-"
    if params >= 1000:
        return f"{params/1000:.1f}T"
    if params >= 100:
        return f"{params:.0f}B"
    if params >= 10:
        return f"{params:.1f}B"
    if params >= 1:
        return f"{params:.1f}B"
    return f"{params:.2f}B"

def build_full():
    """Build full model data from 全量模型详细表.csv (compact array format)."""
    rows = read_csv("全量模型详细表.csv")
    result = []
    for r in rows:
        if not r.get("厂商"):
            continue
        params = safe_float(r.get("参数量(B)", ""))
        full_name = r.get("模型全称", "")
        display_name = r.get("显示名", "") or (full_name.split("/")[-1] if "/" in full_name else full_name)
        result.append([
            r["厂商"],                               # 0: vendor
            r.get("组织", ""),                        # 1: org
            display_name,                            # 2: display name
            r.get("模型类型", ""),                     # 3: type
            get_type_key(r.get("模型类型", "")),       # 4: type key
            params,                                  # 5: params (B)
            format_params(params),                   # 6: params display
            r.get("许可协议", ""),                     # 7: license
            classify_license(r.get("许可协议", "")),   # 8: license key
            r.get("框架", ""),                         # 9: framework
            r.get("精度/量化", ""),                     # 10: precision
            safe_int(r.get("下载量", "")),              # 11: downloads
            safe_int(r.get("点赞数", "")),              # 12: likes
            format_date(r.get("更新时间", "")),         # 13: updated
            r.get("魔搭地址", "")                      # 14: url
        ])
    return result

def build_flagship():
    """Build flagship model data - curated from 精选旗舰模型.md (use mainstream as base, pick flagships)."""
    # Parse the flagship models from the markdown's summary table
    md_path = SRC_DIR / "精选旗舰模型.md"
    with open(md_path, "r", encoding=CSV_ENCODING) as f:
        content = f.read()

    # Extract the summary table rows
    result = []
    in_summary = False
    header_seen = False
    separator_seen = False

    for line in content.split("\n"):
        line = line.strip()
        if line.startswith("## 汇总表"):
            in_summary = True
            continue
        if in_summary and line.startswith("## "):
            break
        if not in_summary:
            continue
        if line.startswith("|") and "厂商" in line and "模型名称" in line:
            header_seen = True
            continue
        if header_seen and line.startswith("|---"):
            separator_seen = True
            continue
        if not separator_seen:
            continue
        if not line.startswith("|"):
            continue

        cols = [c.strip() for c in line.split("|")[1:-1]]
        if len(cols) < 10:
            continue

        vendor = cols[0].strip()
        name_raw = cols[1].strip().replace("**", "")
        type_str = cols[2].strip()
        params_str = cols[3].strip()
        task = cols[4].strip()
        license_str = cols[5].strip().replace(" ✅", "")
        framework = cols[6].strip()
        precision = cols[7].strip()
        downloads_str = cols[8].strip().replace(",", "")
        url_match = re.search(r'\(([^)]+)\)', cols[9])
        url = url_match.group(1) if url_match else ""

        # Parse params
        params_val = None
        if "T" in params_str:
            try:
                params_val = float(params_str.replace("T", "").strip()) * 1000
            except:
                pass
        elif "B" in params_str:
            try:
                params_val = float(params_str.replace("B", "").strip())
            except:
                pass

        result.append({
            "v": vendor,
            "n": name_raw,
            "t": type_str,
            "tk": get_type_key(type_str),
            "p": params_val,
            "pd": params_str,
            "task": task,
            "l": license_str,
            "lk": classify_license(license_str),
            "fw": framework,
            "q": precision,
            "dl": safe_int(downloads_str),
            "url": url
        })

    return result

def main():
    print("Building compare data...")

    vendors = build_vendor_summary()
    print(f"  Vendors: {len(vendors)}")

    flagship = build_flagship()
    print(f"  Flagship: {len(flagship)}")

    mainstream = build_mainstream()
    print(f"  Mainstream: {len(mainstream)}")

    full = build_full()
    print(f"  Full: {len(full)}")

    # Write JS file
    js = []
    js.append("// Auto-generated by build-data.py — DO NOT EDIT")
    js.append(f"// Generated: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}")
    js.append(f"// Source: 魔搭社区 OpenAPI 采集")
    js.append("")

    js.append("// 厂商汇总")
    js.append(f"var VENDOR_SUMMARY = {json.dumps(vendors, ensure_ascii=False)};")
    js.append("")

    js.append("// 精选旗舰模型")
    js.append(f"var FLAGSHIP_MODELS = {json.dumps(flagship, ensure_ascii=False)};")
    js.append("")

    js.append("// 主流模型详细表")
    js.append(f"var MAINSTREAM_MODELS = {json.dumps(mainstream, ensure_ascii=False)};")
    js.append("")

    js.append("// 全量模型 — 紧凑格式 [vendor, org, name, type, typeKey, params, paramsDisplay, license, licenseKey, framework, precision, downloads, likes, updated, url]")
    js.append(f"var FULL_MODELS_COLS = ['vendor','org','name','type','typeKey','params','paramsDisplay','license','licenseKey','framework','precision','downloads','likes','updated','url'];")
    js.append(f"var FULL_MODELS = {json.dumps(full, ensure_ascii=False)};")
    js.append("")

    # Write stats
    total_models = len(full)
    total_vendors = len(vendors)
    open_source = sum(1 for m in mainstream if m["lk"] == "open")
    max_params = max((m["p"] or 0) for m in mainstream)
    total_downloads = sum(m["dl"] for m in mainstream)

    js.append(f"var COMPARE_STATS = {{")
    js.append(f"  totalModels: {total_models},")
    js.append(f"  totalVendors: {total_vendors},")
    js.append(f"  openSource: {open_source},")
    js.append(f"  maxParams: {max_params},")
    js.append(f"  totalDownloads: {total_downloads},")
    js.append(f"  mainstreamCount: {len(mainstream)},")
    js.append(f"  flagshipCount: {len(flagship)}")
    js.append(f"}};")

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(js))

    size_kb = os.path.getsize(OUT_FILE) / 1024
    print(f"\n  Output: {OUT_FILE}")
    print(f"  Size: {size_kb:.0f} KB")
    print("Done!")

if __name__ == "__main__":
    main()
