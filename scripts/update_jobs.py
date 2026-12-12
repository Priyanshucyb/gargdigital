# -*- coding: utf-8 -*-
"""
Daily SarkariNetwork Jobs Sync for Garg Digital Services (Rishikesh).
Fetches latest jobs, admit cards, results and updates from sarkarinetwork.com
using only Python standard library, updates jobs-data.json and sitemap.xml.
"""
from datetime import datetime, timezone, timedelta
import html as html_lib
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

SKIP_URLS = (
    "/category/", "/tag/", "/author/", "/wp-", "/privacy", "/contact",
    "/about", "/disclaimer", "/terms", "/govt-scheme-and-id/",
    "/arunachal-pradesh/", "/himachal-pradesh/", "/jammu-kashmir/",
    "/uttar-pradesh/", "/bihar/", "/rajasthan/", "/haryana/", "/punjab/",
    "/delhi/", "/madhya-pradesh/", "/uttarakhand/", "/jharkhand/",
    "/maharashtra/", "/gujarat/", "/chandigarh/", "/offline-form/",
    "/latest-jobs/", "/admit-card/", "/result/", "/answer-key/",
    "/admission/", "/syllabus/", "/sarkari-yojana/"
)

POST_HINTS = (
    "recruitment", "vacancy", "form", "result", "admit", "exam", "answer",
    "admission", "notice", "status", "2025", "2026", "2027", "ssc", "upsc",
    "rrb", "ibps", "uksssc", "ukpsc", "hssc", "dsssb", "bpssc", "bpsc",
    "rpsc", "upessc", "nta", "neet", "jee", "net", "constable", "teacher",
    "officer", "trainee", "apprentice", "clerk", "assistant", "engineer"
)


def classify_title(title):
    low = title.lower()
    if any(k in low for k in ("admit card", "hall ticket", "exam city", "call letter", "pet/pst", "pet / pst", "interview letter")):
        return ("admit", "Admit Card", "Posted")
    if any(k in low for k in ("result", "merit list", "score card", "cutoff", "cut off", "cml list", "final list", "pro. candidates")):
        return ("result", "Result", "Posted")
    if "answer key" in low:
        return ("answer", "Answer Key", "Posted")
    if any(k in low for k in ("offline form", "offline vacancy")) or low.endswith(" offline"):
        return ("offline", "Offline Form", "Last Date")
    if any(k in low for k in ("admission", "jeecup", "aissee", "deled", "polytechnic", "re-registration", "counseling", "counselling")):
        return ("admission", "Admission", "Last Date")
    if any(k in low for k in ("exam date", "exam schedule", "postponed", "exam calendar", "date sheet", "skill test date")):
        return ("exam", "Exam Date", "Posted")
    return ("latest", "Latest Jobs", "Posted")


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


def parse_links(page_html):
    raw_links = re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', page_html, re.S | re.I)
    items = []
    seen_urls = set()
    for href, inner in raw_links:
        href = href.strip()
        if not href or "sarkarinetwork.com/" not in href:
            continue
        low_href = href.lower()
        if low_href in ("https://sarkarinetwork.com/", "http://sarkarinetwork.com/"):
            continue
        if any(skip in low_href for skip in SKIP_URLS) or "#" in low_href:
            continue
        title = html_lib.unescape(re.sub(r"<[^>]+>|\s+", " ", inner)).strip()
        if len(title) < 14 or len(title) > 140:
            continue
        if not (any(h in low_href for h in POST_HINTS) or any(h in title.lower() for h in POST_HINTS)):
            continue
        if href in seen_urls:
            continue
        seen_urls.add(href)
        items.append((classify_title(title), title, href))
    return items


def main():
    if not os.path.exists(JOBS_JSON_PATH):
        print(f"ERROR: {JOBS_JSON_PATH} not found.")
        return 1

    with open(JOBS_JSON_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    existing_by_slug = {j["slug"]: j for j in data.get("jobs", []) if "slug" in j}
    existing_by_title = {j["title"].strip().lower(): j for j in data.get("jobs", []) if "title" in j}

    try:
        page_html = fetch_html(SOURCE_URL)
    except Exception as exc:
        print(f"WARN: Could not fetch {SOURCE_URL}: {exc}")
        return 0

    items = parse_links(page_html)
    if len(items) < 15:
        print(f"WARN: Parsed only {len(items)} items from {SOURCE_URL}; keeping existing jobs-data.json untouched.")
        return 0

    new_jobs = []
    seen_slugs = set()
    for (cat_id, cat_label, date_label), title, href in items:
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

    for j in data.get("jobs", []):
        if j["slug"] not in seen_slugs and len(new_jobs) < 280:
            seen_slugs.add(j["slug"])
            new_jobs.append(j)

    uk_slugs = []
    for j in new_jobs:
        if any(k in j["title"].lower() for k in UK_KEYWORDS) and j["slug"] not in uk_slugs:
            uk_slugs.append(j["slug"])
    for s in data.get("uttarakhandJobs", []):
        if s not in uk_slugs:
            uk_slugs.append(s)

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

    print(f"Synced {len(items)} live items from SarkariNetwork (total {len(new_jobs)} jobs, updated {TODAY_DISPLAY}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
