"""
stats_appendixC.py - Bảng Phụ lục C cho báo cáo pilot D2 (Review 22/11/2026).

Bám theo:
  - Mục D2 (bảng nhiệm vụ): số thô; số sau từng bước lọc (ngôn ngữ, >= 3 từ, khử trùng);
    % khuyến nghị (Steam) hoặc phân bố sao (Google Play); độ dài; % trùng;
    so với số đối chứng Mục 4, giải thích chênh lệch > 5%; đánh dấu đợt sự kiện PUBG; Go/No-go.
  - Mục 4: các chỉ số người review đã đếm (dùng làm cột đối chứng).
  - Mục 6.3: gắn cờ event_id cho đợt review bombing PUBG (bùng phát từ 20/09/2026, tháng 09-10).
  - Mục 6.4: khử trùng chính xác + gần trùng (MinHash, Jaccard ~0,8); trần 500 bình luận/game;
    ghi số token để biết tỷ lệ bị cắt ở 256 token (cần --tokenizer).

Đầu vào: một hay nhiều file <ten>_labeled.csv do filter_lang.py tạo ra (hoặc thư mục chứa chúng).
Steam và Google Play có thể đưa vào cùng lúc; cột source phân biệt nền tảng.

Cách dùng:
    python stats_appendixC.py steam_schema_labeled.csv
    python stats_appendixC.py steam45_labeled.csv gplay_schema_labeled.csv --name pilot_D2
    python stats_appendixC.py steam45_labeled.csv --tokenizer uitnlp/visobert   (cần transformers)

Đầu ra (<ten> = --name, mặc định "appendixC"):
    <ten>.xlsx               các sheet: tong_quan, theo_nguon, theo_game, so_sanh_muc4, go_nogo
    <ten>_theo_game.csv      bảng theo game (dán vào Phụ lục C)
    <ten>_theo_nguon.csv     bảng theo nền tảng + TỔNG
    <ten>_final.csv          các bình luận dùng được sau khi khử gần trùng, có cột event_id
    <ten>_neardup_pairs.csv  các cặp gần trùng bị loại (để kiểm tay ngưỡng 0,8)
"""

import argparse
import hashlib
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# In tiếng Việt ra cửa sổ cmd của Windows không bị lỗi font/encoding
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

# ---------------------------------------------------------------------------
# Tham số mặc định (đều đổi được qua dòng lệnh)
# ---------------------------------------------------------------------------
GO_THRESHOLD = 15_000          # ngưỡng bình luận hợp lệ (Mục 4)
CAP_PER_GAME = 500             # trần mỗi game = 10% của tập gán nhãn 5.000 (Mục 6.4)
RECENT_FROM = "2025-07-01"     # mốc "đăng gần đây" cho tập test (Mục 4, 6.4)
EVENT_GAME = "PUBG"            # tên game chứa chuỗi này (không phân biệt hoa thường)
EVENT_START, EVENT_END = "2026-09-20", "2026-10-31"
EVENT_ID = "PUBG_2026_09"
NEAR_DUP_J = 0.8               # ngưỡng Jaccard gần trùng (Mục 6.4)
MAX_TOKENS = 256

# Số đối chứng Mục 4 (Steam, 45 game, 51.398 dòng). Đơn vị: % trừ khi ghi khác.
MUC4 = [
    ("Tổng số dòng", "n_raw", 51398, "dòng"),
    ("Tiếng Việt có dấu (% toàn bộ)", "m4_vi_dau", 24.5, "%"),
    ("Tiếng Việt không dấu (% toàn bộ)", "m4_vi_khong_dau", 11.0, "%"),
    ("Tiếng Anh (% toàn bộ)", "m4_en", 21.2, "%"),
    ("Quá ngắn để xác định (% toàn bộ)", "m4_qua_ngan", 35.0, "%"),
    ("Không có chữ cái (% toàn bộ)", "m4_khong_chu", 3.6, "%"),
    ("Khác (% toàn bộ)", "m4_khac", 4.6, "%"),
    ("Dưới 3 từ (% toàn bộ)", "pct_under3", 52.8, "%"),
    ("Trùng văn bản (% toàn bộ)", "pct_dup_raw", 47.3, "%"),
    ("Dùng được (% số dòng) [VN, >=3 từ, không trùng chính xác]", "pct_usable_exact", 24.9, "%"),
    ("Không dấu trong phần dùng được (%)", "pct_khong_dau_usable", 23.6, "%"),
    ("% khuyến nghị - thô", "rec_raw", 73.0, "%"),
    ("% khuyến nghị - phần dùng được", "rec_usable", 56.8, "%"),
    ("Độ dài phần dùng được - trung vị (từ)", "len_median", 8, "từ"),
    ("Độ dài phần dùng được - trung bình (từ)", "len_mean", 19.1, "từ"),
    ("Phần dùng được có >= 10 từ (%)", "pct_ge10", 42.9, "%"),
    ("Game lớn nhất chiếm (% phần dùng được)", "top1_share", 43.0, "%"),
    ("Đợt sự kiện PUBG (% phần dùng được)", "pct_event", 30.1, "%"),
]

VI_CHARS = re.compile("[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
NEEDED = ["source", "game", "text", "lang_label", "n_words",
          "lang_ok", "len_ok", "dup_exact", "keep", "reason"]


# ---------------------------------------------------------------------------
# Đọc dữ liệu
# ---------------------------------------------------------------------------
def collect(inputs):
    files = []
    for x in map(Path, inputs):
        if x.is_dir():
            files += sorted(x.glob("*_labeled.csv"))
        elif x.is_file():
            files.append(x)
        else:
            print(f"Bỏ qua (không tồn tại): {x}")
    return files


def to_bool(s):
    return s.astype(str).str.strip().str.lower().isin(["true", "1"])


def load(files):
    frames = []
    for f in files:
        df = pd.read_csv(f, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        miss = [c for c in NEEDED if c not in df.columns]
        if miss:
            sys.exit(f"{f.name} thiếu cột {miss}. Hãy chạy filter_lang.py trước và dùng file *_labeled.csv.")
        for c in ("rating", "date"):  # thiếu thì để trống, các chỉ số liên quan sẽ là NaN
            if c not in df.columns:
                print(f"LƯU Ý: {f.name} không có cột '{c}'.")
                df[c] = ""
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    for c in ["lang_ok", "len_ok", "dup_exact", "keep"]:
        df[c] = to_bool(df[c])
    df["n_words"] = pd.to_numeric(df["n_words"], errors="coerce").fillna(0).astype(int)
    df["rating_num"] = pd.to_numeric(df["rating"], errors="coerce")
    df["date_dt"] = pd.to_datetime(df["date"], errors="coerce", format="mixed")
    df["norm"] = df["text"].str.lower().str.split().str.join(" ")
    return df


# ---------------------------------------------------------------------------
# Khử gần trùng: MinHash + LSH, xác nhận lại bằng Jaccard thật trên tập shingle
# ---------------------------------------------------------------------------
P = (1 << 31) - 1


def shingles(text, k=5):
    t = re.sub(r"[^\w\s]", "", text.lower())
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= k:
        return {t} if t else set()
    return {t[i:i + k] for i in range(len(t) - k + 1)}


def h32(s):
    return int.from_bytes(hashlib.md5(s.encode("utf-8")).digest()[:4], "little") % P


def near_duplicates(texts, threshold=NEAR_DUP_J, num_perm=128, bands=32, seed=1):
    """Trả về (mảng bool: là bản gần trùng của một dòng đứng trước, danh sách cặp)."""
    rng = np.random.default_rng(seed)
    a = rng.integers(1, P, num_perm, dtype=np.int64)
    b = rng.integers(0, P, num_perm, dtype=np.int64)
    rows = num_perm // bands
    sets = [shingles(t) for t in texts]
    buckets = {}
    is_dup = np.zeros(len(texts), dtype=bool)
    pairs = []
    for i, sh in enumerate(sets):
        if not sh:
            continue
        x = np.fromiter((h32(s) for s in sh), dtype=np.int64)
        sig = ((np.outer(x, a) + b) % P).min(axis=0)
        cands = set()
        keys = [(bd, sig[bd * rows:(bd + 1) * rows].tobytes()) for bd in range(bands)]
        for k in keys:
            cands.update(buckets.get(k, ()))
        best_j, best = 0.0, None
        for j in cands:
            inter = len(sh & sets[j])
            jac = inter / (len(sh) + len(sets[j]) - inter)
            if jac > best_j:
                best_j, best = jac, j
        if best is not None and best_j >= threshold:
            is_dup[i] = True
            pairs.append((best, i, round(best_j, 3)))
            continue  # không đưa bản trùng vào bucket: chỉ so với các dòng được giữ
        for k in keys:
            buckets.setdefault(k, []).append(i)
    return is_dup, pairs


# ---------------------------------------------------------------------------
# Chỉ số
# ---------------------------------------------------------------------------
def pct(a, b):
    return round(100 * a / b, 1) if b else np.nan


def muc4_lang(df):
    """Xếp lại nhãn theo đúng 6 nhóm của Mục 4 để so sánh."""
    has_vi = df["text"].str.contains(VI_CHARS)
    no_letter = df["reason"].eq("no_letters")
    short = ~has_vi & ~no_letter & (df["n_words"] < 3)
    rest = ~has_vi & ~no_letter & ~short
    cat = pd.Series("khac", index=df.index)
    cat[rest & df["lang_label"].isin(["vi_no_diacritic", "mixed", "vi_diacritic"])] = "vi_khong_dau"
    cat[rest & df["lang_label"].eq("en")] = "en"
    cat[short] = "qua_ngan"
    cat[no_letter] = "khong_chu"
    cat[has_vi] = "vi_dau"
    return cat


def metrics(g, rating_kind, tok_counts=None):
    """Chỉ số cho một nhóm dòng (một game, một nền tảng hoặc toàn bộ)."""
    n = len(g)
    u = g[g["final"]]
    m = {
        "n_raw": n,
        "after_lang": int(g["lang_ok"].sum()),
        "after_len3": int((g["lang_ok"] & g["len_ok"]).sum()),
        "after_dedup_exact": int(g["keep"].sum()),
        "after_dedup_near": len(u),
    }
    m["pct_usable"] = pct(m["after_dedup_near"], n)
    m["pct_usable_exact"] = pct(m["after_dedup_exact"], n)
    for lab in ["vi_diacritic", "vi_no_diacritic", "mixed", "en", "other"]:
        m[f"pct_{lab}"] = pct((g["lang_label"] == lab).sum(), n)
    m["pct_under3"] = pct((g["n_words"] < 3).sum(), n)
    m["pct_dup_raw"] = pct(g["norm"].duplicated().sum(), n)
    m["pct_khong_dau_usable"] = pct((~u["text"].str.contains(VI_CHARS)).sum(), len(u))

    if rating_kind == "rec":
        m["rec_raw"] = pct((g["rating_num"] == 1).sum(), g["rating_num"].notna().sum())
        m["rec_usable"] = pct((u["rating_num"] == 1).sum(), u["rating_num"].notna().sum())
        ne = u[u["event_id"] == ""]
        m["rec_usable_no_event"] = pct((ne["rating_num"] == 1).sum(), ne["rating_num"].notna().sum())
    else:
        valid = u["rating_num"].dropna()
        for s in range(1, 6):
            m[f"star{s}_pct"] = pct((valid == s).sum(), len(valid))
        m["star_mean"] = round(valid.mean(), 2) if len(valid) else np.nan
        m["pct_neg_1_2_star"] = pct((valid <= 2).sum(), len(valid))

    w = u["n_words"]
    m["len_median"] = float(w.median()) if len(u) else np.nan
    m["len_mean"] = round(w.mean(), 1) if len(u) else np.nan
    m["pct_ge10"] = pct((w >= 10).sum(), len(u))
    if tok_counts is not None:
        t = tok_counts.loc[u.index]
        m["tok_median"] = float(t.median()) if len(u) else np.nan
        m[f"pct_over_{MAX_TOKENS}_tok"] = pct((t > MAX_TOKENS).sum(), len(u))
    m["n_event"] = int((u["event_id"] != "").sum())
    m["pct_event"] = pct(m["n_event"], len(u))
    m["n_recent"] = int((u["date_dt"] >= pd.Timestamp(RECENT_FROM)).sum())
    m["n_recent_no_event"] = int(((u["date_dt"] >= pd.Timestamp(RECENT_FROM)) & (u["event_id"] == "")).sum())
    return m


def concentration(u):
    per_game = u.groupby("game").size().sort_values(ascending=False)
    total = per_game.sum()
    return {
        "n_games": int(u["game"].nunique()),
        "top1_game": per_game.index[0] if len(per_game) else "",
        "top1_share": pct(per_game.iloc[0], total) if len(per_game) else np.nan,
        "games_ge50": int((per_game >= 50).sum()),
        "games_ge100": int((per_game >= 100).sum()),
        "games_lt20": int((per_game < 20).sum()),
        "after_cap": int(per_game.clip(upper=CAP_PER_GAME).sum()),
    }


VI_HEADERS = {
    "source": "Nguồn", "game": "Game", "n_games": "Số game",
    "n_raw": "Số thô", "after_lang": "Sau lọc ngôn ngữ", "after_len3": "Sau >=3 từ",
    "after_dedup_exact": "Sau khử trùng chính xác", "after_dedup_near": "Sau khử gần trùng (dùng được)",
    "pct_usable": "% dùng được", "pct_usable_exact": "% dùng được (chỉ trùng chính xác)",
    "pct_vi_diacritic": "% VN có dấu", "pct_vi_no_diacritic": "% VN không dấu", "pct_mixed": "% trộn Việt-Anh",
    "pct_en": "% tiếng Anh", "pct_other": "% khác", "pct_under3": "% dưới 3 từ",
    "pct_dup_raw": "% trùng (thô)", "pct_khong_dau_usable": "% không dấu trong dùng được",
    "rec_raw": "% khuyến nghị (thô)", "rec_usable": "% khuyến nghị (dùng được)",
    "rec_usable_no_event": "% khuyến nghị (dùng được, trừ sự kiện)",
    "star1_pct": "% 1 sao", "star2_pct": "% 2 sao", "star3_pct": "% 3 sao", "star4_pct": "% 4 sao",
    "star5_pct": "% 5 sao", "star_mean": "Sao trung bình", "pct_neg_1_2_star": "% 1-2 sao",
    "len_median": "Độ dài trung vị (từ)", "len_mean": "Độ dài TB (từ)", "pct_ge10": "% >=10 từ",
    "tok_median": "Token trung vị", f"pct_over_{MAX_TOKENS}_tok": f"% > {MAX_TOKENS} token",
    "n_event": "Số bình luận sự kiện", "pct_event": "% sự kiện",
    "n_recent": f"Đăng từ {RECENT_FROM}", "n_recent_no_event": f"Đăng từ {RECENT_FROM} (trừ sự kiện)",
    "after_cap": f"Sau trần {CAP_PER_GAME}/game", "top1_game": "Game lớn nhất", "top1_share": "% game lớn nhất",
    "games_ge50": "Số game >=50", "games_ge100": "Số game >=100", "games_lt20": "Số game <20",
}


def rating_kind_of(df_source):
    vals = set(df_source["rating_num"].dropna().unique())
    return "rec" if vals <= {0, 1} else "stars"


def main():
    global CAP_PER_GAME, GO_THRESHOLD, NEAR_DUP_J
    ap = argparse.ArgumentParser(description="Bảng Phụ lục C cho pilot D2.")
    ap.add_argument("inputs", nargs="+", help="File *_labeled.csv (từ filter_lang.py) hoặc thư mục")
    ap.add_argument("--name", default="appendixC", help="Tiền tố file đầu ra")
    ap.add_argument("--outdir", default=None, help="Thư mục ghi (mặc định: cạnh file đầu vào đầu tiên)")
    ap.add_argument("--cap", type=int, default=CAP_PER_GAME)
    ap.add_argument("--threshold", type=int, default=GO_THRESHOLD)
    ap.add_argument("--jaccard", type=float, default=NEAR_DUP_J)
    ap.add_argument("--tokenizer", default=None,
                    help="Tên tokenizer HuggingFace (vd uitnlp/visobert) để đếm token; cần cài transformers")
    args = ap.parse_args()
    CAP_PER_GAME, GO_THRESHOLD, NEAR_DUP_J = args.cap, args.threshold, args.jaccard

    files = collect(args.inputs)
    if not files:
        sys.exit("Không tìm thấy file *_labeled.csv nào.")
    first = Path(args.inputs[0])
    outdir = Path(args.outdir) if args.outdir else (first if first.is_dir() else first.parent)
    outdir.mkdir(parents=True, exist_ok=True)
    df = load(files)
    print(f"Đọc {len(files)} file, {len(df)} dòng.")

    # Đợt sự kiện PUBG (Mục 6.3)
    is_event = (df["game"].str.contains(EVENT_GAME, case=False, regex=False)
                & df["date_dt"].between(pd.Timestamp(EVENT_START), pd.Timestamp(EVENT_END) + pd.Timedelta(days=1),
                                        inclusive="left"))
    df["event_id"] = np.where(is_event, EVENT_ID, "")

    # Khử gần trùng trên các dòng đã qua 3 bước (toàn bộ nền tảng, trước khi chia tập)
    idx = df.index[df["keep"]]
    dup, pairs = near_duplicates(df.loc[idx, "text"].tolist(), threshold=NEAR_DUP_J)
    df["near_dup"] = False
    df.loc[idx[dup], "near_dup"] = True
    df["final"] = df["keep"] & ~df["near_dup"]
    print(f"Khử gần trùng (Jaccard >= {NEAR_DUP_J}): loại {int(dup.sum())} dòng.")

    tok = None
    if args.tokenizer:
        try:
            from transformers import AutoTokenizer
            print(f"Đang đếm token bằng {args.tokenizer} ...")
            tk = AutoTokenizer.from_pretrained(args.tokenizer)
            tok = pd.Series(0, index=df.index)
            tok[df["final"]] = [len(tk(t)["input_ids"]) for t in df.loc[df["final"], "text"]]
        except ImportError:
            print("LƯU Ý: chưa cài thư viện transformers nên KHÔNG đếm được token.\n"
                  "  Cách sửa: python -m pip install transformers sentencepiece\n"
                  "  Các bảng khác vẫn được tạo bình thường, chỉ thiếu cột token.")
            tok = None
        except Exception as e:  # noqa: BLE001
            print(f"LƯU Ý: không tải được tokenizer '{args.tokenizer}' ({e}).\n"
                  "  Lần đầu chạy cần có mạng Internet để tải tokenizer.\n"
                  "  Các bảng khác vẫn được tạo bình thường, chỉ thiếu cột token.")
            tok = None

    kinds = {s: rating_kind_of(g) for s, g in df.groupby("source")}

    # Bảng theo game
    rows = []
    for (s, game), g in df.groupby(["source", "game"]):
        m = metrics(g, kinds[s], tok)
        m["after_cap"] = min(m["after_dedup_near"], CAP_PER_GAME)
        rows.append({"source": s, "game": game, **m})
    by_game = pd.DataFrame(rows).sort_values(["source", "after_dedup_near"], ascending=[True, False])

    # Bảng theo nền tảng + tổng
    rows = []
    for s, g in df.groupby("source"):
        rows.append({"source": s, **concentration(g[g["final"]]), **metrics(g, kinds[s], tok)})
    if df["source"].nunique() > 1:
        tot = {"source": "TỔNG", **concentration(df[df["final"]]),
               **metrics(df, "rec" if set(kinds.values()) == {"rec"} else "stars", tok)}
        # % khuyến nghị / phân bố sao không gộp được giữa 2 nền tảng
        for k in list(tot):
            if k.startswith(("rec_", "star", "pct_neg")):
                tot[k] = np.nan
        rows.append(tot)
    by_source = pd.DataFrame(rows)

    # So với Mục 4 (chỉ Steam)
    comp = pd.DataFrame()
    steam = df[df["source"].str.lower() == "steam"]
    if len(steam):
        sm = {**metrics(steam, "rec", tok), **concentration(steam[steam["final"]])}
        cat = muc4_lang(steam).value_counts()
        for k in ["vi_dau", "vi_khong_dau", "en", "qua_ngan", "khong_chu", "khac"]:
            sm[f"m4_{k}"] = pct(cat.get(k, 0), len(steam))
        sm["n_raw_unit"] = len(steam)
        out = []
        for label, key, ref, unit in MUC4:
            ours = sm.get(key, np.nan)
            diff = round(ours - ref, 1) if unit != "dòng" and pd.notna(ours) else np.nan
            out.append({"Chỉ số": label, "Pipeline nhóm": ours, "Mục 4": ref, "Đơn vị": unit,
                        "Chênh lệch (điểm %)": diff,
                        "Cần giải thích (>5)": "CÓ" if pd.notna(diff) and abs(diff) > 5 else "",
                        "Giải thích (nhóm điền)": ""})
        comp = pd.DataFrame(out)

    # Go/No-go
    total_usable = int(df["final"].sum())
    total_cap = int(df[df["final"]].groupby(["source", "game"]).size().clip(upper=CAP_PER_GAME).sum())
    go = total_usable >= GO_THRESHOLD
    gonogo = pd.DataFrame([
        ("Ngưỡng bình luận hợp lệ", GO_THRESHOLD),
        ("Tổng dùng được (sau khử gần trùng, mọi nền tảng)", total_usable),
        *[(f"  - {s}", int(g["final"].sum())) for s, g in df.groupby("source")],
        (f"Sau trần {CAP_PER_GAME}/game", total_cap),
        ("Trong đó thuộc đợt sự kiện", int((df["final"] & (df["event_id"] != "")).sum())),
        ("Tập gán nhãn cần lấy mẫu", 5000),
        ("Kết luận", "GO" if go else "NO-GO (chưa đạt ngưỡng)"),
        ("Ghi chú", "Kết luận dựa trên tổng dùng được so với ngưỡng 15.000 (Mục 4). "
                    "Nếu chỉ có dữ liệu một nền tảng, đây chưa phải kết luận cuối."),
    ], columns=["Mục", "Giá trị"])

    # Tổng quan (dạng bảng Mục 4)
    ov = by_source.set_index("source").T
    ov.index = [VI_HEADERS.get(i, i) for i in ov.index]

    # Ghi file
    stem = outdir / args.name
    by_game.rename(columns=VI_HEADERS).to_csv(f"{stem}_theo_game.csv", index=False, encoding="utf-8-sig")
    by_source.rename(columns=VI_HEADERS).to_csv(f"{stem}_theo_nguon.csv", index=False, encoding="utf-8-sig")
    keep_cols = [c for c in ["source", "game", "appid", "item_id", "text", "rating", "date", "crawl_time",
                             "playtime", "lang_label", "n_words", "event_id"] if c in df.columns]
    df.loc[df["final"], keep_cols].to_csv(f"{stem}_final.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame([{"giu_text": df.loc[idx[i], "text"], "bi_loai_text": df.loc[idx[j], "text"],
                   "game_giu": df.loc[idx[i], "game"], "game_loai": df.loc[idx[j], "game"], "jaccard": jac}
                  for i, j, jac in pairs]).to_csv(f"{stem}_neardup_pairs.csv", index=False, encoding="utf-8-sig")
    with pd.ExcelWriter(f"{stem}.xlsx", engine="openpyxl") as xw:
        ov.to_excel(xw, sheet_name="tong_quan")
        by_source.rename(columns=VI_HEADERS).to_excel(xw, sheet_name="theo_nguon", index=False)
        by_game.rename(columns=VI_HEADERS).to_excel(xw, sheet_name="theo_game", index=False)
        if len(comp):
            comp.to_excel(xw, sheet_name="so_sanh_muc4", index=False)
        gonogo.to_excel(xw, sheet_name="go_nogo", index=False)
        for ws in xw.sheets.values():
            for col in ws.columns:
                width = max(len(str(c.value)) if c.value is not None else 0 for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)

    with pd.option_context("display.width", 200, "display.max_columns", 50):
        print(ov.to_string())
        if len(comp):
            print("\nSo với Mục 4 (Steam):")
            print(comp.to_string(index=False))
        print()
        print(gonogo.to_string(index=False))
    print(f"\nĐã ghi {stem.name}.xlsx, _theo_game.csv, _theo_nguon.csv, _final.csv, _neardup_pairs.csv")


if __name__ == "__main__":
    main()


