#!/usr/bin/env python3
"""ロト7の当選番号を公開ページから取得し、data/loto7.csv を更新する。

- 本数字・ボーナス数字: ロトナンバーズの履歴ページ（一覧表）から取得する。
  ページはHTMLの表なので、タグを取り除いたテキストから
  「回号 日付 本数字7個 ボーナス2個」の並びを取り出す。
- セット球: 公式の機械可読な発表がないため、うまさくの次回予想ページに載る
  「前回のセット球」が取れた場合だけ補う。直近数回分までさかのぼって
  空欄を埋めにいく。取れなければ空欄のままにする（推測で埋めない）。
- 既存の行（特に入力済みのセット球）は上書きしない。
  取得した数字が既存行と食い違う場合は既存行を守り、警告を出す。
"""
import csv
import datetime
import html as html_lib
import io
import re
import sys
import urllib.request

HISTORY_URL = "https://lotto-japan.com/loto7-history.html"
CSV_PATH = "data/loto7.csv"
HEADER = ["回号", "日付", "セット", "数字1", "数字2", "数字3", "数字4", "数字5",
          "数字6", "数字7", "ボーナス1", "ボーナス2"]
# セット球の空欄を埋めにいくのは直近この回数まで（相手サイトへの負荷対策）
SET_BACKFILL_DRAWS = 6


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as res:
        return res.read().decode("utf-8", errors="replace")


def _valid(draw_no, y, mo, d, nums):
    """回号・日付・数字9個（本数字7＋ボーナス2）が妥当か確かめる。"""
    if not (1 <= draw_no <= 2000) or len(nums) != 9:
        return None
    main, bonus = nums[:7], nums[7:]
    if main != sorted(main) or len(set(main)) != 7:
        return None
    if len(set(bonus)) != 2 or set(bonus) & set(main):
        return None
    if not all(1 <= n <= 37 for n in nums):
        return None
    try:
        date = datetime.date(y, mo, d)
    except ValueError:
        return None
    if date < datetime.date(2013, 4, 1):  # ロト7開始（2013年4月）より前は誤読
        return None
    return [str(draw_no), date.isoformat(), ""] + [str(n) for n in nums]


def parse_history(page_html):
    """一覧表から「回号 日付 本数字7個 ボーナス2個」を取り出す。"""
    draws = {}

    # まず元のHTMLのまま、区切り文字（|）形式があれば拾う
    for m in re.finditer(
            r"\|\s*(\d{1,4})\s*\|\s*(\d{4})/(\d{1,2})/(\d{1,2})\s*\|\s*"
            r"([\d ]+?)\s*\|\s*([\d ]+?)\s*\|", page_html):
        nums = [int(x) for x in (m.group(5) + " " + m.group(6)).split()]
        row = _valid(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                     int(m.group(4)), nums)
        if row:
            draws.setdefault(int(m.group(1)), row)

    # HTMLの表形式: タグを空白に置き換えたテキストから並びを取り出す。
    # 例) 707 2026/12/11 8 12 15 17 21 31 37 5 16
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", page_html))
    sep = r"[\s,\[\]\"'|]+"
    for m in re.finditer(
            r"(?<!\d)(\d{1,4})" + sep +
            r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})" +
            r"((?:" + sep + r"\d{1,2}){9})(?!\d)", text):
        nums = [int(x) for x in re.findall(r"\d{1,2}", m.group(5))]
        row = _valid(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                     int(m.group(4)), nums)
        if row:
            draws.setdefault(int(m.group(1)), row)
    return draws


def try_fetch_set(draw_no, draw_date):
    """次回予想ページ（翌週分）に載る「前回＝この回」のセット球を試す。

    ページ内でこの回号の近くにある「Xセット球」だけを採用する。
    失敗したら None（空欄のまま）。
    """
    try:
        d = datetime.date.fromisoformat(draw_date)
        nxt = d + datetime.timedelta(days=7)  # 次回抽せん日（金曜）
        url = ("https://blog.umasaku.com/loto/loto7spc/"
               f"loto7-next-{nxt.strftime('%Y%m%d')}/")
        page = fetch(url)
        text = html_lib.unescape(re.sub(r"<[^>]+>", " ", page))
        text = re.sub(r"\s+", " ", text)
        # ロト7のセット球はA〜Jの10種類。ページ冒頭の「前回の抽選情報」欄
        # だけを見る（分析欄のセット球表記を誤って拾わないため）。
        # 欄内にこの回号があることを確認してから最初の「Xセット球」を採る。
        head = re.search(r"前回の抽選情報(.{0,1000})", text)
        if head and re.search(r"第\s*" + str(draw_no) + r"\s*回", head.group(1)):
            m = re.search(r"([A-J])\s*セット球", head.group(1))
            if m:
                return m.group(1)
        print(f"set-ball not found for draw {draw_no}", file=sys.stderr)
    except Exception as e:  # 取れないのは想定内。空欄のままにする。
        print(f"set-ball fetch skipped for draw {draw_no}: {e}",
              file=sys.stderr)
    return None


def main():
    existing = {}
    try:
        with open(CSV_PATH, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                existing[int(row["回号"])] = [row[h] for h in HEADER]
    except FileNotFoundError:
        pass

    fetched = parse_history(fetch(HISTORY_URL))
    if not fetched:
        print("no draws parsed; aborting without changes", file=sys.stderr)
        return 1

    merged = dict(existing)
    added = 0
    for no, row in fetched.items():
        if no not in merged:
            merged[no] = row
            added += 1
        elif merged[no][3:] != row[3:] or merged[no][1] != row[1]:
            # 既存行と食い違う場合は既存を守る（取得元の誤読対策）
            print(f"warning: draw {no} differs from existing row; "
                  "keeping existing", file=sys.stderr)

    # 直近数回のセット球の空欄を埋めにいく
    sets_filled = 0
    for no in sorted(merged, reverse=True)[:SET_BACKFILL_DRAWS]:
        if not merged[no][2]:
            s = try_fetch_set(no, merged[no][1])
            if s:
                merged[no][2] = s
                sets_filled += 1

    latest_no = max(merged)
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
        print(f"updated: total={len(merged)} added={added} "
              f"sets_filled={sets_filled} latest={latest_no}")
    else:
        print(f"no change: total={len(merged)} latest={latest_no}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
