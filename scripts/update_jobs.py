
# -*- coding: utf-8 -*-
"""
Daily SarkariNetwork Jobs Sync for Garg Digital Services (Rishikesh).
Fetches latest jobs, admit cards, results and updates from sarkarinetwork.com
using only Python standard library, updates jobs-data.json and sitemap.xml.
"""
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOBS_JSON_PATH = os.path.join(ROOT, "jobs-data.json")
SITEMAP_PATH = os.path.join(ROOT, "sitemap.xml")
SOURCE_URL = "https://sarkarinetwork.com/"

IST = timezone(timedelta(hours=5, minutes=30))
NOW_IST = datetime.now(IST)
TODAY_DISPLAY = NOW_IST.strftime("%-d %b %Y") if os.name != "nt" else NOW_IST.strftime("%#d %b %Y")
TODAY_ISO = NOW_IST.strftime("%Y-%m-%d")
TODAY_POSTED = NOW_IST.strftime("%d/%m/%Y")

UK_KEYWORDS = (
    "uksssc", "ukpsc", "uttarakhand", "dehradun", "rishikesh",
    "haridwar", "haldwani", "nainital", "almora", "pauri",
    "tehri", "hnbgu", "aiims rishikesh", "fri dehradun"
)

CAT_MAP = {
    "latest": ("latest", "Latest Jobs", "Posted"),
    "latest jobs": ("latest", "Latest Jobs", "Posted"),
    "admit": ("admit", "Admit Card", "Posted"),
    "admit card": ("admit", "Admit Card", "Posted"),
    "result": ("result", "Result", "Posted"),
    "results": ("result", "Result", "Posted"),
    "answer key": ("answer", "Answer Key", "Posted"),
    "admission": ("admission", "Admission", "Last Date"),
    "offline form": ("offline", "Offline Form", "Last Date"),
}


class SarkariNetworkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_heading = False
        self.heading_buf = []
        self.current_cat = None
        self.in_a = False
        self.a_href = ""
        self.a_buf = []
        self.items = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        attr_dict = dict(attrs)
        if t in ("h2", "h3", "h4"):
            self.in_heading = True
            self.heading_buf = []
        elif t == "a":
            self.in_a = True
            self.a_href = attr_dict.get("href", "").strip()
            self.a_buf = []

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("h2", "h3", "h4") and self.in_heading:
            self.in_heading = False
            heading = re.sub(r"\s+", " ", "".join(self.heading_buf)).strip().lower()
            for k, v in CAT_MAP.items():
                if k in heading:
                    self.current_cat = v
                    break
        elif t == "a" and self.in_a:
            self.in_a = False
            title = re.sub(r"\s+", " ", "".join(self.a_buf)).strip()
            href = self.a_href
            if (
                self.current_cat
                and title
                and len(title) >= 8
                and len(title) <= 140
                and href
                and "sarkarinetwork.com" in href
                and not any(x in href.lower() for x in ("/category/", "/tag/", "privacy", "contact", "about", "disclaimer", "#"))
            ):
                self.items.append((self.current_cat, title, href))

    def handle_data(self, data):
        if self.in_heading:
            self.heading_buf.append(data)
        if self.in_a:
            self.a_buf.append(data)


def make_slug(cat_id, title):
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return f"{cat_id}-{base[:70]}"


def fetch_html(url):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8", errors="replace")


def main():
    if not os.path.exists(JOBS_JSON_PATH):
        print(f"ERROR: {JOBS_JSON_PATH} not found.")
        return 1

    with open(JOBS_JSON_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    existing_by_slug = {j["slug"]: j for j in data.get("jobs", []) if "slug" in j}
    existing_by_title = {j["title"].strip().lower(): j for j in data.get("jobs", []) if "title" in j}

    try:
        html = fetch_html(SOURCE_URL)
    except Exception as exc:
        print(f"WARN: Could not fetch {SOURCE_URL}: {exc}")
        return 0

    parser = SarkariNetworkParser()
    parser.feed(html)

    if len(parser.items) < 10:
        print(f"WARN: Parsed only {len(parser.items)} items from {SOURCE_URL}; keeping existing jobs-data.json untouched.")
        return 0

    new_jobs = []
    seen_slugs = set()
    for (cat_id, cat_label, date_label), title, href in parser.items:
        slug = make_slug(cat_id, title)
        if slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        prev = existing_by_slug.get(slug) or existing_by_title.get(title.lower())
        job_obj = {
            "slug": slug,
            "title": title,
            "date": prev["date"] if prev and prev.get("date") else f"{TODAY_POSTED} 09:00 AM",
            "catId": cat_id,
            "catLabel": cat_label,
            "dateLabel": date_label,
            "sourceUrl": href,
            "details": prev.get("details") if prev else None,
        }
        new_jobs.append(job_obj)

    # Keep existing jobs not in current scrape (up to 260 total) so archive & details stay rich
    for j in data.get("jobs", []):
        if j["slug"] not in seen_slugs and len(new_jobs) < 260:
            seen_slugs.add(j["slug"])
            new_jobs.append(j)

    uk_slugs = list(data.get("uttarakhandJobs", []))
    for j in new_jobs:
        low = j["title"].lower()
        if any(k in low for k in UK_KEYWORDS) and j["slug"] not in uk_slugs:
            uk_slugs.insert(0, j["slug"])

    notifs = [
        {"title": j["title"], "date": j["date"], "slug": j["slug"]}
        for j in new_jobs[:8]
    ]

    data["lastUpdated"] = TODAY_DISPLAY
    data["notifications"] = notifs
    data["uttarakhandJobs"] = uk_slugs[:12]
    data["jobs"] = new_jobs

    with open(JOBS_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

    if os.path.exists(SITEMAP_PATH):
        with open(SITEMAP_PATH, "r", encoding="utf-8") as f:
            sm = f.read()
        sm_updated = re.sub(r"<lastmod>\d{4}-\d{2}-\d{2}</lastmod>", f"<lastmod>{TODAY_ISO}</lastmod>", sm)
        with open(SITEMAP_PATH, "w", encoding="utf-8") as f:
            f.write(sm_updated)

    print(f"Synced {len(parser.items)} live items from SarkariNetwork (total {len(new_jobs)} jobs, updated {TODAY_DISPLAY}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
