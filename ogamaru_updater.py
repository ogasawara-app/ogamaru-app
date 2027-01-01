#!/usr/bin/env python3
"""
おがさわら丸・ははじま丸 公式情報自動取得 & 通知スクリプト (Ver.1.6)
----------------------------------------------------------------
修正内容 (Ver.1.6):
- 東京宝島うみそら便の実ページ文字列
  「母島 沖港 [運航] [運航] [その他情報あり] ※運航状況が「[条件付運航]」の場合：…」
  を正確に解析するよう全面改修:
  1. 「※運航状況が「...」の場合：」以降の定型注釈を完全にカット
  2. 画像altタグ（[運航] / [条件付運航] / [欠航] / [その他情報あり] 等）を構造的に判定
     - 全ての運航アイコンが [運航] で欠航・条件付アイコンが無ければ「通常運航」と判定
       （「[その他情報あり]」や注釈文の「[条件付運航]」に惑わされない）
     - 実際に欠航・条件付・時間変更アイコンがある場合は、備考欄の端的な本文のみを抽出
"""

import argparse
import hashlib
from http.client import HTTPException
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.request import Request, urlopen
from urllib.parse import urljoin
from urllib.error import URLError, HTTPError

from bs4 import BeautifulSoup
from schedule_timing import SHIPS, checked_at, daytime, due_ships, morning_retry_due, morning_window, timestamp
import adaptive_watch as watch
from hahajima_rules import complete_hahajima_report, planned_hahajima_times

JST = timezone(timedelta(hours=9))

SOURCES = {
    "ogamaru_info": "https://www.ogasawarakaiun.co.jp/info/",
    "ogamaru_next": "https://www.ogasawarakaiun.co.jp/info/?page_id=9",
    "ogamaru_service": "https://www.ogasawarakaiun.co.jp/service/",
    "hahajima_service": "https://www.ogasawarakaiun.co.jp/service/hahajima.html",
    "hahajima_status": "https://www.islandaccess.metro.tokyo.lg.jp/traffic/hahajima/",
    "hahajima_operator": "https://www.tokaikisen.co.jp/schedule/",
}

ALERT_KEYWORDS = [
    "変更", "遅延", "欠航", "繰り上げ", "繰り下げ", "延発",
    "代船", "台風", "抜港", "運休", "時間変更", "臨時", "早発", "延期", "繰上げ", "繰下げ"
]

OUTPUT_JSON = Path("schedule_data.json")
USER_AGENT = "Mozilla/5.0 (compatible; OgamaruScheduleBot/1.6; +https://ogasawara-app.github.io/)"


def fetch_html(url: str, timeout: int = 15, *, attempts=3) -> str:
    # Retry temporary network/server errors, not permanent client errors or 429.
    for attempt in range(attempts):
        try:
            req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*", "Cache-Control": "no-cache", "Pragma": "no-cache"})
            with urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace")
        except HTTPError as exc:
            if exc.code not in (408, 500, 502, 503, 504) or attempt+1 == attempts or (exc.headers and exc.headers.get("Retry-After")):
                raise
        except (URLError, TimeoutError, ConnectionError):
            if attempt+1 == attempts:
                raise
        time.sleep(2 ** attempt)


def valid_next(text):
    return bool(re.search(DATE_RE, text) and re.search(r"おがさわら丸|父島|東京|竹芝", text)
                and re.search(r"発|着|欠航|運休|変更|未定|判断|決定", text))


def parse_ogamaru_next(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    main = soup.select_one("article, .entry-content, main, #main") or soup.body
    text = main.get_text(" ", strip=True) if main else soup.get_text(" ", strip=True)
    return unicodedata.normalize("NFKC", re.sub(r"\s+", " ", text))[:4000]


def notice_date(value):
    if not value: return None
    value = value.strip()
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return (d.astimezone(JST) if d.tzinfo else d).date().isoformat()
    except ValueError:
        m = re.search(r'(\d{4})[年./-](\d{1,2})[月./-](\d{1,2})', value)
        if m:
            try: return datetime(*map(int,m.groups())).date().isoformat()
            except ValueError: pass
    return None


def notice_clock(raw, title, day):
    """Only an explicit publication clock or a timezone-aware post timestamp."""
    label = unicodedata.normalize("NFKC", title)
    m = re.search(r"(\d{1,2})[月/](\d{1,2})日?(?:\(.{1,3}?\))?\s*(\d{1,2}):(\d{2})\s*発表", label)
    if day and m and "発表予定" not in label:
        d = datetime.fromisoformat(day).replace(tzinfo=JST)
        month, num, hour, minute = map(int, m.groups())
        if (month, num) == (d.month, d.day) and hour < 24 and minute < 60:
            return d.replace(hour=hour, minute=minute).isoformat()
    stamp = watch.timestamp((raw or "").strip().replace("Z", "+00:00"))
    return stamp.isoformat() if stamp else None


def parse_ogamaru_info(html: str) -> List[Dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    items: List[Dict[str, Any]] = []
    articles = soup.select("article, .post, .info-list li, .news-list li, .newsList:has(.newsTitle)")
    if not articles:
        for a in soup.select("a[href*='?p='], a[href*='/info/']"):
            title = a.get_text(" ", strip=True)
            if len(title) > 8:
                matched = [kw for kw in ALERT_KEYWORDS if kw in title]
                items.append({
                    "title": title,
                    "url": urljoin(SOURCES["ogamaru_info"], a.get("href", "")),
                    "body": "", "published_date": None, "source": "official_info",
                    "is_alert": len(matched) > 0,
                    "matched_keywords": matched,
                })
        return items[:10]

    for art in articles[:10]:
        title_el = art.select_one("h2, h3, .entry-title, a")
        title = title_el.get_text(" ", strip=True) if title_el else art.get_text(" ", strip=True)[:80]
        link_el = (title_el if title_el and title_el.name == "a" else title_el.select_one("a[href]") if title_el else None) or art.select_one("a[href]")
        url = urljoin(SOURCES["ogamaru_info"], link_el["href"]) if link_el else SOURCES["ogamaru_info"]
        date_el = art.select_one("time, .entry-date, .post-date, .published, .newsDate")
        raw_date = (date_el.get("datetime") or date_el.get_text(" ", strip=True)) if date_el else None
        published = notice_date(raw_date)
        body_text = "" if "newsList" in art.get("class", []) else art.get_text(" ", strip=True)
        matched = [kw for kw in ALERT_KEYWORDS if kw in title or kw in body_text]
        items.append({
            "title": title,
            "url": url,
            "body": body_text[:4000], "published_date": published, "source": "official_info",
            "posted_iso": notice_clock(raw_date, title, published),
            "is_alert": len(matched) > 0,
            "matched_keywords": matched,
        })
    return items


def strip_umisora_boilerplate(text: str) -> str:
    """
    東京宝島うみそら便のページ内の定型注釈・凡例・連絡先を完全に除去する。
    """
    # 1. Cut off explanatory notes ("※運航状況が「...」の場合：..." etc.)
    cleaned = re.split(
        r"(?:※\s*運航状況が|【運航状況のご案内について】|本ページの情報に基づく|大型客船は|☏|TEL|電話|受付時間|お問い合わせ)",
        text,
    )[0]

    # 2. Remove repeated legend strings
    legend_patterns = [
        r"\[?\s*条件付就航\s*[・･]\s*時間変更\s*[・･]\s*ダイヤ変更\s*[・･]\s*その他情報あり\s*\]?",
        r"\[?\s*条件付就航\s*[・･]\s*その他情報あり\s*\]?",
        r"\[?\s*欠航\s*[・･]\s*運休\s*\]?",
        r"\[?\s*運航\s*\(\s*予定\s*\)\s*\]?",

    ]
    for pat in legend_patterns:
        cleaned = re.sub(pat, " ", cleaned)

    return re.sub(r"\s+", " ", cleaned).strip()


def parse_hahajima_status(html: str) -> Dict[str, str]:
    """
    東京宝島うみそら便（母島）のステータスと端的な変更内容を抽出する (Ver.1.6)。
    - 画像altタグ（[運航] / [欠航] / [条件付運航] / [時間変更] / [その他情報あり] 等）と本文を分離して判定
    - 「※運航状況が「[条件付運航]」の場合：…」のような定型説明文は完全に除外
    - 「[その他情報あり]」が付いていても実際の便ステータスがすべて「[運航]」なら「通常運航」を返す
    - 実際に欠航・条件付・時間変更がある場合は、装飾タグを除いた端的な内容だけを返す
    """
    if not html or not html.strip():
        return {"status": "確認不能", "is_alert": "false", "reason": "empty_html", "source_url": SOURCES["hahajima_status"]}

    soup = BeautifulSoup(html, "html.parser")
    for el in soup.select(".legend, .icon-legend, .status-legend, .note-list"):
        el.decompose()

    for img in soup.find_all("img"):
        alt = (img.get("alt") or "").strip()
        if alt:
            img.replace_with(f" [{alt}] ")

    raw_text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))

    # Isolate "(ははじま丸)" block if present, otherwise "【母島】/母島 沖港" block
    ship_blocks = re.findall(r"[（(]ははじま丸[）)]\s*(.+?)(?=【|[（(][^）)]+丸[）)]|$)", raw_text)
    if ship_blocks:
        section_raw = " ".join(ship_blocks)
    else:
        m = re.search(r"(?:【母島】|母島\s*沖港)(.*)", raw_text)
        if not m:
            return {"status": "確認不能", "is_alert": "false", "reason": "hahajima_section_not_found", "source_url": SOURCES["hahajima_status"]}
        section_raw = m.group(1)

    # Strip boilerplate ("※運航状況が「[条件付運航]」の場合：..." and legends) BEFORE checking any keywords!
    cleaned = strip_umisora_boilerplate(section_raw)
    if not cleaned:
        return {"status": "確認不能", "is_alert": "false", "reason": "empty_after_boilerplate_strip", "source_url": SOURCES["hahajima_status"]}

    # Extract all bracketed icon tags like [運航], [欠航], [条件付運航], [時間変更], [その他情報あり]
    icon_tags = re.findall(r"\[([^\]]+)\]", cleaned)
    # Remove bracketed icon tags and port header to inspect actual human-written remarks
    plain_remarks = re.sub(r"\[[^\]]+\]", " ", cleaned)
    plain_remarks = re.sub(r"^(?:【母島】|母島\s*沖港)\s*", "", plain_remarks)
    plain_remarks = re.sub(r"[・･\*]+", " ", plain_remarks)
    plain_remarks = re.sub(r"\s+", " ", plain_remarks).strip()

    # Check if any icon tag indicates cancellation or conditional/time change
    has_cancel_tag = any(re.search(r"(欠航|運休(?!日))", t) for t in icon_tags)
    has_change_tag = any(re.search(r"(条件付|時間変更|時刻変更|ダイヤ変更|繰り上げ|繰り下げ|遅延)", t) for t in icon_tags)
    has_normal_tag = any(re.search(r"^(?:通常)?運航(?:\(予定\))?$", t) for t in icon_tags)

    if has_cancel_tag or re.search(r"(全便欠航|本日欠航|欠航決定|欠航|運休(?!日))", plain_remarks):
        summary = plain_remarks if plain_remarks else "欠航・運休"
        if len(summary) > 40:
            summary = summary[:39].rstrip() + "…"
        return {"status": summary, "is_alert": "true", "source_url": SOURCES["hahajima_status"]}

    if has_change_tag or re.search(r"(条件付|時間変更|時刻変更|ダイヤ変更|繰り上げ|繰り下げ|遅延|延発|抜港)", plain_remarks):
        # Build a concise string combining tag label (if not already in plain_remarks) + plain_remarks
        cond_tag = next((t for t in icon_tags if re.search(r"(条件付|時間変更|時刻変更|ダイヤ変更|繰り上げ|繰り下げ|遅延)", t)), "")
        if plain_remarks and cond_tag and cond_tag not in plain_remarks:
            summary = f"{cond_tag}（{plain_remarks}）"
        elif plain_remarks:
            summary = plain_remarks
        else:
            summary = cond_tag or "時刻変更・条件付"
        if len(summary) > 40:
            summary = summary[:39].rstrip() + "…"
        return {"status": summary, "is_alert": "true", "source_url": SOURCES["hahajima_status"]}

    if any(re.search(r"運航なし|運航無し|運休日", t) for t in icon_tags) or re.search(r"運航なし|運航無し|運休日", plain_remarks):
        return {"status": "一部運航・要確認" if has_normal_tag else "運航なし", "is_alert": "false", "source_url": SOURCES["hahajima_status"]}

    if has_normal_tag or re.fullmatch(r"通常運航|運航", plain_remarks):
        return {"status": "通常運航", "is_alert": "false", "source_url": SOURCES["hahajima_status"]}

    return {"status": "確認不能", "is_alert": "false", "source_url": SOURCES["hahajima_status"]}


# The operator links to Tokaikisen's daily sailing table. Read individual rows,
# their own publication timestamps, and remarks even when marked "就航".
REPORT_RE = re.compile(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日\s*(?:\([^)]*\))?\s*(\d{1,2}):(\d{2})\s*現在")
HAHA_CHANGE_RE = re.compile(r"変更|早出|早発|繰り[上下]げ|繰[上下]げ|遅延|延発|抜港|条件付|臨時")
HAHA_CANCEL_RE = re.compile(r"欠航|運休")
def report_timestamp(text, now):
    m = REPORT_RE.search(unicodedata.normalize("NFKC", text))
    if not m: return None
    try:
        dt = datetime(*map(int,m.groups()),tzinfo=JST)
        if dt.date() != now.date() or dt > now + timedelta(minutes=5): return None
        return dt.isoformat()
    except ValueError:
        return None

def today_operator_remarks(remarks, now):
    """A daily row can carry an advisory for another sailing date."""
    keep = []
    for part in re.split(r"[。\n;]", remarks):
        clause = re.sub(r"\s+", "", part).lstrip("※")
        date = re.match(DATE_RE, clause)
        target = resolve_date(*date.groups(), now) if date else None
        # Only discard an unambiguous, separately dated advisory. Keep
        # ranges, mixed dates, undated warnings and the row's own status.
        if not re.search(r"本日|今日|当日", clause):
            if target and target != now.date().isoformat() and not re.search(
                    DATE_RE + r"|\d+日|から|まで|[〜~・\-]", clause[date.end():]):
                continue
            if not date and re.match(r"^(?:明日|明後日|あす|あさって)", clause) and not re.search(DATE_RE, clause):
                continue
        keep.append(part)
    return "。".join(keep).strip("。 ")


def dated_haha_change(clause, direction, now):
    """Accept only explicit lists of sailing days and one definite departure."""
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", clause)).lstrip("※")
    token = r"(?:(?:\d{4}年)?\d{1,2}[月/])?\d{1,2}日?(?:\([月火水木金土日]\))?"
    match = re.fullmatch(
        rf"({token}(?:[・、,]{token})*|明日|明後日|あす|あさって)(?:は|の)?"
        r"([^0-9:～~〜]*?)(?:(\d{1,2})(?::|時)(\d{2})分?(?:発|出港)?[にへ](?:変更|繰り上げ|繰り下げ)|"
        r"(欠航|運休))(?:と)?(?:いたします|します|になります|となります|です|しました)?[!！]?", text)
    if not match:
        return []
    dates, context, hour, minute, cancel = match.groups()
    if re.search(r"未定|場合|可能性|予定|検討|調整|判断|条件|かも|から|まで|本日|今日|明日|当日|着|欠航|運休|[〜~-]", context):
        return []
    if ("母島" if direction == "out" else "父島") in context or "行" in context:
        return []
    if not cancel and (int(hour) > 23 or int(minute) > 59):
        return []
    targets = []
    if dates in ("明日", "明後日", "あす", "あさって"):
        targets.append((now.date() + timedelta(days=1 if dates in ("明日", "あす") else 2)).isoformat())
    else:
        for item in re.split("[・、,]", dates):
            full = re.fullmatch(DATE_RE, item)
            short = re.fullmatch(r"(\d{1,2})日(?:\([月火水木金土日]\))?", item)
            if full:
                target = resolve_date(*full.groups(), now)
            elif targets and short:
                target = resolve_date(*targets[-1].split("-")[:2], short[1], now)
            else:
                return []
            if not target or targets and target <= targets[-1]:
                return []
            targets.append(target)
    if any(day < now.date().isoformat() or direction not in (planned_hahajima_times(day) or {}) for day in targets):
        return []
    return [{"target_date": day, "direction": direction, "cancelled": bool(cancel),
             "departure": None if cancel else f"{int(hour):02d}:{minute}"} for day in targets]


def parse_hahajima_operator(html, now, advance=None):
    soup = BeautifulSoup(html, "html.parser")
    records = {}
    for row in soup.select("tr"):
        cells = [unicodedata.normalize("NFKC", x.get_text(" ",strip=True) + " " + " ".join(img.get("alt","") for img in x.select("img"))).strip() for x in row.find_all("td",recursive=False)]
        if len(cells) < 5 or not re.search(r"ははじま(?:丸|まる)", cells[2]): continue
        # The same route is labelled by either origin or destination.
        outbound = "父島発" in cells[1] or "母島行" in cells[1]
        inbound = "母島発" in cells[1] or "父島行" in cells[1]
        if outbound == inbound:
            continue
        direction = "out" if outbound else "back"
        published = None
        for prev in row.find_all_previous(string=True,limit=350):
            v = unicodedata.normalize("NFKC",str(prev))
            if REPORT_RE.search(v):
                published = report_timestamp(v,now)
                break
        if not published: continue
        raw_status = cells[4]
        remaining = []
        for clause in re.split(r"[。\n;]", " ".join(cells[5:])):
            changes = dated_haha_change(clause, direction, now)
            if advance is not None:
                advance.extend(dict(c, published_at=published) for c in changes
                               if c["target_date"] > now.date().isoformat())
            if not changes or any(c["target_date"] == now.date().isoformat() for c in changes):
                remaining.append(clause)
        remarks = today_operator_remarks("。".join(remaining), now)
        # Strip only a complete decorative wrapper; keep cancellation/change text.
        rest_status = re.sub(r"^(?:【\s*(運休日)\s*】|\[\s*(運休日)\s*\])$", "運休日", raw_status)
        rest_remarks = re.sub(r"^(?:【\s*(運休日)\s*】|\[\s*(運休日)\s*\])$", "運休日", remarks)
        # A scheduled holiday is not a cancellation or a time change.
        rest = (cells[0] in ("", "---", "--", "-") and
                (rest_status == "運休日" and rest_remarks in ("", "運休日") or
                 rest_status in ("", "---", "--", "-") and rest_remarks == "運休日"))
        cancelled = not rest and bool(HAHA_CANCEL_RE.search(raw_status))
        changed = not rest and bool(HAHA_CHANGE_RE.search(raw_status+" "+remarks) or HAHA_CANCEL_RE.search(remarks))
        normal = bool(re.fullmatch(r"(?:就航|運航|通常運航)(?:\s*\([^)]*\))?",raw_status))
        # Keep an unknown row if it contains an actual alert; never infer a departure.
        if not (normal or cancelled or changed or rest): continue
        m = re.fullmatch(r"(\d{1,2}):(\d{2})",cells[0])
        departure = None
        if m and int(m[1])<24 and int(m[2])<60 and normal and not cancelled:
            departure = f"{int(m[1]):02d}:{m[2]}"
        record = {"target_date":now.date().isoformat(),"direction":direction,"departure":departure,
                  "cancelled":cancelled,"is_alert":cancelled or changed,"scheduled_rest":rest,"status":raw_status,
                  "remarks":remarks[:500],"published_at":published,"source_url":SOURCES["hahajima_operator"]}
        old=records.get(direction)
        if not old or published>old["published_at"]: records[direction]=record
        elif published==old["published_at"] and record!=old:
            # Multiple or conflicting rows cannot be collapsed into a guessed sailing.
            records[direction]={**record,"departure":None,"cancelled":False,"scheduled_rest":False,"is_alert":True,"remarks":"同時刻の複数便・異なる情報あり。原文を確認"}
    return list(records.values())

def summarize_hahajima(operator_rows, metro, metro_current, previous, now, previous_rows=None):
    today = now.date().isoformat()
    rows = [r for r in operator_rows if r.get("target_date") == today]
    published = max((r.get("published_at") or "" for r in rows), default="")
    alerts = [r for r in rows if r["is_alert"]]
    primary = {"target_date": today, "source_url": SOURCES["hahajima_operator"], "published_at": published or None}
    if alerts:
        parts = [("父島発" if r["direction"] == "out" else "母島発") + " " + ("欠航・運休" if r["cancelled"] else (r["departure"] + "（変更情報あり）" if r["departure"] else "変更情報あり")) for r in alerts]
        return {**primary, "status": "／".join(parts), "is_alert": "true"}
    # Both directions explicitly report a holiday. Correct the old generic
    # false alert even when the publication timestamp has not changed.
    rest_day = {r["direction"] for r in rows if r.get("scheduled_rest")} == {"out", "back"}
    if rest_day and not (metro_current and metro.get("is_alert") == "true"):
        prior_status = previous.get("status", "")
        legacy_false_alert = prior_status in ("父島発 変更情報あり／母島発 変更情報あり", "母島発 変更情報あり／父島発 変更情報あり")
        prior_current_alert = previous.get("target_date") == today and previous.get("is_alert") == "true"
        if not prior_current_alert or legacy_false_alert or published > (previous.get("published_at") or ""):
            return {**primary, "status": "運航なし", "is_alert": "false"}
    # An incomplete or older primary report cannot clear an existing alert.
    prior_alert = previous.get("target_date") == today and previous.get("is_alert") == "true"
    complete = complete_hahajima_report(rows, today)
    # Clear prior alerts only with newer reports for every previously affected leg.
    affected = [r for r in (previous_rows or []) if r.get("target_date") == today and r.get("is_alert")]
    by_direction = {r["direction"]: r for r in rows}
    if affected:
        recovered = all(r["direction"] in by_direction and
                        (by_direction[r["direction"]].get("published_at") or "") >
                        (r.get("published_at") or previous.get("published_at") or "") for r in affected)
    else:
        # Older snapshots may lack leg details; do not guess the affected direction.
        recovered = {r["direction"] for r in rows} == {"out", "back"} and published > (previous.get("published_at") or "")
    if prior_alert and (not complete or not recovered):
        return {**previous, "status": "前回の変更情報あり（最新未確認）", "stale": True}
    # The primary operator's complete current report does not depend on a
    # second source being available. If they disagree, expose the conflict.
    if complete:
        if metro_current and metro.get("is_alert") == "true":
            return {**primary, "status": "東海汽船と補助情報に相違あり（要確認）", "is_alert": "true",
                    "secondary_status": metro.get("status")}
        return {**primary, "status": "通常運航", "is_alert": "false"}
    # A supplementary source can flag a change, but cannot establish normal service.
    if metro_current and metro.get("is_alert") == "true":
        return {**metro, "target_date": today}
    if metro_current and metro.get("status") == "運航なし" and not rows:
        return {**metro, "target_date": today}
    return {**primary, "status": "確認不能", "is_alert": "false"}

# Only accept dates, ports and times in the same clause. Do not guess a voyage
# from a headline, a Tokyo time, or a multi-date free-form notice.
DATE_RE = r"(?:(\d{4})年\s*)?(\d{1,2})[/月]\s*(\d{1,2})日?(?:\s*[（(][^）)]{1,4}[）)])?"
TIME_RE = r"(\d{1,2})\s*[:時]\s*(\d{2})分?"

def resolve_date(year, month, day, now_jst):
    try:
        if year:
            return datetime(int(year), int(month), int(day)).date().isoformat()
        candidates = []
        for y in (now_jst.year-1, now_jst.year, now_jst.year+1):
            try: candidates.append(datetime(y, int(month), int(day)).date())
            except ValueError: pass
        if not candidates: return None
        return min(candidates, key=lambda d: abs((d-now_jst.date()).days)).isoformat()
    except ValueError:
        return None


def extract_schedule_updates(text: str, now_jst: datetime) -> List[Dict[str, str]]:
    results = {}
    dates = list(re.finditer(DATE_RE, text))
    for i, m in enumerate(dates):
        clause = text[m.end():dates[i+1].start() if i+1 < len(dates) else len(text)]
        clause = re.split(r"[。\n]", clause)[0]
        # Official next-sailing format: 12/1(火) 父島 15時00分発
        direct = re.match(r"\s*(?:の\s*)?父島\s*" + TIME_RE + r"\s*(発|着|出港|入港)", clause)
        # Explicit change/restoration format: 12月1日の父島出港時刻を15時00分から13時00分に変更
        change = re.match(r"\s*(?:の\s*)?父島\s*(出港|入港)(?:時刻)?(?:を|は|が)?\s*(.*)", clause)
        if direct:
            hour, minute, kind = direct.groups()
            if re.search(r"欠航|運休|未定|中止|変更の可能性|予定を変更", clause):
                continue
        elif change:
            kind, tail = change.groups()
            if not re.search(r"変更|繰り上げ|繰り下げ|延発|遅延|戻|復旧", tail) or re.search(r"欠航|運休|未定|可能性|場合|検討", tail):
                continue
            if watch.has_decision(tail):
                continue
            times = re.findall(TIME_RE, tail)
            after = re.search(r"(?:から|→|⇒)\s*" + TIME_RE, tail)
            if after and len(times) == 2:
                hour, minute = after.groups()
            elif len(times) == 1:
                hour, minute = times[0]
            else:
                continue
        else:
            continue
        date = resolve_date(*m.groups(), now_jst)
        if not date or int(hour) > 23 or int(minute) > 59:
            continue
        kind = "dep" if kind in ("発", "出港") else "arr"
        results[(date, kind)] = {"target_date": date, "type": kind, "new_time": f"{int(hour):02d}:{int(minute):02d}"}
    return list(results.values())


def extract_cancellations(text, now_jst):
    pair = joint_cancel_days(text, now_jst)
    results = [{"target_date": pair[1], "type":"dep"}] if pair else []
    for m in re.finditer(DATE_RE + r"\s*(?:の\s*)?父島\s*(出港|入港)(?:便|予定)?(?:は|を|が)?\s*(?:欠航|運休)(?:です|します|となります|決定|。|$)", text):
        date = resolve_date(*m.groups()[:3], now_jst)
        if date:
            results.append({"target_date": date, "type": "dep" if m.group(4) == "出港" else "arr"})
    return results


# Tokyo is a separate leg. Never put these facts in the Chichijima dep/arr lists.
TOKYO_PORT = r"(?:東京(?:港)?(?:\(竹芝(?:桟橋|客船ターミナル)?\)|竹芝(?:桟橋)?)?|竹芝(?:桟橋|客船ターミナル)?)"
TOKYO_CLOCK = r"(?:(?:午前|午後)?\d{1,2}(?::\d{2}|時(?:\d{1,2}分|半)?))(?!\d)"
TOKYO_OUT = r"(?:出港|出航|出発|発(?!表))"
TOKYO_CHANGE = r"(?:変更|繰り?[上下]げ|早発|延発|延期|遅延|戻|復旧)"
TOKYO_LEG = re.compile(
    r"(?:の)?(?:おがさわら丸|おが丸)?(?:の)?(?:"
    + TOKYO_PORT + r"(?:" + TOKYO_CLOCK + r")?" + TOKYO_OUT +
    r"|" + TOKYO_CLOCK + TOKYO_PORT + TOKYO_OUT + r")(?:予定)?(?:便|日時|時刻|時間|日)?")
TOKYO_UNCERTAIN = re.compile(r"未定|可能性|検討|調整中|場合|おそれ|判断|条件付|見合わせ|決まり次第|臨時便|増便|追加便")


# Resolve only an explicit common cancellation. Both dated legs must be present.
_JOINT_CANCEL = re.compile(
    DATE_RE + r"(?:の)?" + TOKYO_PORT + r"(?:" + TOKYO_CLOCK + r")?" + TOKYO_OUT +
    r"(?:便)?(?:・|、|および|及び|と)" + DATE_RE +
    r"(?:の)?父島(?:" + TOKYO_CLOCK + r")?" + TOKYO_OUT +
    r"(?:便)?(?:は|を|が)(?:いずれも|ともに)?(?:欠航|運休)"
    r"(?:となります|とします|します|いたします|です|決定)?(?=$|[。、!！】(])")


def joint_cancel_days(value, now):
    text = watch.compact(value)
    if re.search(r"ははじま丸|はは丸|母島|条件付|可能性|検討|発表予定|未定|取り消|取消|撤回", text) or watch.PENDING.search(text):
        return None
    m = _JOINT_CANCEL.search(text)
    if not m:
        return None
    tokyo = resolve_date(*m.groups()[:3], now)
    chichi = resolve_date(*m.groups()[3:], now)
    if tokyo and chichi and 1 <= (datetime.fromisoformat(chichi)-datetime.fromisoformat(tokyo)).days <= 7:
        return tokyo, chichi
    return None


def notice_without_clock(value):
    return re.sub(r"[(~〜]?\d{1,2}[/月]\d{1,2}日?(?:\(.{1,3}?\))?\s*\d{1,2}:\d{2}\s*発表(?!予定)[)~〜]?",
                  "", unicodedata.normalize("NFKC", value))


def tokyo_time(value):
    m = watch.CLOCK.fullmatch(value)
    if not m:
        return None
    amp, hour, minutes, colon = m.groups()
    h, minute = int(hour), int(minutes or colon or (30 if value.endswith("半") else 0))
    if amp:
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if amp == "午後" else 0)
    return f"{h:02d}:{minute:02d}" if h < 24 and minute < 60 else None


def extract_tokyo_departures(text, now):
    rows = []
    for line in re.split(r"[。！？\n]", unicodedata.normalize("NFKC", text)):
        # Keep day and clock separate in "1/6 11:00 東京発".
        line = re.sub(r"(\d{1,2}/\d{1,2})\s+(?=\d{1,2}[:時])", r"\1日", line)
        line = watch.compact(line)
        if watch.PENDING.search(line) or TOKYO_UNCERTAIN.search(line) or watch.has_decision(line):
            continue
        pair = joint_cancel_days(line, now)
        if pair:
            row = {"target_date":pair[0], "cancelled":True}
            if row not in rows:
                rows.append(row)
            continue
        dates = list(re.finditer(DATE_RE, line))
        skip = -1
        for i, match in enumerate(dates):
            if i == skip:
                continue
            day = resolve_date(*match.groups(), now)
            part = line[match.end():dates[i+1].start() if i+1 < len(dates) else None]
            leg = TOKYO_LEG.match(part)
            if not day or not leg:
                continue
            tail = re.split(r"父島|母島|東京着|入港|到着|受付|乗船手続", part[leg.end():])[0]
            tail = re.sub(r"^(?:の)?(?:おがさわら丸|おが丸)(?:の出港時刻)?", "", tail)
            tail = re.sub(r"^の(?:出港)?(?:時刻|日時|時間)", "", tail)
            original = None
            clock = re.search(TOKYO_CLOCK, leg[0])
            time = clock[0] if clock else None
            if re.match(r"(?:は|を|が)?[、:]?(?:欠航|運休)(?:です|します|いたします|とな|とし|決定|[、(]|$)", tail):
                rows.append({"target_date": day, "cancelled": True})
                continue
            if re.search(r"欠航|運休|中止|取り消", tail):
                continue
            # Require a link between the two days. A second sailing is not a move.
            if i+1 < len(dates) and re.fullmatch(r"(?:を|は|から|→|⇒|変更後:?|は、|を、|から、|を変更し、)", part[leg.end():]):
                after = dates[i+1]
                dest = resolve_date(*after.groups(), now)
                value = line[after.end():dates[i+2].start() if i+2 < len(dates) else None]
                new = re.match(r"(?:の)?(?:" + TOKYO_PORT + r")?(" + TOKYO_CLOCK + r")(?:" + TOKYO_PORT + r")?(?:" + TOKYO_OUT + r"|に変更|へ変更|に延期|へ延期|に繰|へ繰|$)", value)
                if not dest or abs((datetime.fromisoformat(dest)-datetime.fromisoformat(day)).days) > 3:
                    continue
                if not new:
                    if dest != day and re.match(r"(?:へ|に)(?:延期|変更|繰り?[上下]げ)(?:します|いたします|とな|$)", value):
                        rows.append({"original_date":day, "target_date":dest, "cancelled":False})
                        skip = i+1
                    continue
                original, day, time, skip = day, dest, new[1], i+1
            else:
                change = re.match(r"(?:は|を|が)?[、:]?(?:" + TOKYO_CLOCK + r"(?:発)?(?:から|を|→|⇒))?"
                                  r"(" + TOKYO_CLOCK + r")(?:発)?(?:に|へ)?" + TOKYO_CHANGE, tail)
                arrow = re.match(r"(?:" + TOKYO_CLOCK + r")?(?:→|⇒)(" + TOKYO_CLOCK + r")(?:発)?$", tail)
                direct = re.fullmatch(r"[:は]?(" + TOKYO_CLOCK + r")(?:発|出港)?(?:の予定です|、|,)?", tail)
                if change or arrow or (direct and not clock):
                    time = (change or arrow or direct)[1]
                elif re.search(TOKYO_CHANGE + r"|から|→|⇒|変更前", tail) or "変更前" in line[max(0,match.start()-6):match.start()]:
                    continue
            if time and (formatted := tokyo_time(time)):
                row = {"target_date": day, "new_time": formatted, "cancelled": False}
                if original and original != day:
                    row["original_date"] = original
                if row not in rows:
                    rows.append(row)
    return rows


def tokyo_notice_rows(n, now):
    dates = n.get("target_dates") or []
    if notice_vessels(n) != {"oga"} or not dates:
        return []
    title, body = n.get("title") or "", n.get("body") or ""
    text = unicodedata.normalize("NFKC", title + "。" + body)
    if n.get("posted_iso"):
        text = notice_without_clock(text)
    if TOKYO_UNCERTAIN.search(text) or watch.PENDING.search(watch.compact(text)):
        return []
    if len(dates) == 1:
        prefix = datetime.fromisoformat(dates[0]).strftime("%Y年%m月%d日 ")
        text += "。" + "。".join(prefix + c.strip() for c in re.split(r"[。\n]", body))
    return [r for r in extract_tokyo_departures(text, now)
            if r["target_date"] in dates and (r["cancelled"] or r.get("original_date") or
                r.get("new_time") != "11:00" or re.search(r"戻|復旧|通常通り|定刻通り", text))]


def covered_tokyo_notice(n, data, now):
    """A dated Tokyo headline can refer to a precise change in the current timetable."""
    if notice_vessels(n) != {"oga"} or data.get("tokyo_conflict"):
        return False
    dates = set(n.get("target_dates") or [])
    title = watch.compact(n.get("title") or "")
    text = title + watch.compact(n.get("body") or "")
    if (not dates or not re.search(TOKYO_PORT + TOKYO_OUT, title)
            or re.search(r"父島|母島|ははじま丸|はは丸|再変更", text)
            or TOKYO_UNCERTAIN.search(text) or watch.PENDING.search(text)):
        return False
    for row in data.get("tokyo_departures", []):
        if not dates <= {row["target_date"],row.get("original_date")}:
            continue
        if row["cancelled"] != bool(re.search(r"欠航|運休", title)):
            continue
        if row in tokyo_notice_rows(n, now):
            return True
        for direct in extract_tokyo_departures(data.get("next_summary") or "",now):
            if (row["target_date"]==direct["target_date"] and row.get("new_time")==direct.get("new_time")
                    and row["cancelled"]==direct["cancelled"] and (row.get("original_date") or row.get("new_time")!="11:00")):
                return True
    return False


def collect_tokyo(summary, notices, previous, now):
    """Retain confirmed changes, but never recycle a routine 11:00 check."""
    today = now.date().isoformat()
    def key(r):
        return r.get("original_date") or r["target_date"]
    old = {key(r): r for r in previous if r.get("original_date") or r.get("new_time") != "11:00"}
    fresh = {}
    conflict = False
    html = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
    planned = set(re.findall(r"tokyoDep: '(\d{4}-\d{2}-\d{2})'", html))
    direct = extract_tokyo_departures(summary, now)
    if watch.PENDING.search(watch.compact(summary)) or watch.has_decision(summary):
        direct = [r for r in direct if r["cancelled"]]
    for r in direct + [row for n in notices for row in tokyo_notice_rows(n, now)]:
        day = r["target_date"]
        if not r.get("original_date") and day not in planned:
            # Only a unique adjacent sailing in the next-ship timetable can supply a missing origin.
            matches = [d for d in planned if abs((datetime.fromisoformat(d)-datetime.fromisoformat(day)).days) <= 2]
            if (len(matches) == 1 and len(direct) == 1 and r in direct
                    and not re.search(r"臨時便|増便|追加便|ははじま丸|はは丸", summary)):
                r = dict(r, original_date=matches[0])
        origin = key(r)
        if max(day, origin) < today:
            continue
        if origin in fresh and fresh[origin]["target_date"] == day and not (r["cancelled"] or fresh[origin]["cancelled"]):
            # A notice may name only the new date while the timetable supplies the time.
            if not r.get("new_time"):
                continue
            if not fresh[origin].get("new_time"):
                fresh[origin] = r
        if origin in fresh and fresh[origin] != r:
            conflict = True
        fresh[origin] = r
    if not conflict:
        old.update(fresh)
    return [old[k] for k in sorted(old)], conflict


def first_time_change(updates):
    return next((u for u in updates if u["new_time"] != ("11:00" if u["type"] == "arr" else "15:00")), None)


def bind_early_departure(updates, summary, today):
    """Bind a unique explicit Chichijima sailing to its scheduled stay."""
    deps = [u for u in updates if u["type"] == "dep"]
    if (len(deps) != 1 or watch.PENDING.search(watch.compact(summary))
            or re.search(r"臨時便|増便|追加便|ははじま丸|はは丸", summary)):
        return
    sailing = deps[0]["target_date"]
    if sailing < today:
        return
    html = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
    stays = re.findall(r"stayDates: +\[([^\]]*)\], chichiDep: '(\d{4}-\d{2}-\d{2})'", html)
    matches = [planned for dates, planned in stays if f"'{sailing}'" in dates]
    if len(matches) == 1:
        deps[0]["original_date"] = matches[0]


def merge_persisted_overrides(existing, new_override, today_str):
    # Explicit normal times supersede earlier changes; no inferred restoration.
    updates = new_override if isinstance(new_override, list) else ([new_override] if new_override else [])
    by_key = {}
    for item in list(existing) + updates:
        if isinstance(item, dict) and item.get("target_date") and item.get("type") in ("arr", "dep") and item.get("new_time"):
            by_key[(item.get("original_date", item["target_date"]), item["type"])] = dict(item)
    return sorted(by_key.values(), key=lambda x: (x["target_date"], x["type"]))


# Only dates in a change-related clause count as candidates, never the fetch date.
# An undated or ambiguous report is NOT classified as expired or confirmed.
CHANGE_RE = r"欠航|運休|変更|遅延|繰り?上げ|繰り?下げ|未定|条件付|延発|抜港|中止|代船|臨時|早発|延期"

# A closed date range has a calendar endpoint, unlike a sailing time range.
RANGE_END_RE = re.compile(r"\s*(?:[〜～~–—−-]|から)\s*(?:(?:(\d{4})年\s*)?(\d{1,2})[/月]\s*)?(\d{1,2})(?:日)?(?![\d:時分/])(?:\s*[（(][^）)]{1,4}[）)])?")
SHIP_RE = r"おがさわら丸|おが丸|ははじま丸|はは丸|父島|母島|東京|竹芝|出港|入港|出発|到着|発便|着便|運航|便"

def notice_target_dates(clause, anchor, published):
    clause = unicodedata.normalize("NFKC", clause)
    dates, uncertain = set(), False
    pos = 0
    while (m := re.search(DATE_RE, clause[pos:])) is not None:
        end = pos + m.end()
        first = resolve_date(*m.groups(), anchor) if m.group(1) or published else None
        if not first:
            uncertain = True
        suffix = clause[end:]
        r = RANGE_END_RE.match(suffix)
        if r:
            end += r.end()
            if first:
                a = datetime.fromisoformat(first).date()
                y, mo, day = r.groups()
                try:
                    month = int(mo) if mo else a.month
                    year = int(y) if y else a.year + int(month < a.month)
                    b = datetime(year, month, int(day)).date()
                    # A bare end day smaller than the start day is ambiguous.
                    if not 0 <= (b-a).days <= 62:
                        raise ValueError('ambiguous range')
                    dates.update((a+timedelta(days=i)).isoformat() for i in range((b-a).days+1))
                except ValueError:
                    uncertain = True
                    dates.add(first)
        else:
            if first: dates.add(first)
            if re.match(r"\s*(?:[〜～~–—−-]|から|以降|まで)", suffix): uncertain = True
        pos = end
    # Do not consider 07:30～09:30 an open date range.
    if re.search(r"以降|当面|しばらく|無期限|期間未定|期間不明|終了日未定|までの間", clause): uncertain = True
    return dates, uncertain

def classify_notices(items, now_jst):
    today = now_jst.date().isoformat()
    active, unresolved, past = [], [], []
    for item in items:
        if not item.get("is_alert"): continue
        item = dict(item)
        published = notice_date(item.get("published_date"))
        anchor = datetime.fromisoformat(published).replace(tzinfo=JST) if published else now_jst
        dates = set()
        ambiguous = False
        title = item.get("title") or ""
        if item.get("posted_iso"):
            # The clock in parentheses dates the announcement, not the voyage.
            title = notice_without_clock(title)
            if item.get("body"):
                item["body"] = notice_without_clock(item["body"])
        # A dated sailing headline provides context even if it says only "について".
        title_context = bool(re.search(SHIP_RE, title))
        for i, clause in enumerate(re.split(r"[。！？\n]", title + "。" + (item.get("body") or ""))):
            if not ((i == 0 and title_context) or (re.search(CHANGE_RE, clause) and (title_context or re.search(SHIP_RE, clause)))):
                continue
            found, uncertain = notice_target_dates(clause, anchor, published)
            dates.update(found)
            ambiguous |= uncertain
        item["target_dates"] = sorted(dates)
        if dates and not ambiguous and max(dates) < today:
            item["notice_state"] = "past_target"
            past.append(item)
        elif dates and not ambiguous:
            item["notice_state"] = "current_candidate"
            active.append(item)
        else:
            item["notice_state"] = "unresolved"
            unresolved.append(item)
    return active, unresolved, past


# Keep monitoring observations separate from the last confirmed presentation.
def notice_vessels(n):
    if "vessel" in n:
        return {"oga","haha"} if n["vessel"] == "both" else {n["vessel"]} if n["vessel"] in ("oga","haha") else {"oga"}
    title = n.get("title") or ""
    text = title if re.search(r"ははじま丸|おがさわら丸", title) else title + (n.get("body") or "")
    ships = set()
    if "ははじま丸" in text: ships.add("haha")
    if "おがさわら丸" in text: ships.add("oga")
    return ships or {"oga"}


def confirmed_notice(n, ship, now):
    if "confirmed_ships" in n: return ship in n["confirmed_ships"]
    dates = n.get("target_dates") or []
    if not dates: return False
    text = unicodedata.normalize("NFKC", (n.get("title") or "") + "。" + (n.get("body") or ""))
    # Never treat an old time mentioned in an undecided announcement as a new time.
    if re.search(r"未定|可能性|検討|決まり次第|調整中", text): return False
    if ship == "oga":
        # A single dated heading can supply context for the following port clause.
        contextual = text
        if len(dates) == 1:
            prefix = datetime.fromisoformat(dates[0]).strftime("%Y年%m月%d日 ")
            contextual += "。" + "。".join(prefix + c.strip() for c in re.split(r"[。\n]", n.get("body") or ""))
        facts = extract_schedule_updates(contextual, now) + extract_cancellations(contextual, now)
        facts += tokyo_notice_rows(n, now)
        return set(dates) <= {d for f in facts for d in (f["target_date"], f.get("original_date"))}
    # The dated notice must explicitly connect the port to the NEW time.
    time = r"(?:午前|午後)?\s*\d{1,2}\s*[:時]\s*\d{2}分?"
    if len(dates) != 1: return False
    return bool(re.search(r"(?:父島|母島)発(?:時刻)?\s*(?:を|は)?\s*" + time +
                          r"(?:\s*(?:を|から|→)\s*" + time + r")?\s*(?:\([^)]*\)\s*)?(?:に|へ)", text)
                or re.search(r"(?:全便|父島発|母島発)(?:便)?(?:は|を)?\s*欠航(?:です|します|となります|決定|。|$)", text))


def matches_early_notice(notice, moves, now):
    """A dated operator headline can corroborate, but cannot create, a move."""
    title = unicodedata.normalize("NFKC", notice.get("title") or "")
    text = title + "。" + (notice.get("body") or "")
    if notice.get("source") == "official_info" and "ははじま丸" not in title:
        original = re.search(DATE_RE + r"\s*父島\s*\d{1,2}:\d{2}発は、?1日早発となります", title)
        if original and not re.search(r"可能性|未定|検討|欠航|取消|再変更", text):
            old = resolve_date(*original.groups(), now)
            return bool(old and notice.get("target_dates") == [old] and any(
                u.get("original_date") == old and
                (datetime.fromisoformat(old)-datetime.fromisoformat(u["target_date"])).days == 1
                for u in moves))
    if (not re.search(r"おがさわら丸|おが丸", title) or
            re.search(r"欠航|運休|中止|未定|可能性|検討|取り消|取消|調整中|見合わせ", text)):
        return False
    match = re.search(DATE_RE + r"\s*(?:の)?父島(?:発|出港)に(?:変更|繰り?上げ)", title)
    if not match:
        # Some bulletins only say "early" in the headline and specify the
        # new sailing in the notice. Require the same day AND clock.
        body = unicodedata.normalize("NFKC", notice.get("body") or "")
        found = re.findall(DATE_RE + r"\s*父島発\s*(午前|午後)?(\d{1,2})時(\d{2})分\s*に変更", body)
        if len(found) != 1 or "早発" not in title:
            return False
        year, month, day, ap, h, m = found[0]
        if ap and not 1 <= int(h) <= 12:
            return False
        hour = int(h) if not ap else int(h) % 12 + (12 if ap == "午後" else 0)
        date = resolve_date(year, month, day, now)
        moves = [r for r in moves if r.get("new_time") == f"{hour:02d}:{m}"]
    else:
        date = resolve_date(*match.groups(), now)
    for move in moves:
        if not move.get("original_date") or date != move["target_date"]:
            continue
        if not set(notice.get("target_dates") or []) <= {date, move["original_date"]}:
            continue
        # Conflicting explicitly stated sailing times require further review.
        clocks = re.findall(r"(?:(午前|午後)\s*)?(\d{1,2})[:時](\d{2})分?\s*(?:発|出港)",
                            unicodedata.normalize("NFKC", text))
        for ap, h, m in clocks:
            hour = int(h) if not ap else int(h) % 12 + (12 if ap == "午後" else 0)
            if f"{hour:02d}:{m}" != move["new_time"]:
                return False
        return True
    return False


def paired_times(html, move, now):
    """Only accept an explicit before/after pair matching the next-sailing page."""
    text = watch.compact(BeautifulSoup(html, "html.parser").get_text(" ",strip=True))
    if re.search(r"未定|検討中|欠航|再変更|変更の可能性",text):
        return {}, None
    def day(d):
        dt = datetime.fromisoformat(d)
        return rf"0?{dt.month}月0?{dt.day}日(?:\(.\))?"
    target = move["target_date"]
    clock = r"((?:[01]?\d|2[0-3]):[0-5]\d)"
    pair = day(move["original_date"]) + clock + "父島発⇒" + day(target) + clock + "父島発"
    sailings = re.findall(pair,text)
    if len(sailings)!=1 or sailings[0][1].zfill(5)!=move["new_time"]:
        return {}, None
    arrival = {}
    tokyo = re.findall(r"東京着⇒" + DATE_RE + clock + r"東京着",text)
    if len(tokyo)==1:
        y,m,d,at=tokyo[0]
        dst=resolve_date(y,m,d,now)
        if dst and target < dst <= move["original_date"]:
            arrival = {"tokyo_arrival":dst, "tokyo_time":at.zfill(5)}
    leg = day(target)+r"[^。日]{0,85}?"+clock+"母島発→"+clock+"父島着⇒"+clock+"母島発→"+clock+"父島着"
    returns = re.findall(leg, text.split("ははじま丸の運航変更")[-1])
    if "ははじま丸の運航変更" not in text or len(returns)!=1:
        return arrival, None
    old,_,dep,arr = (v.zfill(5) for v in returns[0])
    if not dep < old or not dep < arr:
        return arrival, None
    return arrival, dict(source="official_pair", vessel="haha", target_dates=[target],
                         kind="time_change",confirmed_ships=["haha"],is_alert=True,direction="back",
                         old_departure=old,new_departure=dep,new_arrival=arr)


def add_paired_times(data, previous, now):
    view = data["confirmed_view"]
    for move in view["persisted_overrides"]:
        if not move.get("original_date") or move["target_date"] < now.date().isoformat():
            continue
        for prior in previous.get("confirmed_view",{}).get("persisted_overrides",[]):
            if prior.get("tokyo_arrival") and all(move.get(k)==prior.get(k) for k in ("original_date","target_date","new_time")):
                move.update(tokyo_arrival=prior["tokyo_arrival"],tokyo_time=prior["tokyo_time"])
        if move.get("tokyo_arrival") or "oga" in view["pending_ships"]:
            continue
        urls = {n["url"] for n in data["alerts"] if n.get("source")=="official_info" and
                re.fullmatch(r"https://www\.ogasawarakaiun\.co\.jp/info/\?p=\d+", n.get("url",""))
                and matches_early_notice(n,[move],now)}
        if len(urls)!=1:
            continue
        try:
            arrival, leg = paired_times(fetch_html(urls.pop()), move, now)
        except (OSError, HTTPException, ValueError, LookupError):
            continue
        move.update(arrival)
        if not leg or any(r.get("target_date")==move["target_date"] and r.get("direction")=="back"
                          for r in view["hahajima_live_rows"]):
            continue
        same = [a for a in view["alerts"] if "haha" in notice_vessels(a)
                and move["target_date"] in a.get("target_dates",[]) and a.get("direction")!="out"]
        if all(a.get("source")=="village" and a.get("new_departure")==leg["new_departure"] for a in same):
            view["alerts"]=[a for a in view["alerts"] if a not in same]+[leg]


def retain_village_facts(view, prior, previous, today):
    """Keep verified municipal facts only until the operator catches up or revises."""
    for move in prior.get("persisted_overrides", []):
        old = move.get("original_date")
        if move.get("source") != "village" or not old or old < today:
            continue
        dates = {old, move["target_date"]}
        if any(c["type"] == "dep" and c["target_date"] in dates for c in view["cancellations"]):
            view["persisted_overrides"] = [r for r in view["persisted_overrides"] if r != move]
            continue
        # Replace only the exact stale observation that preceded the broadcast.
        view["persisted_overrides"] = [
            move if r.get("type") == "dep" and r.get("target_date") == old
            and not r.get("original_date") and r in previous.get("persisted_overrides", []) else r
            for r in view["persisted_overrides"]]
    for n in prior.get("alerts", []):
        if n.get("source") not in ("village","official_pair") or n.get("vessel") != "haha" or len(n.get("target_dates", [])) != 1:
            continue
        target = n["target_dates"][0]
        def same_leg(row):
            return row.get("direction") == n.get("direction") and row.get("target_date") == target
        replaced = any(same_leg(row) and (row.get("departure") or row.get("cancelled") or row.get("scheduled_rest"))
                       for row in view["hahajima_live_rows"])
        replaced |= any(a != n and a.get("vessel") == "haha" and a.get("direction") == n.get("direction")
                        and target in a.get("target_dates", []) and a.get("new_departure") for a in view["alerts"])
        if n.get("new_arrival") and any(same_leg(r) and not r.get("cancelled") and r.get("departure")==n.get("new_departure")
                                        for r in view["hahajima_live_rows"]):
            replaced = False
        view["alerts"] = [a for a in view["alerts"] if a != n]
        if target >= today and not replaced:
            view["alerts"].append(n)


def confirmed_presentation(data, previous, now, checked=SHIPS):
    prior = previous.get("confirmed_view")
    if not isinstance(prior, dict):
        # Bootstrap from the old format only if its contents pass the same checks.
        prior = confirmed_presentation(previous, {}, now) if previous else {}
    today = now.date().isoformat()
    all_notices = list(data.get("alerts") or [])
    unresolved = list(data.get("unresolved_notices") or [])
    status = data.get("source_status") or {}
    pending = []
    accepted = {}
    haha_partial_safe = False
    for ship in SHIPS:
        if ship not in checked:
            accepted[ship] = False
            if not prior.get(ship + "_confirmed_iso") or ship in prior.get("pending_ships", []):
                pending.append(ship)
            continue
        notices = [n for n in all_notices if ship in notice_vessels(n)]
        uncertain = any(ship in notice_vessels(n) for n in unresolved)
        uncertain |= any(not confirmed_notice(n, ship, now) and
                         not (ship == "oga" and (matches_early_notice(n, data.get("persisted_overrides", []), now)
                                                  or covered_tokyo_notice(n, data, now)))
                         for n in notices)
        if ship == "oga":
            summary = data.get("next_summary") or ""
            facts = extract_schedule_updates(summary, now) + extract_cancellations(summary, now)
            facts += extract_tokyo_departures(summary, now)
            uncertain |= bool(data.get("tokyo_conflict"))
            uncertain |= any(not r["cancelled"] and not r.get("new_time")
                             for r in data.get("tokyo_departures", []))
            uncertain |= bool(re.search(CHANGE_RE, summary) and not facts)
            uncertain |= bool(re.search(r"未定|可能性|検討|調整中", summary) or watch.PENDING.search(watch.compact(summary)) or watch.has_decision(summary))
            ready = status.get("ogamaru_next") == "ok" and status.get("ogamaru_info") == "ok"
        else:
            h = data.get("hahajima_status") or {}
            rows = data.get("hahajima_live_rows") or []
            ready = (status.get("hahajima_operator") == "ok" and h.get("target_date") == today
                     and h.get("status") != "確認不能" and not h.get("stale"))
            uncertain |= any(r.get("is_alert") and not (r.get("cancelled") or re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", r.get("departure") or "")) for r in rows)
            uncertain |= h.get("is_alert") == "true" and not any(r.get("is_alert") for r in rows)
            haha_partial_safe = ready and not uncertain
            reported = {r.get("direction") for r in rows if r.get("target_date") == today}
            prior_alert_directions = {r.get("direction") for r in prior.get("hahajima_live_rows", [])
                                      if r.get("target_date") == today and r.get("is_alert")}
            uncertain |= not complete_hahajima_report(rows, today)
            uncertain |= not prior_alert_directions <= reported
            by_direction = {r.get("direction"): r for r in rows if r.get("target_date") == today}
            for old in prior.get("hahajima_live_rows", []):
                new = by_direction.get(old.get("direction"))
                if old.get("target_date") == today and old.get("is_alert") and new:
                    clearing = not new.get("is_alert") or (old.get("cancelled") and not new.get("cancelled"))
                    uncertain |= clearing and (new.get("published_at") or "") <= (old.get("published_at") or "")

        accepted[ship] = bool(ready and not uncertain)
        if not accepted[ship]: pending.append(ship)
    view = {"confirmation_schema": 1, "pending_ships": pending, "alerts": [], "unresolved_notices": [], "source_status": {}}
    fields = {"oga": ["next_summary", "next_warning", "parsed_override", "persisted_overrides", "cancellations", "tokyo_departures"],
              "haha": ["hahajima_status", "hahajima_live_rows"]}
    defaults = {"next_summary": "", "parsed_override": None, "persisted_overrides": [], "cancellations": [], "tokyo_departures": [],
                "hahajima_status": {"status": "確認不能", "is_alert": "false"}, "hahajima_live_rows": []}
    for ship in ("oga", "haha"):
        selected = data if accepted[ship] else prior
        for field in fields[ship]:
            if field == "next_warning":
                view[field] = selected.get(field, bool(re.search(CHANGE_RE, selected.get("next_summary") or "")))
            else: view[field] = selected.get(field, defaults[field])
        for n in selected.get("alerts") or []:
            if (ship == "oga" and accepted[ship] and notice_vessels(n) == {"oga"}
                    and (matches_early_notice(n, view["persisted_overrides"], now)
                         or covered_tokyo_notice(n, data, now))):
                continue  # The moved sailing already supplies the dated, precise line.
            if ship in notice_vessels(n) and n not in view["alerts"]: view["alerts"].append(n)
        keys = ("ogamaru_next", "ogamaru_info") if ship == "oga" else ("hahajima_operator", "hahajima_status")
        for key in keys: view["source_status"][key] = (selected.get("source_status") or {}).get(key, "unconfirmed")
        view[ship + "_confirmed_iso"] = data.get("updated_iso") if accepted[ship] else prior.get(ship + "_confirmed_iso")
    # A confirmed cancellation remains actionable even while another change is pending.
    if "oga" in checked and not accepted["oga"]:
        cancellations = {(r["target_date"], r["type"]): r for r in view["cancellations"]}
        for r in data.get("cancellations") or []:
            cancellations[(r["target_date"], r["type"])] = r
        view["cancellations"] = list(cancellations.values())
        tokyo = {r.get("original_date", r["target_date"]):r for r in view["tokyo_departures"]}
        for r in data.get("tokyo_departures", []):
            if (r.get("cancelled") or (r.get("original_date") and not r.get("new_time"))) and not data.get("tokyo_conflict"):
                tokyo[r.get("original_date", r["target_date"])] = r
        view["tokyo_departures"] = list(tokyo.values())
    if "haha" in checked and not accepted["haha"]:
        # Partial reports may add definite changes, but never erase another leg.
        retained = {r["direction"]: r for r in view["hahajima_live_rows"] if r.get("target_date") == today}
        for r in data.get("hahajima_live_rows") or []:
            if r.get("target_date") != today:
                continue
            definite = r.get("cancelled") or (haha_partial_safe and r.get("is_alert") and
                       re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", r.get("departure") or ""))
            old = retained.get(r["direction"])
            if old and old.get("cancelled") and not r.get("cancelled") and (r.get("published_at") or "") <= (old.get("published_at") or ""):
                continue
            if definite and (not old or (r.get("published_at") or "") >= (old.get("published_at") or "")):
                retained[r["direction"]] = r
        if retained:
            view["hahajima_live_rows"] = list(retained.values())
            view["hahajima_status"] = summarize_hahajima(list(retained.values()), {}, False, {}, now)
    # A dated standalone notice can still arrive through Ogasawara's news page.
    # It does not count as checking the Hahajima operator.
    if "oga" in checked and "haha" not in checked:
        for n in all_notices:
            if notice_vessels(n) == {"haha"} and confirmed_notice(n, "haha", now):
                clean = public_notice(n, now)
                if clean not in view["alerts"]:
                    view["alerts"].append(clean)
    # After departure, retain only the affected arrival day, not a history of departures.
    view["affected_arrivals"] = [d for d in prior.get("affected_arrivals", []) if d >= today]
    retain_village_facts(view, prior, previous, today)
    # Missing information never advances the timestamp shown to the user.
    stamps = [view.get(s + "_confirmed_iso") for s in ("oga", "haha")]
    view["confirmed_updated_iso"] = (prior.get("confirmed_updated_iso") if pending else min(stamps) if all(stamps) else None)
    return view



def public_notice(n, now):
    if "vessel" in n:
        return {k: n[k] for k in ("vessel","target_dates","published_date","modified_date","source","url","is_alert","matched_keywords","notice_state","confirmed_ships","direction","old_departure","new_departure","new_arrival","kind","notice_id") if k in n}
    title = unicodedata.normalize("NFKC", n.get("title") or "")
    body = unicodedata.normalize("NFKC", n.get("body") or "")
    text = title + "。" + body
    ship_text = title if re.search(r"おがさわら丸|おが丸|ははじま丸|はは丸", title) else text
    ships = [ship for ship, pattern in (("oga",r"おがさわら丸|おが丸"),("haha",r"ははじま丸|はは丸")) if re.search(pattern,ship_text)]
    v = {k:n[k] for k in ("target_dates","published_date","modified_date","source","url","is_alert","matched_keywords","notice_state") if k in n}
    v["vessel"] = "both" if len(ships)==2 else ships[0] if ships else "unknown"
    v["confirmed_ships"] = sorted(ship for ship in notice_vessels(n) if confirmed_notice(n,ship,now))
    v["notice_id"] = hashlib.sha256((str(n.get("url"))+title).encode()).hexdigest()
    v["kind"] = next((label for pattern,label in ((r"欠航|運休","cancelled"),(r"条件付","conditional"),(r"抜港","skipped"),(r"変更|遅延|繰り上げ|繰り下げ|延発","time_change")) if re.search(pattern,title)), "change")
    direction = re.search(r"(父島|母島)発(?:時刻)?変更", title)
    if v["vessel"] == "haha" and "haha" in v["confirmed_ships"] and direction and len(v.get("target_dates",[])) == 1:
        port = direction[1]
        dest = "母島" if port == "父島" else "父島"
        v["direction"] = "out" if port == "父島" else "back"
        t = r"(?:(午前|午後)\s*)?(\d{1,2})(?::|時)\s*(\d{2})分?"
        def fmt(groups):
            amp,h,m = groups
            h,m = int(h),int(m)
            if amp and not 1 <= h <= 12: return None
            if amp: h = h % 12 + (12 if amp == "午後" else 0)
            return f"{h:02d}:{m:02d}" if h < 24 and m < 60 else None
        pair = re.search(port+r"発(?:時刻)?\s*を\s*"+t+r"\s*\(\s*"+dest+r"着\s*"+t+r"\s*\)\s*(?:に|へ)",body)
        oldnew = re.search(port+r"発\s*"+t+r"\s*(?:を|から)\s*"+t+r"\s*(?:に|へ)",body)
        new = re.search(port+r"発(?:時刻)?\s*を\s*"+t+r"\s*(?:\([^)]{1,80}\)\s*)?(?:に|へ)",body)
        if pair:
            v["new_departure"],v["new_arrival"] = fmt(pair.groups()[:3]),fmt(pair.groups()[3:])
        elif oldnew:
            v["old_departure"],v["new_departure"] = fmt(oldnew.groups()[:3]),fmt(oldnew.groups()[3:])
        elif new:
            v["new_departure"] = fmt(new.groups())
    return v


def haha_calendar_changes(previous, view, advance, now):
    """One final timetable exception per leg, never a log of observations."""
    today = now.date().isoformat()
    changes = {}
    plans = {}

    def put(row):
        day, direction = row.get("target_date"), row.get("direction")
        if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or direction not in ("out", "back"):
            return
        if day not in plans:
            plans[day] = planned_hahajima_times(day) or {}
        planned = plans[day].get(direction)
        if not planned:
            return
        key = day, direction
        cancelled = row.get("cancelled") is True
        departure = None if cancelled else row.get("departure")
        if not cancelled and (not isinstance(departure, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", departure)):
            return
        if departure == planned:
            changes.pop(key, None)
        else:
            changes[key] = dict(target_date=day, direction=direction, departure=departure, cancelled=cancelled)

    for row in previous.get("haha_calendar_changes", []):
        put(row)
    # Only the newest, unambiguous report for a future leg can replace it.
    for key in {(r["target_date"], r["direction"]) for r in advance}:
        candidates = [r for r in advance if (r["target_date"], r["direction"]) == key]
        latest = max(r["published_at"] for r in candidates)
        rows = [r for r in candidates if r["published_at"] == latest]
        if all(r == rows[0] for r in rows):
            put(rows[0])
        else:
            changes.pop(key, None)
    # Keep explicitly confirmed notices even if a later fetch drops the article.
    for n in view.get("alerts", []):
        dates = n.get("target_dates", [])
        if (n.get("vessel") == "haha" and n.get("kind") == "time_change" and len(dates) == 1
                and dates[0] >= today and "haha" in n.get("confirmed_ships", [])
                and not any(r["target_date"] == dates[0] and r["direction"] == n.get("direction") for r in advance)):
            put(dict(target_date=dates[0], direction=n.get("direction"), departure=n.get("new_departure")))
    # Today's confirmed table supersedes advance announcements, including
    # reinstatements. Missing legs and unrelated updates do not clear changes.
    for row in view.get("hahajima_live_rows", []):
        if row.get("target_date") == today and not row.get("scheduled_rest"):
            put(row)
    return [changes[k] for k in sorted(changes)]


def public_snapshot(data, now):
    # Allowlist the public contract: parser text and future internal fields must
    # never leak merely because a caller included them in the observation.
    fields = ("schema_version", "updated_at", "updated_iso", "confirmation_schema",
              "pending_ships", "confirmed_updated_iso", "oga_confirmed_iso", "haha_confirmed_iso")
    result = {key: data[key] for key in fields if key in data}
    if "check_minutes" in data and "confirmation_schema" not in data:
        result["check_minutes"] = list(daytime(data))
        if "haha_check_minutes" in data:
            result["haha_check_minutes"] = list(daytime(data, "haha"))
        for ship in SHIPS:
            key = ship + "_checked_iso"
            if key in data and (stamp := timestamp(data[key])):
                result[key] = stamp.isoformat()
    if data.get("morning_retry") is True:
        result["morning_retry"] = True
    today = now.date().isoformat()
    if "haha_calendar_changes" in data:
        result["haha_calendar_changes"] = haha_calendar_changes(data, {}, [], now)
    result["notice_schema"] = 2
    result["next_warning"] = data.get("next_warning",bool(re.search(CHANGE_RE,data.get("next_summary") or "")))
    for key in ("alerts","unresolved_notices"):
        result[key] = []
        for notice in data.get(key, []):
            dates = notice.get("target_dates") or []
            if dates and max(dates) < today:
                continue
            clean = public_notice(notice, now)
            clean["target_dates"] = [d for d in dates if d >= today]
            result[key].append(clean)
    affected = {d for d in data.get("affected_arrivals", []) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) and d >= today}
    for row in data.get("tokyo_departures", []):
        origin = row.get("original_date") or row["target_date"]
        arrival = (datetime.fromisoformat(origin) + timedelta(days=1)).date().isoformat()
        if row.get("original_date") or row.get("new_time") != "11:00":
            if arrival >= today:
                affected.add(arrival)
        else:
            affected.discard(arrival)
    result["affected_arrivals"] = sorted(affected)
    result["tokyo_departures"] = [
        {k: row[k] for k in ("target_date","original_date","new_time","cancelled") if k in row}
        for row in data.get("tokyo_departures", [])
        if max(row.get("target_date", ""), row.get("original_date", "")) >= today]
    for key in ("persisted_overrides","cancellations"):
        fields = ("target_date", "type", "new_time", "original_date", "tokyo_arrival", "tokyo_time") if key == "persisted_overrides" else ("target_date", "type")
        result[key] = []
        for row in data.get(key, []):
            if max(row.get("target_date", ""), row.get("original_date", "")) < today:
                continue
            clean = {k: row[k] for k in fields if k in row}
            if row.get("source") == "village" and clean.get("original_date"):
                clean["source"] = "village"
            result[key].append(clean)
    override = data.get("parsed_override")
    result["parsed_override"] = ({k: override[k] for k in ("target_date", "type", "new_time") if k in override}
                                 if override and override.get("target_date", "") >= today else None)
    if isinstance(data.get("confirmed_view"),dict):
        result["confirmed_view"] = public_snapshot(data["confirmed_view"],now)
    if "source_status" in data:
        result["source_status"] = {k: v if v in ("ok","parse_uncertain","stale_or_uncertain","unconfirmed") else "error" for k,v in data["source_status"].items() if k in SOURCES}
    if "hahajima_live_rows" in data:
        result["hahajima_live_rows"] = []
        for r in data["hahajima_live_rows"]:
            if r.get("target_date", "") < today:
                continue
            row = {k:r[k] for k in ("target_date","direction","departure","cancelled","is_alert","scheduled_rest","published_at","source_url") if k in r}
            raw = str(r.get("status",""))+" "+str(r.get("remarks",""))
            row["status"] = "運休日" if row.get("scheduled_rest") else "欠航" if row.get("cancelled") else "就航" if row.get("departure") else "変更情報あり"
            row["remarks"] = "同時刻の複数便・異なる情報" if "同時刻の複数便・異なる情報" in raw else "条件付運航" if "条件付" in raw else "要確認" if re.search(r"欠航|運休(?!日)|未定|抜港|中止|確認|相違|複数便",raw) else ""
            result["hahajima_live_rows"].append(row)
    if "hahajima_status" in data:
        h = data["hahajima_status"]
        if h.get("target_date", today) < today:
            h = {"status": "確認不能", "is_alert": "false"}
        clean = {k:h[k] for k in ("target_date","source_url","published_at","is_alert","stale") if k in h}
        status = h.get("status","")
        if status in ("通常運航","運航なし","確認不能","前回の変更情報あり（最新未確認）","東海汽船と補助情報に相違あり（要確認）"):
            clean["status"] = status
        else:
            parts = [("父島発" if r["direction"]=="out" else "母島発")+" "+("欠航・運休" if r.get("cancelled") else (r["departure"]+"（変更情報あり）" if r.get("departure") else "変更情報あり")) for r in result.get("hahajima_live_rows",[]) if r.get("is_alert")]
            clean["status"] = "／".join(parts) or ("欠航・運休" if re.search(r"欠航|運休",status) else "条件付運航" if "条件付" in status else "変更情報あり" if h.get("is_alert")=="true" else "確認不能")
        result["hahajima_status"] = clean
    return result


def compute_fingerprint(data: Dict[str, Any]) -> str:
    comparable = {
        "next_warning": data.get("next_warning"),
        "alerts": data.get("alerts"),
        "unresolved_notices": data.get("unresolved_notices"),
        "hahajima_status": data.get("hahajima_status"),
        "hahajima_live_rows": data.get("hahajima_live_rows"),
        "parsed_override": data.get("parsed_override"),
        "persisted_overrides": data.get("persisted_overrides"),
        "source_status": data.get("source_status"),
        "cancellations": data.get("cancellations"),
        "tokyo_departures": data.get("tokyo_departures", []),
    }
    serialized = json.dumps(comparable, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def send_line_broadcast(message: str, token: str) -> bool:
    url = "https://api.line.me/v2/bot/message/broadcast"
    payload = json.dumps({"messages": [{"type": "text", "text": message}]}).encode("utf-8")
    req = Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except (URLError, HTTPError) as e:
        print(f"[WARN] LINE通知の送信に失敗しました: {e}", file=sys.stderr)
        return False


def send_webhook(message: str, webhook_url: str) -> bool:
    payload = json.dumps({"text": message, "content": message}).encode("utf-8")
    req = Request(webhook_url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except (URLError, HTTPError) as e:
        print(f"[WARN] Webhook通知の送信に失敗しました: {e}", file=sys.stderr)
        return False


def build_notification_text(data: Dict[str, Any]) -> str:
    lines = ["【おが丸・はは丸 入出港カレンダー（非公式）】運航情報に更新がありました"]
    if data.get("alerts"):
        kws = sorted({kw for a in data["alerts"] for kw in a.get("matched_keywords", [])})
        kw_text = "・".join(kws) if kws else "運航変更"
        lines.append("")
        lines.append(f"⚠ 検知された変更種別: {kw_text}")
    if data.get("parsed_override"):
        ov = data["parsed_override"]
        kind = "入港" if ov["type"] == "arr" else "出港"
        lines.append(f"■ 検知時刻: {ov['target_date']} {kind} {ov['new_time']}")
    if data.get("hahajima_status"):
        lines.append(f"■ ははじま丸: {data['hahajima_status']['status']}")
    lines.append("")
    lines.append("詳細は公式サイトをご確認ください:")
    lines.append("https://www.ogasawarakaiun.co.jp/")
    lines.append(f"確認時刻: {data['updated_at']}")
    return "\n".join(lines)


def run_test_mode() -> int:
    now_jst = datetime(2026, 11, 27, 16, 0, tzinfo=JST)

    # 1) Actual production HTML pattern reported in screenshot:
    #    "母島 沖港 [運航] [運航] [その他情報あり] ※運航状況が「[条件付運航]」の場合：…"
    #    Must return "通常運航" with is_alert="false"!
    actual_prod_html = """
    <html><body>
      <div class="port">
        母島 沖港
        <img alt="運航" src="ok.png">
        <img alt="運航" src="ok.png">
        <img alt="その他情報あり" src="info.png">
        <p>※運航状況が「<img alt="条件付運航" src="cond.png">」の場合：天候により抜港する場合があります。</p>
      </div>
    </body></html>
    """
    res1 = parse_hahajima_status(actual_prod_html)
    assert res1["status"] == "通常運航" and res1["is_alert"] == "false", f"res1={res1}"

    # 2) Actual conditional sailing with concise reason -> must return concise text without icon noise
    cond_haha_html = """
    <html><body>
      <div class="port">
        母島 沖港
        <img alt="条件付運航" src="cond.png">
        <span>海上不良のため</span>
        <p>※運航状況が「<img alt="条件付運航" src="cond.png">」の場合：天候により抜港する場合があります。</p>
      </div>
    </body></html>
    """
    res2 = parse_hahajima_status(cond_haha_html)
    assert res2["status"] == "条件付運航（海上不良のため）" and res2["is_alert"] == "true", f"res2={res2}"

    # 3) Broken / empty HTML -> "確認不能"
    broken_html = "<html><body><div>メンテナンス中です</div></body></html>"
    assert parse_hahajima_status(broken_html)["status"] == "確認不能"

    # 4) Time override parser
    ov1 = first_time_change(extract_schedule_updates("12月1日の父島出港時刻を15時00分から13時00分に変更します。", now_jst))
    assert ov1 == {"target_date": "2026-12-01", "type": "dep", "new_time": "13:00"}

    print("ALL STRICT TESTS PASSED!")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="おがさわら丸・ははじま丸 公式情報更新スクリプト")
    parser.add_argument("--adaptive", action="store_true", help="定期実行で臨時確認を判定する")
    parser.add_argument("--test", action="store_true", help="テストを実行する")
    parser.add_argument("--output", default=str(OUTPUT_JSON), help="出力JSONファイルパス")
    args = parser.parse_args()

    if args.test:
        return run_test_mode()

    now_jst = datetime.now(JST)
    out_path = Path(args.output)
    prev_fingerprint: Optional[str] = None
    existing_overrides: List[Dict[str, str]] = []
    existing_cancellations = []
    previous_haha = {}
    prev_data = {}
    if out_path.exists():
        try:
            prev_data = json.loads(out_path.read_text(encoding="utf-8"))
            prev_fingerprint = prev_data.get("fingerprint")
            previous_haha = (prev_data.get("confirmed_view") or prev_data).get("hahajima_status") or {}
            existing_cancellations = prev_data.get("cancellations") or []
            existing_overrides = (prev_data.get("persisted_overrides") or []) if prev_data.get("schema_version") == 2 else []
        except Exception:
            prev_fingerprint = None

    probe = None
    state = {}
    checked = set(SHIPS)
    minutes = {ship: list(daytime(prev_data, ship)) for ship in SHIPS}
    if args.adaptive:
        state_path = Path(os.environ["WATCH_STATE"])
        state = watch.read_state(state_path)
        checked = due_ships(prev_data, now_jst)
        regular_haha = "haha" in checked
        reason = watch.plan(prev_data, state, now_jst, checked)
        if not regular_haha and "haha" in checked:
            state["haha_probe_day"] = now_jst.date().isoformat()
        if not reason:
            return 0
        if out_path.resolve() == Path("schedule_data.json").resolve():
            watch.refresh_weights(state, prev_data, now_jst)
        minutes["oga"] = watch.daily_minutes(prev_data, state, now_jst)
        minutes["haha"] = watch.daily_minutes(prev_data, state, now_jst, "haha", minutes["oga"])
        if "oga" in checked or reason != "regular":
            watch.record_check(state, now_jst, reason, minutes["oga"])
        if reason != "regular":
            try:
                probe = parse_ogamaru_next(fetch_html(SOURCES["ogamaru_next"], attempts=1))
            except (OSError, HTTPException, ValueError, LookupError):
                probe = ""
            if valid_next(probe) and state.get("digest") != watch.digest(probe):
                checked.add("oga")
            elif not checked:
                state_path.write_text(json.dumps(state))
                return 0

    source_status = dict(prev_data.get("source_status") or {})

    tokyo = (prev_data.get("confirmed_view") or prev_data).get("tokyo_departures", [])
    tokyo_conflict = False
    next_summary = ""
    info_items = []
    if "oga" in checked:
        for key, parser_fn in (("ogamaru_next", parse_ogamaru_next), ("ogamaru_info", parse_ogamaru_info)):
            try:
                parsed = (probe if key == "ogamaru_next" and probe is not None
                          else parser_fn(fetch_html(SOURCES[key])))
                if key == "ogamaru_next":
                    next_summary = parsed
                    valid = valid_next(parsed)
                else:
                    info_items = parsed
                    valid = bool(parsed)
                source_status[key] = "ok" if valid else "parse_uncertain"
            except Exception as e:
                source_status[key] = f"error: {e}"
                print(f"[WARN] {key}: {e}", file=sys.stderr)

        alerts, unresolved, _ = classify_notices(info_items, now_jst)
        updates = extract_schedule_updates(next_summary, now_jst) if source_status["ogamaru_next"] == "ok" else []
        if watch.PENDING.search(watch.compact(next_summary)) or watch.has_decision(next_summary):
            updates = []
        tokyo, tokyo_conflict = collect_tokyo(
            next_summary if source_status["ogamaru_next"] == "ok" else "", alerts, tokyo, now_jst)
        change = first_time_change(updates)
        parsed_override = change.copy() if change else None
        bind_early_departure(updates, next_summary, now_jst.date().isoformat())
        # Preserve explicitly cancelled events across source failures; only an explicit
        # replacement sailing time clears a cancellation for that same event.
        cancellation_map = {(c["target_date"],c["type"]): c for c in existing_cancellations if isinstance(c,dict) and c.get("target_date") and c.get("type")}
        for u in updates: cancellation_map.pop((u["target_date"],u["type"]),None)
        cancellations = extract_cancellations(next_summary, now_jst) if source_status["ogamaru_next"] == "ok" else []
        for notice in alerts:
            if notice_vessels(notice) != {"oga"} or tokyo_conflict:
                continue
            pair = joint_cancel_days((notice.get("title") or "")+"。"+(notice.get("body") or ""), now_jst)
            if (pair and set(pair) <= set(notice["target_dates"]) and
                    any(r["target_date"] == pair[0] and r.get("cancelled") for r in tokyo)
                    and not any(r["target_date"] == pair[1] and r["type"] == "dep" for r in updates)):
                row = {"target_date":pair[1], "type":"dep"}
                if row not in cancellations:
                    cancellations.append(row)
        for c in cancellations:
            cancellation_map[(c["target_date"],c["type"])] = c
        persisted_overrides = merge_persisted_overrides(existing_overrides, updates, now_jst.strftime("%Y-%m-%d"))
        merged_cancellations = list(cancellation_map.values())
    else:
        alerts = prev_data.get("alerts", [])
        unresolved = prev_data.get("unresolved_notices", [])
        parsed_override = prev_data.get("parsed_override")
        persisted_overrides = existing_overrides
        merged_cancellations = existing_cancellations

    advance = []
    if "haha" in checked:
        metro_current = False
        try:
            haha_html = fetch_html(SOURCES["hahajima_status"])
            haha_status = parse_hahajima_status(haha_html)
            metro_text = BeautifulSoup(haha_html,"html.parser").get_text(" ",strip=True)
            metro_current = bool(report_timestamp(metro_text, now_jst)) and haha_status["status"] != "確認不能"
            source_status["hahajima_status"] = "ok" if metro_current else "stale_or_uncertain"
        except Exception as e:
            print(f"[WARN] ははじま丸運航ページの取得に失敗しました: {e}", file=sys.stderr)
            haha_status = {"status": "確認不能", "is_alert": "false", "reason": str(e), "source_url": SOURCES["hahajima_status"]}
            source_status["hahajima_status"] = f"error: {e}"

        try:
            operator_rows = parse_hahajima_operator(fetch_html(SOURCES["hahajima_operator"]), now_jst, advance)
            source_status["hahajima_operator"] = "ok" if operator_rows else "stale_or_uncertain"
        except Exception as e:
            advance.clear()
            operator_rows = []
            source_status["hahajima_operator"] = f"error: {e}"
        haha_status = summarize_hahajima(operator_rows,haha_status,metro_current,previous_haha,now_jst,
                                          (prev_data.get("confirmed_view") or prev_data).get("hahajima_live_rows", []))

    else:
        operator_rows = prev_data.get("hahajima_live_rows", [])
        haha_status = prev_data.get("hahajima_status", {})

    new_data = {
        "schema_version": 2,
        "cancellations": merged_cancellations,
        "tokyo_departures": tokyo,
        "affected_arrivals": prev_data.get("affected_arrivals", []),
        "tokyo_conflict": tokyo_conflict,
        "notice_schema": 1,
        "unresolved_notices": unresolved,
        "updated_at": now_jst.strftime("%Y-%m-%d %H:%M JST"),
        "updated_iso": now_jst.isoformat(),
        "next_summary": next_summary,
        "alerts": alerts,
        "hahajima_status": haha_status,
        "hahajima_live_rows": operator_rows,
        "parsed_override": parsed_override,
        "persisted_overrides": persisted_overrides,
        "source_status": source_status,
    }
    if "oga" not in checked:
        new_data["next_warning"] = prev_data.get("next_warning", False)
    last = timestamp(prev_data.get("updated_iso"))
    retry_used = (prev_data.get("morning_retry") and last
                  and last.astimezone(JST).date() == now_jst.date()
                  and any(morning_window(prev_data, now_jst, ship) for ship in SHIPS))
    if (retry_used or morning_retry_due(prev_data, now_jst) or
            (probe is not None and "oga" in checked and morning_window(prev_data, now_jst))):
        new_data["morning_retry"] = True
    for ship, key in (("oga","check_minutes"), ("haha","haha_check_minutes")):
        new_data[key] = minutes[ship]
        stamp = now_jst if ship in checked else checked_at(prev_data, ship)
        new_data[ship + "_checked_iso"] = stamp.isoformat()
    new_data["confirmed_view"] = confirmed_presentation(new_data, prev_data, now_jst, checked)
    if "oga" in checked:
        add_paired_times(new_data, prev_data, now_jst)
    if args.adaptive:
        if "oga" in checked and source_status["ogamaru_next"] == "ok":
            changed_time = parsed_override or any("original_date" in u for u in updates)
            confirmed = bool(changed_time or cancellations)
            def key(row):
                return tuple(row.get(k) for k in ("type","original_date","target_date","new_time"))
            old = {key(r) for r in existing_overrides}
            fresh = [u for u in updates if (u.get("original_date") or u == parsed_override) and key(u) not in old]
            fresh += [c for c in cancellations if c not in existing_cancellations]
            prior_tokyo = (prev_data.get("confirmed_view") or prev_data).get("tokyo_departures", [])
            if "oga" not in new_data["confirmed_view"]["pending_ships"]:
                new_tokyo = [r for r in tokyo if r not in prior_tokyo and
                             (r.get("original_date") or r.get("new_time") != "11:00")]
                fresh += new_tokyo
                confirmed |= bool(new_tokyo)
            dates = {d for u in fresh for d in (u["target_date"], u.get("original_date")) if d}
            # Use only dated notices, never the ship's clock or the time of our poll.
            if dates:
                ports = {"tokyo":set(), "chichi":set()}
                for row in fresh:
                    port = "chichi" if row.get("type") == "dep" else "tokyo" if not row.get("type") else None
                    if port:
                        ports[port].update(d for d in (row["target_date"], row.get("original_date")) if d)
                watch.learn_delay(state, now_jst, [a for a in alerts if "oga" in notice_vessels(a)],
                                  dates, port_dates=ports)
            watch.observe(state, now_jst, next_summary, info_items, confirmed)
        if "oga" in checked and source_status["ogamaru_info"] == "ok":
            standalone = [a for a in alerts if notice_vessels(a) == {"haha"}
                          and not re.search(r"おがさわら丸|おが丸", (a.get("title") or "") + (a.get("body") or ""))
                          and confirmed_notice(a, "haha", now_jst)]
            watch.learn_delay(state, now_jst, standalone, {d for a in standalone for d in a["target_dates"]}, "haha")
        if "haha" in checked:
            watch.learn_operator(state, now_jst, new_data, prev_data)
        state_path.write_text(json.dumps(state))
    new_data["haha_calendar_changes"] = haha_calendar_changes(prev_data, new_data["confirmed_view"], advance, now_jst)
    new_data = public_snapshot(new_data, now_jst)
    new_fingerprint = compute_fingerprint(new_data)
    new_data["fingerprint"] = new_fingerprint

    changed = new_fingerprint != prev_fingerprint
    temp_path = out_path.with_suffix(out_path.suffix + ".tmp")
    temp_path.write_text(json.dumps(new_data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_path.replace(out_path)
    print(f"[INFO] {out_path} を保存しました (changed={changed}, alerts={len(alerts)}, haha={new_data['hahajima_status']['status']})")

    if changed and (alerts or prev_fingerprint is not None):
        msg = build_notification_text(new_data)
        line_token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
        webhook_url = os.environ.get("WEBHOOK_URL", "").strip()

        if line_token and probe is None:
            ok = send_line_broadcast(msg, line_token)
            print(f"[INFO] LINE通知送信: {'成功' if ok else '失敗'}")
        if webhook_url and probe is None:
            ok = send_webhook(msg, webhook_url)
            print(f"[INFO] Webhook通知送信: {'成功' if ok else '失敗'}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
