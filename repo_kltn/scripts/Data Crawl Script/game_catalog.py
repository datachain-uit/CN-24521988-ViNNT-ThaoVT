"""
game_catalog.py - DANH SÁCH GAME ĐỒNG NHẤT cho Steam (PC) và Google Play (di động).

Mỗi "cặp" (slot) gồm: một thể loại + game trên Steam + game trên Google Play.
Nhờ vậy hai nền tảng có CÙNG thể loại, CÙNG số lượng game -> so sánh PC vs di động (RQ1) công bằng.

Loại ghép cặp (từ chặt đến lỏng):
  "cùng tựa"     : đúng một game phát hành trên cả hai nền tảng
  "cùng IP"      : cùng thương hiệu nhưng là hai bản game khác nhau (vd PUBG và PUBG Mobile)
  "cùng thể loại": hai game khác nhau, tương đồng về lối chơi

Sửa danh sách: thêm dấu # đầu dòng để bỏ một cặp; muốn thêm thì thêm tuple mới theo đúng mẫu.
Một cặp có thể có NHIỀU gói Google Play (bản quốc tế / bản Việt Nam) - tất cả được cào và gộp sau.

LƯU Ý: dòng ghi [đã xác minh] là đã đối chiếu với nguồn công khai. Các mã còn lại ghi theo hiểu biết
"""
import csv
import os

# (thể loại, loại ghép cặp, [(appid, tên Steam)], [(package id, tên Google Play)])
PAIRS = [
    # ===== CÙNG TỰA (cùng một game trên cả hai nền tảng) =====
    ("ARPG", "cùng tựa",
     [(3513350, "Wuthering Waves")],                                   # [đã xác minh: lên Steam 28/04/2025]
     [("com.kurogame.wutheringwaves.global", "Wuthering Waves")]),
    ("ARPG", "cùng tựa",
     [(4162040, "Zenless Zone Zero")],                                 # [đã xác minh: lên Steam 17/06/2026]
     [("com.HoYoverse.Nap", "Zenless Zone Zero")]),
    ("Party", "cùng tựa",
     [(945360, "Among Us")],
     [("com.innersloth.spacemafia", "Among Us")]),
    ("Party", "cùng tựa",
     [(1677740, "Stumble Guys")],
     [("com.kitkagames.fallbuddies", "Stumble Guys")]),
    ("Thể thao", "cùng tựa",
     [(1665460, "eFootball")],
     [("jp.konami.pesam", "eFootball")]),
    ("Sandbox", "cùng tựa",
     [(105600, "Terraria")],
     [("com.and.games505.TerrariaPaid", "Terraria")]),
    ("Sinh tồn", "cùng tựa",
     [(346110, "ARK Survival Evolved")],
     [("com.studiowildcard.wardrumstudios.ark", "ARK Survival Evolved (di động)")]),
    ("Mô phỏng", "cùng tựa",
     [(413150, "Stardew Valley")],
     [("com.chucklefish.stardewvalley", "Stardew Valley")]),
    ("Chiến thuật", "cùng tựa",
     [(1258940, "Rise of Kingdoms")],
     [("com.lilithgame.roc.gp", "Rise of Kingdoms")]),
    ("Thẻ bài", "cùng tựa",
     [(1997040, "Marvel Snap")],
     [("com.nvsgames.snap", "Marvel Snap")]),
    ("Roguelike", "cùng tựa",
     [(1794680, "Vampire Survivors")],
     [("com.poncle.vampiresurvivors", "Vampire Survivors")]),

    # ===== CÙNG IP (cùng thương hiệu, khác bản game) =====
    ("Battle Royale", "cùng IP",
     [(578080, "PUBG BATTLEGROUNDS")],
     [("com.vng.pubgmobile", "PUBG Mobile VN"), ("com.tencent.ig", "PUBG Mobile Global")]),
    ("FPS", "cùng IP",
     [(1938090, "Call of Duty")],
     [("com.activision.callofduty.shooter", "Call of Duty Mobile")]),
    ("Thể thao", "cùng IP",
     [(2669320, "EA SPORTS FC 25")],
     [("com.ea.gp.fifamobile", "EA SPORTS FC Mobile")]),
    ("MMORPG", "cùng IP",
     [(582660, "Black Desert")],
     [("com.pearlabyss.blackdesertm", "Black Desert Mobile")]),
    ("Đối kháng", "cùng IP",
     [(976310, "Mortal Kombat 11")],
     [("com.wb.goog.mkx", "Mortal Kombat Mobile")]),
    ("Thế giới mở", "cùng IP",
     [(271590, "Grand Theft Auto V")],
     [("com.rockstargames.gtasa", "GTA San Andreas")]),

    # ===== CÙNG THỂ LOẠI (khác game, tương đồng lối chơi) =====
    ("MOBA", "cùng thể loại",
     [(570, "Dota 2")],
     [("com.garena.game.kgvn", "Lien Quan Mobile")]),
    ("Hero Shooter", "cùng thể loại",
     [(2767030, "Marvel Rivals")],
     [("com.supercell.brawlstars", "Brawl Stars")]),
    ("FPS", "cùng thể loại",
     [(730, "Counter-Strike 2")],
     [("com.netease.newspike", "Blood Strike")]),
    ("Battle Royale", "cùng thể loại",
     [(1172470, "Apex Legends")],
     [("com.dts.freefireth", "Free Fire"), ("com.dts.freefiremax", "Free Fire MAX")]),
    ("ARPG", "cùng thể loại",
     [(2358720, "Black Myth Wukong")],
     [("com.miHoYo.GenshinImpact", "Genshin Impact")]),
    ("RPG", "cùng thể loại",
     [(1086940, "Baldur's Gate 3")],
     [("com.HoYoverse.hkrpgoversea", "Honkai Star Rail")]),
    ("Kinh dị", "cùng thể loại",
     [(381210, "Dead by Daylight")],
     [("com.netease.dwrg", "Identity V")]),
    ("Sandbox", "cùng thể loại",
     [(1623730, "Palworld")],
     [("com.mojang.minecraftpe", "Minecraft")]),
    ("Mô phỏng", "cùng thể loại",
     [(1222670, "The Sims 4")],
     [("com.haegin.playtogether", "Play Together")]),
    ("Đua xe", "cùng thể loại",
     [(1551360, "Forza Horizon 5")],
     [("com.gameloft.android.ANMP.GloftA9HM", "Asphalt 9")]),
    ("Chiến thuật", "cùng thể loại",
     [(813780, "Age of Empires II DE")],
     [("com.supercell.clashofclans", "Clash of Clans")]),
]


def _build():
    steam, play, info = {}, {}, {}
    for slot, (genre, kind, s_list, p_list) in enumerate(PAIRS, start=1):
        for appid, name in s_list:
            if appid in steam:
                raise ValueError(f"Steam: mã bị trùng {appid}")
            steam[appid] = (name, genre)
            info[("steam", str(appid))] = (slot, kind)
        for pkg, name in p_list:
            if pkg in play:
                raise ValueError(f"Google Play: mã bị trùng {pkg}")
            play[pkg] = (name, genre)
            info[("google_play", pkg)] = (slot, kind)
    return steam, play, info


STEAM_GAMES, PLAY_GAMES, PAIR_INFO = _build()   # scraper & check_ids dùng STEAM_GAMES / PLAY_GAMES


def export_pairs(path="data/game_pairs.csv"):
    """Xuất bảng ghép cặp để dùng khi gộp dữ liệu / làm báo cáo D2."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["pair_id", "genre", "pair_type", "platform", "game_id", "game_name"])
        for slot, (genre, kind, s_list, p_list) in enumerate(PAIRS, start=1):
            for appid, name in s_list:
                w.writerow([slot, genre, kind, "steam", appid, name])
            for pkg, name in p_list:
                w.writerow([slot, genre, kind, "google_play", pkg, name])
    return path


if __name__ == "__main__":
    from collections import Counter
    n_pairs = len(PAIRS)
    print(f"Số cặp: {n_pairs} | Steam: {len(STEAM_GAMES)} game | Google Play: {len(PLAY_GAMES)} gói")
    print("Theo loại ghép cặp :", dict(Counter(k for _, k, _, _ in PAIRS)))
    print("Theo thể loại      :", dict(Counter(g for g, _, _, _ in PAIRS)))
    if n_pairs < 20:
        print("CẢNH BÁO: dưới 20 cặp - chưa đủ yêu cầu >= 20 game mỗi nền tảng của D2.")
    print("Đã ghi bảng ghép cặp:", export_pairs())
