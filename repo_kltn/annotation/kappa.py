"""ViGameABSA D3 - tinh do dong thuan giua 2 nguoi gan nhan.

Dung:  python kappa.py annotation_A.xlsx annotation_B.csv [--out ket_qua_kappa]
       python kappa.py --simulate            # tao 2 file gia lap 200 dong va chay thu

Cot bat buoc: id, 10 cot khia canh (trong / POS / NEG / NEU), conflict, off_topic,
start_time, end_time. Ket qua: in ra man hinh + <out>/kappa_summary.csv,
<out>/kappa_per_aspect.csv, <out>/disagreements.csv
"""
import argparse, os, sys
import numpy as np
import pandas as pd

ASPECTS = ["GAMEPLAY", "GRAPHICS", "SOUND", "STORY", "CONTROL_UI",
           "PERFORMANCE", "MONETIZATION", "OPERATION", "COMMUNITY", "GENERAL"]
POL_MAP = {"POS": "POS", "POSITIVE": "POS", "P": "POS", "+": "POS",
           "NEG": "NEG", "NEGATIVE": "NEG", "N": "NEG", "-": "NEG",
           "NEU": "NEU", "NEUTRAL": "NEU", "0": "NEU", "U": "NEU"}


def cohen_kappa(a, b):
    a, b = list(a), list(b)
    if not a:
        return float("nan")
    cats = sorted(set(a) | set(b))
    po = np.mean([x == y for x, y in zip(a, b)])
    pe = sum((a.count(c) / len(a)) * (b.count(c) / len(b)) for c in cats)
    if pe >= 1.0:  # ca hai deu chi dung 1 nhan duy nhat
        return 1.0 if po == 1.0 else 0.0
    return (po - pe) / (1 - pe)


def load(path):
    if path.lower().endswith((".xlsx", ".xls")):
        sheets = pd.read_excel(path, sheet_name=None)  # bo qua sheet Huong_dan / nguon
        df = next((d for d in sheets.values() if "id" in map(str, d.columns) and "GAMEPLAY" in map(str, d.columns)), None)
        if df is None:
            sys.exit(f"{path}: khong tim thay sheet co cot id + GAMEPLAY")
    else:
        df = pd.read_csv(path)
    df.columns = [str(c).strip() for c in df.columns]
    miss = [c for c in ["id", *ASPECTS, "conflict", "off_topic"] if c not in df.columns]
    if miss:
        sys.exit(f"{path}: thieu cot {miss}")
    for a in ASPECTS:
        raw = df[a].fillna("").astype(str).str.strip().str.upper()
        bad = sorted(set(raw) - set(POL_MAP) - {"", "NAN"})
        if bad:
            sys.exit(f"{path}: cot {a} co gia tri la {bad}")
        df[a] = raw.map(lambda v: POL_MAP.get(v, ""))
    for c in ["conflict", "off_topic"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int).clip(0, 1)
    return df.set_index("id")


def minutes_per_100(df):
    if not {"start_time", "end_time"} <= set(df.columns):
        return float("nan"), float("nan")
    s = pd.to_datetime(df["start_time"], errors="coerce")
    e = pd.to_datetime(df["end_time"], errors="coerce")
    dur = (e - s).dt.total_seconds() / 60
    dur = dur[(dur >= 0) & dur.notna()]
    per_row = dur.sum() / len(dur) * 100 if len(dur) else float("nan")
    wall = (e.max() - s.min()).total_seconds() / 60 / len(df) * 100 if s.notna().any() else float("nan")
    return per_row, wall


def run(fa, fb, out):
    A, B = load(fa), load(fb)
    ids = A.index.intersection(B.index)
    if len(ids) < max(len(A), len(B)):
        print(f"[canh bao] chi {len(ids)} id chung (A={len(A)}, B={len(B)})")
    A, B = A.loc[ids], B.loc[ids]
    rows, pol_a, pol_b, dis = [], [], [], []
    for asp in ASPECTS:
        pa, pb = (A[asp] != ""), (B[asp] != "")
        both = pa & pb
        k_det = cohen_kappa(pa.astype(int), pb.astype(int))
        k_pol = cohen_kappa(A.loc[both, asp], B.loc[both, asp]) if both.sum() else float("nan")
        k_4 = cohen_kappa(A[asp].replace("", "NONE"), B[asp].replace("", "NONE"))
        rows.append(dict(aspect=asp, n_A=int(pa.sum()), n_B=int(pb.sum()), n_both=int(both.sum()),
                         kappa_detect=k_det, kappa_polarity=k_pol, kappa_4class=k_4))
        pol_a += list(A.loc[both, asp]); pol_b += list(B.loc[both, asp])
        for i in ids[(A[asp] != B[asp]).values]:
            dis.append(dict(id=i, aspect=asp, A=A.at[i, asp], B=B.at[i, asp]))
    per = pd.DataFrame(rows)
    mA, wA = minutes_per_100(A); mB, wB = minutes_per_100(B)
    summ = {
        "n_items": len(ids),
        "kappa_detect_mean (10 khia canh)": per["kappa_detect"].mean(),
        "kappa_polarity (gop, cap cung khia canh)": cohen_kappa(pol_a, pol_b),
        "n_cap_polarity": len(pol_a),
        "kappa_off_topic": cohen_kappa(A["off_topic"], B["off_topic"]),
        "kappa_conflict": cohen_kappa(A["conflict"], B["conflict"]),
        "conflict_rate_A": A["conflict"].mean(), "conflict_rate_B": B["conflict"].mean(),
        "off_topic_rate_A": A["off_topic"].mean(), "off_topic_rate_B": B["off_topic"].mean(),
        "phut_per_100_A (tong tung dong)": mA, "phut_per_100_B (tong tung dong)": mB,
        "phut_per_100_A (dau-cuoi phien)": wA, "phut_per_100_B (dau-cuoi phien)": wB,
    }
    for c in ["off_topic", "conflict"]:
        for i in ids[(A[c] != B[c]).values]:
            dis.append(dict(id=i, aspect=c, A=A.at[i, c], B=B.at[i, c]))
    os.makedirs(out, exist_ok=True)
    per.round(4).to_csv(f"{out}/kappa_per_aspect.csv", index=False, encoding="utf-8-sig")
    pd.Series(summ).round(4).to_csv(f"{out}/kappa_summary.csv", header=["value"], encoding="utf-8-sig")
    d = pd.DataFrame(dis)
    if len(d) and "text" in A.columns:
        d["text"] = d["id"].map(A["text"])
    d.to_csv(f"{out}/disagreements.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 140)
    print(per.round(3).to_string(index=False)); print()
    for k, v in summ.items():
        print(f"{k:45s} {v:.3f}" if isinstance(v, float) else f"{k:45s} {v}")
    print(f"\nDa ghi ket qua vao {out}/")


def simulate(folder, n=200, seed=0):
    """Nhan gia lap: B = A co nhieu ~15%. Chi de kiem tra code, KHONG phai ket qua."""
    rng = np.random.default_rng(seed)
    prev = dict(zip(ASPECTS, [.35, .15, .06, .08, .08, .30, .25, .25, .10, .40]))
    t0 = pd.Timestamp("2026-11-28 08:00:00")
    def make(base=None, noise=0.0, speed=1.0):
        recs, t = [], t0
        for i in range(n):
            r = {"id": f"S{i:03d}", "platform": "steam" if i % 4 == 0 else "googleplay",
                 "text": f"binh luan gia lap {i}"}
            for a in ASPECTS:
                v = (base[i][a] if base else
                     (rng.choice(["POS", "NEG", "NEU"], p=[.4, .45, .15]) if rng.random() < prev[a] else ""))
                if base and rng.random() < noise:
                    v = rng.choice(["", "POS", "NEG", "NEU"])
                r[a] = v
            r["off_topic"] = int(base[i]["off_topic"] if base and rng.random() > noise else rng.random() < .08)
            if r["off_topic"]:
                for a in ASPECTS: r[a] = ""
            r["conflict"] = int(base[i]["conflict"] if base and rng.random() > noise else rng.random() < .07)
            dur = pd.Timedelta(seconds=float(rng.gamma(4, 9) * speed))
            r["start_time"], r["end_time"] = t, t + dur
            t = t + dur + pd.Timedelta(seconds=float(rng.integers(2, 10)))
            r["note"] = ""
            recs.append(r)
        return recs
    a = make(); b = make(base=a, noise=0.15, speed=1.3)
    os.makedirs(folder, exist_ok=True)
    pa, pb = f"{folder}/sim_annotator_A.xlsx", f"{folder}/sim_annotator_B.csv"
    pd.DataFrame(a).to_excel(pa, index=False)
    pd.DataFrame(b).to_csv(pb, index=False, encoding="utf-8-sig")
    return pa, pb


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("file_a", nargs="?"); ap.add_argument("file_b", nargs="?")
    ap.add_argument("--out", default="ket_qua_kappa")
    ap.add_argument("--simulate", action="store_true")
    g = ap.parse_args()
    if g.simulate:
        fa, fb = simulate("sim")
        run(fa, fb, g.out)
    elif g.file_a and g.file_b:
        run(g.file_a, g.file_b, g.out)
    else:
        ap.print_help()
