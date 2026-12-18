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
TWO_PHASE_FROM = "2026-12-18"  # この日から「試練を先に全部取得→基準を超えた人のいる王国だけ他のランキングを取得」にする
THRESHOLD = 2900  # 試練のステージ数の基準（mystic_ranking.py の既定と同じ）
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

PHASE1_DONE = {}
_orig_fetch_all = mr.fetch_all
_orig_merge = mr.merge_and_rank


class RateLimiter:
    """1分あたり max_calls 回まで待ち無しで進め、超えそうなときだけ待つ（429が返ったら取得側が待って再試行）"""
    def __init__(self, max_calls=60, window=60.0):
        self.max_calls, self.window, self.times = max_calls, window, []

    def wait(self):
        import time as _t
        now = _t.monotonic()
        self.times = [x for x in self.times if now - x < self.window]
        if len(self.times) >= self.max_calls:
            _t.sleep(max(0.0, self.window - (now - self.times[0])) + 0.2)
        self.times.append(_t.monotonic())


def fetch_two_phase(ordered):
    """1) 秘境の試練を全王国分取得 → 基準を超えた人がいる王国を決める。2) その王国だけ、残りのランキングを取得。結果は従来と同じ。"""
    import time
    raw, truncated = {}, []
    other_boards = [b for b in list(mr.BOARD_KEYS) + list(mr.EXTRA_BOARDS) if b != "mystic_trial"]
    limiter = RateLimiter()
    for kid in ordered:
        limiter.wait()  # 60回までは待たず、超えそうなときだけ待つ
        data = mr.get(f"/kingdoms/{kid}/ranks", {"board": "mystic_trial", "limit": 100})
        rows = data.get("board", {}).get("rows", []) if data and data.get("ok") else []
        if len(rows) == 100:
            truncated.append((kid, "mystic_trial"))
        raw[kid] = {"mystic_trial": rows}
        for b in other_boards:
            raw[kid][b] = []
    PHASE1_DONE["at"] = datetime.now(JST).strftime("%Y-%m-%d %H:%M")  # 同盟を読み取り終えた時刻
    print(f"フェーズ1（秘境の試練）完了: {len(ordered)}王国")
    targets = [k for k in ordered if any(r.get("score", 0) > THRESHOLD for r in raw[k]["mystic_trial"])]
    print(f"フェーズ2: 基準（{THRESHOLD}）を超えた人がいる{len(targets)}王国だけ、残りのランキングを取得します")
    for kid in targets:
        for b in other_boards:
            data = mr.get(f"/kingdoms/{kid}/ranks", {"board": b, "limit": 100})
            rows = data.get("board", {}).get("rows", []) if data and data.get("ok") else []
            if len(rows) == 100 and b in mr.BOARD_KEYS:
                truncated.append((kid, b))
            raw[kid][b] = rows
            time.sleep(0.3)
        print(f"kid={kid} done")
    return raw, truncated


def fetch_all_prioritized(kid_list):
    pri = (load_json(PRIORITY_PATH) or {}).get("kid_priority") or {}
    ordered = sorted(kid_list, key=lambda k: (pri.get(str(k), 10**6), k))  # 上位同盟のいる王国から
    if pri:
        print("取得順（上位同盟のいる王国から）:", ordered[:10], "…")
    if today >= TWO_PHASE_FROM:
        return fetch_two_phase(ordered)
    return _orig_fetch_all(ordered)


def merge_with_freeze(raw, threshold, threshold_board="mystic_trial"):
    results, counts = _orig_merge(raw, threshold, threshold_board)
    roster = load_json(ROSTER_PATH)
    # ローカルPCで9:00ちょうどに取った名簿（snapshot_at あり）がある日は、それを使って同盟を揃える
    use_frozen = bool(roster) and (today > FREEZE_DATE or bool(roster.get("snapshot_at")))
    if use_frozen:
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
            json.dump({"date": today, "saved_at": PHASE1_DONE.get("at") or datetime.now(JST).strftime("%Y-%m-%d %H:%M"), "tags": {str(r["gid"]): r["tag"] for r in results}}, f, ensure_ascii=False, indent=1)
        print(f"同盟の名簿を保存しました（{len(results)}人）")
    # 同盟ごとに表示する日時 ＝ 名簿を固定した日時（名簿の snapshot_at、無ければ保存した日時）。名簿に無い同盟は None（「名簿外」と表示）
    roster2 = load_json(ROSTER_PATH) or {}
    fixed_at = roster2.get("snapshot_at") or roster2.get("saved_at") or roster2.get("date")
    in_roster = set((roster2.get("tags") or {}).values())
    dates = {r["tag"]: (fixed_at if r["tag"] in in_roster else None) for r in results}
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
    if tag == "なし" or tag not in _dates:
        return m.group(0)
    d = _dates.get(tag)
    label = ("名簿固定 " + d + "（日本時間）") if d else "名簿外（固定後に登場）"
    return m.group(1) + m.group(3) + '<br><span class="a-fixed">' + label + "</span>" + m.group(4)


_page, _n = re.subn(r'(<span class="tag">([^<]*)</span>(?: <span class="me-tag">[^<]*</span>)?</div><span class="a-meta">)([^<]*)(</span>)', _add_date, _page)
if "a-fixed" in _page and ".a-fixed{" not in _page:
    _page = _page.replace("</style>", ".a-fixed{font-size:.85em;opacity:.8}\n</style>", 1)
_STK = """<style>
.page{ max-width:min(1600px,100%); }
.desktop-only table .stk{ position:sticky; z-index:5; }
.desktop-only thead th.stk{ z-index:12; }
.desktop-only tbody tr:not(.row-me) td.stk{ background:var(--surface); }
.desktop-only tbody tr:hover td.stk{ background:var(--surface-2); }
.desktop-only table .stk-last{ box-shadow:2px 0 0 var(--border); }
</style>
<script>
(function(){
  var t=document.querySelector('.desktop-only table'); if(!t) return;
  var N=5;
  function fix(){
    var ths=t.querySelectorAll('thead th'); var left=[],x=0;
    for(var i=0;i<N;i++){ left.push(x); x+=ths[i].getBoundingClientRect().width; }
    t.querySelectorAll('tr').forEach(function(tr){
      for(var i=0;i<N;i++){ var c=tr.children[i]; if(!c) continue; c.classList.add('stk'); c.style.left=left[i]+'px'; if(i==N-1) c.classList.add('stk-last'); }
    });
  }
  fix(); window.addEventListener('resize',fix); window.addEventListener('load',fix);
})();
</script>
"""
if "stk-last" not in _page:
    _page = _page.replace("</body>", _STK + "</body>", 1)
with open(out, "w", encoding="utf-8", newline="") as f:
    f.write(_page)
print(f"同盟カードに固定日を入れました: {_n}件")

test_out = os.path.join(root, "test", "flame-dragon", "flame-area12.html")
os.makedirs(os.path.dirname(test_out), exist_ok=True)
shutil.copyfile(out, test_out)
print("✅ 本番とテストの両方に出力しました:", out)
