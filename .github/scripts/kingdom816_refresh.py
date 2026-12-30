# -*- coding: utf-8 -*-
"""816鯖ランキング（kingdom-816/ranking-816.html）の毎日更新。
試練の上位100人を取り直し、ペット・研究・領主装備・宝石の総力(ステージ)つきの表を作り直す。
生成ロジックは kingdom_ranking.py。出力先は環境変数 KS_OUT_DIR（既定: 本番＝リポジトリ直下）。できあがったページは test/ にもコピーする。
環境変数: MIGHTPULSE_API_KEY, KS_OUT_DIR（任意）"""
import os
import sys
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
site = Path(os.environ.get("KS_OUT_DIR") or ROOT)
out = site / "kingdom-816" / "ranking-816.html"
os.environ["KS_SITE_DIR"] = str(site)
sys.argv = ["kingdom_ranking.py", "--kids", "816", "--label", "816鯖", "--category", "flame-dragon",
            "--out", str(out), "--no-index-update", "--threshold", "-1"]
runpy.run_path(str(Path(__file__).with_name("kingdom_ranking.py")), run_name="__main__")

# テスト環境にも同じページを置く（API をもう一度叩かずにコピー）
import shutil
test_out = ROOT / "test" / "kingdom-816" / "ranking-816.html"
if out.exists() and test_out.parent.exists():
    shutil.copyfile(out, test_out)
