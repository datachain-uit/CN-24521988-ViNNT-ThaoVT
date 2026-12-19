"""ghim_requirements.py - Sinh requirements.txt và requirements-tuy-chon.txt từ một file pip freeze (Review 06, V44).

Cách dùng (từ thư mục gốc repo, trong đúng môi trường Python đã chạy lay_mau.py kiem-tra):
  python -m pip freeze > docs/moi_truong/pip_freeze_YYYYMMDD.txt
  python scripts/ghim_requirements.py docs/moi_truong/pip_freeze_YYYYMMDD.txt

Script chỉ lấy đúng các gói repo dùng (LOI, TUY_CHON) với phiên bản y như trong file freeze, ghi kèm
phiên bản Python và tên file freeze làm bằng chứng. File freeze đầy đủ được commit cùng để đối chiếu.
Gói nào không có trong freeze thì dừng và báo, không tự đoán phiên bản.
"""
import platform
import re
import sys
from pathlib import Path

LOI = ["pandas", "pyarrow", "numpy", "langdetect", "openpyxl"]           # src/preprocess, src/sampling, annotation
TUY_CHON = ["requests", "google-play-scraper", "transformers", "sentencepiece", "protobuf"]   # crawl, tokenizer


def chuan(ten):
    return re.sub(r"[-_.]+", "-", ten).lower()


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    fz = Path(sys.argv[1])
    ban = {}
    for dong in fz.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        m = re.match(r"^([A-Za-z0-9_.\-]+)==([^\s;]+)", dong.strip())
        if m:
            ban[chuan(m.group(1))] = m.group(2)
    thieu = [g for g in LOI if chuan(g) not in ban]
    if thieu:
        sys.exit(f"File freeze thiếu gói lõi: {', '.join(thieu)}. Cài vào đúng môi trường rồi freeze lại.")
    nguon = fz.as_posix()
    py = platform.python_version()
    dau = (f"# Sinh bằng scripts/ghim_requirements.py từ {nguon}\n"
           f"# (pip freeze trên máy đã chạy lay_mau.py kiem-tra; Python {py}, {platform.system()}).\n"
           f"# Phiên bản lấy nguyên từ file freeze, không suy ra. pandas/pyarrow quyết định sha256 của khung.parquet.\n")
    Path("requirements.txt").write_text(
        dau + "# Gói lõi: src/preprocess, src/sampling, annotation. Cài: pip install -r requirements.txt\n"
        + "".join(f"{g}=={ban[chuan(g)]}\n" for g in LOI), encoding="utf-8")
    co = [g for g in TUY_CHON if chuan(g) in ban]
    khong = [g for g in TUY_CHON if chuan(g) not in ban]
    Path("requirements-tuy-chon.txt").write_text(
        dau + "# Gói tùy chọn: crawl (requests, google-play-scraper), đếm token (transformers, sentencepiece, protobuf).\n"
        + "-r requirements.txt\n" + "".join(f"{g}=={ban[chuan(g)]}\n" for g in co)
        + "".join(f"{g}    # chưa cài trên máy freeze, chưa ghim\n" for g in khong), encoding="utf-8")
    print("Đã ghi requirements.txt:", ", ".join(f"{g}=={ban[chuan(g)]}" for g in LOI))
    print("Đã ghi requirements-tuy-chon.txt:", ", ".join(f"{g}=={ban[chuan(g)]}" for g in co) or "(không có gói nào)")
    if khong:
        print("Chưa ghim (không có trong freeze):", ", ".join(khong))


if __name__ == "__main__":
    main()
