# -*- coding: utf-8 -*-
"""炎龍 第12エリア（759〜823鯖）の毎日自動更新（GitHub Actions）。
- 2026-12-20（日本時間）まで毎日、mystic_ranking.py と同じ集計でページを作り直す。翌日以降は何もしない（最後の数字が残る）。
- 取得順：前回の結果で「上位同盟のメンバーがいる王国」から先に取得する（priority.json）。
- 同盟：2026-12-18（日本時間）の実行までは最新の同盟を反映して名簿（roster.json）に保存。12-19以降は、名簿にある人の同盟は変えない（名前・数字は更新）。
出力: flame-dragon/flame-area12.html（本番）と test/flame-dragon/flame-area12.html（テスト）。
"""
import os
import sys
import json
import shutil
from datetime import datetime, timezone, timedelta

STOP_DATE = "2026-12-20"    # この日まで更新する（含む）
FREEZE_DATE = "2026-12-18"  # この日の実行までは同盟を反映。翌日以降は同盟を固定
JST = timezone(timedelta(hours=9))
today = datetime.now(JST).strftime("%Y-%m-%d")
if today > STOP_DATE:
    print(f"{today}: 停止日（{STOP_DATE}）を過ぎているため、何もしません。")
    sys.exit(0)

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.abspath(os.path.join(here, "..", ".."))
data_dir = os.path.join(root, ".github", "data", "flame-area12")
os.makedirs(data_dir, exist_ok=True)
PRIORITY_PATH = os.path.join(data_dir, "priority.json")
ROSTER_PATH = os.path.join(data_dir, "roster.json")
DATES_PATH = os.path.join(data_dir, "alliance_dates.json")


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


os.environ["KS_SITE_DIR"] = root
sys.path.insert(0, here)
import mystic_ranking as mr  # noqa: E402

_orig_fetch_all = mr.fetch_all
_orig_merge = mr.merge_and_rank


def fetch_all_prioritized(kid_list):
    pri = (load_json(PRIORITY_PATH) or {}).get("kid_priority") or {}
    ordered = sorted(kid_list, key=lambda k: (pri.get(str(k), 10**6), k))  # 上位同盟のいる王国から
    if pri:
        print("取得順（上位同盟のいる王国から）:", ordered[:10], "…")
    return _orig_fetch_all(ordered)


def merge_with_freeze(raw, threshold, threshold_board="mystic_trial"):
    results, counts = _orig_merge(raw, threshold, threshold_board)
    roster = load_json(ROSTER_PATH)
    if today > FREEZE_DATE and roster:
        frozen = roster.get("tags") or {}
        n = 0
        for r in results:
            t = frozen.get(str(r["gid"]))
            if t is not None and t != r["tag"]:
                r["tag"] = t
                n += 1
        print(f"同盟を固定しました（名簿の同盟に置き換え: {n}人）")
    elif today <= FREEZE_DATE or not roster:
        with open(ROSTER_PATH, "w", encoding="utf-8") as f:
            json.dump({"date": today, "tags": {str(r["gid"]): r["tag"] for r in results}}, f, ensure_ascii=False, indent=1)
        print(f"同盟の名簿を保存しました（{len(results)}人）")
    # 同盟ごとの「同盟を固定した日付」。固定日（12/18）までは毎回その日付で更新、以降は最初に名簿に載った日付のまま（新しい同盟だけ載った日）
    dates_old = (load_json(DATES_PATH) or {}).get("dates") or {}
    dates = {}
    for r in results:
        t = r["tag"]
        now_s = datetime.now(JST).strftime("%Y-%m-%d %H:%M")  # 日本時間（取得が終わった時刻）
        if today <= FREEZE_DATE:
            dates[t] = now_s
        else:
            dates[t] = dates_old.get(t) or now_s
    with open(DATES_PATH, "w", encoding="utf-8") as f:
        json.dump({"dates": dates}, f, ensure_ascii=False, indent=1)
    # 次回の取得順のため、王国ごとの「最上位同盟の順位」を保存（同盟順位は、同盟ごとの最上位メンバーの総合順位順）
    best_by_tag = {}
    for r in sorted(results, key=lambda x: x["rank"]):
        best_by_tag.setdefault(r["tag"], r["rank"])
    tag_order = {t: i + 1 for i, t in enumerate(sorted(best_by_tag, key=lambda t: best_by_tag[t]))}
    kid_pri = {}
    for r in results:
        kid_pri[str(r["kid"])] = min(kid_pri.get(str(r["kid"]), 10**6), tag_order[r["tag"]])
    with open(PRIORITY_PATH, "w", encoding="utf-8") as f:
        json.dump({"date": today, "kid_priority": kid_pri}, f, ensure_ascii=False, indent=1)
    return results, counts


mr.fetch_all = fetch_all_prioritized
mr.merge_and_rank = merge_with_freeze

out = os.path.join(root, "flame-dragon", "flame-area12.html")
sys.argv = ["mystic_ranking.py", "--from", "759", "--to", "823", "--label", "第12エリア",
            "--category", "flame-dragon", "--out", out, "--no-index-update"]
mr.main()

if not os.path.exists(out):
    print("❌ 出力ファイルができませんでした。")
    sys.exit(1)
# 同盟カードに「同盟固定 日付」を入れる
import re  # noqa: E402
import html as _html  # noqa: E402
_dates = (load_json(DATES_PATH) or {}).get("dates") or {}
with open(out, encoding="utf-8") as f:
    _page = f.read()


def _add_date(m):
    tag = _html.unescape(m.group(2))
    d = _dates.get(tag)
    if not d or tag == "なし":
        return m.group(0)
    return m.group(1) + m.group(3) + '<br><span class="a-fixed">同盟固定 ' + d + "（日本時間）</span>" + m.group(4)


_page, _n = re.subn(r'(<span class="tag">([^<]*)</span></div><span class="a-meta">)([^<]*)(</span>)', _add_date, _page)
if "a-fixed" in _page and ".a-fixed{" not in _page:
    _page = _page.replace("</style>", ".a-fixed{font-size:.85em;opacity:.8}\n</style>", 1)
with open(out, "w", encoding="utf-8", newline="") as f:
    f.write(_page)
print(f"同盟カードに固定日を入れました: {_n}件")

test_out = os.path.join(root, "test", "flame-dragon", "flame-area12.html")
os.makedirs(os.path.dirname(test_out), exist_ok=True)
shutil.copyfile(out, test_out)
print("✅ 本番とテストの両方に出力しました:", out)
