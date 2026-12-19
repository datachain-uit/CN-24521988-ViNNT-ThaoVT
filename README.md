# vigame-absa

Phân tích cảm xúc theo khía cạnh (ABSA) cho bình luận game tiếng Việt (Steam, Google Play). Code khóa luận tốt nghiệp.

Repo chỉ chứa **code, cấu hình và các file kết quả không có văn bản bình luận**. Dữ liệu thô, file có văn bản bình luận, file gán nhãn và checkpoint mô hình bị loại khỏi git bằng `.gitignore`; các thư mục `data/` và `outputs/` chỉ giữ `.gitkeep`.

## Cấu trúc

Mọi đường dẫn trong repo đều tính từ thư mục gốc. Code chỉ nằm trong `src/`, `annotation/`, `scripts/`, `notebooks/`.

```
vigame-absa/
├── .gitignore
├── .gitattributes             # giữ nguyên byte (CRLF) của file nhật ký lấy mẫu
├── requirements.txt           # gói lõi, ghim phiên bản
├── requirements-tuy-chon.txt  # crawl, tokenizer (chưa ghim)
├── configs/        quota_5000.csv (quota 15 tầng, Phụ lục C)
├── data/
│   ├── raw/        CSV thô (không commit)
│   ├── interim/    steam_6cot.parquet, gp_6cot.parquet, *_N_game.csv (không commit)
│   ├── processed/  kết quả lọc ngôn ngữ (không commit)
│   └── sampling/   khung mẫu và mẫu đã rút: chỉ commit 5 loại file, xem bảng dưới
├── annotation/     kappa.py, validate_annotation.py, mau_file_gan_nhan.xlsx, agreement/
├── src/
│   ├── collect/    check_pilot.py, steam/, googleplay/
│   ├── preprocess/ steam_to_parquet.py, gp_to_parquet.py, filter_lang.py, stats_appendixC.py
│   ├── sampling/   lay_mau.py, README.md
│   ├── models/
│   └── eval/
├── scripts/        run_all.bat (lọc ngôn ngữ + bảng Phụ lục C, Windows), ghim_requirements.py
├── outputs/        predictions/, logs/ (không commit)
├── notebooks/      K1, colab/
└── docs/           proposal/, weekly_reports/
```

### File được commit trong `data/` và `annotation/`

`.gitignore` chặn `data/**`, `*.csv`, `*.xlsx`, `*.parquet`, rồi mở lại đúng các file không có văn bản bình luận. `git add -A` sẽ tự đưa vào các file sau, **không cần `git add -f`**:

| File | Nội dung |
|---|---|
| `configs/*.csv` | Quota |
| `data/sampling/sampling_log.csv` | Nhật ký lấy mẫu (chỉ ghi thêm) |
| `data/sampling/khung_theo_tang.csv` | N_h từng tầng |
| `data/sampling/khung_manifest.json` | Tham số, seed, sha256 đầu vào và khung |
| `data/sampling/kappa_vong*.csv` | ID và trọng số các vòng κ |
| `data/sampling/mau5000_dongbang.csv` | Mẫu chính đã đóng băng (ID, trọng số) |
| `annotation/mau_file_gan_nhan.xlsx` | File mẫu gán nhãn (chỉ dòng tiêu đề) |
| `annotation/agreement/**/kappa_summary.csv`, `kappa_per_aspect.csv` | Kết quả κ theo vòng. `disagreements.csv` có văn bản nên không commit |

`.gitattributes` đặt `-text` cho `data/sampling/*.csv`, `data/sampling/*.json`, `configs/*.csv` để git không đổi ký tự xuống dòng, nhờ đó sha256 của file trên clone mới trùng sha256 ghi trong `sampling_log.csv`.

Không commit: `khung.parquet`, `*_noi_bo.parquet`, `vongK_nguoiX_*.xlsx`, mọi file trong `data/raw`, `data/interim`, `data/processed`, `outputs/`.

## Cài đặt

Python 3.12.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows; Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
# thêm khi cần crawl hoặc đếm token:
pip install -r requirements-tuy-chon.txt
```

`requirements.txt` và `requirements-tuy-chon.txt` sinh từ `pip freeze` trên máy đã chạy `lay_mau.py kiem-tra` (file freeze đầy đủ commit trong `docs/moi_truong/`). `pandas` và `pyarrow` phải đúng bản ghim thì `khung.parquet` mới trùng sha256 với manifest. Sinh lại khi đổi môi trường:

```bash
python -m pip freeze > docs/moi_truong/pip_freeze_YYYYMMDD.txt
python scripts/ghim_requirements.py docs/moi_truong/pip_freeze_YYYYMMDD.txt
```

## Chạy

Mọi lệnh chạy **từ thư mục gốc repo**. `lay_mau.py` dừng và báo lỗi nếu chạy từ thư mục khác.

```bash
# 1) Cắt 6 cột, lưu parquet vào data/interim
python src/preprocess/steam_to_parquet.py "<thư mục CSV Steam thô>" --outdir data/interim
python src/preprocess/gp_to_parquet.py "<thư mục CSV Google Play thô>" --outdir data/interim

# 2) Lấy mẫu: lập khung -> vòng κ -> mẫu chính 5.000 (chi tiết: src/sampling/README.md)
python src/sampling/lay_mau.py khung \
    --steam data/interim/steam_6cot.parquet --steam-n data/interim/steam_N_game.csv \
    --gp data/interim/gp_6cot.parquet --gp-n data/interim/gp_N_game.csv \
    --outdir data/sampling
python src/sampling/lay_mau.py kappa --vong 1 --outdir data/sampling
python src/sampling/lay_mau.py chinh --quota configs/quota_5000.csv --outdir data/sampling

# Kiểm chứng (clone mới + dữ liệu data/interim): lập lại khung, các vòng κ, mẫu chính vào thư mục tạm và so
python src/sampling/lay_mau.py kiem-tra --outdir data/sampling
python src/sampling/lay_mau.py kiem-tra --outdir data/sampling --dung-khung-co-san   # nhanh, bỏ lập lại khung

# 3) Kiểm tra file gán nhãn và tính κ
python annotation/validate_annotation.py data/sampling/vong1_nguoiA_YYYYMMDD.xlsx data/sampling/vong1_nguoiB_YYYYMMDD.xlsx
python annotation/kappa.py data/sampling/vong1_nguoiA_YYYYMMDD.xlsx data/sampling/vong1_nguoiB_YYYYMMDD.xlsx --out annotation/agreement/vong1
python annotation/kappa.py --simulate --out outputs/logs/kappa_thu    # chạy thử không cần dữ liệu
```

- Lọc ngôn ngữ + Phụ lục C trên Windows: đặt CSV vào `data/raw/`, nhấp đúp `scripts/run_all.bat` (kết quả ở `data/processed/`). Chạy tay: `python src/preprocess/filter_lang.py data/raw --name pilot --outdir data/processed`.
- K1: mở notebook K1 trong `notebooks/` trên Kaggle, bật GPU T4, *Save & Run All*.
- Pilot Google Play: `python src/collect/check_pilot.py data/raw/Danh-sach-game-pilot.xlsx`.

## Còn thiếu

- [ ] Script crawl Steam + `to_schema.py` → `src/collect/steam/`
- [ ] Script crawl Google Play (Thảo) → `src/collect/googleplay/`
- [ ] Hướng dẫn gán nhãn dạng `annotation/guideline_v*.md` (hiện là .docx, ngoài repo)
