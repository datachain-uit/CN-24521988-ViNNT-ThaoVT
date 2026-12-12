# Lấy mẫu gán nhãn (D2, Review 04: V27, Mục 6.2, 6.3, Phụ lục C)

`lay_mau.py` làm ba việc theo thứ tự. Chạy từ thư mục gốc repo (script dừng nếu chạy từ thư mục khác). Script dùng lại `src/preprocess/filter_lang.py` (lọc ngôn ngữ) và `src/preprocess/stats_appendixC.py` (khử gần trùng), nên lọc giống hệt pipeline D2.

```bash
# 1) Lập khung: lọc, khử trùng, gắn event_id, áp trần 500/game và 200 bình luận sự kiện
python src/sampling/lay_mau.py khung \
    --steam data/interim/steam_6cot.parquet --steam-n data/interim/steam_N_game.csv \
    --gp data/interim/gp_6cot.parquet --gp-n data/interim/gp_N_game.csv \
    --outdir data/sampling
# 2) Vòng κ (50 Steam + 50 Google Play, cùng tầng); vòng sau: --vong 2, --vong 3
python src/sampling/lay_mau.py kappa --vong 1 --outdir data/sampling
# 3) Mẫu chính 5.000 (loại các bình luận vòng κ)
python src/sampling/lay_mau.py chinh --quota configs/quota_5000.csv --outdir data/sampling
```

## Kiểm chứng khung trên một bản clone mới

```bash
pip install -r requirements.txt          # pandas/pyarrow đúng bản ghim
# chép steam_6cot.parquet, gp_6cot.parquet, steam_N_game.csv, gp_N_game.csv vào data/interim/
python src/sampling/lay_mau.py kiem-tra --outdir data/sampling
```

Lệnh `kiem-tra` đọc `khung_manifest.json` (đã commit), so sha256 của 4 file đầu vào, lập lại khung **vào một thư mục tạm** bằng đúng tham số trong manifest (không ghi gì vào `data/sampling`, không thêm dòng vào `sampling_log.csv`), rồi so `n_khung`, `khung_sha256`, nội dung `khung.parquet` (nếu có) và `khung_theo_tang.csv`. Mã thoát 0 khi khớp hết. Mất khoảng 5–6 phút (lọc ngôn ngữ 539.154 dòng và khử gần trùng).

`khung_sha256` là sha256 của file parquet nên phụ thuộc phiên bản pandas và pyarrow (ghi trong metadata của file). Từ bản 0.2, manifest mới ghi thêm `moi_truong` (phiên bản Python và thư viện) và `khung_noi_dung_sha256` (sha256 theo nội dung, không phụ thuộc phiên bản thư viện). Manifest ngày 05/12 không có hai trường này và không bị sửa.

## Đầu vào

| Tệp | Nội dung |
|---|---|
| `*_6cot.parquet` (hoặc .csv) | 6 cột `review_id, app_id, content, score, created_at, app_version` (Mục 6.2). Steam: `score` 1 = khuyến nghị, 0 = không. Google Play: 1–5 sao |
| `*_N_game.csv` | `app_id, game, N_game` (số dòng thô của game). Dòng TOTAL bị bỏ qua |
| `configs/quota_5000.csv` | `stratum, n` theo bảng Phụ lục C. Sửa file này khi đổi tỷ trọng, và ghi lý do bằng `--ghi-chu` |

Nếu đầu vào đã có cột `lang_label` hoặc `near_dup` (ví dụ từ notebook Colab lọc theo khúc) thì script dùng luôn, không tính lại.

Google Play: nếu đầu vào là mẫu 30.000 dòng/game đã rút sẵn thì `p_tho = số dòng trong đầu vào / N_game`. Nếu đầu vào là dữ liệu đầy đủ thì script tự rút tối đa `--max-raw 30000` dòng/game (seed 42).

## Công thức

- Tầng h = nền tảng × cảm xúc × độ dài. Cảm xúc: Steam `neg/pos`; Google Play `neg` (1–2 sao), `mid` (3), `pos` (4–5). Độ dài: `L1` 3–4 từ, `L2` 5–9 từ, `L3` từ 10 từ.
- `frame_prob = p_tho × p_tran`. `p_tran` = số giữ lại / số dùng được, tính riêng cho phần sự kiện và phần ngoài sự kiện của từng game.
- `pi = frame_prob × n_h / N_h`, `weight = 1 / pi`. `N_h` là số bình luận của tầng trong khung, không trừ phần đã rút cho vòng κ. Các lần rút là rút không hoàn lại nối tiếp trong cùng tầng, nên xác suất vào một lần rút cỡ n vẫn là n / N_h.
- Tầng thiếu thì lấy hết, phần thiếu dồn sang tầng cùng nền tảng–cảm xúc có độ dài liền kề (L2 dồn sang L3 trước, rồi L1). Phần không dồn được ghi ở cột `thieu`.
- Sự kiện: Steam app 578080, từ 20/09/2026 đến hết 31/10/2026, `event_id = PUBG_2026_09` (giống `stats_appendixC.py`). Đổi bằng `--event-app/--event-start/--event-end`.
- `--pool-co-dinh pool.csv` (cột `review_id`): giữ nguyên pool PUBG 500 bình luận đã che tên, không rút lại. `p_tran` tính theo số sự kiện và ngoài sự kiện của pool.

## Đầu ra (trong `--outdir`)

| Tệp | Commit? | Nội dung |
|---|---|---|
| `sampling_log.csv` | Có | Nhật ký chỉ ghi thêm: số dòng qua từng bước lọc theo game, trần, N_h, quota, n_h, phần thiếu, dồn tầng, loại vòng κ, ghi chú |
| `khung_theo_tang.csv` | Có | N_h từng tầng. Trả lời câu hỏi 3, Mục 9 Review 04 |
| `khung_manifest.json` | Có | Tham số, seed, sha256 của đầu vào và của khung |
| `kappa_vong<k>.csv`, `mau5000_dongbang.csv` | Có | ID, metadata, tầng, N_h, n_h, frame_prob, pi, weight. Không có văn bản |
| `khung.parquet`, `*_noi_bo.parquet` | Không | Có văn bản, chỉ dùng nội bộ |
| `vong<k>_nguoiA/B_<ngày>.xlsx` | Không | File gán nhãn theo mẫu, xáo thứ tự, không hiện số sao |

Khóa an toàn: không lập lại khung khi khung đã có; không rút lại vòng κ đã rút; không ghi đè mẫu 5.000 đã đóng băng trừ khi có `--ghi-de --ghi-chu "<lý do>"`. Script dừng nếu `khung.parquet` bị sửa so với manifest.

Che tên `[NGƯỜI]` (V31) làm trên file gán nhãn sau khi rút, vì che tên không ảnh hưởng xác suất chọn. Script in cảnh báo khi trong vòng κ có bình luận sự kiện.
