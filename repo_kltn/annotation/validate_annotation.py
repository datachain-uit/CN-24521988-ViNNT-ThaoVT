"""Kiem tra file gan nhan truoc khi nop / tinh kappa (Review 04, Phu luc B).

Dung:  python validate_annotation.py file1.xlsx [file2.xlsx ...]
Tra ma loi 1 neu co bat ky van de nao (dung duoc trong run_all.bat).
Quy uoc ten file: vongK_nguoiX_YYYYMMDD.xlsx (canh bao neu khac).
"""
import re
import sys
import os
import pandas as pd

# 11 khia canh, dung thu tu Review 04 Muc 6.1 (giong kappa.py)
ASPECTS = ["GAMEPLAY", "CONTROL_UI", "GRAPHICS", "SOUND", "STORY", "LOCALIZATION",
           "PERFORMANCE", "MONETIZATION", "OPERATION", "COMMUNITY", "GENERAL"]
POLS = {"POS", "NEG", "NEU"}
NAME_RE = re.compile(r"^vong\d+_nguoi[A-Za-z0-9]+_\d{8}\.(xlsx|csv)$", re.I)


def load(path):
    if path.lower().endswith((".xlsx", ".xls")):
        sheets = pd.read_excel(path, sheet_name=None)
    else:
        sheets = {"csv": pd.read_csv(path)}
    return next((d for d in sheets.values()
                 if {"id", "GAMEPLAY"} <= set(map(str, d.columns))), None)


def check(path):
    df = load(path)
    if df is None:
        return [f"không tìm thấy sheet có cột id và GAMEPLAY"]
    df.columns = [str(c).strip() for c in df.columns]
    need = ["id", "text", *ASPECTS, "conflict", "off_topic"]
    miss = [c for c in need if c not in df.columns]
    if miss:
        return [f"thiếu cột {miss}"]
    lab = df[ASPECTS].fillna("").astype(str)
    lab = lab.apply(lambda c: c.str.strip().str.upper())
    errs = []
    bad = sorted(set(lab.values.ravel()) - POLS - {""})
    if bad:
        errs.append(f"giá trị cực tính lạ: {bad}")
    for c in ["conflict", "off_topic"]:
        v = pd.to_numeric(df[c], errors="coerce")
        badv = df[c].notna() & ~v.isin([0, 1])
        if badv.any():
            errs.append(f"{c} không phải 0/1: {int(badv.sum())} dòng, id "
                        f"{df.loc[badv, 'id'].astype(str).tolist()[:8]}")
    has = (lab != "").sum(axis=1)
    off = pd.to_numeric(df.off_topic, errors="coerce").fillna(0).astype(int)
    con = pd.to_numeric(df.conflict, errors="coerce").fillna(0).astype(int)
    note = (df["note"] if "note" in df.columns else pd.Series("", index=df.index))
    note = note.fillna("").astype(str).str.strip().str.lower()
    rules = {
        "trùng id": df.id.duplicated(),
        "trùng văn bản": df.text.astype(str).str.strip().str.lower().duplicated(),
        "đúng chủ đề nhưng không có khía cạnh nào": (off == 0) & (has == 0),
        "off_topic = 1 nhưng vẫn có khía cạnh": (off == 1) & (has > 0),
        "conflict = 1 nhưng không có khía cạnh": (con == 1) & (has == 0),
        "dòng ví dụ/mẫu lẫn trong dữ liệu": note.str.startswith("mẫu"),
    }
    if {"start_time", "end_time"} <= set(df.columns):
        s = pd.to_datetime(df.start_time, errors="coerce")
        e = pd.to_datetime(df.end_time, errors="coerce")
        rules["end_time trước start_time"] = e < s
        rules["thiếu thời gian"] = s.isna() | e.isna()
    for name, mask in rules.items():
        if mask.any():
            ids = df.loc[mask, "id"].astype(str).tolist()[:8]
            errs.append(f"{name}: {int(mask.sum())} dòng, id {ids}")
    on = int((off == 0).sum())
    gen_only = ((lab["GENERAL"] != "") & (has == 1) & (off == 0)).sum() / max(on, 1)
    print(f"{path}: {len(df)} dòng | off_topic {off.mean():.1%} | "
          f"conflict {con.mean():.1%} | chỉ GENERAL {gen_only:.1%}")
    if not NAME_RE.match(os.path.basename(path)):
        print(f"  CẢNH BÁO  tên file nên theo dạng vongK_nguoiX_YYYYMMDD.xlsx")
    return errs


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console
    any_err = False
    for path in sys.argv[1:]:
        problems = check(path)
        print("\n".join("  LỖI  " + p for p in problems) or "  Không phát hiện lỗi.")
        any_err |= bool(problems)
    sys.exit(1 if any_err else 0)
