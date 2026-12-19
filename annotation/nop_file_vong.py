"""Buoc nop file vong kappa (Review 05 Muc 6.4 + Review 06 Muc 6.2).

Dung (tu thu muc goc repo, moi nguoi chay tren file CUA MINH):
    python annotation/nop_file_vong.py vong2_nguoiA_20261216.xlsx

Thu tu:
  1) chay validate_annotation.check() tren file;
  2) co LOI  -> dung lai, KHONG in sha256 (sua file roi chay lai);
     co CANH BAO ti le off_topic / conflict -> doc lai Muc 4.2 va Muc 5 cua huong dan,
     tu ra lai cac dong cua minh (khong mo file cua nguoi kia), luu file roi chay lai;
  3) khong loi -> in sha256 va gio nop, kem mot dong san de dan vao kenh chung cua nhom.
Sau khi da gui sha256, KHONG sua file nua: moi thay doi deu lam doi ma.
sha256 in ra trung voi: certutil -hashfile <file> SHA256 (Windows) / shasum -a 256 <file>.
"""
import hashlib
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate_annotation import check  # noqa: E402


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(path):
    if not os.path.isfile(path):
        sys.exit(f"Không thấy file: {path}")
    errs, warns = check(path)
    for w in warns:
        print("  CẢNH BÁO  " + w)
    if errs:
        print("\n".join("  LỖI  " + e for e in errs))
        print("\n=> CHƯA NỘP: sửa các lỗi trên, lưu file rồi chạy lại. Chưa tính sha256.")
        return 1
    ty_le = [w for w in warns if w.startswith(("off_topic", "conflict "))]
    if ty_le:
        print("\n=> Có cảnh báo tỷ lệ. Trước khi nộp: đọc lại Mục 4.2 và Mục 5 của hướng dẫn, "
              "tự rà lại các dòng của mình (không mở file của người kia), lưu file rồi chạy lại.\n"
              "   Nếu đã rà xong và giữ nguyên nhãn, dùng mã sha256 dưới đây.")
    ma, gio = sha256(path), datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"\n  Không phát hiện lỗi.\n  sha256 : {ma}\n  giờ    : {gio}")
    print("\nDán dòng này vào kênh chung của nhóm, rồi đưa file vào thư mục chỉ GVHD truy cập:")
    print(f"  [{gio}] {os.path.basename(path)} sha256={ma}")
    print("Sau khi gửi mã: KHÔNG sửa file nữa.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
