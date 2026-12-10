#!/usr/bin/env python3
"""
Live Visual Sourcing MVP — Single-file web app + YouTube Data API v3 backend.
Event: Mesa GTM Buildathon, Quest 1 (Magicroll AI)
Scope: Real visuals table + text storyboard + rejected bucket + pins.
No AI video. No AI image. No Instagram/X scraping. No Most Replayed data.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.env"


def load_config(path: Path = CONFIG_PATH) -> dict[str, str]:
    """Load key=value pairs from config.env; OS environment variables always win."""
    cfg: dict[str, str] = {
        "YOUTUBE_API_KEY": "",
        "PORT": "8765",
        "HOST": "127.0.0.1",
        "TIMEZONE": "Asia/Kolkata",
        "CONFIDENCE_HIGH": "80",
        "CONFIDENCE_MID": "70",
        "MAX_RESULTS_PER_QUERY": "8",
    }
    if path.exists():
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k:
                cfg[k] = v
    # Environment variables take precedence over config file
    for k in list(cfg.keys()):
        env_val = os.environ.get(k)
        if env_val is not None and env_val.strip() != "":
            cfg[k] = env_val.strip()
    return cfg


def get_ist_tz(tz_name: str = "Asia/Kolkata") -> timezone | Any:
    if ZoneInfo is not None:
        try:
            return ZoneInfo(tz_name)
        except Exception:
            pass
    return timezone(timedelta(hours=5, minutes=30), name="IST")


def get_time_window(now_ist: datetime | None = None, tz_name: str = "Asia/Kolkata") -> dict[str, Any]:
    """Time window: 00:00:00 IST today to the exact paste time (now_ist)."""
    tz = get_ist_tz(tz_name)
    now = now_ist.astimezone(tz) if now_ist else datetime.now(tz)
    start_ist = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end_ist = now
    start_utc = start_ist.astimezone(timezone.utc)
    end_utc = end_ist.astimezone(timezone.utc)
    return {
        "timezone": tz_name,
        "start_ist": start_ist,
        "end_ist": end_ist,
        "start_iso_utc": start_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end_iso_utc": end_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "display": f"{start_ist.strftime('%d %b %Y, %H:%M')} IST to {end_ist.strftime('%H:%M')} IST",
        "date_label": start_ist.strftime("%d %b %Y"),
    }


# ---------------------------------------------------------------------------
# 1. Script Parser & 5-Check Validation
# ---------------------------------------------------------------------------

EVENT_KEYWORDS = {
    "fire", "blaze", "flood", "flooding", "waterlogging", "rain", "rainfall",
    "cyclone", "storm", "earthquake", "quake", "tremor", "landslide", "collapse",
    "crash", "accident", "collision", "derailment", "blast", "explosion", "leak",
    "protest", "march", "strike", "rally", "demonstration", "clash", "riot",
    "launch", "lift-off", "liftoff", "mission", "satellite", "rocket",
    "summit", "conference", "briefing", "speech", "address", "announcement",
    "verdict", "ruling", "hearing", "arrest", "detained", "raid", "rescue",
    "evacuation", "evacuated", "outage", "blackout", "disruption", "delay",
    "cyberattack", "breach", "hack", "merger", "acquisition", "ipo", "deal",
    "inauguration", "inaugurated", "opened", "unveiled", "released", "declared",
    "broke", "erupted", "struck", "hit", "damaged", "injured", "killed", "died",
    "closed", "shut", "suspended", "cancelled", "canceled", "diverted", "alert",
    "warning", "advisory", "match", "final", "victory", "won", "defeated",
    "wildfire", "heatwave", "fog", "smog", "pollution", "aqi", "spill",
    "election", "vote", "voting", "poll", "results", "budget", "policy", "rate",
    "cut", "hike", "surge", "plunge", "fell", "rose", "crisis", "emergency",
    "incident", "breaking", "update", "report", "reported", "confirmed",
}

KNOWN_PLACES = {
    "india", "mumbai", "delhi", "new delhi", "bengaluru", "bangalore", "chennai",
    "kolkata", "hyderabad", "pune", "ahmedabad", "jaipur", "lucknow", "kochi",
    "chandigarh", "bhopal", "indore", "surat", "nagpur", "patna", "guwahati",
    "noida", "gurugram", "gurgaon", "thane", "navi mumbai", "maharashtra",
    "karnataka", "tamil nadu", "kerala", "gujarat", "rajasthan", "uttar pradesh",
    "west bengal", "telangana", "andhra pradesh", "punjab", "haryana", "bihar",
    "odisha", "assam", "goa", "himachal", "uttarakhand", "kashmir", "ladakh",
    "sriharikota", "usa", "us", "united states", "uk", "united kingdom", "london",
    "new york", "washington", "california", "tokyo", "japan", "china", "beijing",
    "shanghai", "dubai", "uae", "singapore", "paris", "france", "germany", "berlin",
    "ukraine", "kyiv", "russia", "moscow", "israel", "gaza", "iran", "australia",
    "sydney", "melbourne", "canada", "toronto", "pakistan", "karachi", "lahore",
    "bangladesh", "dhaka", "nepal", "kathmandu", "sri lanka", "colombo",
    "airport", "station", "highway", "expressway", "metro", "bridge", "port",
    "harbour", "harbor", "parliament", "supreme court", "secretariat", "downtown",
}

PUBLIC_ROLES = {
    "pm", "prime minister", "president", "minister", "cm", "chief minister",
    "governor", "mayor", "mp", "mla", "senator", "congressman", "spokesperson",
    "ceo", "chairman", "chairperson", "director", "commissioner", "chief",
    "judge", "justice", "police", "firefighters", "fire brigade", "ndrf", "sdrf",
    "isro", "nasa", "un", "who", "rbi", "sebi", "imd", "ndma", "army", "navy",
    "air force", "coast guard", "officials", "authorities", "government",
    "ministry", "department", "administration", "agency", "court", "committee",
    "protesters", "demonstrators", "residents", "commuters", "passengers",
    "workers", "farmers", "students", "doctors", "scientists", "engineers",
    "air india", "indigo", "vistara", "spicejet", "railways", "indian railways",
    "bmc", "dda", "bbmp", "dmrc", "bcci", "icc", "fifa", "openai", "google",
    "microsoft", "apple", "meta", "amazon", "tesla", "spacex", "tata", "reliance",
    "infosys", "adani", "hdfc", "sbi",
}

PUBLIC_TITLE_PREFIXES = {
    "pm", "president", "minister", "cm", "governor", "mayor", "senator",
    "dr", "dr.", "prof", "prof.", "chief", "judge", "justice", "gen", "gen.",
    "general", "captain", "coach", "ceo", "chairman", "director", "mp", "mla",
}

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "as", "is", "was", "are", "were", "be", "been", "has",
    "have", "had", "that", "this", "it", "its", "their", "they", "we", "our",
    "today", "now", "just", "breaking", "news", "update", "report", "reports",
    "said", "says", "after", "amid", "over", "into", "near", "across", "about",
    "more", "than", "also", "still", "several", "many", "some", "all", "no",
    "not", "being", "under", "during", "while", "when", "where", "who", "how",
}

MONTH_WORDS = {
    "jan", "january", "feb", "february", "mar", "march", "apr", "april",
    "may", "jun", "june", "jul", "july", "aug", "august", "sep", "sept",
    "september", "oct", "october", "nov", "november", "dec", "december",
}

DAY_WORDS = {
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
}


def parse_script(script: str) -> dict[str, Any]:
    """
    Run the 5 checks in PRD priority order:
      1. What happened (block if missing)
      2. When (default to today; pin: "time not given, assumed today.")
      3. Where (pin: "location not given.")
      4. Who (pin: "people not named." Never search private individuals.)
      5. How (pin: "cause not given, hypothesised.")
    """
    cleaned = re.sub(r"\s+", " ", (script or "").strip())
    lower = cleaned.lower()
    words = re.findall(r"[a-zA-Z0-9'-]+", cleaned)
    lower_words = [w.lower() for w in words]

    pins: list[dict[str, str]] = []

    # 1. What happened (Priority 1 — required)
    has_event_kw = any(w in EVENT_KEYWORDS for w in lower_words)
    # Also accept a clear declarative sentence (>= 5 words with a verb-like token)
    has_verb_like = bool(re.search(
        r"\b(is|was|are|were|has|have|had|\w+ed|\w+ing|hits|strikes|launches|announces|reports|begins|starts|stops|halts|faces|sees)\b",
        lower,
    ))
    non_meta_words = [
        w for w in lower_words
        if w not in KNOWN_PLACES and w not in MONTH_WORDS and w not in DAY_WORDS
        and w not in {"today", "yesterday", "tonight", "morning", "evening", "afternoon", "ist", "am", "pm", "breaking", "news"}
        and not re.fullmatch(r"\d+", w)
    ]

    if not cleaned or len(non_meta_words) < 2 or (not has_event_kw and not (len(non_meta_words) >= 5 and has_verb_like)):
        return {
            "blocked": True,
            "block_reason": "What happened is missing. Please describe the incident or event before sourcing visuals.",
            "fields": {
                "what_happened": None,
                "when": None,
                "where": None,
                "who": None,
                "how": None,
            },
            "pins": [
                {"field": "What happened", "message": "Missing required field — blocked until added."}
            ],
            "search_query": "",
            "private_names_redacted": [],
        }

    # Summarize "what happened" without 140-char ellipsis truncation (end at last full sentence within 200 chars)
    sentences_all = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    first_sentence = sentences_all[0] if sentences_all else cleaned
    if len(first_sentence) <= 200:
        what_happened = first_sentence
    else:
        cut = first_sentence[:200].rsplit(" ", 1)[0].rstrip(",;:")
        what_happened = cut if cut else first_sentence[:200]

    # 2. When (Priority 2)
    when_patterns = [
        r"\b\d{1,2}:\d{2}\s*(?:am|pm|ist|utc)?\b",
        r"\b\d{1,2}\s*(?:am|pm)\b",
        r"\b(?:today|this morning|this afternoon|this evening|tonight|earlier today|just now|hours? ago|minutes? ago|overnight|dawn|noon|midnight)\b",
        r"\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*(?:\s+\d{4})?\b",
        r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?\b",
        r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    ]
    when_matches: list[str] = []
    for pat in when_patterns:
        for m in re.finditer(pat, cleaned, flags=re.IGNORECASE):
            val = m.group(0).strip()
            if val.lower() not in [x.lower() for x in when_matches]:
                when_matches.append(val)
    if when_matches:
        when_val: str | None = ", ".join(when_matches[:3])
    else:
        when_val = None
        pins.append({"field": "When", "message": "time not given, assumed today."})

    # 3. Where (Priority 3)
    where_found: list[str] = []
    for place in sorted(KNOWN_PLACES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(place)}\b", lower):
            # Capture original casing if present
            m = re.search(rf"\b{re.escape(place)}\b", cleaned, flags=re.IGNORECASE)
            label = m.group(0) if m else place.title()
            if label.lower() not in [x.lower() for x in where_found]:
                where_found.append(label)
    # Also check prepositional capitalized phrases: "in <Place>", "at <Place>", "near <Place>"
    for m in re.finditer(r"\b(?:in|at|near|outside|across)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+){0,2})\b", cleaned):
        cand = m.group(1).strip()
        if cand.lower() not in MONTH_WORDS and cand.lower() not in DAY_WORDS and cand.lower() not in [x.lower() for x in where_found]:
            if cand.lower() not in PUBLIC_ROLES:
                where_found.append(cand)
    if where_found:
        where_val: str | None = ", ".join(where_found[:3])
    else:
        where_val = None
        pins.append({"field": "Where", "message": "location not given."})

    # 4. Who (Priority 4 — never search private individuals)
    who_public: list[str] = []
    for role in sorted(PUBLIC_ROLES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(role)}\b", lower):
            m = re.search(rf"\b{re.escape(role)}\b", cleaned, flags=re.IGNORECASE)
            label = m.group(0) if m else role
            if label.lower() not in [x.lower() for x in who_public]:
                who_public.append(label)

    # Detect titled public figures: e.g. "PM Narendra Modi", "Minister Ashwini Vaishnaw"
    titled_names: set[str] = set()
    for m in re.finditer(
        r"\b(PM|Prime Minister|President|Minister|CM|Chief Minister|Governor|Mayor|Senator|Dr\.|Chief|Judge|Justice|CEO|Chairman|Director|MP|MLA)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b",
        cleaned,
    ):
        full = m.group(0).strip()
        titled_names.add(m.group(2).strip().lower())
        if full.lower() not in [x.lower() for x in who_public]:
            who_public.append(full)

    # Detect likely private individual names (Two capitalized words not in places, months, public roles, titled names)
    private_names_redacted: list[str] = []
    place_tokens = {p.lower() for p in where_found} | KNOWN_PLACES
    for m in re.finditer(r"\b([A-Z][a-z]{2,}\s+[A-Z][a-z]{2,})\b", cleaned):
        cand = m.group(1).strip()
        cand_low = cand.lower()
        # Skip sentence-start common phrases or known entities
        first_w, second_w = cand_low.split(" ", 1)
        if (
            cand_low in place_tokens
            or first_w in place_tokens
            or second_w in place_tokens
            or cand_low in PUBLIC_ROLES
            or cand_low in titled_names
            or first_w in PUBLIC_TITLE_PREFIXES
            or first_w in MONTH_WORDS
            or second_w in MONTH_WORDS
            or first_w in STOPWORDS
            or first_w in EVENT_KEYWORDS
            or second_w in EVENT_KEYWORDS
            or second_w in {"airport", "station", "bridge", "highway", "expressway", "court", "police", "fire", "metro", "port", "news", "times", "post", "india", "ministry", "department", "authority", "commission", "council", "board", "hospital", "university", "school", "bank", "tower", "building", "road", "street", "nagar", "district", "valley", "river", "lake", "sea", "ocean"}
        ):
            continue
        # Check if preceded by a public title
        prefix_slice = cleaned[max(0, m.start() - 20):m.start()].lower().strip()
        if any(prefix_slice.endswith(t) for t in PUBLIC_TITLE_PREFIXES):
            continue
        if cand not in private_names_redacted:
            private_names_redacted.append(cand)

    if private_names_redacted:
        pins.append({
            "field": "Privacy (Who)",
            "message": f"private individual(s) excluded from search ({len(private_names_redacted)} redacted — never search private people).",
        })

    if who_public:
        who_val: str | None = ", ".join(who_public[:4])
    elif private_names_redacted:
        who_val = "Private individual(s) mentioned (excluded from search)"
    else:
        who_val = None
        pins.append({"field": "Who", "message": "people not named."})

    # 5. How (Priority 5)
    how_patterns = [
        r"\b(?:due to|caused by|triggered by|sparked by|because of|following|amid|after a|after an|suspected|blamed on|linked to)\s+([^.,;]{4,80})",
        r"\b(short circuit|heavy rain|torrential rain|cloudburst|technical snag|engine failure|gas leak|brake failure|signal failure|human error|structural collapse|cyberattack|ransomware)\b",
    ]
    how_val: str | None = None
    for pat in how_patterns:
        m = re.search(pat, cleaned, flags=re.IGNORECASE)
        if m:
            how_val = m.group(0).strip().rstrip(".,;")
            break
    if not how_val:
        pins.append({"field": "How", "message": "cause not given, hypothesised."})

    # Build clean search query (strictly excluding private individual names!)
    sanitized_for_query = cleaned
    for pname in private_names_redacted:
        sanitized_for_query = re.sub(re.escape(pname), " ", sanitized_for_query)

    # Pick high-signal keywords for YouTube search (5-8 words max for precision)
    query_tokens: list[str] = []
    # Prioritize where + event keywords + salient nouns
    for loc in where_found[:2]:
        for tok in re.findall(r"[a-zA-Z0-9]+", loc):
            if tok.lower() not in [q.lower() for q in query_tokens]:
                query_tokens.append(tok)
    for tok in re.findall(r"[a-zA-Z0-9-]+", sanitized_for_query):
        tl = tok.lower()
        if len(tl) < 3 or tl in STOPWORDS or tl in MONTH_WORDS or tl in DAY_WORDS:
            continue
        if re.fullmatch(r"\d+", tl):
            continue
        if tl in EVENT_KEYWORDS or (tok[0].isupper() and tl not in STOPWORDS):
            if tl not in [q.lower() for q in query_tokens]:
                query_tokens.append(tok)
        if len(query_tokens) >= 7:
            break
    if len(query_tokens) < 4:
        for tok in re.findall(r"[a-zA-Z0-9-]+", sanitized_for_query):
            tl = tok.lower()
            if len(tl) >= 4 and tl not in STOPWORDS and tl not in [q.lower() for q in query_tokens]:
                query_tokens.append(tok)
            if len(query_tokens) >= 6:
                break

    search_query = " ".join(query_tokens[:7]).strip()

    return {
        "blocked": False,
        "block_reason": None,
        "fields": {
            "what_happened": what_happened,
            "when": when_val,
            "where": where_val,
            "who": who_val,
            "how": how_val,
        },
        "pins": pins,
        "search_query": search_query,
        "keywords": [t.lower() for t in query_tokens],
        "private_names_redacted": private_names_redacted,
    }


# ---------------------------------------------------------------------------
# 2. YouTube Data API v3 Search & Metadata Enrichment
# ---------------------------------------------------------------------------

def scrub_secret(text: str, secret: str = "") -> str:
    """Remove any API key value or Google API key pattern from error text."""
    cleaned = str(text or "")
    if secret:
        cleaned = cleaned.replace(secret, "[REDACTED]")
        cleaned = cleaned.replace(urllib.parse.quote(secret, safe=""), "[REDACTED]")
    cleaned = re.sub(r"([?&]key=)[^&\s\"']+", r"\1[REDACTED]", cleaned)
    cleaned = re.sub(r"AIza[0-9A-Za-z\-_]{10,}", "[REDACTED]", cleaned)
    return cleaned


def http_get_json(url: str, timeout: int = 12, api_key: str = "") -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "LiveVisualSourcingMVP/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        detail = body
        try:
            err_json = json.loads(body)
            detail = err_json.get("error", {}).get("message", body)
        except Exception:
            pass
        safe_detail = scrub_secret(detail, api_key)
        raise RuntimeError(f"YouTube API HTTP {e.code}: {safe_detail}") from None
    except urllib.error.URLError as e:
        safe_reason = scrub_secret(str(e.reason), api_key)
        raise RuntimeError(f"Network error contacting YouTube API: {safe_reason}") from None


def search_youtube(
    query: str,
    window: dict[str, Any],
    api_key: str,
    max_results: int = 8,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Search YouTube Data API v3 within [publishedAfter, publishedBefore]:
      1. Creative Commons pass (videoLicense=creativeCommon) for Blue items
      2. Standard pass for Green (official/public domain) and Yellow/Red items
    Then enrich all unique video IDs via /videos to get exact status.license and metadata.
    """
    notes: list[str] = []
    if not api_key:
        notes.append("YOUTUBE_API_KEY is not set in environment or config.env — YouTube search skipped.")
        return [], notes
    if not query:
        notes.append("Empty search query — YouTube search skipped.")
        return [], notes

    base_search = "https://www.googleapis.com/youtube/v3/search"
    found_map: dict[str, dict[str, Any]] = {}

    passes = [
        ("creativeCommon", {"videoLicense": "creativeCommon"}),
        ("any", {}),
    ]
    for pass_name, extra in passes:
        params = {
            "part": "snippet",
            "type": "video",
            "q": query,
            "publishedAfter": window["start_iso_utc"],
            "publishedBefore": window["end_iso_utc"],
            "maxResults": str(max_results),
            "order": "relevance",
            "safeSearch": "moderate",
            "key": api_key,
        }
        params.update(extra)
        url = f"{base_search}?{urllib.parse.urlencode(params)}"
        data = http_get_json(url, api_key=api_key)
        for item in data.get("items", []):
            vid = item.get("id", {}).get("videoId")
            if not vid:
                continue
            if vid not in found_map:
                found_map[vid] = {
                    "video_id": vid,
                    "snippet": item.get("snippet", {}),
                    "found_via_cc_filter": pass_name == "creativeCommon",
                }
            elif pass_name == "creativeCommon":
                found_map[vid]["found_via_cc_filter"] = True

    if not found_map:
        return [], notes

    # Enrich via /videos endpoint (max 50 IDs per call)
    video_ids = list(found_map.keys())[:25]
    details_url = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode({
        "part": "snippet,status,contentDetails,statistics",
        "id": ",".join(video_ids),
        "key": api_key,
    })
    details_data = http_get_json(details_url, api_key=api_key)
    enriched: list[dict[str, Any]] = []
    for item in details_data.get("items", []):
        vid = item.get("id")
        if not vid:
            continue
        snippet = item.get("snippet", {})
        status = item.get("status", {})
        stats = item.get("statistics", {})
        thumbs = snippet.get("thumbnails", {})
        thumb_url = (
            thumbs.get("medium", {}).get("url")
            or thumbs.get("high", {}).get("url")
            or thumbs.get("default", {}).get("url")
            or ""
        )
        enriched.append({
            "video_id": vid,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "title": snippet.get("title", "").strip(),
            "description": snippet.get("description", "").strip(),
            "channel_title": snippet.get("channelTitle", "").strip(),
            "channel_id": snippet.get("channelId", ""),
            "published_at": snippet.get("publishedAt", ""),
            "thumbnail": thumb_url,
            "license": status.get("license", "youtube"),  # "creativeCommon" or "youtube"
            "found_via_cc_filter": found_map.get(vid, {}).get("found_via_cc_filter", False),
            "view_count": int(stats.get("viewCount", 0) or 0),
            "live_broadcast": snippet.get("liveBroadcastContent", "none"),
        })

    return enriched, notes


# ---------------------------------------------------------------------------
# 3. Rights Classification, Scoring (0-100), and Routing
# ---------------------------------------------------------------------------

RISKY_OR_NON_NEWS_SIGNALS = (
    "animated", "animation", "anime", "drama", "episode", "manhwa", "recap",
    "audiobook", "audio book", "漫剧", "短剧", "숏폼", "드라마", "한글자막",
    "ai generated", "ai-generated", "midjourney", "sora", "runway", "veo",
    "simulation", "simulated", "cgi", "full movie", "short film", "parody",
    "reaction video", "reacts to", "roast", "meme", "remix", "music video", "official video",
    "lyric video", "gameplay", "gta", "minecraft", "roblox", "trailer", "teaser",
    "compilation", "top 10", "prank", "clickbait", "shorts viral",
    "status video", "whatsapp status", "fan made", "fan-made", "reupload",
)

COMMENTARY_EXPLAINER_SIGNALS = {
    "explained", "explainer", "why ", "analysis", "commentary", "recap",
    "roundup", "last 24 hours", "top stories", "khabrein", "history behind",
    "war behind", "deep dive", "breakdown", "opinion", "editorial", "podcast",
    "panel", "debate", "what we know", "everything you need to know", "summary",
}


def is_event_footage(video: dict[str, Any]) -> bool:
    """Return False for commentary, explainer, or recap videos; True for event footage."""
    title_low = video.get("title", "").lower()
    chan_low = video.get("channel_title", video.get("owner", "")).lower()
    combined = f"{title_low} {chan_low}"
    return not any(sig in combined for sig in COMMENTARY_EXPLAINER_SIGNALS)


def parse_youtube_utc(published_at: str) -> datetime | None:
    if not published_at:
        return None
    try:
        return datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except ValueError:
        return None


def classify_rights(video: dict[str, Any]) -> tuple[str, str, str]:
    """
    Return (label, credit_line, rights_note).
    Rules:
      - A YouTube item can NEVER be Green.
      - Red: clearly not usable (animation, anime, drama, AI/CGI, non-news entertainment).
      - Blue: Creative Commons (videoLicense=creativeCommon in YouTube API). Must show credit line.
      - Yellow: standard-licence YouTube video (editor must decide).
      - Green: ONLY with a verifiable non-YouTube public-domain/CC0/official-release signal.
               Never award Green from a channel name or title.
    """
    title_low = video.get("title", "").lower()
    chan_low = video.get("channel_title", video.get("owner", "")).lower()
    desc_low = video.get("description", "").lower()
    combined = f"{title_low} {chan_low} {desc_low}"

    # 1. Red: clearly unusable non-news/synthetic/entertainment content (consistent across title, channel, description)
    for sig in RISKY_OR_NON_NEWS_SIGNALS:
        if sig in combined:
            return (
                "Red",
                "",
                f"Clearly not usable ('{sig}') — rejected.",
            )

    is_youtube = bool(video.get("video_id")) or "youtube.com" in video.get("url", "").lower() or "youtu.be" in video.get("url", "").lower()

    # 2. Blue: Creative Commons confirmed via YouTube API
    is_cc = video.get("license") == "creativeCommon" or bool(video.get("found_via_cc_filter"))
    if is_cc:
        owner = video.get("channel_title", "Unknown Creator")
        credit = f"Credit: {owner} (CC BY, via YouTube)"
        note = "Creative Commons license (videoLicense=creativeCommon)."
        return ("Blue", credit, note)

    # 3. Green: ONLY non-YouTube items with a verifiable public-domain/CC0/official-release signal
    if not is_youtube and video.get("verified_public_domain") is True:
        owner = video.get("channel_title", "Verified source")
        return ("Green", f"Source: {owner} (Verified Public Domain / CC0)", "Verifiable public-domain/CC0 release.")

    # 4. Yellow: standard-licence YouTube video (never Green)
    if is_youtube:
        return (
            "Yellow",
            f"Standard YouTube licence — {video.get('channel_title', 'Unknown')} (Editor must decide)",
            "Standard YouTube license; editor must decide.",
        )

    # Fallback Red for unknown non-YouTube sources
    return ("Red", "", "Unverified source without clear rights basis.")


def score_video(video: dict[str, Any], parsed: dict[str, Any], label: str) -> tuple[int, list[str], int]:
    """Compute a transparent 0-100 confidence score (no bonus for unverified channel names)."""
    title_low = video.get("title", "").lower()
    desc_low = video.get("description", "").lower()
    combined = f"{title_low} {desc_low}"

    reasons: list[str] = []
    score = 0
    topic_match_score = 0

    # 1. Keyword relevance (0-55 pts)
    keywords = [k for k in parsed.get("keywords", []) if len(k) >= 3]
    if keywords:
        title_hits = sum(1 for k in keywords if k in title_low)
        body_hits = sum(1 for k in keywords if k in combined)
        title_ratio = title_hits / len(keywords)
        body_ratio = body_hits / len(keywords)
        kw_pts = min(55, int(round(title_ratio * 35 + body_ratio * 20)))
        topic_match_score = kw_pts
        score += kw_pts
        reasons.append(f"topic match {body_hits}/{len(keywords)} keywords (+{kw_pts})")

    # 2. Location match bonus (0-15 pts)
    where_val = parsed.get("fields", {}).get("where")
    if where_val:
        loc_parts = [p.strip().lower() for p in where_val.split(",") if p.strip()]
        if any(lp in combined for lp in loc_parts):
            score += 15
            reasons.append("location matched (+15)")
    else:
        score += 8

    # 3. License clarity (0-20 pts — no channel-name bonus)
    if label == "Green":
        score += 20
        reasons.append("verifiable public-domain/CC0 release (+20)")
    elif label == "Blue":
        score += 20
        reasons.append("Creative Commons license (+20)")
    elif label == "Yellow":
        score += 12
        reasons.append("standard YouTube license (+12)")
    else:
        score += 5

    # 4. Metadata completeness (0-10 pts)
    if video.get("thumbnail") and video.get("description"):
        score += 10
        reasons.append("complete metadata (+10)")
    elif video.get("thumbnail"):
        score += 5

    score = max(0, min(100, score))
    return score, reasons, topic_match_score


def one_line_description(video: dict[str, Any]) -> str:
    title = re.sub(r"\s+", " ", video.get("title", "")).strip()
    desc = re.sub(r"\s+", " ", video.get("description", "")).strip()
    if title and len(title) >= 35:
        return title[:120] + ("…" if len(title) > 120 else "")
    combined = f"{title} — {desc}" if desc else title
    return combined[:120] + ("…" if len(combined) > 120 else "")


def evaluate_and_route(
    videos: list[dict[str, Any]],
    parsed: dict[str, Any],
    window: dict[str, Any],
    high_threshold: int = 80,
    mid_threshold: int = 70,
) -> dict[str, Any]:
    """
    Apply strict IST time-window check, relevance floor, rights labeling, confidence scoring, and routing:
      0. Outside IST window -> Rejected bucket
      1. Topic match score == 0 -> Rejected bucket ("No topic match to the script."), every label incl. Yellow
      2. Red (any score) -> Rejected bucket, with reason
      3. Yellow (any score) -> Editor Queue Section A ("Yellow: editor must decide.")
      4. Green or Blue, score >= 80 -> Visual Table ("Ready")
      5. Green or Blue, score 70-79 -> Editor Queue Section B ("Lower confidence 70-79: editor to confirm.")
      6. Green or Blue, score < 70 -> Rejected bucket, with reason
    """
    tz = get_ist_tz(window["timezone"])
    start_ist: datetime = window["start_ist"]
    end_ist: datetime = window["end_ist"]

    table_rows: list[dict[str, Any]] = []
    editor_queue_yellow: list[dict[str, Any]] = []
    editor_queue_lower_conf: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for vid in videos:
        pub_utc = parse_youtube_utc(vid.get("published_at", ""))
        pub_ist = pub_utc.astimezone(tz) if pub_utc else None
        posted_ist_str = pub_ist.strftime("%d %b %Y, %H:%M IST") if pub_ist else "Unknown"

        label, credit_line, rights_note = classify_rights(vid)
        score, score_reasons, topic_match_score = score_video(vid, parsed, label)
        footage_flag = is_event_footage(vid)

        item = {
            "video_id": vid.get("video_id", ""),
            "preview": vid.get("thumbnail", ""),
            "source_url": vid.get("url", ""),
            "title": vid.get("title", ""),
            "owner": vid.get("channel_title", "Unknown"),
            "credit_line": credit_line,
            "posted_ist": posted_ist_str,
            "description": one_line_description(vid),
            "label": label,
            "rights_note": rights_note,
            "score": score,
            "topic_match_score": topic_match_score,
            "score_breakdown": "; ".join(score_reasons),
            "is_footage": footage_flag,
            "status": "",
            "rejection_reason": "",
        }

        # Check 0: Strict IST time window (00:00 to paste time, same day)
        if pub_ist is None or pub_ist < start_ist or pub_ist > end_ist:
            item["status"] = "Rejected"
            item["rejection_reason"] = (
                f"Outside today's IST time window ({window['display']}); posted {posted_ist_str}."
            )
            rejected.append(item)
            continue

        # Rule 1 (Relevance floor): Zero topic match -> Rejected for every label including Yellow
        if topic_match_score == 0:
            item["status"] = "Rejected"
            item["rejection_reason"] = "No topic match to the script."
            rejected.append(item)
            continue

        # Rule 2: Red (any score) -> Rejected
        if label == "Red":
            item["status"] = "Rejected"
            item["rejection_reason"] = f"Red rights label: {rights_note}"
            rejected.append(item)
            continue

        # Rule 2b (Auto-reject commentary): non-footage rejected for every label except Red
        if not footage_flag:
            item["status"] = "Rejected"
            item["rejection_reason"] = "Commentary or explainer, not event footage."
            rejected.append(item)
            continue

        # Rule 3: Yellow (any score, including below 70) -> Editor Queue Section A
        if label == "Yellow":
            item["status"] = "Pending editor decision (Yellow)"
            editor_queue_yellow.append(item)
            continue

        # Rules 3-5: Green or Blue
        if score >= high_threshold:
            item["status"] = "Ready"
            table_rows.append(item)
        elif score >= mid_threshold:
            item["status"] = "Lower confidence 70–79 (editor to confirm)"
            editor_queue_lower_conf.append(item)
        else:
            item["status"] = "Rejected"
            item["rejection_reason"] = (
                f"{label} item scored {score}/100 (below {mid_threshold}): {item['score_breakdown']}."
            )
            rejected.append(item)

    # Sort each bucket by score descending
    table_rows.sort(key=lambda x: x["score"], reverse=True)
    editor_queue_yellow.sort(key=lambda x: x["score"], reverse=True)
    editor_queue_lower_conf.sort(key=lambda x: x["score"], reverse=True)
    rejected.sort(key=lambda x: x["score"], reverse=True)

    # Assign 1-based row numbers for Table A references in the storyboard
    for idx, row in enumerate(table_rows, start=1):
        row["row_num"] = idx

    return {
        "table_rows": table_rows,
        "editor_queue_yellow": editor_queue_yellow,
        "editor_queue_lower_conf": editor_queue_lower_conf,
        "rejected": rejected,
    }


# ---------------------------------------------------------------------------
# 4. Text Storyboard Builder (Section B)
# ---------------------------------------------------------------------------

def build_storyboard(script: str, parsed: dict[str, Any], table_rows: list[dict[str, Any]], window: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Build a scene-by-scene text storyboard from the script.
    A scene may reference a table row ONLY if that row is event footage (is_footage=True).
    Commentary, explainer, or recap videos are never referenced as scene visuals.
    """
    fields = parsed["fields"]
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", script.strip()) if s.strip()]
    first_sentence = sentences[0] if sentences else script.strip()
    what = fields.get("what_happened") or first_sentence
    where = fields.get("where")
    when = fields.get("when") or f"today ({window['date_label']}, assumed)"
    who = fields.get("who")
    how = fields.get("how")

    def trim_word_boundary(text: str, limit: int) -> str:
        text = text.strip()
        if len(text) <= limit:
            return text
        cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:")
        return cut if cut else text[:limit]

    footage_rows = [r for r in table_rows if r.get("is_footage", False)]

    def visual_ref(idx: int) -> dict[str, Any]:
        if idx < len(footage_rows):
            r = footage_rows[idx]
            title_short = r["title"][:90] + ("…" if len(r["title"]) > 90 else "")
            return {
                "has_real_visual": True,
                "row_ref": f'Table A, Row #{r["row_num"]}: "{title_short}" [{r["label"]}]',
                "row_num": r["row_num"],
            }
        return {
            "has_real_visual": False,
            "row_ref": "Hypothesised: no confirmed footage.",
            "row_num": None,
        }

    scenes: list[dict[str, Any]] = []

    # Scene 1: Breaking Hook / Establishing
    ref0 = visual_ref(0)
    scenes.append({
        "scene_num": 1,
        "title": "Opening / Breaking Hook",
        "visual_direction": (
            f"Wide establishing shot of {where} showing the immediate scene of the incident."
            if where
            else "Wide establishing shot of the incident scene (location not given — hypothesised framing)."
        ),
        "caption": first_sentence if len(first_sentence) <= 200 else trim_word_boundary(first_sentence, 200),
        **ref0,
    })

    # Scene 2: Core Incident Detail (must not repeat Scene 1)
    ref1 = visual_ref(1)
    scenes.append({
        "scene_num": 2,
        "title": "Core Incident Footage",
        "visual_direction": f"Closer on-the-ground angle capturing what happened ({when}).",
        "caption": f"Developing: {trim_word_boundary(first_sentence, 90)}",
        **ref1,
    })

    # Scene 3: Key People / Official Response
    ref2 = visual_ref(2)
    scenes.append({
        "scene_num": 3,
        "title": "Official Response / Key Figures",
        "visual_direction": (
            f"Cutaway showing {who} responding or briefing media."
            if who and "Private individual" not in who
            else "Cutaway of emergency or official response (people not named — hypothesised)."
        ),
        "caption": (
            sentences[2]
            if len(sentences) > 2
            else (f"Authorities and {who} are monitoring the situation." if who else "Officials have not yet named key individuals involved.")
        ),
        **ref2,
    })

    # Scene 4: Cause / Context / What's Next
    ref3 = visual_ref(3)
    scenes.append({
        "scene_num": 4,
        "title": "Cause & Next Steps",
        "visual_direction": (
            f"Contextual visual illustrating the reported cause ({how}) with lower-third timeline graphic."
            if how
            else "Contextual graphic card summarizing known facts (cause not given — hypothesised)."
        ),
        "caption": (
            f"Reported cause: {how}. Stay tuned for verified updates."
            if how
            else "Cause is not yet confirmed; updates will follow as verified visuals arrive."
        ),
        **ref3,
    })

    return scenes


def run_pipeline(
    script: str,
    cfg: dict[str, str],
    now_ist: datetime | None = None,
    mock_videos: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Full end-to-end sourcing pipeline."""
    window = get_time_window(now_ist=now_ist, tz_name=cfg.get("TIMEZONE", "Asia/Kolkata"))
    parsed = parse_script(script)

    if parsed["blocked"]:
        return {
            "blocked": True,
            "block_reason": parsed["block_reason"],
            "parsed": parsed,
            "time_window": {
                "display": window["display"],
                "start_iso_utc": window["start_iso_utc"],
                "end_iso_utc": window["end_iso_utc"],
                "timezone": window["timezone"],
            },
        }

    api_key = cfg.get("YOUTUBE_API_KEY", "").strip()
    max_results = int(cfg.get("MAX_RESULTS_PER_QUERY", "8") or "8")
    high_t = int(cfg.get("CONFIDENCE_HIGH", "80") or "80")
    mid_t = int(cfg.get("CONFIDENCE_MID", "70") or "70")

    api_error: str | None = None
    search_notes: list[str] = []

    if mock_videos is not None:
        videos = mock_videos
    else:
        try:
            videos, search_notes = search_youtube(
                query=parsed["search_query"],
                window=window,
                api_key=api_key,
                max_results=max_results,
            )
        except Exception as exc:
            videos = []
            api_error = scrub_secret(str(exc), api_key)

    routed = evaluate_and_route(
        videos=videos,
        parsed=parsed,
        window=window,
        high_threshold=high_t,
        mid_threshold=mid_t,
    )

    storyboard = build_storyboard(
        script=script,
        parsed=parsed,
        table_rows=routed["table_rows"],
        window=window,
    )

    # Combine script pins with system/search pins
    all_pins = list(parsed["pins"])
    for note in search_notes:
        all_pins.append({"field": "Search", "message": note})
    if api_error:
        all_pins.append({"field": "YouTube API Error", "message": api_error})

    has_queued_candidates = bool(routed["editor_queue_yellow"] or routed["editor_queue_lower_conf"])
    if routed["table_rows"]:
        table_empty_msg = None
    elif has_queued_candidates:
        table_empty_msg = "No items approved yet. Approve items in the editor queue below to add them here."
    else:
        table_empty_msg = "No real visuals found in the time window."

    return {
        "blocked": False,
        "time_window": {
            "display": window["display"],
            "start_iso_utc": window["start_iso_utc"],
            "end_iso_utc": window["end_iso_utc"],
            "timezone": window["timezone"],
        },
        "parsed": parsed,
        "search_query": parsed["search_query"],
        "api_configured": bool(api_key),
        "api_error": api_error,
        "table_rows": routed["table_rows"],
        "table_empty_message": table_empty_msg,
        "editor_queue_yellow": routed["editor_queue_yellow"],
        "editor_queue_lower_conf": routed["editor_queue_lower_conf"],
        "rejected": routed["rejected"],
        "storyboard": storyboard,
        "storyboard_label": "Hypothesised where no source confirms it.",
        "pins": all_pins,
        "disclaimer": "Rights labels are indicative, not legal advice.",
        "out_of_scope": [
            "Instagram and X: not scraped (a live build cannot use a logged-in session; consumer subscriptions such as Grok do not provide programmatic API access).",
            "YouTube 'Most Replayed' data: not available via YouTube Data API v3.",
            "No AI-generated video and no AI-generated images.",
        ],
    }


# ---------------------------------------------------------------------------
# 5. Single-Page Web UI (HTML + CSS + JS)
# ---------------------------------------------------------------------------

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Live Visual Sourcing MVP</title>
<style>
  :root {
    --bg: #0e1116;
    --surface: #161b22;
    --surface-2: #1d2430;
    --border: #2c3545;
    --text: #e8edf4;
    --muted: #93a1b5;
    --accent: #3b82f6;
    --accent-hover: #2563eb;
    --green-bg: #103322; --green-fg: #4ade80; --green-bd: #1f5f3f;
    --blue-bg: #102a46; --blue-fg: #60a5fa; --blue-bd: #1e4d82;
    --yellow-bg: #3b2d0c; --yellow-fg: #facc15; --yellow-bd: #715412;
    --red-bg: #3d1419; --red-fg: #f87171; --red-bd: #7a232d;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    line-height: 1.5;
  }
  .wrap { max-width: 1200px; margin: 0 auto; padding: 24px 20px 64px; }
  header {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start;
    gap: 12px; border-bottom: 1px solid var(--border); padding-bottom: 16px; margin-bottom: 20px;
  }
  h1 { margin: 0; font-size: 1.55rem; letter-spacing: -0.02em; }
  .subtitle { color: var(--muted); font-size: 0.9rem; margin-top: 4px; }
  .status-bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .chip {
    font-size: 0.78rem; padding: 4px 10px; border-radius: 999px;
    background: var(--surface-2); border: 1px solid var(--border); color: var(--muted);
  }
  .chip.ok { background: var(--green-bg); color: var(--green-fg); border-color: var(--green-bd); }
  .chip.warn { background: var(--yellow-bg); color: var(--yellow-fg); border-color: var(--yellow-bd); }

  .card {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 10px; padding: 18px; margin-bottom: 18px;
  }
  .card h2 {
    margin: 0 0 10px; font-size: 1.08rem; display: flex; align-items: center;
    justify-content: space-between; gap: 10px; flex-wrap: wrap;
  }
  .presets { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
  .btn {
    cursor: pointer; border: 1px solid var(--border); background: var(--surface-2);
    color: var(--text); border-radius: 7px; padding: 8px 14px; font-size: 0.86rem; font-weight: 500;
  }
  .btn:hover { border-color: var(--accent); }
  .btn-primary { background: var(--accent); border-color: var(--accent); color: #fff; }
  .btn-primary:hover { background: var(--accent-hover); }
  .btn-approve { background: var(--green-bg); border-color: var(--green-bd); color: var(--green-fg); padding: 5px 10px; font-size: 0.8rem; }
  .btn-reject { background: var(--red-bg); border-color: var(--red-bd); color: var(--red-fg); padding: 5px 10px; font-size: 0.8rem; }
  .btn:disabled { opacity: 0.5; cursor: not-allowed; }

  textarea {
    width: 100%; min-height: 110px; background: var(--bg); color: var(--text);
    border: 1px solid var(--border); border-radius: 8px; padding: 12px;
    font-family: inherit; font-size: 0.95rem; resize: vertical;
  }
  textarea:focus { outline: none; border-color: var(--accent); }
  .actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-top: 12px; }
  .disclaimer {
    font-size: 0.82rem; color: var(--yellow-fg); background: var(--yellow-bg);
    border: 1px solid var(--yellow-bd); border-radius: 7px; padding: 8px 12px; margin-bottom: 16px;
  }
  .alert-error {
    background: var(--red-bg); border: 1px solid var(--red-bd); color: var(--red-fg);
    border-radius: 8px; padding: 12px 14px; margin-bottom: 16px;
  }

  .fields-grid {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px;
  }
  .field-box {
    background: var(--bg); border: 1px solid var(--border); border-radius: 7px; padding: 10px;
  }
  .field-box .k { font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }
  .field-box .v { font-size: 0.88rem; margin-top: 4px; }
  .field-box .v.missing { color: var(--yellow-fg); font-style: italic; }

  table { width: 100%; border-collapse: collapse; font-size: 0.86rem; }
  th, td { border-bottom: 1px solid var(--border); padding: 10px 8px; text-align: left; vertical-align: top; }
  th { color: var(--muted); font-weight: 600; font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.04em; }
  .thumb { width: 112px; height: 63px; object-fit: cover; border-radius: 5px; background: #000; display: block; }
  a { color: #60a5fa; text-decoration: none; }
  a:hover { text-decoration: underline; }

  .pill {
    display: inline-block; padding: 2px 8px; border-radius: 999px;
    font-size: 0.75rem; font-weight: 600; border: 1px solid transparent; white-space: nowrap;
  }
  .pill-Green { background: var(--green-bg); color: var(--green-fg); border-color: var(--green-bd); }
  .pill-Blue { background: var(--blue-bg); color: var(--blue-fg); border-color: var(--blue-bd); }
  .pill-Yellow { background: var(--yellow-bg); color: var(--yellow-fg); border-color: var(--yellow-bd); }
  .pill-Red { background: var(--red-bg); color: var(--red-fg); border-color: var(--red-bd); }
  .credit { display: block; font-size: 0.75rem; color: var(--blue-fg); margin-top: 4px; }
  .muted { color: var(--muted); font-size: 0.82rem; }
  .empty-box {
    padding: 16px; border: 1px dashed var(--border); border-radius: 8px;
    color: var(--muted); text-align: center;
  }

  .scene {
    background: var(--bg); border: 1px solid var(--border); border-radius: 8px;
    padding: 12px 14px; margin-bottom: 10px;
  }
  .scene-head { display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 6px; }
  .scene-ref-real { color: var(--green-fg); font-size: 0.8rem; font-weight: 600; }
  .scene-ref-hyp { color: var(--yellow-fg); font-size: 0.8rem; font-style: italic; }

  .pins-list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 6px; }
  .pins-list li {
    background: var(--bg); border: 1px solid var(--border); border-left: 3px solid var(--yellow-fg);
    border-radius: 6px; padding: 8px 12px; font-size: 0.86rem;
  }
  .oos-list { margin: 8px 0 0; padding-left: 18px; color: var(--muted); font-size: 0.84rem; }

  .checkpoint-bar {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    gap: 12px; background: var(--surface-2); border: 1px solid var(--border);
    border-radius: 10px; padding: 14px 18px; margin-top: 18px;
  }
  .approved-banner {
    background: var(--green-bg); border: 1px solid var(--green-bd); color: var(--green-fg);
    border-radius: 8px; padding: 12px 14px; margin-top: 12px; font-weight: 600;
  }
  .table-wrap { overflow-x: auto; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>Live Visual Sourcing MVP</h1>
      <div class="subtitle">Real visuals from today (Asia/Kolkata) with indicative rights labels + text storyboard. No AI video or images.</div>
    </div>
    <div class="status-bar">
      <span id="apiChip" class="chip">Checking YouTube API…</span>
      <span id="windowChip" class="chip">Window: 00:00 IST → paste time</span>
    </div>
  </header>

  <div class="disclaimer">
    <strong>Rights Disclaimer:</strong> Rights labels are indicative, not legal advice. Nothing publishes automatically — editor approval is required.
  </div>

  <section class="card">
    <h2>1. Paste Breaking-News Script</h2>
    <div class="presets">
      <button class="btn" type="button" onclick="loadPreset(1)">Test 1: Today's Real Event</button>
      <button class="btn" type="button" onclick="loadPreset(2)">Test 2: Missing Where &amp; When</button>
      <button class="btn" type="button" onclick="loadPreset(3)">Test 3: No Results (Storyboard Only)</button>
      <button class="btn" type="button" onclick="loadPreset(4)">Test: Missing What Happened (Blocks)</button>
    </div>
    <textarea id="scriptInput" placeholder="Paste your breaking-news script here (include what happened; when, where, who, how will be checked and pinned if missing)…"></textarea>
    <div class="actions">
      <button id="runBtn" class="btn btn-primary" type="button" onclick="runSourcing()">Source Real Visuals</button>
      <span id="runStatus" class="muted"></span>
    </div>
  </section>

  <div id="blockBox" class="alert-error" style="display:none;"></div>

  <div id="resultsRoot" style="display:none;">
    <section class="card">
      <h2>Parsed Script Checks <span id="queryChip" class="chip"></span></h2>
      <div id="fieldsGrid" class="fields-grid"></div>
    </section>

    <section id="queueSection" class="card" style="display:none;">
      <h2>
        <span>Editor Decision Queue</span>
        <span id="queueCount" class="chip warn"></span>
      </h2>

      <div id="queueSectionA" style="display:none; margin-bottom:16px;">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:6px;">
          <strong>Section A — Yellow: editor must decide.</strong>
          <span id="queueACount" class="chip warn"></span>
        </div>
        <p class="muted" style="margin-top:0;">Standard-licence YouTube videos (any score). Approve or reject one at a time.</p>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Preview</th><th>Source</th><th>Owner</th><th>Posted (IST)</th><th>Description</th><th>Label</th><th>Score</th><th>Decision</th>
              </tr>
            </thead>
            <tbody id="queueABody"></tbody>
          </table>
        </div>
      </div>

      <div id="queueSectionB" style="display:none;">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:6px;">
          <strong>Section B — Lower confidence 70–79: editor to confirm.</strong>
          <div style="display:flex; gap:8px; align-items:center;">
            <span id="queueBCount" class="chip"></span>
            <button class="btn btn-approve" type="button" onclick="approveAllLowerConf()">Approve all shown</button>
          </div>
        </div>
        <p class="muted" style="margin-top:0;">Green or Blue items scored 70–79. Not included in Table A unless approved.</p>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Preview</th><th>Source</th><th>Owner</th><th>Posted (IST)</th><th>Description</th><th>Label</th><th>Score</th><th>Decision</th>
              </tr>
            </thead>
            <tbody id="queueBBody"></tbody>
          </table>
        </div>
      </div>
    </section>

    <section class="card">
      <h2>
        <span>A. Visual Table (Real Visuals Only)</span>
        <span id="tableCount" class="chip"></span>
      </h2>
      <div id="tableEmpty" class="empty-box" style="display:none;"></div>
      <div id="tableWrap" class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>#</th><th>Preview</th><th>Source</th><th>Owner</th><th>Posted (IST)</th><th>Description</th><th>Label</th><th>Score</th><th>Status</th>
            </tr>
          </thead>
          <tbody id="tableBody"></tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <h2>
        <span>B. Text Storyboard</span>
        <span class="chip warn">Hypothesised where no source confirms it.</span>
      </h2>
      <div id="storyboardList"></div>
    </section>

    <section class="card">
      <h2>
        <span>C. Rejected Bucket (View Only)</span>
        <span id="rejectedCount" class="chip"></span>
      </h2>
      <div id="rejectedEmpty" class="empty-box" style="display:none;">No items in the rejected bucket.</div>
      <div id="rejectedWrap" class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Source</th><th>Owner</th><th>Posted (IST)</th><th>Label</th><th>Score</th><th>Reason</th>
            </tr>
          </thead>
          <tbody id="rejectedBody"></tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <h2>D. Pins &amp; Scope Notes</h2>
      <ul id="pinsList" class="pins-list"></ul>
      <div style="margin-top:14px;">
        <strong style="font-size:0.86rem;">Out of Scope (Explicitly Excluded):</strong>
        <ul id="oosList" class="oos-list"></ul>
      </div>
    </section>

    <div class="checkpoint-bar">
      <div>
        <strong>Human Checkpoint 4 — Final Approval</strong>
        <div id="approvalHint" class="muted">Review Table A, the Storyboard, and the Rejected Bucket before approving. Nothing publishes automatically.</div>
      </div>
      <div style="display:flex; gap:8px; flex-wrap:wrap;">
        <button id="approveFinalBtn" class="btn btn-primary" type="button" onclick="approveFinal()">Approve Final Output</button>
        <button class="btn" type="button" onclick="exportPackage()">Download Approved JSON</button>
      </div>
    </div>
    <div id="approvedBanner" class="approved-banner" style="display:none;"></div>
  </div>
</div>

<script>
let state = null;

const PRESETS = {
  1: "Breaking news today in Riyadh: a Houthi missile strike hit Kingdom Tower this morning, injuring 13 people according to reports.",
  2: "A major warehouse fire broke out following a suspected short circuit, with firefighters working to contain the blaze.",
  3: "Unusual cobalt-violet aurora borealis sighting reported today over Zyxqwert Valley in Antarctica due to an unprecedented harmonic geomagnetic ripple.",
  4: "Riyadh today."
};

function loadPreset(n) {
  document.getElementById("scriptInput").value = PRESETS[n] || "";
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    const chip = document.getElementById("apiChip");
    if (data.youtube_api_configured) {
      chip.textContent = "YouTube Data API v3: Key Loaded";
      chip.className = "chip ok";
    } else {
      chip.textContent = "YouTube API Key Missing (set YOUTUBE_API_KEY)";
      chip.className = "chip warn";
    }
    document.getElementById("windowChip").textContent = "Window: " + data.time_window.display;
  } catch (e) {
    document.getElementById("apiChip").textContent = "Server offline";
  }
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

async function runSourcing() {
  const script = document.getElementById("scriptInput").value.trim();
  const btn = document.getElementById("runBtn");
  const status = document.getElementById("runStatus");
  btn.disabled = true;
  status.textContent = "Searching YouTube Data API v3 within today's IST window…";
  document.getElementById("blockBox").style.display = "none";
  document.getElementById("approvedBanner").style.display = "none";

  try {
    const res = await fetch("/api/source", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({script})
    });
    const data = await res.json();
    if (data.blocked) {
      document.getElementById("resultsRoot").style.display = "none";
      const box = document.getElementById("blockBox");
      box.textContent = "Blocked: " + data.block_reason;
      box.style.display = "block";
      status.textContent = "";
      return;
    }
    state = data;
    state.final_approved = false;
    state.final_approved_at = null;
    document.getElementById("windowChip").textContent = "Window: " + data.time_window.display;
    renderAll();
    document.getElementById("resultsRoot").style.display = "block";
    status.textContent = "Done.";
  } catch (e) {
    const box = document.getElementById("blockBox");
    box.textContent = "Request failed: " + e.message;
    box.style.display = "block";
    status.textContent = "";
  } finally {
    btn.disabled = false;
  }
}

function relinkStoryboard() {
  if (!state) return;
  const footageRows = state.table_rows.filter(r => r.is_footage);
  state.storyboard.forEach((sc, i) => {
    if (i < footageRows.length) {
      const r = footageRows[i];
      const titleShort = r.title.length > 90 ? r.title.slice(0, 90) + "…" : r.title;
      sc.has_real_visual = true;
      sc.row_num = r.row_num;
      sc.row_ref = `Table A, Row #${r.row_num}: "${titleShort}" [${r.label}]`;
    } else {
      sc.has_real_visual = false;
      sc.row_num = null;
      sc.row_ref = "Hypothesised: no confirmed footage.";
    }
  });
}

function decideQueueItem(section, idx, decision) {
  if (!state) return;
  const list = section === "A" ? state.editor_queue_yellow : state.editor_queue_lower_conf;
  const item = list.splice(idx, 1)[0];
  if (!item) return;
  if (decision === "approve") {
    item.status = section === "A" ? "Editor Approved (Yellow)" : "Editor Confirmed (Lower confidence 70–79)";
    state.table_rows.push(item);
    state.table_rows.sort((a, b) => b.score - a.score);
    state.table_rows.forEach((r, i) => { r.row_num = i + 1; });
    state.table_empty_message = null;
  } else {
    item.status = "Rejected";
    item.rejection_reason = section === "A"
      ? "Rejected by editor from Section A (Yellow)."
      : "Rejected by editor from Section B (Lower confidence 70–79).";
    state.rejected.unshift(item);
  }
  relinkStoryboard();
  state.final_approved = false;
  document.getElementById("approvedBanner").style.display = "none";
  renderAll();
}

function approveAllLowerConf() {
  if (!state || state.editor_queue_lower_conf.length === 0) return;
  const items = state.editor_queue_lower_conf.splice(0, state.editor_queue_lower_conf.length);
  items.forEach(item => {
    item.status = "Editor Confirmed (Lower confidence 70–79)";
    state.table_rows.push(item);
  });
  state.table_rows.sort((a, b) => b.score - a.score);
  state.table_rows.forEach((r, i) => { r.row_num = i + 1; });
  state.table_empty_message = null;
  relinkStoryboard();
  state.final_approved = false;
  document.getElementById("approvedBanner").style.display = "none";
  renderAll();
}

function renderAll() {
  if (!state) return;

  // Parsed fields
  document.getElementById("queryChip").textContent = "YouTube query: " + (state.search_query || "—");
  const f = state.parsed.fields;
  const fieldDefs = [
    ["1. What happened", f.what_happened],
    ["2. When", f.when || "Not given (assumed today)"],
    ["3. Where", f.where || "Not given"],
    ["4. Who", f.who || "Not named"],
    ["5. How", f.how || "Not given (hypothesised)"]
  ];
  document.getElementById("fieldsGrid").innerHTML = fieldDefs.map(([k, v]) => {
    const isMiss = v.startsWith("Not ");
    return `<div class="field-box"><div class="k">${esc(k)}</div><div class="v ${isMiss ? "missing" : ""}">${esc(v)}</div></div>`;
  }).join("");

  // Editor Decision Queue (Section A: Yellow, Section B: Lower confidence 70-79)
  const qA = state.editor_queue_yellow || [];
  const qB = state.editor_queue_lower_conf || [];
  const totalQ = qA.length + qB.length;
  const qSec = document.getElementById("queueSection");
  if (totalQ > 0) {
    qSec.style.display = "block";
    document.getElementById("queueCount").textContent = `${totalQ} pending`;
    const renderQueueRow = (sec, it, idx) => `
      <tr>
        <td>${it.preview ? `<img class="thumb" src="${esc(it.preview)}" alt="thumbnail">` : "—"}</td>
        <td><a href="${esc(it.source_url)}" target="_blank" rel="noopener">YouTube</a></td>
        <td>${esc(it.owner)}${it.label === "Blue" && it.credit_line ? `<span class="credit">${esc(it.credit_line)}</span>` : ""}</td>
        <td>${esc(it.posted_ist)}</td>
        <td>${esc(it.description)}</td>
        <td><span class="pill pill-${esc(it.label)}">${esc(it.label)}</span></td>
        <td><strong>${it.score}</strong>/100</td>
        <td style="white-space:nowrap;">
          <button class="btn btn-approve" onclick="decideQueueItem('${sec}', ${idx}, 'approve')">Approve</button>
          <button class="btn btn-reject" onclick="decideQueueItem('${sec}', ${idx}, 'reject')">Reject</button>
        </td>
      </tr>
    `;
    const secAEl = document.getElementById("queueSectionA");
    if (qA.length > 0) {
      secAEl.style.display = "block";
      document.getElementById("queueACount").textContent = `${qA.length} yellow`;
      document.getElementById("queueABody").innerHTML = qA.map((it, idx) => renderQueueRow("A", it, idx)).join("");
    } else {
      secAEl.style.display = "none";
    }
    const secBEl = document.getElementById("queueSectionB");
    if (qB.length > 0) {
      secBEl.style.display = "block";
      document.getElementById("queueBCount").textContent = `${qB.length} lower confidence`;
      document.getElementById("queueBBody").innerHTML = qB.map((it, idx) => renderQueueRow("B", it, idx)).join("");
    } else {
      secBEl.style.display = "none";
    }
  } else {
    qSec.style.display = "none";
  }

  // Table A
  document.getElementById("tableCount").textContent = `${state.table_rows.length} visual(s)`;
  if (state.table_rows.length === 0) {
    const emptyMsg = totalQ > 0
      ? "No items approved yet. Approve items in the editor queue below to add them here."
      : "No real visuals found in the time window.";
    document.getElementById("tableEmpty").textContent = emptyMsg;
    document.getElementById("tableEmpty").style.display = "block";
    document.getElementById("tableWrap").style.display = "none";
  } else {
    document.getElementById("tableEmpty").style.display = "none";
    document.getElementById("tableWrap").style.display = "block";
    document.getElementById("tableBody").innerHTML = state.table_rows.map(r => `
      <tr>
        <td><strong>#${r.row_num}</strong></td>
        <td>${r.preview ? `<img class="thumb" src="${esc(r.preview)}" alt="thumbnail">` : "—"}</td>
        <td><a href="${esc(r.source_url)}" target="_blank" rel="noopener">YouTube</a></td>
        <td>${esc(r.owner)}${r.label === "Blue" && r.credit_line ? `<span class="credit">${esc(r.credit_line)}</span>` : ""}</td>
        <td>${esc(r.posted_ist)}</td>
        <td>${esc(r.description)}</td>
        <td><span class="pill pill-${esc(r.label)}">${esc(r.label)}</span></td>
        <td><strong>${r.score}</strong>/100</td>
        <td>${esc(r.status)}</td>
      </tr>
    `).join("");
  }

  // Storyboard B
  document.getElementById("storyboardList").innerHTML = state.storyboard.map(sc => `
    <div class="scene">
      <div class="scene-head">
        <strong>Scene ${sc.scene_num}: ${esc(sc.title)}</strong>
        <span class="${sc.has_real_visual ? "scene-ref-real" : "scene-ref-hyp"}">${esc(sc.row_ref)}</span>
      </div>
      <div class="muted"><strong>Visual:</strong> ${esc(sc.visual_direction)}</div>
      <div style="margin-top:4px;"><strong>Caption:</strong> ${esc(sc.caption)}</div>
    </div>
  `).join("");

  // Rejected Bucket C
  document.getElementById("rejectedCount").textContent = `${state.rejected.length} rejected`;
  if (state.rejected.length === 0) {
    document.getElementById("rejectedEmpty").style.display = "block";
    document.getElementById("rejectedWrap").style.display = "none";
  } else {
    document.getElementById("rejectedEmpty").style.display = "none";
    document.getElementById("rejectedWrap").style.display = "block";
    document.getElementById("rejectedBody").innerHTML = state.rejected.map(r => `
      <tr>
        <td><a href="${esc(r.source_url)}" target="_blank" rel="noopener">${esc(r.title || "YouTube")}</a></td>
        <td>${esc(r.owner)}</td>
        <td>${esc(r.posted_ist)}</td>
        <td><span class="pill pill-${esc(r.label)}">${esc(r.label)}</span></td>
        <td>${r.score}/100</td>
        <td>${esc(r.rejection_reason)}</td>
      </tr>
    `).join("");
  }

  // Pins D
  const pinsEl = document.getElementById("pinsList");
  if (state.pins.length === 0) {
    pinsEl.innerHTML = "<li><strong>All 5 script fields provided</strong> — no missing-field pins.</li>";
  } else {
    pinsEl.innerHTML = state.pins.map(p => `<li><strong>${esc(p.field)}:</strong> ${esc(p.message)}</li>`).join("");
  }
  document.getElementById("oosList").innerHTML = state.out_of_scope.map(o => `<li>${esc(o)}</li>`).join("");

  // Final approval gate
  const approveBtn = document.getElementById("approveFinalBtn");
  const hint = document.getElementById("approvalHint");
  const pendingCount = (state.editor_queue_yellow || []).length + (state.editor_queue_lower_conf || []).length;
  if (pendingCount > 0) {
    approveBtn.disabled = true;
    hint.textContent = `Clear all ${pendingCount} item(s) in the Editor Decision Queue (Sections A & B) before final approval.`;
  } else {
    approveBtn.disabled = false;
    hint.textContent = "Editor queue cleared. Ready for editor final approval (nothing publishes automatically).";
  }
}

function approveFinal() {
  const pendingCount = state ? ((state.editor_queue_yellow || []).length + (state.editor_queue_lower_conf || []).length) : 0;
  if (!state || pendingCount > 0) return;
  const nowStr = new Date().toLocaleString("en-IN", {timeZone: "Asia/Kolkata", hour12: false}) + " IST";
  state.final_approved = true;
  state.final_approved_at = nowStr;
  const banner = document.getElementById("approvedBanner");
  banner.textContent = `Final output approved by editor at ${nowStr}. Nothing was published automatically.`;
  banner.style.display = "block";
}

function exportPackage() {
  if (!state) return;
  const blob = new Blob([JSON.stringify(state, null, 2)], {type: "application/json"});
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "live-visual-sourcing-output.json";
  a.click();
  URL.revokeObjectURL(url);
}

checkHealth();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# 6. HTTP Server
# ---------------------------------------------------------------------------

class SourcingHandler(BaseHTTPRequestHandler):
    cfg: dict[str, str] = {}

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_html(self, code: int, html: str) -> None:
        raw = html.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        sys.stderr.write(f"[HTTP] {self.address_string()} - {format % args}\n")

    def _resolve_path(self) -> str:
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if "__path" in qs and qs["__path"]:
            return qs["__path"][0]
        if parsed.path in ("/api/index", "/api/index.py"):
            return "/"
        return parsed.path

    def do_GET(self) -> None:  # noqa: N802
        path = self._resolve_path()
        if path in ("/", "/index.html"):
            self._send_html(200, HTML_PAGE)
            return
        if path == "/api/health":
            cfg = load_config()
            win = get_time_window(tz_name=cfg.get("TIMEZONE", "Asia/Kolkata"))
            self._send_json(200, {
                "ok": True,
                "youtube_api_configured": bool(cfg.get("YOUTUBE_API_KEY")),
                "time_window": {
                    "display": win["display"],
                    "start_iso_utc": win["start_iso_utc"],
                    "end_iso_utc": win["end_iso_utc"],
                    "timezone": win["timezone"],
                },
            })
            return
        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self._resolve_path()
        if path != "/api/source":
            self._send_json(404, {"error": "Not found"})
            return
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            req_data = json.loads(body) if body else {}
        except json.JSONDecodeError:
            self._send_json(400, {"error": "Invalid JSON body"})
            return
        script = req_data.get("script", "")
        cfg = load_config()
        result = run_pipeline(script=script, cfg=cfg)
        self._send_json(200, result)


# ---------------------------------------------------------------------------
# 7. Built-in Test Runner (Tests 1 to 3 + Blocking Check)
# ---------------------------------------------------------------------------

def run_prd_tests() -> int:
    cfg = load_config()
    has_key = bool(cfg.get("YOUTUBE_API_KEY"))
    print(f"=== Live Visual Sourcing MVP — PRD Test Suite ===")
    print(f"YOUTUBE_API_KEY configured: {'YES (live API)' if has_key else 'NO (testing routing/window/storyboard with local fixtures + live pipeline checks)'}\n")

    tz = get_ist_tz(cfg.get("TIMEZONE", "Asia/Kolkata"))
    now_ist = datetime.now(tz)
    within_iso = (now_ist - timedelta(minutes=30)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if (now_ist - timedelta(minutes=30)).date() != now_ist.date():
        within_iso = now_ist.replace(hour=0, minute=1, second=0, microsecond=0).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    yesterday_iso = (now_ist - timedelta(days=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    results: list[tuple[str, bool, str]] = []

    # Test 0 (Guardrail): Missing "what happened" must block
    r0 = run_pipeline("Mumbai today.", cfg, now_ist=now_ist, mock_videos=[])
    ok0 = bool(r0.get("blocked"))
    results.append(("Guardrail: Missing 'what happened' blocks", ok0, r0.get("block_reason") or "Did not block"))

    # Test 1: Today's real event
    t1_script = (
        "Breaking news today in Riyadh: a Houthi missile strike hit Kingdom Tower this morning, "
        "injuring 13 people according to reports."
    )
    if has_key:
        r1 = run_pipeline(t1_script, cfg, now_ist=now_ist)
        all_t1 = r1["table_rows"] + r1["editor_queue_yellow"] + r1["editor_queue_lower_conf"] + r1["rejected"]
        no_green_yt = not any(x["label"] == "Green" for x in all_t1)
        all_yellow_in_sec_a = all(x["label"] == "Yellow" for x in r1["editor_queue_yellow"]) and not any(
            x["label"] == "Yellow" for x in r1["table_rows"] + r1["editor_queue_lower_conf"] + r1["rejected"]
            if "Outside today's IST time window" not in x.get("rejection_reason", "")
            and x.get("rejection_reason") not in ("No topic match to the script.", "Commentary or explainer, not event footage.")
        )
        blue_have_credit = all(bool(x["credit_line"]) for x in all_t1 if x["label"] == "Blue")
        no_commentary_in_sb = all(
            (not sc["has_real_visual"]) or any(
                r["row_num"] == sc["row_num"] and r.get("is_footage") for r in r1["table_rows"]
            )
            for sc in r1["storyboard"]
        )
        ok1 = (
            not r1["blocked"]
            and r1["api_error"] is None
            and len(all_t1) > 0
            and no_green_yt
            and all_yellow_in_sec_a
            and blue_have_credit
            and no_commentary_in_sb
        )
        detail1 = (
            f"Table A={len(r1['table_rows'])}, Sec A (Yellow)={len(r1['editor_queue_yellow'])}, "
            f"Sec B (70-79)={len(r1['editor_queue_lower_conf'])}, Rejected={len(r1['rejected'])} | "
            f"no_green_yt={no_green_yt}, blue_credit={blue_have_credit}, no_commentary_in_sb={no_commentary_in_sb}"
        )
    else:
        fixture_videos = [
            {
                "video_id": "vid_std_1",
                "url": "https://www.youtube.com/watch?v=vid_std_1",
                "title": "Why the Houthis Keep Hitting Riyadh's Skyscrapers",
                "description": "Public domain explainer on Riyadh strike.",
                "channel_title": "Wealth Unframed",
                "published_at": within_iso,
                "thumbnail": "https://i.ytimg.com/vi/vid_std_1/mqdefault.jpg",
                "license": "youtube",
                "found_via_cc_filter": False,
            },
            {
                "video_id": "vid_blue_1",
                "url": "https://www.youtube.com/watch?v=vid_blue_1",
                "title": "Riyadh Kingdom Tower strike smoke footage",
                "description": "Creative Commons footage of Riyadh Kingdom Tower.",
                "channel_title": "Civic Lens",
                "published_at": within_iso,
                "thumbnail": "https://i.ytimg.com/vi/vid_blue_1/mqdefault.jpg",
                "license": "creativeCommon",
                "found_via_cc_filter": True,
            },
            {
                "video_id": "vid_red_anime",
                "url": "https://www.youtube.com/watch?v=vid_red_anime",
                "title": "Riyadh tower anime episode reaction video",
                "description": "Animated drama parody.",
                "channel_title": "Anime Hub",
                "published_at": within_iso,
                "thumbnail": "https://i.ytimg.com/vi/vid_red_anime/mqdefault.jpg",
                "license": "youtube",
                "found_via_cc_filter": False,
            },
        ]
        r1 = run_pipeline(t1_script, cfg, now_ist=now_ist, mock_videos=fixture_videos)
        all_t1 = r1["table_rows"] + r1["editor_queue_yellow"] + r1["editor_queue_lower_conf"] + r1["rejected"]
        ok1 = (
            not r1["blocked"]
            and not any(x["label"] == "Green" for x in all_t1)
            and len(r1["editor_queue_yellow"]) == 1
            and all(bool(x["credit_line"]) for x in all_t1 if x["label"] == "Blue")
        )
        detail1 = f"Fixture: Table A={len(r1['table_rows'])}, Sec A={len(r1['editor_queue_yellow'])}, Sec B={len(r1['editor_queue_lower_conf'])}, Rejected={len(r1['rejected'])}"
    results.append(("Test 1: Today's event (no Green YT, Yellow->Sec A, Blue credit, footage-only storyboard)", ok1, detail1))

    # Test 2: Script missing "where" and "when" — Yellow items below 70 must go to Section A, NOT Rejected
    t2_script = "A major warehouse fire broke out following a suspected short circuit, with firefighters working to contain the blaze."
    r2 = run_pipeline(t2_script, cfg, now_ist=now_ist, mock_videos=[] if not has_key else None)
    pin_msgs = [p["message"] for p in r2["pins"]]
    yellow_low_in_sec_a = [x for x in r2["editor_queue_yellow"] if x["score"] < 70]
    yellow_in_rejected = [
        x for x in r2["rejected"]
        if x["label"] == "Yellow"
        and "Outside today's IST time window" not in x.get("rejection_reason", "")
        and x.get("rejection_reason") != "No topic match to the script."
    ]
    ok2 = (
        not r2["blocked"]
        and "time not given, assumed today." in pin_msgs
        and "location not given." in pin_msgs
        and "IST to" in r2["time_window"]["display"]
        and len(yellow_in_rejected) == 0
    )
    detail2 = (
        f"Pins={pin_msgs} | Sec A (Yellow)={len(r2['editor_queue_yellow'])} "
        f"(below-70 count={len(yellow_low_in_sec_a)}, scores={[x['score'] for x in r2['editor_queue_yellow'][:5]]}) | "
        f"Yellow wrongly rejected={len(yellow_in_rejected)}"
    )
    results.append(("Test 2: Missing where/when + Yellow <70 routed to Section A (not Rejected)", ok2, detail2))

    # Test 3: Script with no results -> empty Table A message + storyboard with hypothesised label
    t3_script = "Unusual cobalt-violet aurora borealis sighting reported today over Zyxqwert Valley in Antarctica due to an unprecedented harmonic geomagnetic ripple."
    r3 = run_pipeline(t3_script, cfg, now_ist=now_ist, mock_videos=[] if not has_key else None)
    ok3 = (
        not r3["blocked"]
        and len(r3["table_rows"]) == 0
        and r3["table_empty_message"] == "No real visuals found in the time window."
        and len(r3["storyboard"]) >= 4
        and r3["storyboard_label"] == "Hypothesised where no source confirms it."
        and all(sc["row_ref"] == "Hypothesised: no confirmed footage." for sc in r3["storyboard"])
    )
    detail3 = f"Table A='{r3['table_empty_message']}' | Storyboard={len(r3['storyboard'])} scenes | Ref='{r3['storyboard'][0]['row_ref']}'"
    results.append(("Test 3: No results -> empty Table A + hypothesised storyboard", ok3, detail3))

    # Security check: wrong API key must NEVER appear in error message, pins, or serialized JSON output
    dummy_bad_key = "AIza" + "SyFAKE_TEST_KEY_DO_NOT_LEAK_99999"
    bad_cfg = dict(cfg)
    bad_cfg["YOUTUBE_API_KEY"] = dummy_bad_key
    r_sec = run_pipeline(t1_script, bad_cfg, now_ist=now_ist)
    serialized = json.dumps(r_sec)
    leaked = dummy_bad_key in serialized
    ok_sec = (r_sec.get("api_error") is not None) and (not leaked)
    detail_sec = f"Triggered API error='{r_sec.get('api_error')}' | Key leaked in output={leaked}"
    results.append(("Security check: Wrong API key scrubbed from error & output", ok_sec, detail_sec))

    all_pass = True
    for name, passed, detail in results:
        tag = "PASS" if passed else "FAIL"
        if not passed:
            all_pass = False
        print(f"[{tag}] {name}\n       {detail}\n")

    return 0 if all_pass else 1


def main() -> None:
    if "--run-tests" in sys.argv:
        sys.exit(run_prd_tests())

    cfg = load_config()
    host = cfg.get("HOST", "127.0.0.1")
    port = int(cfg.get("PORT", "8765"))
    SourcingHandler.cfg = cfg
    server = ThreadingHTTPServer((host, port), SourcingHandler)
    key_status = "loaded" if cfg.get("YOUTUBE_API_KEY") else "NOT SET (set YOUTUBE_API_KEY env var or config.env)"
    print(f"Live Visual Sourcing MVP running at http://{host}:{port}")
    print(f"YouTube Data API v3 key: {key_status}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


if __name__ == "__main__":
    main()
