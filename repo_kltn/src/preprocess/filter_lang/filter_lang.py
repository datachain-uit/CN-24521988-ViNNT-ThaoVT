"""
filter_lang.py - Lọc review theo ngôn ngữ (Mục 6.4 đề cương).

Giữ:  tiếng Việt có dấu, tiếng Việt không dấu, trộn Việt-Anh.
Bỏ:   tiếng Anh thuần, ngôn ngữ khác, và dòng không có chữ (".", emoji, ...).

Cách dùng:
    python filter_lang.py steam_schema.csv
    python filter_lang.py gplay_schema.csv --outdir ket_qua --seed 42 --sample 200
    python filter_lang.py "Data Crawl/steam" --name steam45     (cả thư mục CSV)
    python filter_lang.py a.csv b.csv c.csv --name gop            (nhiều file)

Đầu vào: CSV theo schema chung
    source, game, appid, item_id, text, rating, date, crawl_time, playtime
hoặc CSV Steam thô từ steam_scraper.py (cột review, voted_up, recommendation_id, ...):
script tự đổi tên cột sang schema chung. File rỗng và file đầu ra của chính script bị bỏ qua.

Đầu ra (cạnh file đầu vào, hoặc trong --outdir), với <ten> = tên file gốc:
    <ten>_labeled.csv       tất cả dòng + cột lang_label, keep, vi_tokens, en_tokens
    <ten>_vi.csv            chỉ các dòng được giữ (dùng cho bước tiếp theo)
    <ten>_lang_summary.csv  số dòng trước/sau lọc theo source/game (Phụ lục C)
    <ten>_sample200.csv     200 dòng ngẫu nhiên (seed cố định) để 2 thành viên kiểm tay

File đầu vào KHÔNG bị ghi đè.
"""

import argparse
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd

# In tiếng Việt ra cửa sổ cmd của Windows không bị lỗi font/encoding
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

try:
    from langdetect import DetectorFactory, detect_langs
    from langdetect.lang_detect_exception import LangDetectException

    DetectorFactory.seed = 0  # để kết quả langdetect lặp lại được
    HAS_LANGDETECT = True
except ImportError:  # vẫn chạy được, chỉ dựa vào luật
    HAS_LANGDETECT = False

# ---------------------------------------------------------------------------
# 1. Ký tự có dấu tiếng Việt
# ---------------------------------------------------------------------------
# Các chữ CHỈ tiếng Việt mới có (đ, ă, ơ, ư, dấu nặng/hỏi/ngã, ...).
VI_UNIQUE = set(
    "đăơư"
    "ạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹĩũ"
)
# Các chữ có dấu dùng chung với tiếng Pháp/Tây Ban Nha/Bồ Đào Nha...
VI_SHARED = set("áàãâéèêíìóòõôúùý")

# ---------------------------------------------------------------------------
# 2. Từ điển tiếng Việt KHÔNG dấu (các âm tiết hay gặp trong review game).
#    Cố ý bỏ các từ trùng tiếng Anh phổ biến (the, do, an, con, me, to, no...).
# ---------------------------------------------------------------------------
VI_NO_DIACRITIC = set("""
hay qua rat vui choi dep xau chan te do hoa nhung nhg ma toi minh tui bi loi khong ko kh k
dc duoc dk ok oki nha nhe nhen nhi oi ui roi r chua van vua cung cx cg mot hai ba
vl vcl vc vkl vai cl dm dmm dit lon cut deo deck dek dell
nen la cai nhu ban trc truoc sau muot lag giat ra vao vo cho cu mai thoi gian ton tien
dai ngan kha hoi nhieu lam lun luon thi vi neu khi nao gi j sao
nguoi ae anh em chi bro mn moi mng hong hok hem
tot de kho kho dang dau mat het hoan hao tuyet voi tam on duoc bth binh thuong
nap tien phi tra mua ban sever may tinh dien thoai mang yeu manh nhanh cham
cay nhan vat nv skin ky nang chieu danh dau tran thang thua
game thu nha phat trien cap nhat ban moi tieng viet
cac ngon thich xinh lz loz sml vay ngu dien co du chien thuat kg y
""".split())
# 'game', 'ok', 'lag', 'skin', 'sever' vẫn nằm trong danh sách trên nhưng thực ra là
# từ mượn trung tính: xem NEUTRAL bên dưới (không tính là Anh, cũng không tính là Việt).

# Từ mượn dùng chung trong cả review Việt lẫn Anh -> trung tính.
NEUTRAL = set("""
game games ok oke okay oki lag skin skins server sever map maps boss update ping fps pc
gg wp lol wtf gacha banner event char skill skills buff nerf meta pvp pve rank top
mod bug bugs fix cmt like dlc
""".split())

# ---------------------------------------------------------------------------
# 3. Từ điển tiếng Anh nhỏ (từ phổ biến + từ hay gặp trong review game).
#    Dùng để nhận ra câu trộn Việt-Anh và câu Anh ngắn (langdetect kém với câu ngắn).
# ---------------------------------------------------------------------------
EN_WORDS = set("""
the a an and or but is are was were be been am i you he she it we they my your his her
its our their this that these those of in on at to for with from by as not no yes so
very too much many more most good great nice best better bad worse worst fun funny
cool love like hate play played playing player players graphics graphic gameplay story
amazing awesome beautiful cute fantastic excellent perfect peak trash garbage shit fuck
fucking boring hard easy difficult can can't cannot don't doesn't didn't won't isn't
it's i'm i've do does did have has had get got make made want need please pls plz
recommend recommended worth money time hours friends friend fight fighting combat
character characters design animation content launcher loading screen sound music
servers crash crashes crashing error banned ban cheat cheater cheaters hacker hackers
update updates price free pay new old still just only even really always never ever
again well lot lots all some any every one two first last after before when what why
how who which there here then than now out up down over about into because if
masterpiece banger goat ez noob op broken mid enjoy enjoyed thanks thank wow yeah
dumb stupid sexy entertaining journey hope wish team match matches win lose lost
""".split())

LETTER_RE = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.UNICODE)  # từ = chuỗi chữ cái
NON_LATIN_RE = re.compile(
    r"[Ѐ-ӿ؀-ۿ฀-๿぀-ヿ㐀-鿿가-힯]"
)  # Cyrillic, Ả Rập, Thái, Nhật, Hán, Hàn


def squeeze(word: str):
    """Rút gọn chữ kéo dài: 'goooood' -> {'good', 'god'}, 'hayyyy' -> {'hayy', 'hay'}."""
    two = re.sub(r"(.)\1{2,}", r"\1\1", word)
    one = re.sub(r"(.)\1+", r"\1", word)
    return {word, two, one}


def in_set(word: str, vocab: set) -> bool:
    return any(w in vocab for w in squeeze(word))


def langdetect_top(text: str):
    """Trả về (mã ngôn ngữ, xác suất) của langdetect, hoặc (None, 0)."""
    if not HAS_LANGDETECT:
        return None, 0.0
    try:
        best = detect_langs(text)[0]
        return best.lang, best.prob
    except LangDetectException:
        return None, 0.0


def classify(text) -> dict:
    """Gán nhãn: vi_diacritic / vi_no_diacritic / mixed / en / other."""
    text = unicodedata.normalize("NFC", str(text) if pd.notna(text) else "")
    tokens = [t.lower() for t in LETTER_RE.findall(text)]
    if not tokens:
        return {"lang_label": "other", "vi_tokens": 0, "en_tokens": 0, "reason": "no_letters"}

    vi_dia = vi_nd = en = 0
    shared_accent = 0
    for t in tokens:
        chars = set(t)
        if chars & VI_UNIQUE:
            vi_dia += 1
        elif chars & VI_SHARED:
            shared_accent += 1  # có thể là Việt hoặc Pháp/TBN: để langdetect quyết
        elif in_set(t, NEUTRAL):
            continue
        elif in_set(t, VI_NO_DIACRITIC) and in_set(t, EN_WORDS):
            continue  # trùng cả hai từ điển (vd 'may', 'to') -> mơ hồ, bỏ qua
        elif in_set(t, VI_NO_DIACRITIC):
            vi_nd += 1
        elif in_set(t, EN_WORDS):
            en += 1

    lang, prob = langdetect_top(text) if len(tokens) >= 3 else (None, 0.0)

    # Dấu dùng chung (á, à, ê, ô...) chỉ tính là Việt nếu langdetect đồng ý
    # hoặc câu đã có tín hiệu Việt khác.
    # Dữ liệu là review gắn nhãn 'vietnamese' nên câu ngắn có dấu chung ('game rác',
    # 'Khá') gần như luôn là tiếng Việt; chỉ loại khi langdetect chắc là ngôn ngữ khác.
    if shared_accent and (vi_dia or vi_nd or not (lang in ROMANCE and prob >= 0.9)):
        vi_dia += shared_accent

    vi = vi_dia + vi_nd
    n = len(tokens)

    if vi == 0:
        if lang == "vi":  # langdetect nhận ra tiếng Việt mà từ điển bỏ sót
            label = "vi_diacritic" if shared_accent else "vi_no_diacritic"
            return {"lang_label": label, "vi_tokens": n, "en_tokens": en, "reason": "langdetect_vi"}
        if NON_LATIN_RE.search(text):
            return {"lang_label": "other", "vi_tokens": 0, "en_tokens": en, "reason": "non_latin"}
        if en > 0 or lang == "en":
            return {"lang_label": "en", "vi_tokens": 0, "en_tokens": en, "reason": "en_words/langdetect"}
        return {"lang_label": "other", "vi_tokens": 0, "en_tokens": en,
                "reason": f"langdetect_{lang}" if lang else "unknown_words"}

    # Có tín hiệu Việt. Chống báo nhầm: câu Anh dài chỉ trùng 1-2 từ trong từ điển
    # không dấu (vd 'ma', 'ban') thì vẫn coi là Anh.
    if vi_dia == 0 and ((vi / n < 0.25 and lang == "en" and en >= 3) or (vi == 1 and en >= 3)):
        return {"lang_label": "en", "vi_tokens": vi, "en_tokens": en, "reason": "few_vi_words_en"}
    # Câu không dấu mà langdetect chắc chắn là ngôn ngữ khác (Tây Ban Nha, Pháp...)
    if vi_dia == 0 and lang not in (None, "vi", "en") and prob >= 0.9 and vi / n < 0.3:
        return {"lang_label": "other", "vi_tokens": vi, "en_tokens": en, "reason": f"langdetect_{lang}"}

    if en > 0:
        label = "mixed"
    elif vi_dia > 0:
        label = "vi_diacritic"
    else:
        label = "vi_no_diacritic"
    return {"lang_label": label, "vi_tokens": vi, "en_tokens": en, "reason": "rules"}


ROMANCE = {"fr", "es", "pt", "it", "ca", "ro"}  # các thứ tiếng cũng dùng á, à, ê, ô...

KEEP_LABELS = {"vi_diacritic", "vi_no_diacritic", "mixed"}


OUTPUT_SUFFIXES = ("_labeled", "_vi", "_lang_summary")
RAW_STEAM_MAP = {"review": "text", "recommendation_id": "item_id"}


def collect_files(inputs):
    files = []
    for x in inputs:
        x = Path(x)
        if x.is_dir():
            files += sorted(x.glob("*.csv"))
        elif x.is_file():
            files.append(x)
        else:
            print(f"Bỏ qua (không tồn tại): {x}")
    # bỏ file đầu ra của chính script để chạy lại không bị đếm trùng
    return [f for f in files
            if not f.stem.endswith(OUTPUT_SUFFIXES) and "_sample" not in f.stem]


def load_csv(path):
    """Đọc 1 CSV; nếu là CSV Steam thô thì đổi sang schema chung."""
    try:
        df = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    except pd.errors.EmptyDataError:
        print(f"Bỏ qua (rỗng): {path.name}")
        return None
    if "text" not in df.columns and "review" in df.columns:
        df = df.rename(columns=RAW_STEAM_MAP)
        if "voted_up" in df.columns:
            df["rating"] = df["voted_up"].str.upper().eq("TRUE").astype(int)
        df["source"] = df.get("source", "steam")
        if "date" not in df.columns:
            if "timestamp_created" in df.columns:
                ts = pd.to_numeric(df["timestamp_created"], errors="coerce")
                df["date"] = pd.to_datetime(ts, unit="s", utc=True).dt.strftime("%Y-%m-%dT%H:%M:%S")
            elif "created_date" in df.columns:
                df["date"] = df["created_date"]
        if "playtime" not in df.columns and "playtime_at_review_min" in df.columns:
            df["playtime"] = df["playtime_at_review_min"]
    if "source" not in df.columns:
        df["source"] = "unknown"
    if "game" not in df.columns:
        df["game"] = path.stem
    if "text" not in df.columns:
        print(f"Bỏ qua (không có cột text/review): {path.name}")
        return None
    return df


def main():
    ap = argparse.ArgumentParser(description="Lọc review tiếng Việt / trộn Việt-Anh.")
    ap.add_argument("inputs", nargs="+", help="File CSV hoặc thư mục chứa CSV")
    ap.add_argument("--outdir", default=None, help="Thư mục ghi kết quả (mặc định: cạnh file/thư mục đầu vào)")
    ap.add_argument("--name", default=None, help="Tiền tố tên file đầu ra (mặc định: tên file/thư mục)")
    ap.add_argument("--seed", type=int, default=42, help="Seed cho mẫu kiểm tay")
    ap.add_argument("--sample", type=int, default=200, help="Số dòng mẫu kiểm tay")
    args = ap.parse_args()

    files = collect_files(args.inputs)
    if not files:
        sys.exit("Không tìm thấy file CSV nào.")
    first = Path(args.inputs[0])
    outdir = Path(args.outdir) if args.outdir else (first if first.is_dir() else first.parent)
    outdir.mkdir(parents=True, exist_ok=True)
    stem = args.name or (first.name if first.is_dir() else first.stem)

    frames = [f for f in (load_csv(p) for p in files) if f is not None and len(f)]
    if not frames:
        sys.exit("Các file đều rỗng hoặc sai định dạng.")
    df = pd.concat(frames, ignore_index=True)
    print(f"Đọc {len(frames)} file, {len(df)} dòng.")
    src_set = {Path(p).resolve() for p in files}
    if not HAS_LANGDETECT:
        print("Cảnh báo: chưa cài langdetect (pip install langdetect), chỉ dùng luật.")

    labels = df["text"].apply(classify).apply(pd.Series)
    df = pd.concat([df, labels], axis=1)

    # Bước 1 (Mục 6.4 - ngôn ngữ)
    df["lang_ok"] = df["lang_label"].isin(KEEP_LABELS)
    # Bước 2 (Mục 6.4 - độ dài): >= 3 từ, đếm như Phụ lục B (tách theo khoảng trắng)
    text = df["text"].fillna("").astype(str)
    df["n_words"] = text.str.split().str.len()
    df["len_ok"] = df["n_words"] >= 3
    # Bước 3 (Mục 6.4 - khử trùng chính xác): so sau khi viết thường + gộp khoảng trắng,
    # chỉ xét trong các dòng đã qua bước 1-2, giữ lần xuất hiện đầu.
    # (Khử gần trùng MinHash là bước riêng, chưa làm ở script này.)
    norm = text.str.lower().str.split().str.join(" ")
    passed = df["lang_ok"] & df["len_ok"]
    df["dup_exact"] = False
    df.loc[passed, "dup_exact"] = norm[passed].duplicated()
    df["keep"] = passed & ~df["dup_exact"]

    out_labeled = outdir / f"{stem}_labeled.csv"
    out_kept = outdir / f"{stem}_vi.csv"
    out_summary = outdir / f"{stem}_lang_summary.csv"
    out_sample = outdir / f"{stem}_sample{args.sample}.csv"
    for p in (out_labeled, out_kept, out_summary, out_sample):
        if p.resolve() in src_set:
            sys.exit("Đường dẫn đầu ra trùng file đầu vào, dừng để không ghi đè.")

    # utf-8-sig để Excel mở đúng tiếng Việt
    df.to_csv(out_labeled, index=False, encoding="utf-8-sig")
    df[df["keep"]].drop(columns=["lang_ok", "len_ok", "dup_exact", "keep", "reason"]).to_csv(
        out_kept, index=False, encoding="utf-8-sig")

    # Bảng thống kê cho Phụ lục C: số thô -> nhãn ngôn ngữ -> sau từng bước lọc
    order = ["vi_diacritic", "vi_no_diacritic", "mixed", "en", "other"]
    keys = [df["source"], df["game"]]
    counts = pd.crosstab(keys, df["lang_label"]).reindex(columns=order, fill_value=0)
    counts.insert(0, "before", counts.sum(axis=1))
    g = df.groupby(["source", "game"])
    counts["after_lang"] = g["lang_ok"].sum()
    counts["after_len3"] = g.apply(lambda x: (x["lang_ok"] & x["len_ok"]).sum(), include_groups=False)
    counts["after_dedup"] = g["keep"].sum()
    counts["usable_pct"] = (100 * counts["after_dedup"] / counts["before"]).round(1)
    total = counts.drop(columns="usable_pct").sum().to_frame().T.astype(int)
    total.index = pd.MultiIndex.from_tuples([("TOTAL", "")], names=counts.index.names)
    total["usable_pct"] = round(100 * total["after_dedup"].iloc[0] / total["before"].iloc[0], 1)
    summary = pd.concat([counts, total]).reset_index()
    summary.to_csv(out_summary, index=False, encoding="utf-8-sig")

    # Mẫu kiểm tay: lấy từ TẤT CẢ dòng (cả giữ lẫn bỏ) để đo cả 2 loại lỗi
    n = min(args.sample, len(df))
    sample = df.sample(n=n, random_state=args.seed)[
        ["source", "game", "item_id", "text", "lang_label", "lang_ok"]
    ].copy()
    sample["label_member1"] = ""
    sample["label_member2"] = ""
    sample["note"] = ""
    sample.to_csv(out_sample, index=False, encoding="utf-8-sig")

    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(summary.to_string(index=False))
    print(f"\nGiữ {int(df['keep'].sum())}/{len(df)} dòng.")
    print("Đã ghi:", out_labeled.name, out_kept.name, out_summary.name, out_sample.name, sep="\n  ")


if __name__ == "__main__":
    main()
