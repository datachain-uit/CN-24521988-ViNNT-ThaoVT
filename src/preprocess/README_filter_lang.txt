HƯỚNG DẪN CHẠY: LỌC NGÔN NGỮ + BẢNG PHỤ LỤC C (D2 - Review 22/11/2026)
==========================================================================

Bộ này gồm:
  run_all.bat           chạy tất cả bằng 1 cú nhấp đúp (khuyên dùng)
  filter_lang.py        bước 1: lọc ngôn ngữ, >= 3 từ, bỏ trùng chính xác
  stats_appendixC.py    bước 2: khử gần trùng, làm bảng Phụ lục C, so với Mục 4, Go/No-go
  requirements.txt      danh sách thư viện cần cài

--------------------------------------------------------------------------
BƯỚC 0. CÀI PYTHON (chỉ làm nếu máy chưa có)
--------------------------------------------------------------------------
  1. Vào https://www.python.org/downloads/ , tải Python 3.12 cho Windows.
  2. Mở file cài, NHỚ TICK ô "Add python.exe to PATH" ở màn hình đầu, rồi bấm Install Now.
  3. Kiểm tra: mở cmd (bấm phím Windows, gõ cmd, Enter), gõ:
         python --version
     Thấy hiện "Python 3.12.x" là được.

--------------------------------------------------------------------------
CÁCH 1 (DỄ NHẤT): DÙNG run_all.bat
--------------------------------------------------------------------------
  1. Giải nén file zip ra một thư mục, ví dụ D:\KLTN\loc_du_lieu
  2. Trong thư mục đó, tạo thư mục con tên  data  và chép TẤT CẢ file CSV vào:
       - 45 file CSV Steam thô (tên dạng 1938090.csv) và/hoặc
       - file Google Play theo schema chung (vd gplay_schema.csv)
     KHÔNG chép đồng thời file Steam thô và steam_schema.csv (cùng dữ liệu, sẽ bị đếm 2 lần).
  3. Nhấp đúp run_all.bat. Cửa sổ đen sẽ:
       - cài thư viện (lần đầu mất vài phút, cần mạng),
       - hỏi đường dẫn dữ liệu: bấm Enter để dùng thư mục data,
       - hỏi tên bộ kết quả: bấm Enter (mặc định "ketqua"),
       - chạy 2 bước và tự mở thư mục ket_qua khi xong.
     Có thể kéo thả một thư mục hoặc file CSV vào run_all.bat thay vì dùng thư mục data.

--------------------------------------------------------------------------
CÁCH 2: GÕ LỆNH TAY
--------------------------------------------------------------------------
  1. Mở cmd ngay trong thư mục chứa script: mở thư mục trong File Explorer,
     bấm vào thanh địa chỉ, gõ  cmd  rồi Enter.
  2. Cài thư viện (một lần):
         python -m pip install -r requirements.txt
     (Nếu báo "python is not recognized" thì thay python bằng  py :
         py -m pip install -r requirements.txt )
  3. Bước 1 - lọc ngôn ngữ (ví dụ dữ liệu ở thư mục data):
         python filter_lang.py data --name pilot --outdir data\processed
  4. Bước 2 - bảng Phụ lục C:
         python stats_appendixC.py data\processed\pilot_labeled.csv --name pilot_appendixC --outdir data\processed --tokenizer uitnlp/visobert
     Lần đầu dùng --tokenizer cần mạng để tải tokenizer ViSoBERT.
     Không có mạng thì bỏ phần  --tokenizer uitnlp/visobert : mọi bảng vẫn có, chỉ thiếu cột token.

  Gộp nhiều nguồn nằm ở thư mục khác nhau:
         python filter_lang.py "D:\Data Crawl\steam" --name steam45 --outdir data\processed
         python filter_lang.py gplay_schema.csv --name gplay --outdir data\processed
         python stats_appendixC.py data\processed\steam45_labeled.csv data\processed\gplay_labeled.csv --name pilot_D2 --outdir data\processed --tokenizer uitnlp/visobert
  (Khử gần trùng phải chạy trên cả hai nền tảng cùng lúc như lệnh cuối.)

--------------------------------------------------------------------------
KẾT QUẢ (trong thư mục ket_qua, <ten> = tên bạn đặt)
--------------------------------------------------------------------------
  <ten>_appendixC.xlsx        FILE CHÍNH, gồm 5 sheet:
      tong_quan       chỉ số theo nền tảng (dạng bảng Mục 4)
      theo_nguon      như trên, có dòng TỔNG khi có >= 2 nền tảng
      theo_game       bảng Phụ lục C từng game: số sau từng bước lọc, % nhãn ngôn ngữ,
                      % dưới 3 từ, % trùng, % khuyến nghị (Steam) / % 1-5 sao (Google Play),
                      độ dài, % > 256 token, số bình luận sự kiện PUBG, số đăng từ 01/07/2025, sau trần 500
      so_sanh_muc4    số của nhóm cạnh số Mục 4; "CÓ" = lệch > 5 điểm %, cột Giải thích để nhóm điền
      go_nogo         tổng dùng được, sau trần 500/game, so với ngưỡng 15.000
  <ten>_sample200.csv         200 dòng ngẫu nhiên (seed 42): 2 người điền label_member1, label_member2
  <ten>_appendixC_final.csv   bình luận dùng được (có cột event_id), đầu vào cho bước lấy mẫu 5.000
  <ten>_appendixC_neardup_pairs.csv  các cặp gần trùng bị loại, để kiểm tay
  <ten>_labeled.csv           mọi dòng kèm nhãn ngôn ngữ và lý do (cột reason)
  <ten>_vi.csv                các dòng qua bước 1
  <ten>_lang_summary.csv      số dòng theo game sau bước 1
  File dữ liệu gốc không bao giờ bị sửa hay ghi đè.

--------------------------------------------------------------------------
CÁCH LỌC (tóm tắt, theo Mục 6.3 và 6.4)
--------------------------------------------------------------------------
  số thô -> ngôn ngữ -> >= 3 từ -> bỏ trùng chính xác -> bỏ gần trùng (Jaccard >= 0,8) = dùng được
  Nhãn ngôn ngữ: vi_diacritic (có dấu), vi_no_diacritic (không dấu), mixed (trộn Việt-Anh) được GIỮ;
                 en (tiếng Anh), other (ngôn ngữ khác / emoji / gõ bừa) bị LOẠI.
  Nhận diện: chữ đặc trưng tiếng Việt (đ ă ơ ư ạ ả ...) + từ điển tiếng Việt không dấu
             + từ điển tiếng Anh + langdetect (câu từ 3 từ).
  Sự kiện: event_id = PUBG_2026_09 cho game có tên chứa "PUBG", đăng 20/09 - 31/10/2026.

--------------------------------------------------------------------------
LỖI THƯỜNG GẶP
--------------------------------------------------------------------------
  "python is not recognized"     -> cài lại Python, nhớ tick "Add python.exe to PATH"; hoặc dùng  py
  "No module named ..."          -> chưa cài thư viện: python -m pip install -r requirements.txt
  "Permission denied" khi ghi    -> đang mở file kết quả trong Excel; đóng Excel rồi chạy lại
  "LƯU Ý: chưa cài transformers" -> chỉ thiếu cột token, các bảng khác vẫn đúng
  Chữ tiếng Việt bị lỗi trong Excel -> file đã lưu UTF-8 có BOM nên Excel thường mở đúng;
                                    nếu vẫn lỗi: Data > From Text/CSV > chọn UTF-8
