"""gp_to_parquet.py - Google Play: đếm N_game, cắt 6 cột theo Mục 6.2 (Review 04, 30/11/2026), lưu parquet.

Đầu vào: thư mục chứa các CSV Google Play thô (cột review_id, app_id, game, content, score,
         thumbs_up, created_at, app_version, reply_content, replied_at). Đọc cả thư mục con.
Đầu ra (trong --outdir):
    gp_6cot.parquet   review_id, app_id, content, score, created_at, app_version
    gp_N_game.csv     app_id, game, N_game (số dòng thô), n_unique_id, n_trung_id, n_rong,
                      n_score_loi, n_ngay_loi, n_co_version, file
Cách dùng:  python gp_to_parquet.py "<thư mục GooglePlay>" --outdir ket_qua

Ghi chú:
- Đọc theo khúc (--chunksize) và ghi parquet dần, nên chạy được file 500+ MB trên Colab.
- Giữ nguyên thứ tự dòng trong từng file và giữ mọi dòng (kể cả trùng ID, rỗng). Như vậy rút
  khung 30.000 dòng/game bằng df.sample(n=30000, random_state=42) trên từng game cho ra đúng mẫu
  như notebook lọc cũ (MAX_ROWS_PER_GAME = 30000, seed 42).
- review_id giữ ID gốc, không băm (Mục 6.2). Bỏ reply_content, replied_at, thumbs_up, game.
- score = số sao 1-5 (Int8). created_at giữ nguyên giờ như file thô (không gắn múi giờ).
- app_version: chuỗi, ô trống thành null.
"""
import argparse
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

COLS = ["review_id", "app_id", "content", "score", "created_at", "app_version"]
SCHEMA = pa.schema([("review_id", pa.string()), ("app_id", pa.string()), ("content", pa.string()),
                    ("score", pa.int8()), ("created_at", pa.timestamp("s")), ("app_version", pa.string())])


def convert(c):
    x = pd.DataFrame({
        "review_id": c["review_id"].str.strip(),
        "app_id": c["app_id"].str.strip(),
        "content": c["content"],
        "score": pd.to_numeric(c["score"], errors="coerce").astype("Int8"),
        "created_at": pd.to_datetime(c["created_at"], errors="coerce", format="mixed"),
        "app_version": c["app_version"].str.strip().pipe(lambda v: v.mask(v == "")),
    })
    return x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--outdir", default="ket_qua")
    ap.add_argument("--chunksize", type=int, default=200_000)
    a = ap.parse_args()
    out = Path(a.outdir); out.mkdir(parents=True, exist_ok=True)
    tmp = out / "gp_6cot.parquet.part"
    writer = pq.ParquetWriter(tmp, SCHEMA, compression="zstd")
    stats, total = [], 0
    for f in sorted(Path(a.src).rglob("*.csv")):
        head = pd.read_csv(f, nrows=0, encoding="utf-8-sig").columns
        if not {"review_id", "app_id", "content", "score", "created_at", "app_version"} <= set(head):
            print("BỎ QUA (thiếu cột):", f.name, list(head)); continue
        s = {"app_id": "", "game": "", "N_game": 0, "n_rong": 0, "n_score_loi": 0,
             "n_ngay_loi": 0, "n_co_version": 0, "file": str(f.relative_to(a.src))}
        ids = set(); n_dup = 0
        for c in pd.read_csv(f, dtype=str, keep_default_na=False, encoding="utf-8-sig",
                             chunksize=a.chunksize):
            if not len(c):
                continue
            x = convert(c)
            if not s["app_id"]:
                s["app_id"] = x["app_id"].iloc[0]
                s["game"] = c["game"].iloc[0] if "game" in c.columns else ""
            s["N_game"] += len(x)
            s["n_rong"] += int(x["content"].str.strip().eq("").sum())
            s["n_score_loi"] += int((~x["score"].isin([1, 2, 3, 4, 5])).sum())
            s["n_ngay_loi"] += int(x["created_at"].isna().sum())
            s["n_co_version"] += int(x["app_version"].notna().sum())
            for r in x["review_id"]:
                if r in ids: n_dup += 1
                else: ids.add(r)
            writer.write_table(pa.Table.from_pandas(x[COLS], schema=SCHEMA, preserve_index=False))
        s["n_unique_id"] = len(ids); s["n_trung_id"] = n_dup
        if s["N_game"] == 0:
            s["app_id"] = f.stem
        stats.append(s); total += s["N_game"]
        print(f"{s['app_id']:45s} {s['N_game']:>10,}")
    writer.close()
    tmp.replace(out / "gp_6cot.parquet")
    st = pd.DataFrame(stats)[["app_id", "game", "N_game", "n_unique_id", "n_trung_id", "n_rong",
                               "n_score_loi", "n_ngay_loi", "n_co_version", "file"]]
    st = st.sort_values("N_game", ascending=False)
    dup_app = st[st["app_id"].duplicated(keep=False)]
    if len(dup_app):
        print("CẢNH BÁO: một app nằm ở nhiều file:\n", dup_app.to_string(index=False))
    tot = st.drop(columns=["app_id", "game", "file"]).sum()
    st.loc[len(st)] = {"app_id": "TOTAL", "game": f"{len(stats)} game", **tot.to_dict(), "file": ""}
    st.to_csv(out / "gp_N_game.csv", index=False, encoding="utf-8-sig")
    print(st.drop(columns=["file"]).to_string(index=False))
    print(f"\n{total:,} dòng -> {out / 'gp_6cot.parquet'}")


if __name__ == "__main__":
    main()
