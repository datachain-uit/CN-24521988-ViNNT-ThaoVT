"""Điền số review tiếng Việt vào Danh-sach-game-pilot.xlsx.
Cách dùng: pip install requests openpyxl google-play-scraper
           python check_pilot.py Danh-sach-game-pilot.xlsx
"""
import sys, time, collections
import requests
from openpyxl import load_workbook
from google_play_scraper import reviews, Sort

def steam_summary(appid):
    url = f"https://store.steampowered.com/appreviews/{appid}"
    p = {"json": 1, "language": "vietnamese", "purchase_type": "all",
         "filter": "recent", "num_per_page": 0}
    r = requests.get(url, params=p, timeout=30)
    r.raise_for_status()
    q = r.json()["query_summary"]
    return q["total_reviews"], q["total_positive"], q["total_negative"]

def play_stars(pkg, limit=2000):
    got, token = [], None
    while len(got) < limit:
        batch, token = reviews(pkg, lang="vi", country="vn", sort=Sort.NEWEST,
                               count=min(200, limit - len(got)), continuation_token=token)
        got += batch
        if not batch or token is None or token.token is None:
            break
        time.sleep(0.5)
    c = collections.Counter(x["score"] for x in got)
    return len(got), [c.get(s, 0) for s in range(1, 6)]

def main(path):
    wb = load_workbook(path)
    ws = wb["Steam"]
    for row in ws.iter_rows(min_row=2):
        name, appid = row[1].value, row[2].value
        if not appid: continue
        try:
            tot, pos, neg = steam_summary(appid)
            row[6].value, row[7].value, row[8].value = tot, pos, neg
            print(f"[Steam] {name}: {tot} review VI ({pos}+/{neg}-)")
        except Exception as e:
            row[6].value = "LỖI"; print(f"[Steam] {name}: lỗi {e}")
        time.sleep(1)
    ws = wb["GooglePlay"]
    for row in ws.iter_rows(min_row=2):
        name, pkg = row[1].value, row[2].value
        if not pkg: continue
        try:
            n, stars = play_stars(pkg)
            row[7].value = n
            for i, v in enumerate(stars): row[8 + i].value = v
            print(f"[Play] {name}: {n} bình luận, sao 1-5 = {stars}")
        except Exception as e:
            row[7].value = "LỖI"; print(f"[Play] {name}: lỗi {e}")
    out = path.replace(".xlsx", "_checked.xlsx")
    wb.save(out); print("Đã lưu", out)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "Danh-sach-game-pilot.xlsx")
