# -*- coding: utf-8 -*-
"""9:00（日本時間）ちょうどに、炎龍 第12エリアの同盟名簿だけを取って .github/data/flame-area12 に保存し、push する。
使い方: python work\\flame_area12_snapshot_0900.py 2026-12-18 09:00   （その時刻まで待ってから取得）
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
import mystic_ranking as mr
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
start = datetime.now()
print("取得開始", start.strftime("%H:%M:%S"))
tags = {}
try:  # 上位同盟のいる王国から先に取る（前回の結果 priority.json）
    pri = json.load(open(os.path.join(root, ".github", "data", "flame-area12", "priority.json"), encoding="utf-8")).get("kid_priority") or {}
except Exception:
    pri = {}
order = sorted(range(759, 824), key=lambda k: (pri.get(str(k), 10**6), k))
print("取得順:", order[:8], "…")
limiter = RateLimiter()
for kid in order:
    limiter.wait()  # 60回までは待たず、超えそうなときだけ待つ
    d = mr.get(f"/kingdoms/{kid}/ranks", {"board": "mystic_trial", "limit": 100})
    rows = d.get("board", {}).get("rows", []) if d and d.get("ok") else []
    for r in rows:
        if r.get("score", 0) > 2900:
            tags[str(r["governor_id"])] = r.get("alliance_abbr") or "なし"
end = datetime.now()
print("取得終了", end.strftime("%H:%M:%S"), f"{len(tags)}人 / {len(set(tags.values()))}同盟")
data_dir = os.path.join(root, ".github", "data", "flame-area12")
os.makedirs(data_dir, exist_ok=True)
stamp = target.strftime("%Y-%m-%d %H:%M")
json.dump({"date": day, "snapshot_at": stamp, "source": "local", "tags": tags},
          open(os.path.join(data_dir, "roster.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"dates": {t: stamp for t in set(tags.values())}},
          open(os.path.join(data_dir, "alliance_dates.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
def run(*a):
    r = subprocess.run(a, cwd=root, capture_output=True, text=True, encoding="utf-8")
    print(" ".join(a[:3]), "->", r.returncode, (r.stdout + r.stderr).strip()[:200])
    return r.returncode
run("git", "add", ".github/data/flame-area12")
run("git", "commit", "-m", f"炎龍 第12エリア: 同盟名簿（{stamp} 時点・ローカル取得）")
run("git", "pull", "--rebase", "-q")
run("git", "push", "-q")
