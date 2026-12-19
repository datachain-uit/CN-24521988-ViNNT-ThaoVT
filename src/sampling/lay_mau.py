"""lay_mau.py - Sơ đồ lấy mẫu gán nhãn ViGameABSA (Review 04, 30/11/2026: V27, Mục 6.2, 6.3, Phụ lục C).

Ba lệnh chính, chạy theo thứ tự (lệnh thứ tư kiem-tra chỉ để kiểm chứng khung). Mọi lệnh ghi thêm (không ghi đè) vào <outdir>/sampling_log.csv.

  1) khung  - lập khung mẫu từ dữ liệu 6 cột (review_id, app_id, content, score, created_at, app_version):
              lọc ngôn ngữ (filter_lang.classify), >= 3 từ, khử trùng chính xác, khử gần trùng
              (MinHash, Jaccard 0,8), gắn event_id, rồi ÁP TRẦN NGAY Ở BƯỚC KHUNG (Mục 6.3):
              trần mỗi game (mặc định 500) và trần bình luận sự kiện (mặc định 200).
              Ghi khung.parquet, khung_theo_tang.csv (N_h từng tầng: trả lời câu hỏi 3, Mục 9).
  2) kappa  - rút 1 vòng κ (mặc định 50 Steam + 50 Google Play) theo cùng tầng, từ khung,
              loại các bình luận đã rút ở các lần trước. Ghi kappa_vong<k>.csv và hai file gán nhãn
              vong<k>_nguoiA/B_<ngày>.xlsx (không có số sao, thứ tự xáo trộn).
  3) chinh  - rút mẫu chính 5.000 theo quota (configs/quota_5000.csv), loại các bình luận vòng κ.
              Ghi mau5000_dongbang.csv (KHÔNG có văn bản, để commit) và mau5000_noi_bo.parquet (có văn bản).

Tầng h = nền tảng × cảm xúc × độ dài
  cảm xúc  Steam: neg (score 0, không khuyến nghị) / pos (score 1)
           Google Play: neg (1-2 sao) / mid (3 sao) / pos (4-5 sao)
  độ dài   L1: 3-4 từ, L2: 5-9 từ, L3: >= 10 từ (đếm theo khoảng trắng như filter_lang.py)

Xác suất chọn mẫu (Mục 6.3):  pi = frame_prob × n_h / N_h ;  weight = 1 / pi
  frame_prob = p_tho × p_tran
    p_tho  = số dòng thô của game có trong đầu vào / N_game (Google Play: mẫu tối đa 30.000 dòng/game,
             tức min(1; 30.000 / N_game); Steam: 1)
    p_tran = số giữ lại / số dùng được của phần đó (phần sự kiện và phần ngoài sự kiện tính riêng), 1 nếu không chạm trần
  N_h = số bình luận của tầng h trong khung (KHÔNG trừ phần đã rút cho vòng κ). Vì các lần rút là rút ngẫu
  nhiên không hoàn lại nối tiếp trong cùng tầng, xác suất để một bình luận rơi vào lần rút có cỡ n là n / N_h,
  dù trước đó đã rút vòng κ. Vì vậy vòng κ và mẫu chính đều dùng N_h gốc.

Cách dùng (từ thư mục gốc repo):
  python src/sampling/lay_mau.py khung --steam data/interim/steam_6cot.parquet --steam-n data/interim/steam_N_game.csv \
         --gp data/interim/gp_6cot.parquet --gp-n data/interim/gp_N_game.csv --outdir data/sampling
  python src/sampling/lay_mau.py kappa --vong 1 --outdir data/sampling
  python src/sampling/lay_mau.py chinh --quota configs/quota_5000.csv --outdir data/sampling
  python src/sampling/lay_mau.py kiem-tra --outdir data/sampling   (lập lại khung, các vòng κ và mẫu chính vào
         thư mục tạm, so với manifest và các file đã commit; thêm --dung-khung-co-san để bỏ bước lập lại khung)
Thêm --ghi-chu "..." vào bất kỳ lệnh nào để ghi lý do điều chỉnh (ví dụ đổi tỷ trọng Steam) vào sampling_log.
"""
import argparse
import hashlib
import json
import re
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

HERE = Path(__file__).resolve().parent          # <repo>/src/sampling
ROOT = HERE.parents[1]                           # <repo>
PREPROCESS = ROOT / "src" / "preprocess"         # filter_lang.py, stats_appendixC.py
if not (PREPROCESS / "filter_lang.py").exists():
    sys.exit(f"Không thấy {PREPROCESS / 'filter_lang.py'}. Cấu trúc repo phải là src/preprocess + src/sampling.")
sys.path.insert(0, str(PREPROCESS))
import filter_lang  # noqa: E402  (classify, KEEP_LABELS)
import stats_appendixC  # noqa: E402  (near_duplicates)

VERSION = "0.3 (19/12/2026)"
COLS6 = ["review_id", "app_id", "content", "score", "created_at", "app_version"]
LENGTHS = ["L1", "L2", "L3"]
# Thứ tự dồn phần thiếu sang độ dài liền kề (Phụ lục C); ưu tiên bình luận dài hơn
NEIGHBORS = {"L1": ["L2"], "L2": ["L3", "L1"], "L3": ["L2"]}
ASPECTS = ["GAMEPLAY", "CONTROL_UI", "GRAPHICS", "SOUND", "STORY", "LOCALIZATION",
           "PERFORMANCE", "MONETIZATION", "OPERATION", "COMMUNITY", "GENERAL"]
ANNOT_COLS = ["id", "platform", "text", *ASPECTS, "conflict", "off_topic", "start_time", "end_time", "note"]
PREFIX = {"steam": "ST", "googleplay": "GP"}


# ---------------------------------------------------------------------------
# Tiện ích
# ---------------------------------------------------------------------------
def now():
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rng_for(seed, *keys):
    """RNG riêng cho từng (bước, tầng/game): thêm game hay tầng khác không làm đổi kết quả chỗ này."""
    return np.random.default_rng([seed, *(zlib.crc32(str(k).encode("utf-8")) for k in keys)])


def srs(df, n, rng):
    """Rút ngẫu nhiên đơn giản không hoàn lại n dòng; sắp theo review_id trước để kết quả lặp lại được."""
    df = df.sort_values("review_id", kind="mergesort")
    if n >= len(df):
        return df
    idx = rng.choice(len(df), size=n, replace=False)
    return df.iloc[np.sort(idx)]


def moi_truong():
    """Phiên bản Python và thư viện: sha256 của khung.parquet phụ thuộc pandas/pyarrow (metadata trong file)."""
    import platform
    v = {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__}
    for mod in ("pyarrow", "langdetect"):
        try:
            from importlib.metadata import version
            v[mod] = version(mod)
        except Exception:  # noqa: BLE001
            v[mod] = None
    return v


def noi_dung_sha256(df):
    """sha256 theo NỘI DUNG khung (CSV chuẩn hóa), không phụ thuộc phiên bản pandas/pyarrow như sha256 của file."""
    d = df.sort_values("review_id", kind="mergesort").reset_index(drop=True).copy()
    if "created_at" in d.columns:
        d["created_at"] = pd.to_datetime(d["created_at"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%S%z")
    txt = d.to_csv(index=False, lineterminator="\n", float_format="%.12g")
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()


def read_table(path):
    path = Path(path)
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


class Log:
    """sampling_log.csv: ghi thêm từng dòng, không bao giờ xóa dòng cũ."""
    COLS = ["thoi_gian", "lenh", "buoc", "nen_tang", "doi_tuong", "N", "quota", "n", "thieu", "ghi_chu"]

    def __init__(self, outdir, lenh):
        self.path = Path(outdir) / "sampling_log.csv"
        self.lenh, self.rows, self.t = lenh, [], now()

    def add(self, buoc, nen_tang="", doi_tuong="", N="", quota="", n="", thieu="", ghi_chu=""):
        self.rows.append(dict(thoi_gian=self.t, lenh=self.lenh, buoc=buoc, nen_tang=nen_tang,
                              doi_tuong=doi_tuong, N=N, quota=quota, n=n, thieu=thieu, ghi_chu=ghi_chu))

    def save(self):
        new = pd.DataFrame(self.rows, columns=self.COLS)
        if self.path.exists():
            new = pd.concat([pd.read_csv(self.path, dtype=str, keep_default_na=False,
                                         encoding="utf-8-sig"), new.astype(str)])
        new.to_csv(self.path, index=False, encoding="utf-8-sig")


def sent_stratum(platform, score):
    if platform == "steam":
        return "pos" if score == 1 else "neg"
    return "neg" if score <= 2 else ("mid" if score == 3 else "pos")


def len_stratum(n):
    return "L1" if n < 5 else ("L2" if n < 10 else "L3")   # 3-4 / 5-9 / >= 10 từ


# ---------------------------------------------------------------------------
# 1) KHUNG
# ---------------------------------------------------------------------------
def load_platform(platform, data_path, n_path, max_raw, seed, log):
    df = read_table(data_path)
    miss = [c for c in COLS6 if c not in df.columns]
    if miss:
        sys.exit(f"{data_path}: thiếu cột {miss}")
    df = df[COLS6 + [c for c in ("lang_label", "near_dup") if c in df.columns]].copy()
    df["platform"] = platform
    for c in ("review_id", "app_id"):
        df[c] = df[c].astype(str).str.strip()
    df["content"] = df["content"].fillna("").astype(str)
    df["score"] = pd.to_numeric(df["score"], errors="coerce")
    df["created_at"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)

    nt = read_table(n_path)
    nt = nt[nt["app_id"].astype(str).str.upper() != "TOTAL"].copy()
    nt["app_id"] = nt["app_id"].astype(str).str.strip()
    nt["N_game"] = pd.to_numeric(nt["N_game"])
    if "game" not in nt.columns:
        nt["game"] = nt["app_id"]
    unknown = sorted(set(df.app_id) - set(nt.app_id))
    if unknown:
        sys.exit(f"{platform}: app_id có trong dữ liệu nhưng không có trong {n_path}: {unknown[:10]}")
    if df.review_id.duplicated().any():
        sys.exit(f"{platform}: trùng review_id ({int(df.review_id.duplicated().sum())} dòng)")

    parts = []
    for _, g in nt.iterrows():
        d = df[df.app_id == g.app_id]
        n_in = len(d)
        if n_in > g.N_game:
            sys.exit(f"{platform} {g.app_id}: đầu vào {n_in} dòng > N_game {g.N_game}")
        if max_raw and n_in > max_raw:   # đầu vào là dữ liệu đầy đủ: tự rút mẫu thô tối đa max_raw dòng
            d = srs(d, max_raw, rng_for(seed, "tho", platform, g.app_id))
            log.add("mau_tho", platform, g.app_id, N=n_in, n=len(d),
                    ghi_chu=f"rút ngẫu nhiên {max_raw} dòng thô (seed {seed})")
        d = d.copy()
        d["game"] = str(g.game)
        d["N_game"] = int(g.N_game)
        d["p_tho"] = len(d) / g.N_game if g.N_game else 0.0
        parts.append(d)
        log.add("dau_vao", platform, f"{g.app_id} {g.game}", N=int(g.N_game), n=len(d),
                ghi_chu=f"p_tho = {len(d)}/{int(g.N_game)}")
    return pd.concat(parts, ignore_index=True)


def cmd_khung(a):
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "khung.parquet").exists() and not a.ghi_de:
        sys.exit(f"{out/'khung.parquet'} đã có. Khung phải giữ cố định sau khi đã rút vòng κ; "
                 "dùng --ghi-de --ghi-chu '<lý do>' nếu thật sự cần lập lại.")
    log = Log(out, "khung")
    if a.ghi_chu:
        log.add("ghi_chu", ghi_chu=a.ghi_chu)
    frames = []
    if a.steam:
        frames.append(load_platform("steam", a.steam, a.steam_n, a.max_raw, a.seed, log))
    if a.gp:
        frames.append(load_platform("googleplay", a.gp, a.gp_n, a.max_raw, a.seed, log))
    if not frames:
        sys.exit("Cần ít nhất --steam/--steam-n hoặc --gp/--gp-n")
    df = pd.concat(frames, ignore_index=True)

    # --- Lọc (Mục 6.4 đề cương; như filter_lang.py) ---
    df["bad_score"] = df.score.isna() | ~(
        ((df.platform == "steam") & df.score.isin([0, 1])) | ((df.platform == "googleplay") & df.score.between(1, 5)))
    if "lang_label" not in df.columns or df["lang_label"].isna().all():
        if not filter_lang.HAS_LANGDETECT:
            print("Cảnh báo: chưa cài langdetect, lọc ngôn ngữ chỉ dùng luật (khác pipeline chuẩn).")
            log.add("canh_bao", ghi_chu="chạy không có langdetect: nhãn ngôn ngữ chỉ theo luật")
        print(f"Phân loại ngôn ngữ {len(df):,} dòng ...")
        df["lang_label"] = df["content"].map(lambda t: filter_lang.classify(t)["lang_label"])
        lang_src = "filter_lang.classify"
    else:
        lang_src = "cột lang_label có sẵn trong đầu vào"
    df["lang_ok"] = df.lang_label.isin(filter_lang.KEEP_LABELS)
    df["n_words"] = df.content.str.split().str.len().fillna(0).astype(int)
    df["len_ok"] = df.n_words >= 3
    # thứ tự giữ bản đầu: bình luận đăng sớm nhất (bản gốc), rồi review_id
    df = df.sort_values(["created_at", "platform", "review_id"], na_position="last", kind="mergesort")
    df = df.reset_index(drop=True)
    norm = df.content.str.lower().str.split().str.join(" ")
    ok = df.lang_ok & df.len_ok & ~df.bad_score
    df["dup_exact"] = False
    df.loc[ok, "dup_exact"] = norm[ok].duplicated()
    ok &= ~df.dup_exact
    if "near_dup" in df.columns and df["near_dup"].notna().all():
        df["near_dup"] = df.near_dup.astype(str).str.upper().isin(["TRUE", "1"])
        nd_src = "cột near_dup có sẵn"
    elif a.khong_khu_gan_trung:
        df["near_dup"] = False
        nd_src = "BỎ QUA (--khong-khu-gan-trung)"
        log.add("canh_bao", ghi_chu="không khử gần trùng: chỉ dùng để chạy thử")
    else:
        idx = df.index[ok]
        print(f"Khử gần trùng {len(idx):,} dòng (MinHash, Jaccard >= {a.jaccard}) ...")
        dup, _ = stats_appendixC.near_duplicates(df.loc[idx, "content"].tolist(), threshold=a.jaccard)
        df["near_dup"] = False
        df.loc[idx[dup], "near_dup"] = True
        nd_src = f"stats_appendixC.near_duplicates, Jaccard {a.jaccard}"
    df["usable"] = ok & ~df.near_dup

    for (p, app, game), g in df.groupby(["platform", "app_id", "game"]):
        log.add("loc", p, f"{app} {game}", N=len(g), n=int(g.usable.sum()),
                ghi_chu=(f"điểm lỗi {int(g.bad_score.sum())}; ngôn ngữ loại {int((~g.lang_ok).sum())}; "
                         f"< 3 từ {int((g.lang_ok & ~g.len_ok).sum())}; trùng {int(g.dup_exact.sum())}; "
                         f"gần trùng {int(g.near_dup.sum())}"))
    log.add("loc_tong", N=len(df), n=int(df.usable.sum()), ghi_chu=f"ngôn ngữ: {lang_src}; gần trùng: {nd_src}")

    u = df[df.usable].copy()
    # --- Sự kiện (Review 03 Mục 6.3; stats_appendixC.py) ---
    start = pd.Timestamp(a.event_start, tz="UTC")
    end = pd.Timestamp(a.event_end, tz="UTC") + pd.Timedelta(days=1)
    is_ev = (u.platform == "steam") & (u.app_id == a.event_app) & (u.created_at >= start) & (u.created_at < end)
    u["event_id"] = np.where(is_ev, a.event_id, "")

    # --- Trần ở bước khung ---
    fixed = None
    if a.pool_co_dinh:
        fp = read_table(a.pool_co_dinh)
        col = "review_id" if "review_id" in fp.columns else "item_id"
        fixed = set(fp[col].astype(str).str.strip())
    keep = []
    for (p, app), g in u.groupby(["platform", "app_id"], sort=True):
        ev, ne = g[g.event_id != ""], g[g.event_id == ""]
        if fixed is not None and p == "steam" and app == a.event_app:
            ev_k, ne_k = ev[ev.review_id.isin(fixed)], ne[ne.review_id.isin(fixed)]
            lost = len(fixed) - len(ev_k) - len(ne_k)
            log.add("tran_pool_co_dinh", p, app, N=len(fixed), n=len(ev_k) + len(ne_k),
                    ghi_chu=(f"dùng pool cố định {Path(a.pool_co_dinh).name}: {len(ev_k)} sự kiện + {len(ne_k)} "
                             f"ngoài sự kiện; {lost} id không nằm trong phần dùng được nên bị bỏ"))
            if len(ev_k) > a.cap_event or len(ev_k) + len(ne_k) > a.cap_game:
                sys.exit("Pool cố định vượt trần game hoặc trần sự kiện")
        else:
            ev_k = srs(ev, min(len(ev), a.cap_event), rng_for(a.seed, "tran_su_kien", p, app))
            rest = a.cap_game - len(ev_k)
            ne_k = srs(ne, min(len(ne), rest), rng_for(a.seed, "tran_game", p, app))
        for part, kept, name in ((ev, ev_k, "su_kien"), (ne, ne_k, "ngoai_su_kien")):
            if not len(part):
                continue
            kept = kept.copy()
            kept["p_tran"] = len(kept) / len(part)
            keep.append(kept)
            if len(kept) < len(part) or name == "su_kien":
                log.add(f"tran_{name}", p, f"{app} {g.game.iloc[0]}", N=len(part), n=len(kept),
                        ghi_chu=f"p_tran = {len(kept)}/{len(part)}")
    fr = pd.concat(keep, ignore_index=True)
    assert (fr.event_id != "").sum() <= a.cap_event, "Vượt trần bình luận sự kiện"
    assert fr.groupby("app_id").size().max() <= a.cap_game, "Vượt trần mỗi game"

    fr["frame_prob"] = fr.p_tho * fr.p_tran
    fr["sent"] = [sent_stratum(p, s) for p, s in zip(fr.platform, fr.score)]
    fr["len_h"] = fr.n_words.map(len_stratum)
    fr["stratum"] = fr.platform + "|" + fr.sent + "|" + fr.len_h
    fr = fr.sort_values(["stratum", "review_id"], kind="mergesort").reset_index(drop=True)
    fr["N_h"] = fr.groupby("stratum").review_id.transform("size")
    cols = ["review_id", "platform", "app_id", "game", "content", "score", "created_at", "app_version",
            "n_words", "event_id", "sent", "len_h", "stratum", "N_game", "p_tho", "p_tran", "frame_prob", "N_h"]
    fr[cols].to_parquet(out / "khung.parquet", index=False)

    tab = fr.pivot_table(index=["platform", "sent"], columns="len_h", values="review_id",
                         aggfunc="size", fill_value=0).reindex(columns=LENGTHS, fill_value=0)
    tab["cong"] = tab.sum(axis=1)
    tab = tab.reset_index()
    tab.to_csv(out / "khung_theo_tang.csv", index=False, encoding="utf-8-sig")
    for _, r in tab.iterrows():
        for L in LENGTHS:
            log.add("khung_N_h", r.platform, f"{r.platform}|{r.sent}|{L}", N=int(r[L]))
    log.add("khung_tong", N=len(fr), n=int((fr.event_id != "").sum()),
            ghi_chu=(f"trần game {a.cap_game}, trần sự kiện {a.cap_event} ({a.event_id}: app {a.event_app}, "
                     f"{a.event_start}..{a.event_end}); n = số bình luận sự kiện trong khung; seed {a.seed}"))
    manifest = {"version": VERSION, "time": now(), "seed": a.seed, "args": vars(a),
                "inputs": {str(p): sha256(p) for p in (a.steam, a.steam_n, a.gp, a.gp_n, a.pool_co_dinh) if p},
                "khung_sha256": sha256(out / "khung.parquet"), "n_khung": len(fr),
                "khung_noi_dung_sha256": noi_dung_sha256(fr[cols]), "moi_truong": moi_truong()}
    (out / "khung_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str),
                                             encoding="utf-8")
    log.save()
    print("\nKhung theo tầng (N_h):")
    print(tab.to_string(index=False))
    print(f"\nKhung: {len(fr):,} bình luận, {(fr.event_id != '').sum()} thuộc sự kiện -> {out/'khung.parquet'}")


# ---------------------------------------------------------------------------
# Rút theo quota (dùng chung cho vòng κ và mẫu chính)
# ---------------------------------------------------------------------------
def load_frame(out):
    p = Path(out) / "khung.parquet"
    if not p.exists():
        sys.exit(f"Chưa có {p}. Chạy lệnh 'khung' trước.")
    man = json.loads((Path(out) / "khung_manifest.json").read_text(encoding="utf-8"))
    if sha256(p) != man["khung_sha256"]:
        sys.exit("khung.parquet đã bị thay đổi so với khung_manifest.json. Không rút tiếp trên khung khác.")
    return pd.read_parquet(p), man


def used_ids(out):
    """review_id đã rút ở mọi lần trước (các vòng κ, mẫu chính)."""
    ids = set()
    for f in sorted(Path(out).glob("kappa_vong*.csv")) + sorted(Path(out).glob("mau5000_dongbang.csv")):
        ids |= set(pd.read_csv(f, dtype=str, encoding="utf-8-sig").review_id)
    return ids


def reallocate(quota, avail, log, buoc):
    """Tầng thiếu thì lấy hết, dồn phần thiếu sang tầng cùng nền tảng-cảm xúc có độ dài liền kề (Phụ lục C)."""
    q = {h: int(v) for h, v in quota.items()}
    for _ in range(3):
        moved = False
        for h in sorted(q):
            short = q[h] - avail.get(h, 0)
            if short <= 0:
                continue
            base, L = h.rsplit("|", 1)
            q[h] -= short
            for L2 in NEIGHBORS[L]:
                h2 = f"{base}|{L2}"
                room = avail.get(h2, 0) - q.get(h2, 0)
                if room <= 0:
                    continue
                m = min(room, short)
                q[h2] = q.get(h2, 0) + m
                short -= m
                moved = True
                log.add(buoc + "_don_tang", h.split("|")[0], f"{h} -> {h2}", n=m,
                        ghi_chu=f"{h} chỉ còn {avail.get(h, 0)}; dồn {m} sang độ dài liền kề")
                if not short:
                    break
            if short:   # không dồn được hết: để lại cho vòng sau hoặc báo thiếu
                q[h] += short
        if not moved:
            break
    return q


def draw(fr, quota, exclude, seed, step, log):
    quota = {str(h): int(v) for h, v in dict(quota).items()}
    pool = fr[~fr.review_id.isin(exclude)]
    avail = pool.groupby("stratum").size().to_dict()
    unknown = sorted(set(quota) - set(fr.stratum.unique()))
    for h in unknown:
        log.add(step + "_canh_bao", doi_tuong=h, quota=quota[h], ghi_chu="tầng không có trong khung")
    q = reallocate(quota, avail, log, step)
    parts = []
    for h in sorted(set(q) | set(avail)):
        g = pool[pool.stratum == h]
        want = q.get(h, 0)
        n_h = min(want, len(g))
        pick = srs(g, n_h, rng_for(seed, step, h)).copy()
        pick["n_h"] = n_h
        parts.append(pick)
        log.add(step, h.split("|")[0], h, N=int((fr.stratum == h).sum()),
                quota=int(quota.get(h, 0)), n=n_h, thieu=int(quota.get(h, 0)) - n_h,
                ghi_chu=(f"quota sau dồn {want}; còn trong khung {len(g)} "
                         f"(đã loại {int((fr.stratum == h).sum()) - len(g)} đã rút trước); thieu < 0 là nhận thêm"))
    s = pd.concat(parts, ignore_index=True)
    s["pi"] = s.frame_prob * s.n_h / s.N_h
    s["weight"] = 1.0 / s.pi
    return s


def write_annotation(s, path, seed):
    """File gán nhãn theo mẫu (không có score / game, theo hướng dẫn v0.1: không suy nhãn từ sao)."""
    a = s.sample(frac=1, random_state=seed)[["id", "platform", "content"]].rename(columns={"content": "text"})
    for c in ANNOT_COLS:
        if c not in a.columns:
            a[c] = ""
    a[ANNOT_COLS].to_excel(path, index=False)


def public_cols(s):
    return s[["id", "review_id", "platform", "app_id", "game", "score", "created_at", "n_words", "event_id",
              "stratum", "N_h", "n_h", "frame_prob", "pi", "weight"]]


def split_quota(quota, platform, total):
    """Chia total theo tỷ lệ quota của nền tảng (phần dư lớn nhất)."""
    q = quota[quota.index.str.startswith(platform + "|")]
    if q.sum() == 0 or total == 0:
        return {}
    raw = q / q.sum() * total
    base = np.floor(raw).astype(int)
    rem = (raw - base).sort_values(ascending=False, kind="mergesort")
    base[rem.index[: total - base.sum()]] += 1
    return base.to_dict()


def cmd_kappa(a):
    out = Path(a.outdir)
    fr, man = load_frame(out)
    dst = out / f"kappa_vong{a.vong}.csv"
    if dst.exists():
        sys.exit(f"{dst} đã có. Mỗi vòng chỉ rút một lần.")
    quota = pd.read_csv(a.quota, index_col="stratum", encoding="utf-8-sig")["n"]
    log = Log(out, f"kappa_vong{a.vong}")
    if a.ghi_chu:
        log.add("ghi_chu", ghi_chu=a.ghi_chu)
    q = {**split_quota(quota, "steam", a.n_steam), **split_quota(quota, "googleplay", a.n_gp)}
    excl = used_ids(out)
    log.add("loai_da_rut", N=len(excl), ghi_chu="loại các bình luận đã rút ở các lần trước")
    s = draw(fr, pd.Series(q), excl, man["seed"], f"kappa_vong{a.vong}", log)
    s["id"] = [f"K{a.vong}-{PREFIX[p]}{i:03d}" for i, p in enumerate(s.platform, 1)]
    s["dot_rut"] = f"kappa_vong{a.vong}"
    public_cols(s).assign(dot_rut=s["dot_rut"]).to_csv(dst, index=False, encoding="utf-8-sig")
    s.to_parquet(out / f"kappa_vong{a.vong}_noi_bo.parquet", index=False)
    day = datetime.now().strftime("%Y%m%d")
    for who in ("A", "B"):   # tên theo quy ước của validate_annotation.py: vongK_nguoiX_YYYYMMDD.xlsx
        write_annotation(s, out / f"vong{a.vong}_nguoi{who}_{day}.xlsx", man["seed"] + a.vong)
    n_ev = int((s.event_id != "").sum())
    log.add(f"kappa_vong{a.vong}_tong", N=len(fr), n=len(s),
            ghi_chu=(f"{(s.platform == 'steam').sum()} Steam + {(s.platform == 'googleplay').sum()} Google Play; "
                     f"{n_ev} bình luận sự kiện (che tên trước khi gán); vào train sau phân xử, không vào test"))
    log.save()
    print(s.groupby("stratum").size().to_string())
    print(f"\nVòng κ {a.vong}: {len(s)} bình luận -> {dst}; file gán nhãn vong{a.vong}_nguoiA/B_{day}.xlsx")
    if n_ev:
        print(f"LƯU Ý: {n_ev} bình luận sự kiện PUBG: che tên [NGƯỜI] trong file gán nhãn trước khi gán.")


def cmd_chinh(a):
    out = Path(a.outdir)
    fr, man = load_frame(out)
    dst = out / "mau5000_dongbang.csv"
    if dst.exists() and not a.ghi_de:
        sys.exit(f"{dst} đã đóng băng. Thay đổi phải dùng --ghi-de --ghi-chu '<lý do>' (ghi vào sampling_log).")
    if a.ghi_de and not a.ghi_chu:
        sys.exit("--ghi-de bắt buộc kèm --ghi-chu nêu lý do.")
    quota = pd.read_csv(a.quota, index_col="stratum", encoding="utf-8-sig")["n"]
    log = Log(out, "chinh")
    if a.ghi_chu:
        log.add("ghi_chu", ghi_chu=a.ghi_chu)
    excl = set()
    for f in sorted(out.glob("kappa_vong*.csv")):
        ids = set(pd.read_csv(f, dtype=str, encoding="utf-8-sig").review_id)
        excl |= ids
        log.add("loai_vong_kappa", doi_tuong=f.name, n=len(ids), ghi_chu="loại khỏi pool trước khi rút mẫu chính")
    s = draw(fr, quota, excl, man["seed"], "chinh", log)
    s["id"] = [f"S-{PREFIX[p]}{i:04d}" for i, p in enumerate(s.platform, 1)]
    per_game = s.groupby("app_id").size()
    assert (per_game <= a.cap_game).all(), per_game[per_game > a.cap_game].to_dict()
    assert (s.event_id != "").sum() <= a.cap_event, "Vượt trần bình luận sự kiện"
    public_cols(s).to_csv(dst, index=False, encoding="utf-8-sig")
    s.to_parquet(out / "mau5000_noi_bo.parquet", index=False)
    short = int(quota.sum()) - len(s)
    log.add("chinh_tong", N=len(fr), quota=int(quota.sum()), n=len(s), thieu=short,
            ghi_chu=f"sha256 mau5000_dongbang.csv = {sha256(dst)}")
    log.save()
    tab = s.pivot_table(index=["platform", "sent"], columns="len_h", values="id", aggfunc="size", fill_value=0)
    print(tab.to_string())
    print(f"\nMẫu chính: {len(s)} / {int(quota.sum())} -> {dst}")
    if short > 0:
        print(f"THIẾU {short} bình luận: xem dòng 'thieu' trong sampling_log.csv, sửa quota "
              "(ví dụ chuyển phần Steam thiếu sang Google Play) rồi chạy lại với --ghi-de --ghi-chu.")


# ---------------------------------------------------------------------------
# 4) KIỂM TRA: lập lại khung, các vòng κ và mẫu chính vào thư mục tạm rồi so (không ghi gì vào --outdir)
#    Review 06 (V45, Phụ lục A.3): ngoài khung, rút lại kappa_vong* và mẫu chính theo đúng thứ tự trong
#    sampling_log.csv, so danh sách review_id; so sha256 mau5000_dongbang.csv với dòng nhật ký mới nhất.
# ---------------------------------------------------------------------------
def thu_tu_rut(out):
    """Các lần rút (kappa_vongK, chinh) theo thứ tự lần đầu xuất hiện trong sampling_log.csv, kèm cỡ vòng κ."""
    log = pd.read_csv(out / "sampling_log.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    thu_tu, co = [], {}
    for _, r in log.iterrows():
        lenh = r["lenh"]
        if (lenh == "chinh" or re.fullmatch(r"kappa_vong\d+", lenh)) and lenh not in thu_tu:
            thu_tu.append(lenh)
        m = re.match(r"(\d+) Steam \+ (\d+) Google Play", r["ghi_chu"])
        if r["buoc"] == f"{lenh}_tong" and m:
            co[lenh] = (int(m.group(1)), int(m.group(2)))
    return thu_tu, co


def sha_nhat_ky_moi_nhat(out, ten="mau5000_dongbang.csv"):
    """sha256 của file `ten` ở dòng nhật ký mới nhất có ghi 'sha256 <ten> = ...'."""
    log = pd.read_csv(out / "sampling_log.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    hs = [m.group(1) for g in log["ghi_chu"] for m in [re.search(rf"sha256 {re.escape(ten)} = ([0-9a-f]{{64}})", g)] if m]
    return hs[-1] if hs else None


def cmd_kiem_tra(a):
    import contextlib
    import io
    import shutil
    import tempfile
    out = Path(a.outdir)
    mp = out / "khung_manifest.json"
    if not mp.exists():
        sys.exit(f"Chưa có {mp}.")
    man = json.loads(mp.read_text(encoding="utf-8"))
    ok = True

    def bao(ten, dat, chi_tiet=""):
        nonlocal ok
        ok &= dat
        print(f"  [{'KHỚP' if dat else 'LỆCH'}] {ten}{(': ' + chi_tiet) if chi_tiet else ''}")

    print("Môi trường hiện tại:", moi_truong())
    if man.get("moi_truong"):
        print("Môi trường lúc lập khung:", man["moi_truong"])

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if a.dung_khung_co_san:
            print("\n1-2) Bỏ qua lập lại khung (--dung-khung-co-san): dùng khung.parquet hiện có")
            if not (out / "khung.parquet").exists():
                sys.exit(f"Chưa có {out / 'khung.parquet'}.")
            bao("khung.parquet hiện có so với khung_sha256", sha256(out / "khung.parquet") == man["khung_sha256"])
            if not ok:
                sys.exit("\nkhung.parquet khác manifest: dừng.")
            shutil.copy2(out / "khung.parquet", tmp / "khung.parquet")
            shutil.copy2(mp, tmp / "khung_manifest.json")
        else:
            print("\n1) Đầu vào so với manifest")
            for p, h in man["inputs"].items():
                if not Path(p).exists():
                    bao(p, False, "không tìm thấy file (đặt dữ liệu vào đúng đường dẫn này)")
                else:
                    bao(p, sha256(p) == h)
            if not ok:
                sys.exit("\nĐầu vào khác manifest: dừng, không lập lại khung.")
            args = argparse.Namespace(**{**man["args"], "outdir": str(tmp), "ghi_de": False, "ghi_chu": ""})
            print(f"\n2) Lập lại khung vào thư mục tạm {tmp} (vài phút: lọc ngôn ngữ + khử gần trùng)")
            cmd_khung(args)
            man2 = json.loads((tmp / "khung_manifest.json").read_text(encoding="utf-8"))
            new = pd.read_parquet(tmp / "khung.parquet")
            tang2 = pd.read_csv(tmp / "khung_theo_tang.csv", encoding="utf-8-sig")

            print("\n3) So sánh khung")
            bao("n_khung", man2["n_khung"] == man["n_khung"], f"{man2['n_khung']} / manifest {man['n_khung']}")
            bao("khung_sha256 (byte của file)", man2["khung_sha256"] == man["khung_sha256"],
                "" if man2["khung_sha256"] == man["khung_sha256"] else
                "khác byte: thường do khác phiên bản pandas/pyarrow, xem dòng nội dung bên dưới")
            if man.get("khung_noi_dung_sha256"):
                bao("khung_noi_dung_sha256", man2["khung_noi_dung_sha256"] == man["khung_noi_dung_sha256"])
            if (out / "khung.parquet").exists():
                old = pd.read_parquet(out / "khung.parquet")
                bao("nội dung khung.parquet hiện có", noi_dung_sha256(old) == noi_dung_sha256(new))
            if (out / "khung_theo_tang.csv").exists():
                tang = pd.read_csv(out / "khung_theo_tang.csv", encoding="utf-8-sig")
                bao("khung_theo_tang.csv", tang.equals(tang2))
            if man2["khung_sha256"] != man["khung_sha256"]:
                # khác byte nhưng cùng nội dung: cho các lần rút sau dùng khung lập lại với sha mới
                man_tmp = {**man, "khung_sha256": man2["khung_sha256"]}
                (tmp / "khung_manifest.json").write_text(json.dumps(man_tmp, ensure_ascii=False, indent=2,
                                                                   default=str), encoding="utf-8")

        print("\n4) Rút lại các vòng κ và mẫu chính theo thứ tự trong sampling_log.csv")
        thu_tu, co = thu_tu_rut(out)
        file_cua = {l: ("mau5000_dongbang.csv" if l == "chinh" else f"{l}.csv") for l in thu_tu}
        for lenh in thu_tu:
            goc = out / file_cua[lenh]
            if not goc.exists():
                print(f"  (bỏ qua {lenh}: không có {goc.name})")
                continue
            if lenh == "chinh":
                args = argparse.Namespace(outdir=str(tmp), quota=a.quota, ghi_de=False, ghi_chu="",
                                          cap_game=a.cap_game, cap_event=a.cap_event)
                f = cmd_chinh
            else:
                n_st, n_gp = co.get(lenh, (50, 50))
                args = argparse.Namespace(outdir=str(tmp), vong=int(lenh[len("kappa_vong"):]), n_steam=n_st,
                                          n_gp=n_gp, quota=a.quota, ghi_chu="",
                                          cap_game=a.cap_game, cap_event=a.cap_event)
                f = cmd_kappa
            with contextlib.redirect_stdout(io.StringIO()):
                f(args)
            A = pd.read_csv(goc, dtype=str, keep_default_na=False, encoding="utf-8-sig")
            B = pd.read_csv(tmp / file_cua[lenh], dtype=str, keep_default_na=False, encoding="utf-8-sig")
            cung = set(A.review_id) == set(B.review_id)
            chi_tiet = f"{len(B)} dòng / file đã commit {len(A)}"
            if not cung:
                chi_tiet += (f"; {len(set(A.review_id) - set(B.review_id))} id chỉ có trong file đã commit, "
                             f"{len(set(B.review_id) - set(A.review_id))} id chỉ có trong bản rút lại")
            bao(f"{goc.name}: tập review_id", cung, chi_tiet)
            if cung:
                bao(f"{goc.name}: cặp id - review_id",
                    dict(zip(A.id, A.review_id)) == dict(zip(B.id, B.review_id)))

    print("\n5) sha256 file mẫu chính so với dòng nhật ký mới nhất")
    p = out / "mau5000_dongbang.csv"
    h_log = sha_nhat_ky_moi_nhat(out)
    if p.exists() and h_log:
        h = sha256(p)
        bao("mau5000_dongbang.csv", h == h_log, f"file {h[:12]}… / nhật ký {h_log[:12]}…" + (
            "" if h == h_log else ". Nếu chỉ khác ký tự xuống dòng: kiểm .gitattributes (git check-attr -a)"))
    print("\nKẾT QUẢ:", "KHỚP: khung, các vòng κ và mẫu chính lập lại đúng" if ok else "CÓ LỆCH, xem các dòng [LỆCH]")
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser(description="Sơ đồ lấy mẫu gán nhãn ViGameABSA (Review 04, V27)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--outdir", default="data/sampling")
    common.add_argument("--ghi-chu", default="", help="Lý do / ghi chú, ghi vào sampling_log")
    common.add_argument("--cap-game", type=int, default=500)
    common.add_argument("--cap-event", type=int, default=200)

    k = sub.add_parser("khung", parents=[common], help="Lập khung mẫu")
    k.add_argument("--steam"); k.add_argument("--steam-n")
    k.add_argument("--gp"); k.add_argument("--gp-n")
    k.add_argument("--max-raw", type=int, default=30000, help="Mẫu thô tối đa mỗi game (Mục 6.2)")
    k.add_argument("--seed", type=int, default=42)
    k.add_argument("--jaccard", type=float, default=0.8)
    k.add_argument("--khong-khu-gan-trung", action="store_true", help="Chỉ để chạy thử nhanh")
    k.add_argument("--event-app", default="578080")
    k.add_argument("--event-id", default="PUBG_2026_09")
    k.add_argument("--event-start", default="2026-09-20")
    k.add_argument("--event-end", default="2026-10-31")
    k.add_argument("--pool-co-dinh", help="CSV review_id của pool PUBG đã che tên (giữ nguyên pool cũ)")
    k.add_argument("--ghi-de", action="store_true")

    q = sub.add_parser("kappa", parents=[common], help="Rút một vòng κ")
    q.add_argument("--vong", type=int, required=True)
    q.add_argument("--n-steam", type=int, default=50)
    q.add_argument("--n-gp", type=int, default=50)
    q.add_argument("--quota", default="configs/quota_5000.csv")

    c = sub.add_parser("chinh", parents=[common], help="Rút mẫu chính 5.000")
    c.add_argument("--quota", default="configs/quota_5000.csv")
    c.add_argument("--ghi-de", action="store_true")

    t = sub.add_parser("kiem-tra", parents=[common],
                       help="Lập lại khung, các vòng κ, mẫu chính vào thư mục tạm và so sánh (không ghi gì)")
    t.add_argument("--quota", default="configs/quota_5000.csv")
    t.add_argument("--dung-khung-co-san", action="store_true",
                   help="Bỏ bước lập lại khung (vài phút), dùng khung.parquet hiện có nếu trùng khung_sha256")

    a = ap.parse_args()
    if Path.cwd().resolve() != ROOT:
        sys.exit(f"Chạy từ thư mục gốc repo (đường dẫn mặc định và manifest dùng đường dẫn tương đối):\n  cd \"{ROOT}\"")
    for flag in ("steam", "gp"):
        if a.cmd == "khung" and bool(getattr(a, flag)) != bool(getattr(a, flag + "_n")):
            sys.exit(f"--{flag} cần đi kèm --{flag}-n (bảng N_game)")
    {"khung": cmd_khung, "kappa": cmd_kappa, "chinh": cmd_chinh, "kiem-tra": cmd_kiem_tra}[a.cmd](a)


if __name__ == "__main__":
    main()
