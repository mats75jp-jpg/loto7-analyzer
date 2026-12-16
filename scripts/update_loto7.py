#!/usr/bin/env python3
"""ロト7の当選番号を公開ページから取得し、data/loto7.csv を更新する。

- 本数字・ボーナス数字: ロトナンバーズの履歴ページ（全回の一覧表）から取得する。
- セット球: 公式の機械可読な発表がないため、うまさくの次回予想ページに載る
  「前回のセット球」が取れた場合だけ、最新回に補う。取れなければ空欄のままにする
  （推測で埋めることはしない）。
- 既存の行（特に入力済みのセット球）は上書きしない。新しく増えた回だけ足す。
"""
import csv
import datetime
import io
import re
import sys
import urllib.request

HISTORY_URL = "https://lotto-japan.com/loto7-history.html"
CSV_PATH = "data/loto7.csv"
HEADER = ["回号", "日付", "セット", "数字1", "数字2", "数字3", "数字4", "数字5",
          "数字6", "数字7", "ボーナス1", "ボーナス2"]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as res:
        return res.read().decode("utf-8", errors="replace")


def parse_history(html):
    """一覧表の行「| 回次 | 日付 | 本数字7個 | ボーナス2個 |」を取り出す。"""
    draws = {}
    for m in re.finditer(
            r"\|\s*(\d{1,4})\s*\|\s*(\d{4})/(\d{1,2})/(\d{1,2})\s*\|\s*"
            r"([\d ]+?)\s*\|\s*([\d ]+?)\s*\|", html):
        draw_no = int(m.group(1))
        date = f"{int(m.group(2)):04d}-{int(m.group(3)):02d}-{int(m.group(4)):02d}"
        main = [int(x) for x in m.group(5).split()]
        bonus = [int(x) for x in m.group(6).split()]
        if len(main) == 7 and len(bonus) == 2 and len(set(main)) == 7 \
                and all(1 <= n <= 37 for n in main + bonus):
            draws[draw_no] = [str(draw_no), date, ""] + \
                [str(n) for n in main] + [str(n) for n in bonus]
    return draws


def try_fetch_set_for_latest(latest_no, latest_date):
    """次回予想ページ（抽せん翌週分）に載る前回セット球を試す。失敗したら None。"""
    try:
        d = datetime.date.fromisoformat(latest_date)
        # 次回抽せん日は最新回の7日後（金曜）
        nxt = d + datetime.timedelta(days=7)
        url = ("https://blog.umasaku.com/loto/loto7spc/"
               f"loto7-next-{nxt.strftime('%Y%m%d')}/")
        html = fetch(url)
        m = re.search(r"([A-E])セット球", html)
        if m:
            return m.group(1)
    except Exception as e:  # 取れないのは想定内。空欄のままにする。
        print(f"set-ball fetch skipped: {e}", file=sys.stderr)
    return None


def main():
    existing = {}
    try:
        with open(CSV_PATH, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                existing[int(row["回号"])] = [row[h] for h in HEADER]
    except FileNotFoundError:
        pass

    html = fetch(HISTORY_URL)
    fetched = parse_history(html)
    if not fetched:
        print("no draws parsed; aborting without changes", file=sys.stderr)
        return 1

    merged = dict(existing)
    added = 0
    for no, row in fetched.items():
        if no not in merged:
            merged[no] = row
            added += 1
        else:
            # 既存行は数字だけ最新化し、セット球は既存値を守る
            old_set = merged[no][2]
            merged[no] = row[:2] + [old_set] + row[3:]

    latest_no = max(merged)
    if not merged[latest_no][2]:
        s = try_fetch_set_for_latest(latest_no, merged[latest_no][1])
        if s:
            merged[latest_no][2] = s

    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(HEADER)
    for no in sorted(merged, reverse=True):
        w.writerow(merged[no])
    new_text = out.getvalue()

    old_text = None
    try:
        with open(CSV_PATH, encoding="utf-8") as f:
            old_text = f.read()
    except FileNotFoundError:
        pass
    if old_text != new_text:
        with open(CSV_PATH, "w", encoding="utf-8", newline="") as f:
            f.write(new_text)
        print(f"updated: total={len(merged)} added={added} latest={latest_no}")
    else:
        print(f"no change: total={len(merged)} latest={latest_no}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
