# -*- coding: utf-8 -*-
"""炎龍 第12エリア（759〜823鯖）の毎日自動更新（GitHub Actions）。
2026-12-20（日本時間）まで毎日、mystic_ranking.py と同じ集計でページを作り直す。翌日以降は何もしない（最後の数字が残る）。
出力: flame-dragon/flame-area12.html（本番）と test/flame-dragon/flame-area12.html（テスト）。
"""
import os
import sys
import shutil
import runpy
from datetime import datetime, timezone, timedelta

STOP_DATE = "2026-12-20"  # この日まで更新する（含む）
JST = timezone(timedelta(hours=9))
today = datetime.now(JST).strftime("%Y-%m-%d")
if today > STOP_DATE:
    print(f"{today}: 停止日（{STOP_DATE}）を過ぎているため、何もしません。")
    sys.exit(0)

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.abspath(os.path.join(here, "..", ".."))
os.environ["KS_SITE_DIR"] = root
out = os.path.join(root, "flame-dragon", "flame-area12.html")
sys.argv = ["mystic_ranking.py", "--from", "759", "--to", "823", "--label", "第12エリア",
            "--category", "flame-dragon", "--out", out, "--no-index-update"]
sys.path.insert(0, here)
runpy.run_path(os.path.join(here, "mystic_ranking.py"), run_name="__main__")

if not os.path.exists(out):
    print("❌ 出力ファイルができませんでした。")
    sys.exit(1)
test_out = os.path.join(root, "test", "flame-dragon", "flame-area12.html")
os.makedirs(os.path.dirname(test_out), exist_ok=True)
shutil.copyfile(out, test_out)
print("✅ 本番とテストの両方に出力しました:", out)
