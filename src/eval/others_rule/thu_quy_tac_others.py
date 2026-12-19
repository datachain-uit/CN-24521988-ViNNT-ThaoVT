# -*- coding: utf-8 -*-
"""Thu quy tac OTHERS tren tap dev UIT-ViSFD (Review 04 V29e, Review 05-06: D4).

Quy tac (Review 04, De xuat sua): "gan OTHERS khi khong co khia canh nao vuot nguong".
Moi bien the va nguong deu chon tren DEV. Test chi dung mot lan de xac nhan,
voi bien the + nguong da chot tren dev.

Dau vao:
  --visfd   thu muc chua Train.csv, Dev.csv, Test.csv (giai nen UIT-ViSFD.zip, commit 4b11ec2)
  --prob    thu muc chua seed7_lr5e-05_ep10_{dev,test}_prob.npy va .json
  --out     thu muc ghi ket qua (csv + json)

Chay:  python thu_quy_tac_others.py --visfd visfd --prob k1/results_seed7 --out k1/others_rule/ket_qua
"""
import argparse, json, os, re
import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

ap = argparse.ArgumentParser()
ap.add_argument("--visfd", required=True)
ap.add_argument("--prob", required=True)
ap.add_argument("--tag", default="seed7_lr5e-05_ep10")
ap.add_argument("--out", required=True)
ap.add_argument("--n_boot", type=int, default=1000)
args = ap.parse_args()
os.makedirs(args.out, exist_ok=True)

# ---- 1. Nhan: y het notebook K1 v3 (cell 7) de thu tu 31 cot khop prob.npy ----
TAG = re.compile(r"\{([^{}#]+)(?:#([^{}#]+))?\}")
def parse(s):
    return [a.strip() if not p else f"{a.strip()}#{p.strip()}" for a, p in TAG.findall(str(s))]
tr = pd.read_csv(f"{args.visfd}/Train.csv"); dv = pd.read_csv(f"{args.visfd}/Dev.csv"); te = pd.read_csv(f"{args.visfd}/Test.csv")
assert (len(tr), len(dv), len(te)) == (7786, 1112, 2224)
labels = sorted({l for s in tr.label for l in parse(s)})
assert len(labels) == 31
L = {l: i for i, l in enumerate(labels)}
ASPECTS = sorted({l.split("#")[0] for l in labels if l != "OTHERS"})
POLS = ["Negative", "Neutral", "Positive"]
ASP11 = ASPECTS + ["OTHERS"]
J_OTH = L["OTHERS"]
NON_OTH = [j for j in range(31) if j != J_OTH]
def enc(s):
    v = np.zeros(31, dtype=int)
    for l in parse(s): v[L[l]] = 1
    return v
Ydv = np.stack([enc(s) for s in dv.label]); Yte = np.stack([enc(s) for s in te.label])

Pdv = np.load(f"{args.prob}/{args.tag}_dev_prob.npy"); Pte = np.load(f"{args.prob}/{args.tag}_test_prob.npy")
assert Pdv.shape == Ydv.shape and Pte.shape == Yte.shape
ref = json.load(open(f"{args.prob}/{args.tag}.json"))

# ---- 2. Chi so: y het full_metrics cua notebook ----
def collapse(Y):
    M = np.zeros((len(Y), len(ASP11)), dtype=int)
    for j, l in enumerate(labels): M[:, ASP11.index(l.split("#")[0])] |= Y[:, j]
    return M
def metrics(yt, yp):
    At, Ap = collapse(yt), collapse(yp)
    sent = [f1_score(yt[:, [L[f"{a}#{p}"] for p in POLS]], yp[:, [L[f"{a}#{p}"] for p in POLS]],
                     average="micro", zero_division=0) for a in ASPECTS]
    return {
        "pair_micro_f1": f1_score(yt, yp, average="micro", zero_division=0),
        "pair_macro_f1": f1_score(yt, yp, average="macro", zero_division=0),
        "aspect_micro_f1": f1_score(At, Ap, average="micro", zero_division=0),
        "aspect_macro_f1": f1_score(At, Ap, average="macro", zero_division=0),
        "sentiment_macro_f1_c5": float(np.mean(sent)),
        "OTHERS_f1": f1_score(yt[:, J_OTH], yp[:, J_OTH], zero_division=0),
        "OTHERS_P": float((yt[:, J_OTH] & yp[:, J_OTH]).sum() / max(yp[:, J_OTH].sum(), 1)),
        "OTHERS_R": float((yt[:, J_OTH] & yp[:, J_OTH]).sum() / max(yt[:, J_OTH].sum(), 1)),
        "n_du_doan_OTHERS": int(yp[:, J_OTH].sum()),
        "n_cau_rong": int((yp.sum(1) == 0).sum()),
    }

# Kiem tra tai lap: dev @0,5 phai khop JSON
chk = metrics(Ydv, (Pdv > 0.5).astype(int))
for k in ["pair_micro_f1", "pair_macro_f1", "aspect_micro_f1", "aspect_macro_f1", "sentiment_macro_f1_c5"]:
    assert abs(chk[k] - ref[f"dev_{k}"]) < 1e-4, (k, chk[k], ref[f"dev_{k}"])
chk_t = metrics(Yte, (Pte > ref["dev_threshold"]).astype(int))
for k in ["pair_micro_f1", "aspect_macro_f1"]:
    assert abs(chk_t[k] - ref[f"test_{k}@dev_thr"]) < 1e-4, (k, chk_t[k])
print("Tai lap khop JSON: dev @0,5 va test @nguong dev", ref["dev_threshold"])

# ---- 3. Cac bien the quy tac ----
# B0  : goc (OTHERS theo nguong nhu moi nhan khac)
# R1  : B0 + gan OTHERS cho cau khong co khia canh nao (10 khia canh) vuot nguong   [quy tac Review 04]
# R2  : OTHERS CHI do quy tac: OTHERS = 1 khi va chi khi khong co khia canh nao vuot nguong
#       (bo du doan OTHERS cua mo hinh; OTHERS loai tru voi khia canh khac)
# R3  : R1 + bo OTHERS khi da co khia canh khac (OTHERS loai tru, nhung giu du doan OTHERS cua mo hinh neu cau rong)
#       -> trung R2 ve mat ket qua nen khong tach rieng; thay bang R3 = R1 voi nguong rieng cho OTHERS
def apply(P, t, rule, t_oth=None):
    Y = (P > t).astype(int)
    has_asp = Y[:, NON_OTH].sum(1) > 0
    if rule == "B0":
        return Y
    if rule == "R1":
        Y[~has_asp, J_OTH] = 1
        return Y
    if rule == "R2":
        Y[:, J_OTH] = (~has_asp).astype(int)
        return Y
    if rule == "R3":   # nguong rieng cho OTHERS + quy tac R1
        Y[:, J_OTH] = (P[:, J_OTH] > t_oth).astype(int)
        Y[~has_asp, J_OTH] = 1
        return Y
    raise ValueError(rule)

GRID = np.round(np.arange(0.10, 0.91, 0.05), 2)
rows = []
for rule in ["B0", "R1", "R2"]:
    for t in GRID:
        rows.append({"quy_tac": rule, "nguong": t, "nguong_OTHERS": t, **metrics(Ydv, apply(Pdv, t, rule))})
for t in GRID:
    for to in GRID:
        rows.append({"quy_tac": "R3", "nguong": t, "nguong_OTHERS": to, **metrics(Ydv, apply(Pdv, t, "R3", to))})
grid = pd.DataFrame(rows)
grid.to_csv(f"{args.out}/dev_luoi_nguong.csv", index=False, float_format="%.4f")

# Chon tren dev theo pair_micro_f1 (tieu chi chinh cua nhom), hoa thi lay nguong gan 0,5
def best(rule):
    g = grid[grid.quy_tac == rule].copy()
    g["_d"] = (g.nguong - 0.5).abs() + (g.nguong_OTHERS - 0.5).abs()
    return g.sort_values(["pair_micro_f1", "_d"], ascending=[False, True]).iloc[0]
chosen = {r: best(r) for r in ["B0", "R1", "R2", "R3"]}

# ---- 4. Bootstrap theo cau tren dev: chenh lech so voi B0 (cung nguong chon) ----
rng = np.random.default_rng(42)
n = len(Ydv)
IDX = [rng.integers(0, n, n) for _ in range(args.n_boot)]
def boot_diff(Ya, Yb, key):
    out = []
    for i in IDX:
        out.append(metrics(Ydv[i], Ya[i])[key] - metrics(Ydv[i], Yb[i])[key])
    return np.percentile(out, [2.5, 97.5])

summary = []
b0 = chosen["B0"]
Yb0_dv = apply(Pdv, b0.nguong, "B0")
Yb0_te = apply(Pte, b0.nguong, "B0")
for r, c in chosen.items():
    Ydv_r = apply(Pdv, c.nguong, r, c.nguong_OTHERS)
    Yte_r = apply(Pte, c.nguong, r, c.nguong_OTHERS)
    md, mt = metrics(Ydv, Ydv_r), metrics(Yte, Yte_r)
    row = {"quy_tac": r, "nguong": c.nguong, "nguong_OTHERS": c.nguong_OTHERS}
    row.update({f"dev_{k}": v for k, v in md.items()})
    if r != "B0":
        for key in ["pair_micro_f1", "aspect_macro_f1", "OTHERS_f1"]:
            lo, hi = boot_diff(Ydv_r, Yb0_dv, key)
            row[f"dev_chenh_{key}"] = md[key] - metrics(Ydv, Yb0_dv)[key]
            row[f"dev_chenh_{key}_CI95"] = f"[{lo:+.4f}; {hi:+.4f}]"
    row.update({f"test_{k}": v for k, v in mt.items()})
    summary.append(row)
summ = pd.DataFrame(summary)
summ.to_csv(f"{args.out}/tom_tat_quy_tac_others.csv", index=False, float_format="%.4f")

# Thong tin phu: dev co bao nhieu cau gold la OTHERS, bao nhieu cau B0 du doan rong
info = {
    "dev_n": int(n), "dev_gold_OTHERS": int(Ydv[:, J_OTH].sum()),
    "dev_gold_OTHERS_chi_mot_nhan": int(((Ydv[:, J_OTH] == 1) & (Ydv[:, NON_OTH].sum(1) == 0)).sum()),
    "dev_gold_OTHERS_kem_khia_canh_khac": int(((Ydv[:, J_OTH] == 1) & (Ydv[:, NON_OTH].sum(1) > 0)).sum()),
    "test_gold_OTHERS": int(Yte[:, J_OTH].sum()),
    "tai_lap_khop_json": True, "n_boot": args.n_boot, "tieu_chi_chon": "pair_micro_f1 tren dev",
}
json.dump(info, open(f"{args.out}/thong_tin.json", "w"), indent=1, ensure_ascii=False)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 50)
print(json.dumps(info, ensure_ascii=False))
print(summ.T.to_string())
