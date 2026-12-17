#!/usr/bin/env python3
"""Fetch curated public RSS/Atom feeds and emit a balanced RSS 2.0 feed.xml."""

from __future__ import annotations

import email.utils
import html
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

FEEDS = [
    # Medicine, Clinical & Study
    ("NEJM", "Medicine", "https://www.nejm.org/action/showFeed?jc=nejm&type=etoc&feed=rss"),
    ("REBEL EM", "Medicine", "https://rebelem.com/feed/"),
    ("EMCrit", "Medicine", "https://emcrit.org/feed/"),
    ("STAT News", "Medicine", "https://www.statnews.com/feed/"),
    # Apple, iOS & AI
    ("MacStories", "Apple & AI", "https://www.macstories.net/feed/"),
    ("9to5Mac", "Apple & AI", "https://9to5mac.com/feed/"),
    ("Six Colors", "Apple & AI", "https://sixcolors.com/feed/"),
    ("Simon Willison", "Apple & AI", "https://simonwillison.net/atom/everything/"),
    # Fitness & Longevity
    ("Stronger By Science", "Fitness", "https://www.strongerbyscience.com/feed/"),
    ("Peter Attia MD", "Fitness", "https://peterattiamd.com/feed/"),
    # Fragrance, Menswear & Macro
    ("Bois de Jasmin", "Fragrance", "https://boisdejasmin.com/feed"),
    ("Die, Workwear!", "Menswear", "https://dieworkwear.com/feed/"),
    ("Abnormal Returns", "Finance", "https://abnormalreturns.com/feed/"),
]

MAX_PER_FEED = 2
MAX_TOTAL_ITEMS = 20
TIMEOUT = 15


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _parse_date(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    raw = raw.strip()
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    try:
        iso = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def _clean_text(text: str | None, limit: int = 240) -> str:
    if not text:
        return ""
    plain = re.sub(r"<[^>]+>", " ", html.unescape(text))
    plain = re.sub(r"\s+", " ", plain).strip()
    if len(plain) > limit:
        plain = plain[: limit - 1].rstrip() + "…"
    return plain


def fetch_feed(source: str, category: str, url: str) -> list[dict]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "FrontpageRSS/1.0 (+https://github.com/erudite-e/frontpage-rss)"},
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = resp.read()
    root = ET.fromstring(data)
    root_name = _strip_ns(root.tag).lower()

    items: list[dict] = []
    if root_name in ("rss", "rdf"):
        channel = next((c for c in root if _strip_ns(c.tag) == "channel"), None)
        container = list(channel) if channel is not None else []
        nodes = [c for c in container if _strip_ns(c.tag) == "item"]
        if not nodes:
            nodes = [c for c in root if _strip_ns(c.tag) == "item"]
        for node in nodes[:MAX_PER_FEED]:
            fields = {_strip_ns(c.tag): c.text for c in node}
            title = (fields.get("title") or "").strip()
            link = (fields.get("link") or "").strip()
            if not title or not link:
                continue
            pub_raw = fields.get("pubDate") or fields.get("date")
            items.append(
                {
                    "source": source,
                    "category": category,
                    "title": f"[{source}] {title}",
                    "link": link,
                    "description": _clean_text(fields.get("description")),
                    "pub_dt": _parse_date(pub_raw),
                }
            )
    elif root_name == "feed":
        nodes = [c for c in root if _strip_ns(c.tag) == "entry"]
        for node in nodes[:MAX_PER_FEED]:
            title = ""
            link = ""
            summary = ""
            updated = ""
            for child in node:
                name = _strip_ns(child.tag)
                if name == "title" and child.text:
                    title = child.text.strip()
                elif name == "link":
                    rel = child.attrib.get("rel", "alternate")
                    href = child.attrib.get("href", "")
                    if href and (rel == "alternate" or not link):
                        link = href
                elif name in ("summary", "content") and not summary and child.text:
                    summary = child.text
                elif name in ("published", "updated") and not updated and child.text:
                    updated = child.text
            if not title or not link:
                continue
            items.append(
                {
                    "source": source,
                    "category": category,
                    "title": f"[{source}] {title}",
                    "link": link,
                    "description": _clean_text(summary),
                    "pub_dt": _parse_date(updated),
                }
            )
    return items


def build_rss(items: list[dict], out_path: Path) -> None:
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = "Curated Daily Brief"
    ET.SubElement(channel, "link").text = "https://erudite-e.github.io/frontpage-rss/feed.xml"
    ET.SubElement(channel, "description").text = (
        "Curated public RSS feed: Medicine, Apple & AI, Fitness, Fragrance, Menswear, Macro."
    )
    ET.SubElement(channel, "lastBuildDate").text = email.utils.format_datetime(
        datetime.now(timezone.utc)
    )

    for it in items[:MAX_TOTAL_ITEMS]:
        el = ET.SubElement(channel, "item")
        ET.SubElement(el, "title").text = it["title"]
        ET.SubElement(el, "link").text = it["link"]
        ET.SubElement(el, "guid", isPermaLink="true").text = it["link"]
        ET.SubElement(el, "category").text = it["category"]
        ET.SubElement(el, "pubDate").text = email.utils.format_datetime(it["pub_dt"])
        if it["description"]:
            ET.SubElement(el, "description").text = it["description"]

    tree = ET.ElementTree(rss)
    ET.indent(tree, space="  ")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_path, encoding="utf-8", xml_declaration=True)


def main() -> int:
    all_items: list[dict] = []
    ok = 0
    for source, category, url in FEEDS:
        try:
            fetched = fetch_feed(source, category, url)
            print(f"OK   {source}: {len(fetched)} items")
            all_items.extend(fetched)
            ok += 1
        except Exception as exc:
            print(f"WARN {source} ({url}): {exc}", file=sys.stderr)

    if ok == 0:
        print("ERROR: all feeds failed", file=sys.stderr)
        return 1

    # Group by category, sort each category newest-first, then round-robin
    cat_order = ["Medicine", "Apple & AI", "Fitness", "Fragrance", "Menswear", "Finance"]
    by_cat: dict[str, list[dict]] = {c: [] for c in cat_order}
    for it in all_items:
        by_cat.setdefault(it["category"], []).append(it)
    for lst in by_cat.values():
        lst.sort(key=lambda x: x["pub_dt"], reverse=True)

    balanced: list[dict] = []
    idx = 0
    while len(balanced) < MAX_TOTAL_ITEMS:
        added = False
        for c in cat_order:
            lst = by_cat.get(c, [])
            if idx < len(lst):
                balanced.append(lst[idx])
                added = True
                if len(balanced) >= MAX_TOTAL_ITEMS:
                    break
        if not added:
            break
        idx += 1

    out = Path("docs/feed.xml")
    build_rss(balanced, out)
    print(f"Wrote {len(balanced)} balanced items to {out} from {ok}/{len(FEEDS)} feeds.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
