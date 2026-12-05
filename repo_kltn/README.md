# vigame-absa – Code khóa luận tốt nghiệp

Phân tích cảm xúc theo khía cạnh (ABSA) cho bình luận game tiếng Việt (Steam, Google Play).
Repo chỉ chứa **code, cấu hình và kết quả không có văn bản bình luận**. Dữ liệu thô, file có văn bản bình luận và checkpoint mô hình bị loại khỏi git bằng `.gitignore`.

## Cấu trúc

```
vigame-absa/
├── data/          # raw/ interim/ processed/ sampling/ (không commit dữ liệu thô)
├── annotation/    # guideline_v*.md, agreement/ (kết quả κ từng vòng)
├── configs/       # quota_5000.csv, YAML cho từng thí nghiệm
├── src/           # collect/ preprocess/ sampling/ models/ eval/
├── scripts/       # run_table1.sh, run_table2.sh, ...
├── outputs/       # predictions/ (jsonl), logs/
├── notebooks/     # EDA cho RQ1, notebook K1
└── docs/          # literature_matrix.xlsx, weekly_reports/, proposal/
```

| Thư mục | Nội dung chính |
|---|---|
| `data/` | `interim/`: `steam_6cot.parquet`, `gp_6cot.parquet`, `*_N_game.csv`. `sampling/`: khung mẫu và mẫu đã rút. Chỉ commit `sampling_log.csv`, `khung_theo_tang.csv`, `khung_manifest.json`, `kappa_vong*.csv`, `mau5000_dongbang.csv` (không có văn bản) |
| `annotation/` | Hướng dẫn gán nhãn theo phiên bản, `validate_annotation.py`, `kappa.py`, `agreement/` chứa kết quả κ từng vòng. File gán nhãn `vongK_nguoiX_YYYYMMDD.xlsx` không commit |
| `configs/` | `quota_5000.csv` (quota 15 tầng, Phụ lục C) và cấu hình thí nghiệm |
| `src/collect/` | Script crawl Steam, Google Play và đưa về schema chung |
| `src/preprocess/` | `steam_to_parquet.py`, `gp_to_parquet.py` (cắt 6 cột), `filter_lang.py` (lọc ngôn ngữ), `stats_appendixC.py` (bảng Phụ lục C), `run_all.bat` |
| `src/sampling/` | `lay_mau.py` (lập khung, rút vòng κ, rút mẫu chính 5.000) và `README.md` |
| `src/models/`, `src/eval/` | Code huấn luyện và đánh giá mô hình |
| `scripts/` | Script chạy lại từng bảng kết quả |
| `outputs/` | Dự đoán (jsonl) và log. Không commit checkpoint |
| `notebooks/` | EDA cho RQ1, notebook K1 (ViSoBERT trên UIT-ViSFD, chạy trên Kaggle/Colab GPU T4) |
| `docs/` | Ma trận tài liệu, báo cáo định kỳ, đề cương |

## Cài đặt

```bash
pip install -r requirements.txt
```

## Chạy nhanh

Chạy từ thư mục gốc repo.

```bash
# 1) Cắt 6 cột, lưu parquet
python src/preprocess/steam_to_parquet.py
python src/preprocess/gp_to_parquet.py

# 2) Lấy mẫu: lập khung -> vòng κ -> mẫu chính 5.000
python src/sampling/lay_mau.py khung \
    --steam data/interim/steam_6cot.parquet --steam-n data/interim/steam_N_game.csv \
    --gp data/interim/gp_6cot.parquet --gp-n data/interim/gp_N_game.csv \
    --outdir data/sampling
python src/sampling/lay_mau.py kappa --vong 1 --outdir data/sampling
python src/sampling/lay_mau.py chinh --quota configs/quota_5000.csv --outdir data/sampling

# 3) Kiểm tra file gán nhãn và tính κ
python annotation/validate_annotation.py vong1_nguoiA_YYYYMMDD.xlsx vong1_nguoiB_YYYYMMDD.xlsx
python annotation/kappa.py vong1_nguoiA_YYYYMMDD.xlsx vong1_nguoiB_YYYYMMDD.xlsx
```

- Lọc ngôn ngữ và Phụ lục C (Windows): nhấp đúp `src/preprocess/run_all.bat`.
- K1: mở notebook K1 trong `notebooks/` trên Kaggle hoặc Colab, bật GPU T4, Run all.
