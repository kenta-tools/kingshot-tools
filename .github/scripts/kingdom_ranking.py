# -*- coding: utf-8 -*-
"""
（816鯖ランキング用。work/power_cols の新表示ルール版。毎日9時に kingdom816_refresh.py から呼ぶ）
MightPulse APIで指定した鯖範囲の「秘境の試練」「マスター全体総力」「ペット」ランキングを
取得・集計し、炎龍の覇者 総合ランキングHTMLを自動生成するツール。

使い方:
  python mystic_ranking.py --from 759 --to 835 [--threshold 2900] [--out パス]

必要な環境変数（同フォルダの .env）:
  MIGHTPULSE_API_KEY=kss_...
"""
import sys
import io
import os
import re
import json
import time
import argparse
import html as H
import urllib.request
import urllib.error
from pathlib import Path
from datetime import date, datetime, timezone, timedelta
try:
    from dotenv import load_dotenv
except ImportError:  # GitHub Actions には dotenv が無い（環境変数を直接使う）
    def load_dotenv(*_a, **_k):
        return False

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
API_KEY = os.getenv("MIGHTPULSE_API_KEY")
BASE_URL = "https://api.mightpulse.com/v1"

BOARD_KEYS = {"mystic_trial": "trial", "master_power": "master", "pet_power": "pet"}

# 試練のステージ5つ（2026-11-29ユーザー指示：相手の戦力と同じく、炎龍・聖剣リーグのランキングにも出す）。順位・総合順位の計算には使わず、表示だけ
EXTRA_BOARDS = {"forest_of_life": "forest", "coliseum": "coliseum", "crystal_cave": "crystal", "knowledge_nexus": "nexus", "molten_fort": "molten", "radiant_spire": "radiant"}
EXTRA_LABELS = [("radiant", "試練総合"), ("coliseum", "闘技場"), ("crystal", "宝石"), ("molten", "領主装備"), ("nexus", "研究")]
EXTRA_SHORTS = [s for s, _ in EXTRA_LABELS]
SHOWN_LABELS = [(k, l) for k, l in EXTRA_LABELS if k in ("coliseum",)]
SHOWN_SHORTS = [k for k, _ in SHOWN_LABELS]
# (総力のAPI項目, 保存キー, 見出し, ステージのキー)  ペットの総力は既存の p["pet"]
PWCOLS = [("governor_charm_power", "cpw", "宝石", "crystal"), ("governor_gear_power", "gpw", "領主装備", "molten"), ("research_power", "rpw", "研究", "nexus")]


def jst_today():
    """Actions はUTCなので、日付は日本時間で数える"""
    return datetime.now(timezone(timedelta(hours=9))).date()


def stage_text(entry):
    """score（例 10782）の先頭の桁を除いた数（782）の下1桁を枝番にして 78-2 と表す"""
    if not entry or entry.get("score") is None:
        return None
    t = str(int(entry["score"]))
    n = int(t[1:]) if len(t) > 1 else int(t)
    return f"{n // 10}-{n % 10}"


def rk(n):
    """1位=金・2位=銀・3位=銅・4〜10位=白の丸で囲む"""
    if n is None or n == "—":
        return "—"
    if n <= 3:
        return f'<span class="rk r{n}">{n}</span>'
    if n <= 10:
        return f'<span class="rk">{n}</span>'
    return str(n)


def stage_cells(p):
    return "".join('<td class="num na blk">—</td>' if stage_text(p.get(s)) is None else f'<td class="num blk">{stage_text(p.get(s))}</td>' for s in SHOWN_SHORTS)


def stage_blocks(p):
    out = []
    for s, label in SHOWN_LABELS:
        v = stage_text(p.get(s))
        out.append(f'<div class="stat-block na">{label}<br><b>—</b></div>' if v is None else f'<div class="stat-block">{label}<br><b>{v}</b></div>')
    return "".join(out)


def stage_line(p):
    return " ".join(f"{label}{stage_text(p.get(s)) or '—'}" for s, label in SHOWN_LABELS)
LABELS = {"trial": "試練", "master": "マスター", "pet": "ペット"}
# 出力先はGitHub Pages公開リポジトリ（キングショットHTML）のカテゴリフォルダ直下。
# flame-dragon = 連続鯖範囲（--from/--to）の炎龍の覇者イベント集計
# holy-sword-league = 非連続の鯖リスト（--kids、ブロック等）の聖剣リーグ集計
SITE_DIR = os.environ.get("KS_SITE_DIR") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))  # Actions ではリポジトリのルート
MY_KID = 0  # 816鯖ページは全員が自分の鯖なので「自分」の目印は付けない（2026-12-31ユーザー指示）


_CALLS = []  # (時刻, コスト) 直近60秒のぶん。APIの上限は60回/分で、players/stats は人数ぶん数える


def _throttle(cost, limit=55):
    while True:
        now = time.time()
        _CALLS[:] = [(t, c) for t, c in _CALLS if now - t < 60]
        if sum(c for _t, c in _CALLS) + cost <= limit or not _CALLS:
            break
        time.sleep(max(1.0, 60 - (now - _CALLS[0][0]) + 0.5))
    _CALLS.append((time.time(), cost))


def get(path, params=None):
    url = BASE_URL + path
    _throttle(len(str(params.get("ids")).split(",")) if params and params.get("ids") else 1)
    if params:
        query = "&".join(f"{k}={v}" for k, v in params.items() if v is not None)
        url += "?" + query
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {API_KEY}",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    })
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                return json.loads(res.read())
        except urllib.error.HTTPError as e:
            print(f"  HTTPエラー {e.code} on {url}")
            if e.code == 429:
                time.sleep(5)
                continue
            return None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            print(f"  通信エラー（{attempt + 1}/5回目）on {url}: {e}")
            time.sleep(3)
    return None


def fetch_all(kid_list):
    raw = {}
    truncated = []
    for kid in kid_list:
        raw[kid] = {}
        for board in list(BOARD_KEYS) + list(EXTRA_BOARDS):
            data = get(f"/kingdoms/{kid}/ranks", {"board": board, "limit": 100})
            rows = data.get("board", {}).get("rows", []) if data and data.get("ok") else []
            if len(rows) == 100 and board in BOARD_KEYS:
                truncated.append((kid, board))
            raw[kid][board] = rows
            time.sleep(0.3)
        print(f"kid={kid} done: " + ", ".join(f"{b}={len(raw[kid][b])}" for b in BOARD_KEYS))
    return raw, truncated


def merge_and_rank(raw, threshold, threshold_board="mystic_trial"):
    people = {}
    for kid, boards in raw.items():
        for board_key, short in BOARD_KEYS.items():
            for row in boards.get(board_key, []):
                gid = row["governor_id"]
                if gid not in people:
                    people[gid] = {"name": row["nick_name"], "tag": row.get("alliance_abbr") or "なし", "kid": row["kid"]}
                people[gid][short] = {"score": row["score"]}

    for kid, boards in raw.items():
        for board_key, short in EXTRA_BOARDS.items():
            for row in boards.get(board_key, []):
                _p = people.get(row["governor_id"])
                if _p is not None:
                    _p[short] = {"score": row["score"]}

    threshold_key = BOARD_KEYS[threshold_board]
    qualifying = {gid: p for gid, p in people.items() if threshold_key in p and p[threshold_key]["score"] > threshold}

    def ingroup_rank(key):
        scored = [(gid, p[key]["score"]) for gid, p in qualifying.items() if key in p]
        scored.sort(key=lambda x: -x[1])
        return {gid: i + 1 for i, (gid, _) in enumerate(scored)}, len(scored)

    ranks = {}
    counts = {}
    for short in BOARD_KEYS.values():
        ranks[short], counts[short] = ingroup_rank(short)

    results = []
    for gid, p in qualifying.items():
        r = {"gid": gid, "name": p["name"], "tag": p["tag"], "kid": p["kid"]}
        total = 0
        best = None
        for short in BOARD_KEYS.values():
            rank = ranks[short].get(gid, counts[short] + 1)
            r[short] = p.get(short)
            r[f"{short}_rank"] = ranks[short].get(gid)
            total += rank
            if gid in ranks[short]:
                best = rank if best is None else min(best, rank)
        for _xs in EXTRA_SHORTS + ["forest"]:
            r[_xs] = p.get(_xs)
        r["total"] = total
        r["best"] = best if best is not None else total
        results.append(r)

    results.sort(key=lambda x: (x["total"], x["best"]))
    for i, r in enumerate(results, start=1):
        r["rank"] = i
    return results, counts


def _recompute_total(people):
    """総合順位 = 試練・ペット・マスター・研究 の4つの順位の合計（昇順）。研究が無い人は最下位扱い"""
    keys = ["trial_rank", "pet_rank", "master_rank", "rpw_rank"]
    worst = {k: sum(1 for p in people if p.get(k)) + 1 for k in keys}
    for p in people:
        rs = [p.get(k) for k in keys]
        p["total"] = sum(r if r else worst[k] for r, k in zip(rs, keys))
        have = [r for r in rs if r]
        p["best"] = min(have) if have else p["total"]
    people.sort(key=lambda x: (x["total"], x["best"]))
    for i, p in enumerate(people, start=1):
        p["rank"] = i


def fetch_power(people):
    """対象者の宝石・領主装備の総力を /players/stats で50人ずつ取得し、抽出グループ内の総力順位を付ける（総合順位には使わない）"""
    stats = {}
    pending = [p["gid"] for p in people]
    for attempt in range(4):
        nxt = []
        for i in range(0, len(pending), 50):
            chunk = pending[i:i + 50]
            d = get("/players/stats", {"ids": ",".join(map(str, chunk)), "wait": 20})
            if not d:
                nxt += chunk
                continue
            for pl in d.get("players", []):
                if pl.get("stats"):
                    stats[int(pl["governor_id"])] = pl["stats"]
            nxt += [g for g in chunk if g not in stats]
            time.sleep(1)
        pending = nxt
        print(f"  総力取得 試行{attempt + 1}: 未取得 {len(pending)}")
        if not pending:
            break
        time.sleep(10)
    for key, short, _label, _stage in PWCOLS:
        for p in people:
            v = ((stats.get(p["gid"]) or {}).get(key) or {}).get("value")
            p[short] = {"score": v} if v is not None else None
        scored = sorted([p for p in people if p[short]], key=lambda x: -x[short]["score"])
        for i, p in enumerate(scored, start=1):
            p[short + "_rank"] = i
        for p in people:
            p.setdefault(short + "_rank", None)
    _recompute_total(people)


def pw_text(p, short, stage_short):
    """総力 (ステージ) 例: 38.3M (38-1)。取れない方は省く"""
    power = p.get(short)
    st = stage_text(p.get(stage_short))
    if power and st:
        return f"{abbreviate(power['score'])} ({st})"
    if power:
        return abbreviate(power["score"])
    if st:
        return f"— ({st})"
    return None


def pw_cell(p, short, stage_short, rank_key):
    t = pw_text(p, short, stage_short)
    if t is None:
        return '<td class="num na blk">—</td><td class="num na">N/A</td>'
    return f'<td class="num blk">{rk(p.get(rank_key))}</td><td class="num">{t}</td>'


def pw_block(label, p, short, stage_short, rank_key):
    t = pw_text(p, short, stage_short)
    if t is None:
        return f'<div class="stat-block na">{label}<br><b>—</b></div>'
    return f'<div class="stat-block">{label}<br><b>{p.get(rank_key) or "—"}</b><span class="score">{t}</span></div>'


def pw_m(label, p, short, stage_short, rank_key):
    t = pw_text(p, short, stage_short)
    if t is None:
        return f'<span class="na">{label}N/A</span>'
    return f'{label}{p.get(rank_key) or "—"}<span class="score">・{t}</span>'


def group_alliances(people):
    alliances = {}
    for p in people:
        alliances.setdefault(p["tag"], []).append(p)
    alliance_list = []
    for tag, members in alliances.items():
        members_sorted = sorted(members, key=lambda m: m["rank"])
        alliance_list.append((tag, members_sorted, members_sorted[0]["rank"]))
    alliance_list.sort(key=lambda a: a[2])
    for i, (tag, members, _) in enumerate(alliance_list, start=1):
        for m in members:
            m["a_rank"] = i
    return alliance_list


def esc(s):
    return H.escape(str(s))


def abbreviate(n):
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)


def metric_cell(rank, entry, compact=False):
    if entry is None:
        return '<td class="num na blk">—</td><td class="num na">N/A</td>'
    score = abbreviate(entry["score"]) if compact else f'{entry["score"]:,}'
    return f'<td class="num blk">{rk(rank)}</td><td class="num">{score}</td>'


def metric_stat_block(label, rank, entry, compact=False):
    if entry is None:
        return f'<div class="stat-block na">{label}<br><b>—</b></div>'
    score = abbreviate(entry["score"]) if compact else f'{entry["score"]:,}'
    return f'<div class="stat-block">{label}<br><b>{rank}</b><span class="score">{score}</span></div>'


def metric_m_stats(label, rank, entry, compact=False):
    if entry is None:
        return f'<span class="na">{label}N/A</span>'
    score = abbreviate(entry["score"]) if compact else f'{entry["score"]:,}'
    return f'{label}{rank}<span class="score">・{score}</span>'


def build_fragments(people, alliance_list):
    table_rows = []
    for p in people:
        is_me = p["kid"] == MY_KID
        cls = "trow-top" if p["rank"] <= 3 else ""
        if is_me:
            cls = (cls + " row-me").strip()
        cls_attr = f' class="{cls}"' if cls else ''
        name_html = esc(p["name"]) + (' <span class="me-tag">自分</span>' if is_me else '')
        table_rows.append(
            f'<tr{cls_attr}><td class="num rankcell">{rk(p["rank"])}</td>'
            f'<td class="num">{p["kid"]}</td>'
            f'<td><span class="tag">{esc(p["tag"])}</span></td>'
            f'<td class="num">{rk(p["a_rank"])}</td>'
            f'<td>{name_html}</td>'
            f'{metric_cell(p["trial_rank"], p["trial"])}'
            f'{pw_cell(p, "pet", "forest", "pet_rank")}'
            f'{pw_cell(p, "rpw", "nexus", "rpw_rank")}'
            f'{pw_cell(p, "gpw", "molten", "gpw_rank")}'
            f'{pw_cell(p, "cpw", "crystal", "cpw_rank")}'
            f'{metric_cell(p["master_rank"], p["master"], compact=True)}'
            f'{stage_cells(p)}'
            f'</tr>'
        )

    mobile_rows = []
    for p in people:
        is_me = p["kid"] == MY_KID
        cls = "top" if p["rank"] <= 3 else ""
        if is_me:
            cls = (cls + " row-me").strip()
        cls_attr = f' {cls}' if cls else ''
        name_html = esc(p["name"]) + (' <span class="me-tag">自分</span>' if is_me else '')
        mobile_rows.append(
            f'<div class="p-row{cls_attr}"><span class="p-rank">{p["rank"]}</span>'
            f'<div class="p-main"><div class="p-topline"><span class="tag">{esc(p["tag"])}</span>'
            f'<span class="p-name">{name_html}</span></div>'
            f'<div class="p-subline"><span>鯖{p["kid"]}</span><span>同盟順位{p["a_rank"]}</span></div></div>'
            f'<div class="p-stats">'
            f'{metric_stat_block("試練", p["trial_rank"], p["trial"])}'
            f'{pw_block("ペット", p, "pet", "forest", "pet_rank")}'
            f'{pw_block("研究", p, "rpw", "nexus", "rpw_rank")}'
            f'{pw_block("領主装備", p, "gpw", "molten", "gpw_rank")}'
            f'{pw_block("宝石", p, "cpw", "crystal", "cpw_rank")}'
            f'{metric_stat_block("マスター", p["master_rank"], p["master"], compact=True)}'
            f'</div>'
            f'<div class="p-stats">{stage_blocks(p)}</div>'
            f'</div>'
        )

    alliance_cards = []
    for i, (tag, members, best) in enumerate(alliance_list, start=1):
        kid = members[0]["kid"]
        is_me_alliance = any(m["kid"] == MY_KID for m in members)
        tag_html = f'<span class="tag">{esc(tag)}</span>' if tag != "なし" else '<span class="tag none">なし</span>'
        card_cls = ' me-alliance' if is_me_alliance else ''
        me_badge = ' <span class="me-tag">自分たちの同盟</span>' if is_me_alliance else ''
        body_rows = []
        for m in members:
            stats = (
                f'{metric_m_stats("試練", m["trial_rank"], m["trial"])}<br>'
                f'{pw_m("ペット", m, "pet", "forest", "pet_rank")}<br>'
                f'{pw_m("研究", m, "rpw", "nexus", "rpw_rank")}<br>'
                f'{pw_m("領主装備", m, "gpw", "molten", "gpw_rank")}<br>'
                f'{pw_m("宝石", m, "cpw", "crystal", "cpw_rank")}<br>'
                f'{metric_m_stats("マスター", m["master_rank"], m["master"], compact=True)}<br>'
                f'{stage_line(m)}'
            )
            body_rows.append(
                f'<div class="m-row"><span class="m-rank">{m["rank"]}</span>'
                f'<span class="m-name">{esc(m["name"])}</span>'
                f'<span class="m-stats">{stats}</span></div>'
            )
        alliance_cards.append(
            f'<div class="a-card{card_cls}">'
            f'<div class="a-head"><div class="a-head-left"><span class="a-rank">{i}</span>{tag_html}{me_badge}</div>'
            f'<span class="a-meta">{len(members)}名・鯖{kid}</span></div>'
            f'<div class="a-body">{"".join(body_rows)}</div>'
            f'</div>'
        )

    return "\n".join(table_rows), "\n".join(mobile_rows), "\n".join(alliance_cards)


HEAD = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="robots" content="noindex, nofollow">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{scope_s} 総合ランキング</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Rajdhani:wght@500;600;700&family=Work+Sans:wght@400;500;600&family=JetBrains+Mono:wght@400;500;700&display=swap" rel="stylesheet">
<style>
  :root{{
    --bg:#eef1f2; --surface:#ffffff; --surface-2:#f3f5f7; --surface-3:#e9ecef;
    --ink:#1a2030; --ink-dim:#5b6478; --ink-faint:#8a93a6; --border:#dde1e6;
    --accent:#c1591f; --accent-strong:#a84413; --gold:#93752b; --gold-bg:#f1e6cc; --na:#b7bcc4;
    --shadow: 0 1px 2px rgba(20,24,32,0.06), 0 6px 20px rgba(20,24,32,0.05);
  }}
  @media (prefers-color-scheme: dark){{
    :root:not([data-theme="light"]){{
      --bg:#0f131b; --surface:#171d29; --surface-2:#1e2635; --surface-3:#242d3f;
      --ink:#eef1f7; --ink-dim:#93a0b8; --ink-faint:#5c6884; --border:#2a3348;
      --accent:#ef8a4c; --accent-strong:#ff9d5c; --gold:#d9b464; --gold-bg:#332a17; --na:#4a536b;
      --shadow: 0 1px 2px rgba(0,0,0,0.3), 0 10px 30px rgba(0,0,0,0.35);
    }}
  }}
  :root[data-theme="dark"]{{
    --bg:#0f131b; --surface:#171d29; --surface-2:#1e2635; --surface-3:#242d3f;
    --ink:#eef1f7; --ink-dim:#93a0b8; --ink-faint:#5c6884; --border:#2a3348;
    --accent:#ef8a4c; --accent-strong:#ff9d5c; --gold:#d9b464; --gold-bg:#332a17; --na:#4a536b;
    --shadow: 0 1px 2px rgba(0,0,0,0.3), 0 10px 30px rgba(0,0,0,0.35);
  }}
  *{{box-sizing:border-box;}}
  body{{ margin:0; background:var(--bg); color:var(--ink); font-family:"Work Sans","Yu Gothic UI","Hiragino Kaku Gothic ProN","Noto Sans JP",sans-serif; -webkit-font-smoothing:antialiased; }}
  .page{{ max-width:min(1600px,100%); margin:0 auto; padding:28px 16px 80px; }}
  .back-top{{ display:inline-block; font-size:13px; color:var(--ink-faint); text-decoration:none; margin-right:14px; margin-bottom:10px; }}
  .back-top:hover{{ text-decoration:underline; }}
  .eyebrow-row{{ display:flex; flex-wrap:wrap; gap:8px; margin-bottom:16px; }}
  .pill{{ display:inline-flex; align-items:center; gap:6px; font-family:"Rajdhani","Yu Gothic UI",sans-serif; font-weight:600; font-size:0.75rem; letter-spacing:0.06em; text-transform:uppercase; padding:5px 11px; border-radius:999px; background:var(--surface-2); color:var(--ink-dim); border:1px solid var(--border); }}
  .pill.accent{{ color:var(--accent); border-color:color-mix(in srgb, var(--accent) 40%, var(--border)); }}
  h1{{ font-family:"Rajdhani","Yu Gothic UI","Hiragino Kaku Gothic ProN",sans-serif; font-weight:700; font-size:clamp(1.6rem, 6vw, 2.3rem); letter-spacing:0.01em; line-height:1.15; margin:0 0 10px; text-wrap:balance; }}
  .lede{{ color:var(--ink-dim); font-size:0.92rem; line-height:1.7; margin:0 0 22px; }}
  .lede b{{ color:var(--ink); font-weight:600; }}
  .stats{{ display:grid; grid-template-columns:repeat(2,1fr); gap:1px; background:var(--border); border:1px solid var(--border); border-radius:12px; overflow:hidden; margin-bottom:26px; box-shadow:var(--shadow); }}
  .stat{{ background:var(--surface); padding:12px 14px; }}
  .stat .n{{ font-family:"JetBrains Mono", ui-monospace, monospace; font-size:1.3rem; font-weight:700; font-variant-numeric:tabular-nums; }}
  .stat .l{{ margin-top:2px; font-size:0.7rem; color:var(--ink-faint); }}
  .jump{{ display:flex; gap:8px; margin-bottom:26px; }}
  .jump a{{ font-family:"Rajdhani","Yu Gothic UI",sans-serif; font-weight:600; font-size:0.8rem; color:var(--ink-dim); text-decoration:none; padding:6px 12px; border-radius:8px; background:var(--surface); border:1px solid var(--border); }}
  section{{ margin-bottom:40px; }}
  .sec-head{{ display:flex; align-items:baseline; gap:10px; margin-bottom:4px; }}
  .sec-num{{ font-family:"JetBrains Mono", ui-monospace, monospace; color:var(--accent); font-weight:700; font-size:0.95rem; }}
  h2{{ font-family:"Rajdhani","Yu Gothic UI","Hiragino Kaku Gothic ProN",sans-serif; font-weight:700; font-size:1.2rem; margin:0; }}
  .sec-sub{{ color:var(--ink-faint); font-size:0.78rem; margin:5px 0 16px; line-height:1.6; }}
  .board{{ background:var(--surface); border:1px solid var(--border); border-radius:12px; box-shadow:var(--shadow); overflow:hidden; }}
  .p-row{{ display:flex; align-items:flex-start; gap:10px; padding:10px 12px; border-bottom:1px solid var(--border); flex-wrap:wrap; }}
  .p-row:last-child{{ border-bottom:none; }}
  .p-row:hover{{ background:var(--surface-2); }}
  .p-row.top{{ box-shadow: inset 3px 0 0 var(--accent); background:var(--surface-2); }}
  .p-rank{{ font-family:"JetBrains Mono", ui-monospace, monospace; font-weight:700; font-size:1rem; color:var(--ink-dim); min-width:1.7em; text-align:right; padding-top:2px; flex-shrink:0; }}
  .p-row.top .p-rank{{ color:var(--accent-strong); }}
  .p-main{{ flex:1 1 180px; min-width:0; display:flex; flex-direction:column; gap:3px; }}
  .p-topline{{ display:flex; align-items:center; gap:6px; flex-wrap:wrap; }}
  .p-name{{ font-weight:600; font-size:0.92rem; color:var(--ink); overflow-wrap:anywhere; }}
  .p-subline{{ font-size:0.72rem; color:var(--ink-faint); font-family:"Rajdhani","Yu Gothic UI",sans-serif; display:flex; gap:8px; flex-wrap:wrap; }}
  .tag{{ display:inline-block; font-family:"Rajdhani","Yu Gothic UI",sans-serif; font-weight:600; font-size:0.74rem; background:var(--gold-bg); color:var(--gold); padding:1px 8px; border-radius:6px; }}
  .tag.none{{ background:var(--surface-3); color:var(--ink-faint); }}
  .p-stats{{ flex-basis:100%; display:flex; gap:14px; justify-content:space-between; padding-left:2.1em; margin-top:4px; font-size:0.74rem; color:var(--ink-faint); text-align:center; }}
  .p-stats .stat-block{{ flex:1 1 0; }}
  .p-stats .stat-block b{{ display:block; font-family:"JetBrains Mono", ui-monospace, monospace; font-weight:700; font-size:0.88rem; color:var(--ink-dim); font-variant-numeric:tabular-nums; }}
  .p-stats .na b{{ color:var(--na); }}
  .p-stats .score{{ display:block; font-family:"JetBrains Mono", ui-monospace, monospace; font-size:0.68rem; color:var(--ink-faint); margin-top:1px; }}
  @media (max-width:480px){{ .p-row{{ padding:10px 10px; }} }}
  .mobile-only{{ display:block; }}
  .desktop-only{{ display:none; }}
  @media (min-width:760px){{ .mobile-only{{ display:none; }} .desktop-only{{ display:block; }} }}
  /* overflow-x:auto だけだとCSS仕様上overflow-yも自動でauto扱いになり、
     ページ全体スクロールに対するposition:stickyが効かなくなるため、
     高さを区切って要素自身をスクロールコンテナにし、その中でヘッダーを固定する */
  .table-wrap{{ overflow:auto; max-height:75vh; border:1px solid var(--border); border-radius:12px; box-shadow:var(--shadow); background:var(--surface); }}
  table{{ width:auto; border-collapse:collapse; }}
  thead th{{ position:sticky; top:0; z-index:10; background:var(--surface-2); color:var(--ink-dim); font-family:"Rajdhani","Yu Gothic UI",sans-serif; font-weight:600; font-size:0.68rem; letter-spacing:0; text-align:left; text-transform:uppercase; padding:6px 5px; border-bottom:1px solid var(--border); white-space:nowrap; }}
  th.grp.num{{ text-align:center; border-bottom:1px solid var(--border); }}
  th.blk, td.blk{{ border-left:2px solid var(--border); }}
  tr.sub-row th{{ top:var(--h1,34px); }}
  .rk{{ display:inline-flex; align-items:center; justify-content:center; width:1.55em; height:1.55em; border-radius:50%; border:2px solid #c9ced6; background:#fff; color:#333; font-weight:700; font-size:.85em; line-height:1; }}
  .rk.r1{{ border-color:#d4a017; background:#ffe48a; color:#6b4e00; }}
  .rk.r2{{ border-color:#9aa3ad; background:#e3e7ec; color:#444; }}
  .rk.r3{{ border-color:#b87333; background:#f1cfb3; color:#6a3b12; }}
  tbody td:nth-child(5){{ white-space:normal; max-width:11em; }}
  tbody td.blk, tr.sub-row th.blk, tbody td:nth-child(1), tbody td:nth-child(2), tbody td:nth-child(4){{ width:1%; padding-left:4px; padding-right:4px; }}
  th.num, td.num{{ text-align:right; font-variant-numeric:tabular-nums; }}
  tbody td{{ padding:5px 5px; font-size:0.78rem; border-bottom:1px solid var(--border); white-space:nowrap; }}
  tbody tr:last-child td{{ border-bottom:none; }}
  tbody tr:hover td{{ background:var(--surface-2); }}
  td.rankcell{{ font-family:"JetBrains Mono", ui-monospace, monospace; font-weight:700; }}
  tr.trow-top td.rankcell{{ color:var(--accent-strong); }}
  tr.trow-top{{ box-shadow: inset 3px 0 0 var(--accent); }}
  tr.row-me td, .p-row.row-me, .m-row.row-me{{ background:color-mix(in srgb, var(--accent) 14%, var(--surface)); }}
  .me-tag{{ display:inline-block; font-family:"Rajdhani","Yu Gothic UI",sans-serif; font-weight:700; font-size:0.68rem; background:var(--accent); color:#fff; padding:1px 6px; border-radius:999px; margin-left:4px; vertical-align:middle; }}
  .note{{ color:var(--ink-faint); font-size:0.76rem; line-height:1.7; margin-top:12px; }}
  .legend{{ font-family:"Rajdhani","Yu Gothic UI",sans-serif; font-size:0.76rem; color:var(--ink-faint); margin:0 0 14px; line-height:1.6; }}
  .alliance-grid{{ display:grid; grid-template-columns:1fr; gap:12px; }}
  @media (min-width:640px){{ .alliance-grid{{ grid-template-columns:1fr 1fr; }} }}
  @media (min-width:1000px){{ .alliance-grid{{ grid-template-columns:repeat(3,1fr); }} }}
  @media (min-width:1300px){{ .alliance-grid{{ grid-template-columns:repeat(4,1fr); }} }}
  .m-stats{{ flex-shrink:1; max-width:100%; overflow-wrap:anywhere; }}
  @media (min-width:1000px){{ .m-stats{{ flex-basis:100%; text-align:left; margin-left:0; }} }}
  .a-card{{ background:var(--surface); border:1px solid var(--border); border-radius:12px; box-shadow:var(--shadow); overflow:hidden; }}
  .a-card.me-alliance{{ border:1px solid var(--accent); box-shadow: 0 0 0 1px var(--accent), var(--shadow); }}
  .a-head{{ display:flex; align-items:center; justify-content:space-between; gap:10px; padding:10px 12px; background:var(--surface-2); border-bottom:1px solid var(--border); }}
  .a-head-left{{ display:flex; align-items:center; gap:8px; }}
  .a-rank{{ font-family:"JetBrains Mono", ui-monospace, monospace; font-weight:700; font-size:0.76rem; color:var(--accent); background:var(--surface); border:1px solid var(--border); border-radius:6px; padding:2px 6px; min-width:1.6em; text-align:center; }}
  .a-meta{{ font-size:0.7rem; color:var(--ink-faint); font-family:"Rajdhani",sans-serif; }}
  .a-body{{ padding:4px 12px 8px; }}
  .m-row{{ display:flex; align-items:flex-start; justify-content:space-between; gap:8px; padding:7px 0; border-bottom:1px solid var(--border); font-size:0.82rem; flex-wrap:wrap; }}
  .m-row:last-child{{ border-bottom:none; }}
  .m-name{{ color:var(--ink); flex:1 1 60%; min-width:0; overflow-wrap:anywhere; }}
  .m-rank{{ font-family:"JetBrains Mono", ui-monospace, monospace; font-weight:700; color:var(--ink-dim); font-size:0.78rem; flex-shrink:0; margin-right:4px; }}
  .m-stats{{ flex-shrink:0; text-align:right; font-size:0.72rem; color:var(--ink-faint); line-height:1.5; margin-left:auto; }}
  .na{{ color:var(--na); }}
  footer{{ margin-top:48px; padding-top:16px; border-top:1px solid var(--border); color:var(--ink-faint); font-size:0.74rem; line-height:1.8; }}
  a{{ color:var(--accent); }}
</style>
</head>
"""

BODY = """<body>
<div class="page">

  {back_links}
  <div class="eyebrow-row">
    <span class="pill accent">Kingshot</span>
    <span class="pill">{scope_pill}</span>
    <span class="pill">データ更新: {fetched_at}</span>
  </div>

  <h1>{scope_s} 総合ランキング（API版）</h1>
  <p class="lede">
    MightPulse API（<a href="https://api.mightpulse.com/">api.mightpulse.com</a>）から{scope_s}の全{kid_count}王国分「秘境の試練」「マスター全体総力」「ペット」ランキングを直接取得し、<b>秘境の試練の上位100人</b>を抽出。試練・マスター・ペット・研究の4つの順位を合わせた<b>総合順位</b>で並べています。
  </p>

  <div class="stats">
    <div class="stat"><div class="n">{people_count}</div><div class="l">抽出プレイヤー数（試練上位100人）</div></div>
    <div class="stat"><div class="n">{alliance_count}</div><div class="l">同盟数</div></div>
  </div>

  <div class="jump">
    <a href="#list">① 一覧</a>
    <a href="#alliances">② 同盟別</a>
  </div>

  <section id="list">
    <div class="sec-head"><span class="sec-num">01</span><h2>一覧（総合ランキング順）</h2></div>
    <p class="sec-sub">試練・マスター・ペットの数字はこの抽出グループ内での順位（APIから取得した実スコアで算出）。総合順位は試練・マスター・ペット・研究の4つを合わせて評価した順位です（ペット・研究は総力ベース）。</p>

    <div class="desktop-only table-wrap">
    <table>
    <thead>
    <tr>
      <th class="num" rowspan="2">総合<br>順位</th>
      <th class="num" rowspan="2">鯖(#)</th>
      <th rowspan="2">同盟</th>
      <th class="num" rowspan="2">同盟<br>順位</th>
      <th rowspan="2">名前</th>
      <th class="num grp blk" colspan="2">試練</th><th class="num grp blk" colspan="2">ペット</th><th class="num grp blk" colspan="2">研究</th><th class="num grp blk" colspan="2">領主装備</th><th class="num grp blk" colspan="2">宝石</th><th class="num grp blk" colspan="2">マスター</th>
      <th class="num blk" rowspan="2">闘技場<br>ステージ</th>
    </tr>
    <tr class="sub-row"><th class="num sub blk">順位</th><th class="num sub">ステージ数</th><th class="num sub blk">順位</th><th class="num sub">総力 (ステージ)</th><th class="num sub blk">順位</th><th class="num sub">総力 (ステージ)</th><th class="num sub blk">順位</th><th class="num sub">総力 (ステージ)</th><th class="num sub blk">順位</th><th class="num sub">総力 (ステージ)</th><th class="num sub blk">順位</th><th class="num sub">総合力</th></tr>
    </thead>
    <tbody>
{table_rows}
    </tbody>
    </table>
    <script>(function(){{var r=document.querySelector('thead tr');if(r)document.documentElement.style.setProperty('--h1',r.offsetHeight+'px');}})();</script>
    </div>

    <div class="board mobile-only">
{mobile_rows}
    </div>
    <p class="note">※ 各王国の「上位100位以内」をAPIから取得した上で閾値超の人を抽出しています{truncate_note}。同盟タグが無い人は「なし」として扱っています。</p>
  </section>

  <section id="alliances">
    <div class="sec-head"><span class="sec-num">02</span><h2>同盟でグルーピング</h2></div>
    <p class="legend">同盟のベスト総合順位が高い順に並べ、同盟内はメンバーを総合順位順に表示。</p>

    <div class="alliance-grid">
{alliance_cards}
    </div>
  </section>

  <footer>
    出典：MightPulse API（<a href="https://api.mightpulse.com/">api.mightpulse.com</a>）/v1/kingdoms/{{kid}}/ranks エンドポイント（board=mystic_trial, master_power, pet_power）を{scope_s}の全王国分取得・集計。データ更新日時: {fetched_at}。
  </footer>

</div>
</body>
</html>
"""


def indent(s, n):
    pad = " " * n
    return "\n".join(pad + line for line in s.splitlines())


def next_season_number(index_path):
    """index.html中の既存「Season N」見出しを探し、最大値+1を返す（無ければ1）"""
    if not os.path.exists(index_path):
        return 1
    text = Path(index_path).read_text(encoding="utf-8")
    nums = [int(n) for n in re.findall(r'<h2 class="season">Season\s*(\d+)</h2>', text)]
    return max(nums) + 1 if nums else 1


def add_card_to_season_index(index_path, label_prefix, season_label, title, desc, href, is_me=False):
    """◯◯-index.html の該当Season見出しの下にカードを追加する（無ければ新規セクションを作る）"""
    if not os.path.exists(index_path):
        print(f"  ⚠ {index_path} が見つからないため、まとめページへのカード追加はスキップしました。")
        return
    text = Path(index_path).read_text(encoding="utf-8")
    today = jst_today().isoformat()
    badge = '\n    <span class="me-badge">自分の鯖</span>' if is_me else ''
    card = (
        f'  <a class="tool-card" href="{href}">{badge}\n'
        f'    <div class="icon">📊</div>\n'
        f'    <div class="title">{title}</div>\n'
        f'    <div class="desc">{desc}</div>\n'
        f'    <div class="date">{today}</div>\n'
        f'  </a>\n'
    )
    season_heading = f'<h2 class="season">{season_label}</h2>'
    if season_heading in text:
        m = re.search(re.escape(season_heading) + r'\s*<div class="grid">\n', text)
        if not m:
            print(f"  ⚠ {season_label} の見出しは見つかりましたが、直後の <div class=\"grid\"> が見つかりませんでした。")
            return
        text = text[:m.end()] + card + text[m.end():]
    else:
        # 新しいシーズンは先頭（<div class="sub">の直後）に挿入し、常に最新シーズンが一番上に来るようにする
        new_section = f'\n{season_heading}\n<div class="grid">\n{card}</div>\n'
        m = re.search(r'<div class="sub">.*?</div>\s*\n', text, flags=re.DOTALL)
        if not m:
            print(f"  ⚠ {os.path.basename(index_path)} に <div class=\"sub\"> が見つかりませんでした。")
            return
        text = text[:m.end()] + new_section + text[m.end():]
    Path(index_path).write_text(text, encoding="utf-8")
    print(f"  🔗 {label_prefix}に追加: {season_label}")


def main():
    ap = argparse.ArgumentParser(description="MightPulse APIで鯖範囲／鯖リストの総合ランキングHTMLを生成")
    ap.add_argument("--from", dest="kid_lo", type=int, help="開始鯖番号（連続範囲指定）")
    ap.add_argument("--to", dest="kid_hi", type=int, help="終了鯖番号（連続範囲指定）")
    ap.add_argument("--kids", default=None, help="鯖番号をカンマ区切りで直接指定（ブロックなど連続しない範囲用）。例: 759,762,765")
    ap.add_argument("--label", default=None, help="表示・ファイル名に使う名称（省略時は範囲/リストから自動生成）。例: 第14ブロック")
    ap.add_argument("--threshold", type=int, default=2900, help="抽出する最低ステージ数（試練）。デフォルト2900")
    ap.add_argument("--threshold-board", default="mystic_trial", choices=list(BOARD_KEYS), help="閾値を適用するボード")
    ap.add_argument("--category", default=None, choices=["flame-dragon", "holy-sword-league"],
                     help="出力先カテゴリ。省略時は --kids なら holy-sword-league、--from/--to なら flame-dragon")
    ap.add_argument("--season", default=None, help="holy-sword-league用のシーズンフォルダ名（例: Season2）。省略時はholy-sword-league直下に出力")
    ap.add_argument("--out", default=None, help="出力HTMLパス（省略時はキングショットHTML配下のカテゴリフォルダに自動命名）")
    ap.add_argument("--no-index-update", action="store_true", help="カテゴリのまとめページ（◯◯-index.html）へのカード自動追加をしない")
    args = ap.parse_args()

    if args.kids:
        kid_list = sorted(set(int(x.strip()) for x in args.kids.split(",") if x.strip()))
        scope = args.label or f"{len(kid_list)}王国"
        file_scope = args.label or f"{kid_list[0]}-{kid_list[-1]}鯖{len(kid_list)}王国"
        category = args.category or "holy-sword-league"
    elif args.kid_lo is not None and args.kid_hi is not None:
        if args.kid_lo > args.kid_hi:
            print("❌ --from は --to 以下にしてください")
            return
        kid_list = list(range(args.kid_lo, args.kid_hi + 1))
        scope = args.label or f"{args.kid_lo}–{args.kid_hi}"
        file_scope = args.label or f"{args.kid_lo}-{args.kid_hi}鯖"
        category = args.category or "flame-dragon"
    else:
        print("❌ --from/--to か --kids のどちらかを指定してください")
        return

    # 表題用: ラベル指定時は「ラベル（範囲鯖）」、未指定時は「範囲鯖」（鯖の二重表記を避ける）
    if args.kids:
        scope_s = args.label or f"{len(kid_list)}王国"
        scope_pill = scope_s if args.label else f"鯖 {scope}"
    else:
        rng = f"{args.kid_lo}〜{args.kid_hi}鯖"
        scope_s = f"{args.label}（{rng}）" if args.label else f"{args.kid_lo}–{args.kid_hi}鯖"
        scope_pill = args.label or f"鯖 {scope}"

    if not API_KEY:
        print("❌ MIGHTPULSE_API_KEY が .env に設定されていません。")
        return

    print(f"📡 {scope}（{len(kid_list)}王国）× 3ボードを取得します...")
    raw, truncated = fetch_all(kid_list)

    print(f"\n🧮 集計中（閾値: {args.threshold_board} > {args.threshold}）...")
    people, counts = merge_and_rank(raw, args.threshold, args.threshold_board)
    fetch_power(people)
    if os.environ.get('PW_LIMIT'):
        people = people[:int(os.environ['PW_LIMIT'])]
    alliance_list = group_alliances(people)
    print(f"抽出: {len(people)}人 / {len(alliance_list)}同盟")

    table_rows, mobile_rows, alliance_cards = build_fragments(people, alliance_list)

    truncate_note = ""
    if truncated:
        truncate_note = f"（{len(truncated)}件の王国×ボードで取得上限100件に達しており、取りこぼしの可能性があります）"

    event_prefix = "炎龍の覇者" if category == "flame-dragon" else "聖剣リーグ"
    filename = f"{event_prefix}_総合ランキング_{file_scope}_API版_{jst_today().strftime('%Y%m%d')}.html"

    # TOP・カテゴリ一覧への戻りリンク（--outでの任意パス指定時は深さが読めないので付けない）
    back_links_html = ""
    if args.out and os.path.basename(os.path.dirname(os.path.abspath(args.out))) == "kingdom-816":
        back_links_html = '<a class="back-top" href="../ranking/index.html">← ランキングTOP</a>'
    if not args.out or os.path.dirname(os.path.abspath(args.out)) == os.path.join(SITE_DIR, "flame-dragon"):  # Actions では flame-dragon フォルダ直下に出すので、戻りリンクを付ける
        if category == "flame-dragon":
            back_links_html = '<a class="back-top" href="../index.html">← TOP</a> <a class="back-top" href="flame-dragon-index.html">← 炎龍 ランキングまとめ</a>'
        else:
            depth_prefix = "../../" if args.season else "../"
            index_href = "../holy-sword-league-index.html" if args.season else "holy-sword-league-index.html"
            back_links_html = f'<a class="back-top" href="{depth_prefix}index.html">← TOP</a> <a class="back-top" href="{index_href}">← 聖剣リーグ ランキングまとめ</a>'

    head = HEAD.format(scope=scope, scope_s=scope_s)
    body = BODY.format(
        scope=scope, scope_s=scope_s, scope_pill=scope_pill, kid_count=len(kid_list),
        threshold=args.threshold, people_count=len(people), alliance_count=len(alliance_list),
        table_rows=indent(table_rows, 4), mobile_rows=indent(mobile_rows, 6),
        alliance_cards=indent(alliance_cards, 6), truncate_note=truncate_note,
        today=jst_today().isoformat(), fetched_at=datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M"), back_links=back_links_html,  # fetched_at は日本時間（Actions はUTC）
    )

    if args.out:
        out_path = args.out
    elif category == "flame-dragon":
        out_dir = os.path.join(SITE_DIR, "flame-dragon")
        out_path = os.path.join(out_dir, filename)
    else:  # holy-sword-league
        out_dir = os.path.join(SITE_DIR, "holy-sword-league", args.season) if args.season else os.path.join(SITE_DIR, "holy-sword-league")
        out_path = os.path.join(out_dir, filename)

    # 環境ごとの設定（config.js）を読み込む。サイトをテスト環境（test/）にコピーしたときは、ここで背景の目印が付く
    rel_config = os.path.relpath(os.path.join(SITE_DIR, "config.js"), os.path.dirname(os.path.abspath(out_path))).replace(os.sep, "/")
    head = head.replace('<meta name="robots" content="noindex, nofollow">\n',
                        '<meta name="robots" content="noindex, nofollow">\n<script src="' + rel_config + '"></script>\n', 1)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(head + body)

    print(f"\n✅ 出力: {out_path}")

    is_me = MY_KID in kid_list

    if not args.out and not args.no_index_update:
        desc = f"{len(people)}人・{len(alliance_list)}同盟（MightPulse API版）"
        if category == "flame-dragon":
            index_path = os.path.join(SITE_DIR, "flame-dragon", "flame-dragon-index.html")
            season_label = f"Season {args.season}" if args.season else f"Season {next_season_number(index_path)}"
            href = filename
            title = f"{scope_s} 総合ランキング（API版）"
            add_card_to_season_index(index_path, "flame-dragon/flame-dragon-index.html", season_label, title, desc, href, is_me=is_me)
        else:
            index_path = os.path.join(SITE_DIR, "holy-sword-league", "holy-sword-league-index.html")
            season_label = args.season or f"Season{next_season_number(index_path)}"
            href = f"{args.season}/{filename}" if args.season else filename
            title = args.label or scope
            add_card_to_season_index(index_path, "holy-sword-league/holy-sword-league-index.html", season_label, title, desc, href, is_me=is_me)


if __name__ == "__main__":
    main()
