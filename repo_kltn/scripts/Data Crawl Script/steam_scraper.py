"""
steam_scraper.py - Cào TOÀN BỘ review tiếng Việt của các game trên Steam.

LƯU Ý: Steam đã tắt endpoint cũ (store.steampowered.com/appreviews) từ 22/10/2026,
script này dùng API mới IUserReviewsService/GetAppReviews (không cần API key).

Cách dùng:
    1. Sửa danh sách GAMES bên dưới (appid lấy từ URL cửa hàng Steam).
    2. Chạy:  python steam_scraper.py
    3. Kết quả nằm trong thư mục data/steam/<appid>.csv

Ghi chú:
- Không lưu SteamID / tên người dùng (tránh dữ liệu định danh).
- Chạy lại sẽ bỏ qua game đã cào xong (SKIP_DONE = True).
"""
import csv
import json
import os
import time
from datetime import datetime, timezone

import requests

# ====== CẤU HÌNH ======
# Danh sách game nằm trong file game_catalog.py (STEAM_LIST) - sửa ở đó.
from game_catalog import STEAM_GAMES

GAMES = {appid: info[0] for appid, info in STEAM_GAMES.items()}
LANGUAGE = "vietnamese"   # mã ngôn ngữ của Steam
OUT_DIR = "data/steam"
PAGE_SIZE = 100           # tối đa Steam cho phép mỗi trang
DELAY = 2.0               # giây nghỉ giữa các trang, tránh bị chặn (HTTP 429)
MAX_PER_GAME = None       # None = lấy hết; hoặc đặt số, ví dụ 300 để chạy thử
SKIP_DONE = True          # True = bỏ qua game đã có file .csv hoàn chỉnh
# =======================

URL = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}

FIELDS = [
    "recommendation_id", "appid", "game", "review", "voted_up",
    "votes_up", "votes_funny", "weighted_vote_score", "comment_count",
    "playtime_forever_min", "playtime_at_review_min", "author_num_reviews",
    "timestamp_created", "created_date", "timestamp_updated",
    "language", "steam_purchase", "received_for_free",
    "written_during_early_access", "refunded", "primarily_steam_deck",
    "developer_response",
]


def get_page(appid, cursor):
    """Gọi API 1 trang, tự thử lại khi lỗi mạng / bị giới hạn tốc độ."""
    input_json = {
        "appid": appid,
        "filter": 1,                      # 1 = Recent (mới nhất) -> phân trang được đến hết
        "languages": [LANGUAGE],
        "cursor": cursor,
        "review_type": 0,                 # 0 = tất cả (cả tích cực lẫn tiêu cực)
        "purchase_type": 1,               # 1 = tất cả (mua trên Steam + nhận key)
        "num_per_page": PAGE_SIZE,
        "filter_offtopic_activity": False,  # False = lấy cả review bị đánh dấu off-topic
    }
    params = {"input_json": json.dumps(input_json, separators=(",", ":"))}

    for attempt in range(1, 6):
        try:
            r = requests.get(URL, params=params, headers=HEADERS, timeout=30)
        except requests.RequestException as e:
            print(f"   Lỗi mạng ({e}), thử lại lần {attempt}/5...")
            time.sleep(5 * attempt)
            continue

        if r.status_code == 429:
            wait = 30 * attempt
            print(f"   Bị giới hạn tốc độ (429), chờ {wait}s...")
            time.sleep(wait)
            continue
        if r.status_code != 200:
            print(f"   HTTP {r.status_code}: {r.text[:150]!r}")
            time.sleep(5 * attempt)
            continue
        try:
            j = r.json()
        except ValueError:
            print(f"   Phản hồi không phải JSON (URL cuối: {r.url[:90]}): {r.text[:150]!r}")
            time.sleep(5 * attempt)
            continue
        return j.get("response", j)   # API dịch vụ của Steam thường bọc trong "response"
    return None


def to_row(appid, name, rv):
    a = rv.get("author", {})
    ts = rv.get("timestamp_created", 0)
    return {
        "recommendation_id": rv.get("recommendationid"),
        "appid": appid,
        "game": name,
        "review": rv.get("review", ""),
        "voted_up": rv.get("voted_up"),
        "votes_up": rv.get("votes_up"),
        "votes_funny": rv.get("votes_funny"),
        "weighted_vote_score": rv.get("weighted_vote_score"),
        "comment_count": rv.get("comment_count"),
        "playtime_forever_min": a.get("playtime_forever"),
        "playtime_at_review_min": a.get("playtime_at_review"),
        "author_num_reviews": a.get("num_reviews"),
        "timestamp_created": ts,
        "created_date": datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "timestamp_updated": rv.get("timestamp_updated"),
        "language": rv.get("language"),
        "steam_purchase": rv.get("steam_purchase"),
        "received_for_free": rv.get("received_for_free"),
        "written_during_early_access": rv.get("written_during_early_access"),
        "refunded": rv.get("refunded"),
        "primarily_steam_deck": rv.get("primarily_steam_deck"),
        "developer_response": rv.get("developer_response"),
    }


def scrape_game(appid, name):
    os.makedirs(OUT_DIR, exist_ok=True)
    final = os.path.join(OUT_DIR, f"{appid}.csv")
    part = final + ".part"
    if SKIP_DONE and os.path.exists(final):
        print(f"[{name}] đã có {final}, bỏ qua.")
        return

    print(f"[{name}] (appid {appid}) bắt đầu cào...")
    cursor, seen, expected, complete = "*", set(), None, False

    with open(part, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        while True:
            data = get_page(appid, cursor)
            if data is None:
                print("   Không lấy được dữ liệu, dừng game này (file .part được giữ lại).")
                break

            if expected is None:
                expected = data.get("total_matching")

            batch = data.get("reviews") or []
            new = 0
            for rv in batch:
                rid = rv.get("recommendationid")
                if rid in seen:
                    continue
                seen.add(rid)
                w.writerow(to_row(appid, name, rv))
                new += 1

            print(f"   đã lấy {len(seen)} / {expected if expected is not None else '?'}")

            next_cursor = data.get("cursor")
            hit_limit = MAX_PER_GAME is not None and len(seen) >= MAX_PER_GAME
            if not batch or new == 0 or not next_cursor or next_cursor == cursor or hit_limit:
                complete = True
                break
            cursor = next_cursor
            time.sleep(DELAY)

    if complete:
        os.replace(part, final)
        print(f"[{name}] xong: {len(seen)} review -> {final}")


if __name__ == "__main__":
    for appid, name in GAMES.items():
        scrape_game(appid, name)
        time.sleep(DELAY)
    print("Hoàn tất.")