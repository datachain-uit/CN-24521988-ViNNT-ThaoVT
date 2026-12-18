"""ViGameABSA D3 - tinh do dong thuan giua 2 nguoi gan nhan.

Dung:  python kappa.py annotation_A.xlsx annotation_B.csv [--out ket_qua_kappa]
       python kappa.py --simulate            # tao 2 file gia lap 200 dong va chay thu

Cot bat buoc: id, 11 cot khia canh (trong / POS / NEG / NEU), conflict, off_topic,
start_time, end_time. Ket qua: in ra man hinh + <out>/kappa_summary.csv,
<out>/kappa_per_aspect.csv, <out>/disagreements.csv

Sua theo Review 04 (30/11/2026), Phu luc A: 11 khia canh; kappa = NaN khi khong xac dinh;
trung binh kappa chi tren khia canh co >= MIN_POS luot gan o moi nguoi; them kappa gop,
F1 giua 2 nguoi, ti le chi co GENERAL, thoi gian rong/100 binh luan.
Chi so chinh cho phat hien khia canh: kappa gop va F1 giua 2 nguoi.

Sua theo Review 06 (13/12/2026), Phu luc A.2: them CI 95% bootstrap theo binh luan
(2000 lan, seed 42) cho kappa gop va kappa trung binh. Nguong 0,70 van xet tren gia tri diem.
"""
import argparse, os, sys
import numpy as np
import pandas as pd

# 11 khia canh, dung thu tu Review 04 Muc 6.1
ASPECTS = ["GAMEPLAY", "CONTROL_UI", "GRAPHICS", "SOUND", "STORY", "LOCALIZATION",
           "PERFORMANCE", "MONETIZATION", "OPERATION", "COMMUNITY", "GENERAL"]
MIN_POS = 5   # < 5 luot gan o moi nguoi: khong tinh vao trung binh kappa
POL_MAP = {"POS": "POS", "POSITIVE": "POS", "P": "POS", "+": "POS",
           "NEG": "NEG", "NEGATIVE": "NEG", "N": "NEG", "-": "NEG",
           "NEU": "NEU", "NEUTRAL": "NEU", "0": "NEU", "U": "NEU"}


def cohen_kappa(a, b):
    """Kappa cua Cohen; NaN khi khong xac dinh (ca hai nguoi chi dung mot nhan)."""
    a, b = list(a), list(b)
    if not a:
        return float("nan")
    cats = sorted(set(a) | set(b))
    po = np.mean([x == y for x, y in zip(a, b)])
    pe = sum((a.count(c) / len(a)) * (b.count(c) / len(b)) for c in cats)
    if pe >= 1.0 - 1e-12:          # khong co bien thien: KHONG gan 1.0 (Review 04, V24)
        return float("nan")
    return (po - pe) / (1 - pe)


def pair_f1(A, B, with_polarity):
    """F1 giua hai nguoi tren tap cap (id, khia canh[, cuc tinh])."""
    def pairs(D):
        return {(i, a, D.at[i, a] if with_polarity else "")
                for a in ASPECTS for i in D.index if D.at[i, a] != ""}
    pa, pb = pairs(A), pairs(B)
    return 2 * len(pa & pb) / (len(pa) + len(pb)) if (pa or pb) else float("nan")


def net_minutes_per_100(df, max_gap_min=5):
    """Thoi gian rong tu khoang cach giua cac end_time lien tiep (bo khoang nghi)."""
    if "end_time" not in df.columns:
        return float("nan")
    e = pd.to_datetime(df["end_time"], errors="coerce").dropna().sort_values()
    gaps = e.diff().dt.total_seconds().div(60).dropna()
    gaps = gaps[(gaps > 0) & (gaps <= max_gap_min)]
    return gaps.mean() * 100 if len(gaps) else float("nan")


def general_only_rate(D):
    """Ti le binh luan dung chu de chi co GENERAL (muc tieu <= 30%, Review 04 V25)."""
    has = (D[ASPECTS] != "").sum(axis=1)
    on = D["off_topic"] == 0
    return float(((D["GENERAL"] != "") & (has == 1) & on).sum() / max(int(on.sum()), 1))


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
        raw = df[a].astype(object).fillna("").astype(str).str.strip().str.upper()
        bad = sorted(set(raw) - set(POL_MAP) - {"", "NAN"})
        if bad:
            sys.exit(f"{path}: cot {a} co gia tri la {bad}")
        df[a] = raw.map(lambda v: POL_MAP.get(v, ""))
    for c in ["conflict", "off_topic"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int).clip(0, 1)
    return df.set_index("id")


def bootstrap_ci(A, B, n_boot=2000, seed=42):
    """CI 95% bootstrap theo binh luan cho kappa gop, kappa trung binh (Review 06)."""
    rng = np.random.default_rng(seed)
    da = np.column_stack([(A[a] != "").astype(int).values for a in ASPECTS])
    db = np.column_stack([(B[a] != "").astype(int).values for a in ASPECTS])
    pooled, mean = [], []
    for _ in range(n_boot):
        i = rng.integers(0, len(da), len(da))   # lay mau lai theo binh luan
        x, y = da[i], db[i]
        pooled.append(cohen_kappa(x.ravel(), y.ravel()))
        ks = [cohen_kappa(x[:, j], y[:, j]) for j in range(len(ASPECTS))
              if x[:, j].sum() >= MIN_POS and y[:, j].sum() >= MIN_POS]
        mean.append(np.nanmean(ks) if ks else np.nan)
    out = {}
    for ten, v in [("kappa_detect_pooled", pooled),
                   ("kappa_detect_mean", mean)]:
        lo, hi = np.nanpercentile(v, [2.5, 97.5])
        out[f"{ten}_CI95_thap"], out[f"{ten}_CI95_cao"] = float(lo), float(hi)
    return out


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
    per["du_du_lieu"] = (per.n_A >= MIN_POS) & (per.n_B >= MIN_POS)
    det_a = np.concatenate([(A[a] != "").astype(int).values for a in ASPECTS])
    det_b = np.concatenate([(B[a] != "").astype(int).values for a in ASPECTS])
    summ = {
        "n_items": len(ids),
        "kappa_detect_mean (khia canh du du lieu)":
            per.loc[per.du_du_lieu, "kappa_detect"].mean(),
        "so_khia_canh_du_du_lieu": int(per.du_du_lieu.sum()),
        "kappa_detect_pooled (moi o id x khia canh)": cohen_kappa(det_a, det_b),
        "F1_giua_2_nguoi (khia canh)": pair_f1(A, B, False),
        "F1_giua_2_nguoi (khia canh + cuc tinh)": pair_f1(A, B, True),
        "kappa_polarity (gop, cap cung khia canh)": cohen_kappa(pol_a, pol_b),
        "n_cap_polarity": len(pol_a),
        "kappa_off_topic": cohen_kappa(A["off_topic"], B["off_topic"]),
        "kappa_conflict": cohen_kappa(A["conflict"], B["conflict"]),
        "conflict_rate_A": A["conflict"].mean(),
        "conflict_rate_B": B["conflict"].mean(),
        "off_topic_rate_A": A["off_topic"].mean(),
        "off_topic_rate_B": B["off_topic"].mean(),
        "chi_GENERAL_rate_A": general_only_rate(A),
        "chi_GENERAL_rate_B": general_only_rate(B),
        "phut_rong_per_100_A": net_minutes_per_100(A),
        "phut_rong_per_100_B": net_minutes_per_100(B),
    }
    summ.update(bootstrap_ci(A, B))   # Review 06, Phu luc A.2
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
    prev = dict(zip(ASPECTS, [.35, .08, .15, .06, .08, .04, .30, .25, .25, .10, .40]))
    assert len(prev) == len(ASPECTS)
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
            if not r["off_topic"] and not any(r[x] for x in ASPECTS):
                r["GENERAL"] = rng.choice(["POS", "NEG", "NEU"])  # dung chu de -> >= 1 khia canh
            r["conflict"] = int(base[i]["conflict"] if base and rng.random() > noise else rng.random() < .07)
            if r["off_topic"]:
                r["conflict"] = 0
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
