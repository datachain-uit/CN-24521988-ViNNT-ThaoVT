"""
google_play_scraper_run.py - Cào TOÀN BỘ đánh giá tiếng Việt của game di động trên Google Play,
có LƯU VỊ TRÍ ĐÃ CÀO: nếu bị ngắt (mất mạng, tắt máy, Ctrl+C) thì chạy lại sẽ cào TIẾP
từ chỗ dừng, không phải cào lại từ đầu.

Cách dùng:
    1. Danh sách game nằm trong game_catalog.py (PLAY_LIST).
    2. Chạy:  python google_play_scraper_run.py
    3. Kết quả: data/GooglePlay_new/<package_id>.csv

Các file tạm trong data/GooglePlay_new (tự xóa khi game cào xong):
    <package_id>.csv.part     dữ liệu đang cào dở
    <package_id>.state.json   vị trí đã cào tới

Ghi chú:
- Không cần API key (thư viện đọc trang công khai) - chỉ dùng cho nghiên cứu,
  giữ tốc độ thấp, không công bố thông tin định danh người dùng.
- Không lưu tên người dùng / ảnh đại diện.
"""
import csv
import json
import os
import time

import requests
from google_play_scraper import Sort, reviews

# ====== CẤU HÌNH ======
# Danh sách game nằm trong file game_catalog.py (PLAY_LIST) - sửa ở đó.
from game_catalog import PLAY_GAMES

APPS = {pkg: info[0] for pkg, info in PLAY_GAMES.items()}
LANG, COUNTRY = "vi", "vn"
OUT_DIR = "data/GooglePlay_new"
PAGE_SIZE = 1000           # số đánh giá mỗi lần gọi (tối đa 4500; lỗi nhiều thì hạ xuống 500/200)
DELAY = 1.0                # giây nghỉ giữa các lần gọi
SPLIT_BY_STAR = True       # True = cào riêng từng mức 1-5 sao (lấy được nhiều hơn)
MAX_PER_APP = None         # None = lấy hết; hoặc đặt số để giới hạn game quá lớn
                           # (nếu SPLIT_BY_STAR=True, số này được chia đều cho 5 mức sao)
SKIP_DONE = True           # True = bỏ qua game đã có file .csv hoàn chỉnh
MAX_OFFLINE_MIN = 30       # mất mạng quá số phút này thì dừng (đã lưu vị trí, chạy lại để tiếp tục)
END_RETRIES = 3            # số lần kiểm tra lại trước khi kết luận "đã hết đánh giá"
STALL_PAGES = 15           # gặp liên tiếp ngần này trang KHÔNG có đánh giá mới thì coi như hết dữ liệu
SKIP_DELAY = 0.2           # giây nghỉ sau một trang toàn đánh giá đã có (không cần chậm vì không ghi gì)
CATCHUP_STALL = 3          # khi phải cào lại mức sao từ đầu (vị trí cũ hỏng): dừng sau ngần này trang
                           # toàn đánh giá đã có. Vì xếp MỚI NHẤT trước, đánh giá mới đăng luôn nằm ở đầu,
                           # nên không cần lướt hết hàng nghìn trang cũ. Giả định mức sao đó trước đó đã
                           # cào tới cuối. Đặt None nếu muốn lướt hết như bản trước.
# =======================

FIELDS = [
    "review_id", "app_id", "game", "content", "score", "thumbs_up",
    "created_at", "app_version", "reply_content", "replied_at",
]


class OfflineTooLong(Exception):
    pass


# ---------- Mạng ----------
def wait_for_internet():
    """Chờ đến khi có mạng lại (kiểm tra mỗi 15 giây)."""
    start, announced = time.time(), False
    while True:
        try:
            requests.get("https://www.google.com/generate_204", timeout=10)
            if announced:
                print("   Đã có mạng lại, tiếp tục.")
            return
        except requests.RequestException:
            if not announced:
                print("   Mất kết nối mạng, đang chờ...")
                announced = True
            if time.time() - start > MAX_OFFLINE_MIN * 60:
                raise OfflineTooLong()
            time.sleep(15)


def make_token(token_str, score):
    """Dựng lại 'dấu trang' để cào tiếp từ vị trí đã lưu (dùng lớp nội bộ của thư viện)."""
    if not token_str:
        return None
    try:
        from google_play_scraper.features.reviews import _ContinuationToken
        return _ContinuationToken(token_str, LANG, COUNTRY, Sort.NEWEST,
                                  PAGE_SIZE, score, None)
    except Exception:
        return None   # thư viện đổi cấu trúc -> cào lại mức sao này từ đầu (vẫn đúng, chỉ chậm hơn)


def fetch_page(app_id, score, token, seen):
    """
    Lấy 1 trang. Trả về (batch, next_token); next_token = None nghĩa là ĐÃ HẾT dữ liệu thật.

    Vì sao phải kiểm tra kỹ: thư viện google-play-scraper nuốt lỗi mạng và trả về kết quả
    rỗng giống hệt lúc hết dữ liệu. Nên khi gặp kết quả "không có gì mới" ta chờ có mạng,
    gọi lại vài lần rồi mới kết luận là hết.
    """
    for attempt in range(1, END_RETRIES + 1):
        try:
            batch, nxt = reviews(
                app_id, lang=LANG, country=COUNTRY, sort=Sort.NEWEST,
                count=PAGE_SIZE, filter_score_with=score, continuation_token=token,
            )
        except Exception as e:
            print(f"   Lỗi ({e}), kiểm tra mạng rồi thử lại {attempt}/{END_RETRIES}...")
            wait_for_internet()
            time.sleep(3 * attempt)
            continue

        has_new = any(rv.get("reviewId") not in seen for rv in batch)
        if nxt.token is not None or has_new:
            return batch, nxt

        # Không có gì mới và không còn token: có thể là hết thật, có thể là lỗi mạng bị nuốt
        wait_for_internet()
        time.sleep(2 * attempt)
    return [], None


# ---------- Lưu / nối lại vị trí ----------
def save_state(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def load_state(path, scores):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return None
    return st if st.get("scores") == scores else None


def restore_part(part, rows_expected):
    """Đọc lại file .part theo từng dòng (tiết kiệm RAM), chỉ giữ số dòng đã xác nhận lưu xong."""
    tmp = part + ".tmp"
    seen, n = set(), 0
    with open(part, newline="", encoding="utf-8-sig") as fin, \
            open(tmp, "w", newline="", encoding="utf-8-sig") as fout:
        reader, writer = csv.reader(fin), csv.writer(fout)
        next(reader, None)                       # bỏ dòng tiêu đề cũ
        writer.writerow(FIELDS)
        for row in reader:
            if n >= rows_expected:
                break
            if not row:
                continue
            writer.writerow(row)
            seen.add(row[0])
            n += 1
    os.replace(tmp, part)
    return seen, n


# ---------- Cào 1 game ----------
def scrape_app(app_id, name):
    os.makedirs(OUT_DIR, exist_ok=True)
    final = os.path.join(OUT_DIR, f"{app_id}.csv")
    part = final + ".part"
    state_path = os.path.join(OUT_DIR, f"{app_id}.state.json")
    if SKIP_DONE and os.path.exists(final):
        print(f"[{name}] đã có {final}, bỏ qua.")
        return

    scores = [1, 2, 3, 4, 5] if SPLIT_BY_STAR else [None]
    limit = None if MAX_PER_APP is None else max(1, MAX_PER_APP // len(scores))

    st = load_state(state_path, scores)
    if st and os.path.exists(part):
        seen, rows_written = restore_part(part, st["rows_written"])
        start_pass, saved_tok, got0 = st["pass_idx"], st["token"], st["got"]
        mode = "a"
        where = f"mức {scores[start_pass]} sao" if start_pass < len(scores) and scores[start_pass] else "vị trí đã lưu"
        print(f"[{name}] ({app_id}) CÀO TIẾP: đã có {rows_written} đánh giá, tiếp tục từ {where}...")
    else:
        seen, rows_written = set(), 0
        start_pass, saved_tok, got0 = 0, None, 0
        mode = "w"
        print(f"[{name}] ({app_id}) bắt đầu cào...")

    with open(part, mode, newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if mode == "w":
            w.writeheader()

        for idx in range(start_pass, len(scores)):
            score = scores[idx]
            label = f"{score} sao" if score else "mọi mức sao"
            resuming = (idx == start_pass and saved_tok is not None)
            token = make_token(saved_tok, score) if resuming else None
            verify_resume = token is not None
            got = got0 if idx == start_pass else 0
            if limit is not None and got >= limit:
                print(f"   [{label}] đã đủ hạn mức {limit}, bỏ qua mức này.")
                save_state(state_path, {
                    "scores": scores, "pass_idx": idx + 1, "token": None,
                    "got": 0, "rows_written": rows_written,
                })
                continue
            # Cào tiếp từ vị trí đã lưu: trang kế tiếp phải có đánh giá mới -> ngưỡng thường.
            # Phải cào lại từ đầu mức sao (không có vị trí): có thể phải lướt qua các trang đã có.
            if token is not None or got == 0:
                stall_limit = STALL_PAGES
            elif CATCHUP_STALL is not None:
                stall_limit = CATCHUP_STALL
            else:
                stall_limit = STALL_PAGES + got // max(PAGE_SIZE, 1)
            stall = 0

            while True:
                batch, nxt = fetch_page(app_id, score, token, seen)

                if nxt is None:                      # đã hết đánh giá ở mức sao này
                    if verify_resume:                # token cũ có thể hết hạn -> cào lại từ đầu mức này
                        print("   Vị trí cũ không dùng được, cào lại mức sao này từ đầu "
                              "(bỏ qua đánh giá đã có)...")
                        token, verify_resume = None, False
                        stall = 0
                        stall_limit = (CATCHUP_STALL if CATCHUP_STALL is not None
                                       else STALL_PAGES + got // max(PAGE_SIZE, 1))
                        continue
                    break
                verify_resume = False

                new_in_batch = 0
                for rv in batch:
                    rid = rv.get("reviewId")
                    if rid in seen:
                        continue
                    seen.add(rid)
                    new_in_batch += 1
                    got += 1
                    rows_written += 1
                    w.writerow({
                        "review_id": rid,
                        "app_id": app_id,
                        "game": name,
                        "content": rv.get("content", ""),
                        "score": rv.get("score"),
                        "thumbs_up": rv.get("thumbsUpCount"),
                        "created_at": rv.get("at"),
                        "app_version": rv.get("appVersion"),
                        "reply_content": rv.get("replyContent"),
                        "replied_at": rv.get("repliedAt"),
                    })
                f.flush()
                os.fsync(f.fileno())

                # Chỉ tiến token khi còn trang sau; nếu hết token thì giữ nguyên để vòng sau xác nhận "hết thật"
                if nxt.token is not None:
                    token = nxt
                save_state(state_path, {
                    "scores": scores, "pass_idx": idx,
                    "token": token.token if token is not None else None,
                    "got": got, "rows_written": rows_written,
                })
                if new_in_batch:
                    stall = 0
                    print(f"   [{label}] tổng đã lấy: {len(seen)} (+{new_in_batch} mới)")
                else:
                    stall += 1
                    print(f"   [{label}] trang này toàn đánh giá đã có "
                          f"({stall}/{stall_limit}), tổng: {len(seen)}")
                    if stall >= stall_limit:
                        print(f"   [{label}] không còn đánh giá mới -> kết thúc mức sao này.")
                        break

                if limit is not None and got >= limit:
                    break
                time.sleep(DELAY if new_in_batch else SKIP_DELAY)

            # xong 1 mức sao -> lưu để lần sau bắt đầu từ mức kế tiếp
            save_state(state_path, {
                "scores": scores, "pass_idx": idx + 1, "token": None,
                "got": 0, "rows_written": rows_written,
            })

    os.replace(part, final)
    if os.path.exists(state_path):
        os.remove(state_path)
    print(f"[{name}] xong: {len(seen)} đánh giá -> {final}")


if __name__ == "__main__":
    try:
        for app_id, name in APPS.items():
            scrape_app(app_id, name)
        print("Hoàn tất.")
    except OfflineTooLong:
        print(f"\nMất mạng quá {MAX_OFFLINE_MIN} phút nên dừng. Vị trí đã được lưu - "
              "có mạng lại thì chạy lại script để cào tiếp.")
    except KeyboardInterrupt:
        print("\nĐã dừng theo yêu cầu. Vị trí đã được lưu - chạy lại script để cào tiếp.")