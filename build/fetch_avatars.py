#!/usr/bin/env python3
"""下載角色頭像到專案根目錄 avatars/，並把規格不足的補成遊戲的方形透明頭像。

1. 上游 NIKKE Arena Planner 倉庫（app/assets/avatars/<avatarImg>.webp）：只下載本地沒有的檔案；加 --refresh 全部重抓。
   上游 190 張 si_ 開頭的是遊戲素材（128×128、透明背景），但作者自己補的 22 張規格不一：7 月手裁的白底臉部特寫、
   9 月後從全身立繪裁下的 64～70×128 窄圖，後者在頁面上明顯比較糊。
2. dotgg CDN（nikke.gg 用的 https://static.dotgg.gg/nikke/characters/<圖號>.webp，256×256、透明背景，和 si_ 素材同一張圖）：
   本地頭像缺檔、不是 WebP、寬或高不到 100 px、或沒有透明通道的，都改抓 dotgg 的版本覆蓋；檔名仍是 <avatarImg>.webp，頁面不用改。
   圖號＝deckId 的數字去掉前導零（c472 → 472、c010 → 10），寶物版本共用本體的圖。只讀 WebP 檔頭判斷規格，不需要 Pillow。
3. dotgg 也沒有時，退回 characters.json 記的 nikke-synergy 角色圖網址（avatarUrl → avatarFile）；頁面載入 <avatarImg>.webp 失敗時會改用它。
   這次沒有任何圖要向 dotgg 要時，會對 dotgg 做一次 HEAD 連線檢查並印出結果，排程紀錄才看得出 dotgg 哪天抓不到了。

圖片為遊戲素材（© SHIFT UP / Level Infinite）；上游以 MIT 授權的倉庫隨附，dotgg 為 nikke.gg 的公開 CDN；本工具僅作粉絲用途展示。
GitHub Actions 裡會帶 GITHUB_TOKEN 呼叫 GitHub API（匿名額度在共用 runner 上常被用完）；上游清單抓不到時略過，後面兩步照常。
"""
import json, os, re, struct, sys, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "avatars"
TREE = "https://api.github.com/repos/williamchong/nikke-arena-planner/git/trees/HEAD?recursive=1"
RAW = "https://raw.githubusercontent.com/williamchong/nikke-arena-planner/master/"
DOTGG = "https://static.dotgg.gg/nikke/characters/{}.webp"
UA = {"User-Agent": "Mozilla/5.0 (nikke-pvp-counter fetch script)"}
MIN_SIDE = 100  # 寬或高小於這個值就算低解析（上游的窄圖是 64～70×128；遊戲素材最窄也有 100）
REFRESH = "--refresh" in sys.argv


def get(url, headers=UA):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        return r.read()


def webp_info(data):
    """回傳 (寬, 高, 有無透明通道)；不是 WebP 時回傳 None。只看檔頭。"""
    d = data[:30]
    if len(d) < 30 or d[:4] != b"RIFF" or d[8:12] != b"WEBP":
        return None
    chunk = d[12:16]
    if chunk == b"VP8X":  # 擴充格式：旗標 bit 4 為透明通道，畫布尺寸各 3 bytes（值減一）
        return 1 + int.from_bytes(d[24:27], "little"), 1 + int.from_bytes(d[27:30], "little"), bool(d[20] & 0x10)
    if chunk == b"VP8 ":  # 單純有損：沒有透明通道
        w, h = struct.unpack("<HH", d[26:30])
        return w & 0x3FFF, h & 0x3FFF, False
    if chunk == b"VP8L":  # 無損：14 bits 寬、14 bits 高（值減一）、1 bit 透明通道
        b = int.from_bytes(d[21:25], "little")
        return 1 + (b & 0x3FFF), 1 + ((b >> 14) & 0x3FFF), bool((b >> 28) & 1)
    return None


def why_substandard(info, exists=True):
    """不是遊戲頭像規格的原因；合格時回傳 None。"""
    if not info:
        return "缺檔" if not exists else "不是 WebP"
    w, h, alpha = info
    if min(w, h) < MIN_SIDE:
        return f"只有 {w}×{h}"
    if not alpha:
        return "沒有透明通道（白底手裁圖）"
    return None


def substandard(path):
    try:
        return why_substandard(webp_info(path.read_bytes()))
    except OSError:
        return why_substandard(None, path.exists())


def dotgg_id(c):
    m = re.match(r"c(\d+)", c.get("deckId") or "")
    return str(int(m.group(1))) if m else None


def upstream():
    api = dict(UA)
    if os.environ.get("GITHUB_TOKEN"):
        api["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    tree = json.loads(get(TREE, api).decode("utf-8"))["tree"]
    files = [t["path"] for t in tree if t["path"].startswith("app/assets/avatars/") and t["path"].endswith(".webp")]
    done = skipped = kept = 0
    for p in files:
        dest = OUT / Path(p).name
        if dest.exists() and not REFRESH:
            skipped += 1
            continue
        data = get(RAW + p)
        if dest.exists() and not substandard(dest) and why_substandard(webp_info(data)):  # --refresh：本地已是合格版本（dotgg 換過的），不被上游較差的版本蓋掉
            kept += 1
            continue
        dest.write_bytes(data)
        done += 1
    print(f"上游頭像：下載 {done}，已存在 {skipped}" + (f"，保留本地合格版本 {kept}" if kept else "") + f"，共 {len(files)}，目錄 {OUT}")


def fill_from_dotgg(chars):
    """規格不足的頭像改抓 dotgg；dotgg 沒有的退回 nikke-synergy 的角色圖。"""
    fixed, fallback, failed, attempted = 0, 0, [], 0
    for c in chars:
        img = c.get("avatarImg")
        if not img:
            continue
        dest = OUT / (img + ".webp")
        why = substandard(dest)
        if not why:
            continue
        did = dotgg_id(c)
        if did:
            try:
                attempted += 1
                data = get(DOTGG.format(did))
                bad = why_substandard(webp_info(data))  # 回的是 HTML、空檔或規格不對的圖都不收，免得蓋掉還能用的檔
                if bad:
                    raise ValueError(f"下載到的內容{bad}")
                dest.write_bytes(data)
                fixed += 1
                print(f"  {c['id']}：{why}，改用 dotgg 的 {did}.webp")
                old = c.get("avatarFile")
                if old and old != dest.name:  # 之前退回 nikke-synergy 下載的檔，用不到了；刪不掉也無妨
                    try:
                        (OUT / old).unlink(missing_ok=True)
                    except OSError:
                        pass
                continue
            except Exception as e:
                failed.append(f"{c['id']}（{why}；dotgg {did}.webp）：{e}")
        else:
            failed.append(f"{c['id']}（{why}）：沒有 deckId，不知道 dotgg 圖號")
        url, fn = c.get("avatarUrl"), c.get("avatarFile")  # 備援：新角色才有 nikke-synergy 的網址
        if url and fn and (REFRESH or not (OUT / fn).exists()):
            try:
                (OUT / fn).write_bytes(get(url))
                fallback += 1
                print(f"  {c['id']}：退回 nikke-synergy 的角色圖 {fn}")
            except Exception as e:
                failed.append(f"{c['id']}（nikke-synergy {url}）：{e}")
    print(f"補齊頭像：dotgg {fixed} 張" + (f"，nikke-synergy 備援 {fallback} 張" if fallback else "") + (f"，失敗 {len(failed)} 張" if failed else ""))
    for f in failed:
        print("  失敗：" + f)
    return attempted


def probe_dotgg(chars):
    """沒向 dotgg 要過圖時探一下連線，讓每週的排程紀錄看得出 dotgg 還抓不抓得到（新角色出現時才不會默默沒頭像）。"""
    did = next((dotgg_id(c) for c in chars if dotgg_id(c)), None)
    if not did:
        return
    url = DOTGG.format(did)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA, method="HEAD"), timeout=30) as r:
            print(f"dotgg 連線檢查：正常（HTTP {r.status}，{url}）")
    except Exception as e:
        print(f"dotgg 連線檢查：失敗（{url}）：{e}；之後有新角色時會抓不到頭像")


def main():
    OUT.mkdir(exist_ok=True)
    try:
        upstream()
    except Exception as e:
        print(f"上游倉庫的頭像清單抓取失敗，略過：{e}")
    chars = json.loads((HERE / "data" / "characters.json").read_text(encoding="utf-8"))
    if not fill_from_dotgg(chars):
        probe_dotgg(chars)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
