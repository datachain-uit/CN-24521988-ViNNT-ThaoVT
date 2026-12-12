# annotation/

Chạy từ thư mục gốc repo.

| File | Việc |
|---|---|
| `validate_annotation.py` | Kiểm tra file gán nhãn trước khi nộp / tính κ (11 khía cạnh, nhãn POS/NEG/NEU, conflict, off_topic). Trả mã lỗi 1 nếu có lỗi. Bản này là `validate_annotation_v2.py` cũ: thêm **cảnh báo** (không tính là lỗi) cho dòng conflict = 1 thiếu note `conflict: <KHÍA_CẠNH>` (Hướng dẫn v0.2, Mục 4.2, chờ chốt) |
| `kappa.py` | Cohen's κ giữa 2 người: κ phát hiện, κ cực tính, κ gộp, F1 giữa 2 người. Chạy thử: `python annotation/kappa.py --simulate --out outputs/logs/kappa_thu` |
| `mau_file_gan_nhan.xlsx` | File mẫu gán nhãn (chỉ dòng tiêu đề, cùng cột với file do `lay_mau.py kappa` tạo) |
| `agreement/vong<k>/` | Kết quả κ từng vòng: `python annotation/kappa.py A.xlsx B.xlsx --out annotation/agreement/vong1`. Chỉ `kappa_summary.csv` và `kappa_per_aspect.csv` được commit; `disagreements.csv` có văn bản bình luận nên bị `.gitignore` chặn |

File gán nhãn `vongK_nguoiX_YYYYMMDD.xlsx` nằm ở `data/sampling/` và không commit. Hướng dẫn gán nhãn hiện là file .docx ngoài repo.
