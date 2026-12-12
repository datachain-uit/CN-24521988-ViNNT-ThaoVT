"""steam_to_parquet.py - Steam: đếm N_game, cắt 6 cột theo Mục 6.2 (Review 04, 30/11/2026), lưu parquet.

Đầu vào: thư mục chứa các CSV Steam thô do steam_scraper.py tạo (đọc cả thư mục con).
Đầu ra (trong --outdir):
    steam_6cot.parquet   review_id, app_id, content, score, created_at, app_version
    steam_N_game.csv     app_id, game, N_game (số dòng thô), n_unique_id, n_trung_id, n_rong, file
Cách dùng:  python steam_to_parquet.py "<thư mục steam>" --outdir ket_qua

Quy ước cột (Steam không có sẵn đủ 6 cột như Google Play):
    review_id   = recommendation_id (ID gốc, không băm - Mục 6.2)
    app_id      = appid (chuỗi, để ghép được với package id của Google Play)
    content     = review
    score       = voted_up: 1 = khuyến nghị, 0 = không khuyến nghị (Int8)
    created_at  = timestamp_created đổi sang datetime UTC
    app_version = để trống (API Steam không trả phiên bản game)
Không giữ tên người dùng, SteamID, ảnh đại diện (scraper vốn không lưu).
"""
import argparse
from pathlib import Path
import pandas as pd

COLS = ["review_id", "app_id", "content", "score", "created_at", "app_version"]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--outdir", default="ket_qua")
    a = ap.parse_args()
    out = Path(a.outdir); out.mkdir(parents=True, exist_ok=True)
    parts, stats = [], []
    for f in sorted(Path(a.src).rglob("*.csv")):
        d = pd.read_csv(f, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        if "recommendation_id" not in d.columns:
            print("BỎ QUA (không phải CSV Steam thô):", f.name); continue
        ts = pd.to_numeric(d["timestamp_created"], errors="coerce")
        x = pd.DataFrame({
            "review_id": d["recommendation_id"].str.strip(),
            "app_id": d["appid"].str.strip(),
            "content": d["review"],
            "score": d["voted_up"].str.strip().str.upper().map({"TRUE": 1, "FALSE": 0}).astype("Int8"),
            "created_at": pd.to_datetime(ts, unit="s", utc=True),
            "app_version": pd.Series([None] * len(d), dtype="string"),
        })
        stats.append({"app_id": x["app_id"].iloc[0] if len(x) else "",
                      "game": d["game"].iloc[0] if len(d) else f.stem,
                      "N_game": len(d),
                      "n_unique_id": x["review_id"].nunique(),
                      "n_trung_id": len(d) - x["review_id"].nunique(),
                      "n_rong": int(x["content"].str.strip().eq("").sum()),
                      "n_score_loi": int(x["score"].isna().sum()),
                      "n_ngay_loi": int(x["created_at"].isna().sum()),
                      "file": str(f.relative_to(a.src))})  # đường dẫn file gốc
        parts.append(x)
    df = pd.concat(parts, ignore_index=True)[COLS]
    for c in ["review_id", "app_id", "content"]:
        df[c] = df[c].astype("string")
    st = pd.DataFrame(stats).sort_values("N_game", ascending=False)
    assert st["app_id"].is_unique, "Một game nằm ở 2 file: " + str(st[st.app_id.duplicated(keep=False)])
    df.to_parquet(out / "steam_6cot.parquet", index=False, compression="zstd")
    tot = st.drop(columns=["app_id", "game", "file"]).sum()
    st.loc[len(st)] = {"app_id": "TOTAL", "game": f"{len(stats)} game", **tot.to_dict(), "file": ""}
    st.to_csv(out / "steam_N_game.csv", index=False, encoding="utf-8-sig")
    print(st.to_string(index=False))
    print(f"\n{len(df):,} dòng -> {out/'steam_6cot.parquet'}")

if __name__ == "__main__":
    main()
