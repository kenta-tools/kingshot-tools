# -*- coding: utf-8 -*-
"""聖剣リーグ：指定した日時（日本時間）ちょうどに、各ブロックの同盟名簿だけを取って .github/data/<シーズン>/block*.json に保存し、push する。
（上位同盟のいる王国から先。秘境の試練だけ取る）。この名簿が置かれると、自動更新は「名簿固定・数字だけ更新」で動く。
使い方: python work\\holy_sword_snapshot.py 2026-12-20 09:00
※ ブロック分け（BLOCKS）・基準（THRESHOLD）・保存先（ROSTER_DIR）は holy_sword_s2_refresh.py の設定を使う。次のシーズンでは、先にそちらの設定を直すこと。
"""
import os, re, sys, json, time, subprocess
from datetime import datetime
here = os.path.dirname(os.path.abspath(__file__))
root = os.path.abspath(os.path.join(here, ".."))
for l in open(r"C:\Users\itvalue\claude\キングショット\kingshot_tools\.env", encoding="utf-8"):
    m = re.match(r"\s*MIGHTPULSE_API_KEY\s*=\s*(.+?)\s*$", l)
    if m:
        os.environ["MIGHTPULSE_API_KEY"] = m.group(1).strip("\"'")
sys.path.insert(0, os.path.join(root, ".github", "scripts"))
import holy_sword_s2_refresh as hs
sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")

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


day, hm = sys.argv[1], sys.argv[2]
target = datetime.strptime(f"{day} {hm}", "%Y-%m-%d %H:%M")
while datetime.now() < target:
    time.sleep(0.5)
print("取得開始", datetime.now().strftime("%H:%M:%S"))
stamp = target.strftime("%Y-%m-%d %H:%M")
limiter = RateLimiter()  # 3ブロック合わせて1分60回まで
for block_id, kid_list in hs.BLOCKS.items():
    pri = hs.load_priority(block_id)
    order = sorted(kid_list, key=lambda k: (pri.get(str(k), 10**6), k))
    people = []
    for kid in order:
        limiter.wait()  # 60回までは待たず、超えそうなときだけ待つ
        d = hs.get(f"/kingdoms/{kid}/ranks", {"board": "mystic_trial", "limit": 100})
        rows = d.get("board", {}).get("rows", []) if d and d.get("ok") else []
        for r in rows:
            if r.get("score", 0) > hs.THRESHOLD:
                people.append({"gid": r["governor_id"], "name": r["nick_name"], "tag": r.get("alliance_abbr") or "なし", "kid": r["kid"], "_s": r["score"]})
    people.sort(key=lambda p: -p["_s"])
    roster = [{k: v for k, v in p.items() if k != "_s"} for p in people]
    hs.ROSTER_DIR.mkdir(parents=True, exist_ok=True)
    (hs.ROSTER_DIR / f"block{block_id}.json").write_text(
        json.dumps({"frozenAt": day, "snapshot_at": stamp, "source": "local", "roster": roster}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"第{block_id}ブロック: {len(roster)}人 / {len(set(p['tag'] for p in roster))}同盟")
print("取得終了", datetime.now().strftime("%H:%M:%S"))
def run(*a):
    r = subprocess.run(a, cwd=root, capture_output=True, text=True, encoding="utf-8")
    print(" ".join(a[:3]), "->", r.returncode, (r.stdout + r.stderr).strip()[:200])
run("git", "add", str(hs.ROSTER_DIR))
run("git", "commit", "-m", f"聖剣リーグ: 同盟名簿（{stamp} 時点・ローカル取得）")
run("git", "pull", "--rebase", "-q")
run("git", "push", "-q")
