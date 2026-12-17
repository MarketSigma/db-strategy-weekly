#!/usr/bin/env python3

import os
import re
import json
import html
import argparse
import time
import requests
import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse, quote, urlencode
from daily_approval import token, qatar_day

import feedparser
import anthropic

# Reuse the final article generator so approval and final send use
# the same Doha Bank financial-analysis logic and HTML template.
try:
    import generate_weekly as weekly
except ImportError:
    import generate_weekly_fixed as weekly


client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=180.0, max_retries=1)

TODAY = datetime.date.today().strftime("%d %B %Y").lstrip("0")

NAVY = "#002b5c"
BLUE = "#0072ce"
SLATE = "#2c3e54"
MUTED = "#8a99ad"


# ---------------------------------------------------------------------
# 1. NEWS DISCOVERY CONFIGURATION
# ---------------------------------------------------------------------

# Qatar-first discovery.
#
# IMPORTANT:
# - Qatar is the primary market.
# - GCC is secondary and must have a credible Qatar / Doha Bank channel.
# - Reserve one slot for a verified global development with a credible Qatar banking transmission.
# - Google News RSS is used for targeted discovery because many official
#   and local sites do not expose stable RSS feeds.

STRATEGIC_SEARCHES = [
    # Qatar banking system / regulation / monetary conditions
    ("Qatar", '"Qatar Central Bank" banking sector'),
    ("Qatar", '"Qatar Central Bank" credit growth'),
    ("Qatar", '"Qatar Central Bank" deposits liquidity'),
    ("Qatar", '"Qatar Central Bank" interest rates'),
    ("Qatar", 'Qatar bank lending credit growth'),
    ("Qatar", 'Qatar bank deposits liquidity'),
    ("Qatar", 'Qatar private sector credit'),
    ("Qatar", 'Qatar banking sector profitability liquidity capital'),

    # Qatar economy / sovereign / projects
    ("Qatar", 'Qatar economy GDP growth investment'),
    ("Qatar", 'Qatar government spending projects contracts'),
    ("Qatar", 'Qatar sovereign bond sukuk issuance'),
    ("Qatar", 'Qatar infrastructure project financing'),
    ("Qatar", 'Qatar private sector investment financing'),
    ("Qatar", 'Qatar foreign investment companies expansion'),
    ("Qatar", 'Qatar public private partnership project'),

    # LNG / energy / industrial ecosystem
    ("Qatar", 'QatarEnergy project contract investment financing'),
    ("Qatar", 'Qatar LNG expansion contractors financing'),
    ("Qatar", 'Ras Laffan project contract investment'),
    ("Qatar", 'Qatar energy petrochemical industrial project financing'),

    # Key Qatar client pools / sectors
    ("Qatar", 'Qatar real estate market financing'),
    ("Qatar", 'Qatar mortgage market banking'),
    ("Qatar", 'Qatar SME financing growth'),
    ("Qatar", 'Qatar logistics investment financing'),
    ("Qatar", 'Qatar manufacturing investment financing'),
    ("Qatar", 'Qatar healthcare investment financing'),
    ("Qatar", 'Qatar tourism hospitality investment financing'),
    ("Qatar", 'Qatar aviation investment financing'),
    ("Qatar", 'Qatar trade imports exports finance'),

    # Qatar payments / digital / capital markets
    ("Qatar", 'Qatar payments transaction volumes QCB'),
    ("Qatar", 'Qatar digital payments banking'),
    ("Qatar", 'Qatar transaction banking cash management'),
    ("Qatar", 'Qatar supply chain finance'),
    ("Qatar", 'Qatar open banking launch'),
    ("Qatar", 'Qatar fintech banking partnership'),
    ("Qatar", 'Qatar wealth asset management expansion'),
    ("Qatar", 'Qatar capital markets sukuk bond issuance'),
    ("Qatar", 'Qatar Stock Exchange listing capital markets'),

    # Qatari competitors — useful but no fixed quota
    ("Qatar", '"QNB" Qatar banking partnership launch'),
    ("Qatar", '"Qatar Islamic Bank" banking partnership launch'),
    ("Qatar", '"Commercial Bank Qatar" banking partnership launch'),
    ("Qatar", '"Dukhan Bank" banking partnership launch'),
    ("Qatar", '"Masraf Al Rayan" banking partnership launch'),
    ("Qatar", '"QIIB" Qatar banking partnership launch'),
    ("Qatar", '"Ahlibank Qatar" banking partnership launch'),

    # GCC — secondary only
    ("GCC", 'GCC banking liquidity funding credit growth Qatar'),
    ("GCC", 'GCC bank transaction banking payments Qatar'),
    ("GCC", 'GCC project finance trade finance Qatar'),
    ("GCC", 'GCC banking regulation capital liquidity Qatar'),

    # Reuters-first geopolitical early-warning searches. Keep queries short enough
    # for Google News to return real stories, rather than requiring all keywords.
    ("Global", 'site:reuters.com "Iran" "Trump"'),
    ("Global", 'site:reuters.com "Iran" "war"'),
    ("Global", 'site:reuters.com "US" "Iran"'),
    ("Global", 'site:reuters.com "Strait of Hormuz"'),
    ("Global", 'site:reuters.com "US midterm elections" markets'),
    ("Global", 'site:reuters.com "Trump" "sanctions" Iran'),
    ("Global", 'site:reuters.com "Gulf" "Iran" markets'),
    ("Global", 'site:reuters.com "Trump" tariffs global markets'),
    ("Global", 'US Iran conflict Gulf energy markets Reuters'),
    ("Global", 'Trump election results foreign policy markets Reuters'),

    # Global financial and geopolitical shocks with Qatar banking transmission
    ("Global", 'global banking Basel capital liquidity major change'),
    ("Global", 'global cross-border payments SWIFT major change'),
    ("Global", 'global banks tokenized deposits stablecoin major launch'),
    ("Global", 'major central bank rate decision GCC Qatar banks'),
    ("Global", 'global banking cyber disruption payments major banks'),
    ("Global", 'US Iran military escalation Strait of Hormuz oil LNG shipping insurance'),
    ("Global", 'Iran Israel conflict Gulf shipping energy market disruption'),
    ("Global", 'Red Sea shipping disruption freight insurance trade finance'),
    ("Global", 'global oil LNG supply shock Qatar exports markets'),
    ("Global", 'US Federal Reserve interest rates dollar Gulf bank funding'),
    ("Global", 'Federal Reserve Alberto Musalem interest rate hike November 2026 CNBC'),
    ("Global", 'Federal Reserve FOMC officials rate hike inflation Reuters CNBC'),
    ("Qatar", 'Qatar Central Bank QCB interest rate decision Federal Reserve'),
    ("Global", 'global sanctions banking correspondent payments trade finance'),
    ("Global", 'global financial market volatility emerging market funding liquidity'),
]

DEFAULT_RSS_SOURCES = [
    {"name": "Gulf Times", "rss": "https://www.gulf-times.com/rss", "region": "Qatar", "priority": 100},
    {"name": "The Peninsula Qatar", "rss": "https://thepeninsulaqatar.com/rss", "region": "Qatar", "priority": 100},
    {"name": "Arab News", "rss": "https://www.arabnews.com/rss.xml", "region": "GCC", "priority": 65},
    {"name": "Al Jazeera", "rss": "https://www.aljazeera.com/xml/rss/all.xml", "region": "Regional", "priority": 45},
    {"name": "CNBC Finance", "rss": "https://www.cnbc.com/id/10000664/device/rss/rss.html", "region": "Global", "priority": 20},
    {"name": "BBC Business", "rss": "https://feeds.bbci.co.uk/news/business/rss.xml", "region": "Global", "priority": 15},
    {"name": "BIS Press Releases", "rss": "https://www.bis.org/rss/press_releases.xml", "region": "Global", "priority": 20},
]

DOHA_BANK_TERMS = [
    "doha bank",
    "dhbk",
]

COMPETITOR_NAMES = [
    "dukhan bank",
    "qnb",
    "qatar national bank",
    "qatar islamic bank",
    "qib",
    "commercial bank qatar",
    "commercial bank",
    "masraf al rayan",
    "qiib",
    "qatar international islamic bank",
    "ahlibank qatar",
]

QATAR_TERMS = [
    "qatar",
    "doha",
    "qcb",
    "qatar central bank",
    "qatarenergy",
    "qatar energy",
    "qatar investment authority",
    "qia",
    "qatar stock exchange",
    "qse",
    "qatar financial centre",
    "qatar financial center",
    "qfc",
    "lusail",
    "ras laffan",
]

QATAR_SYSTEM_TERMS = [
    "qatar central bank",
    "qcb",
    "qatar banking sector",
    "qatar banks",
    "qatar bank",
    "qatar stock exchange",
    "qatar financial centre",
    "qatar financial center",
]

GCC_TERMS = [
    "gcc",
    "gulf cooperation council",
    "saudi",
    "saudi arabia",
    "riyadh",
    "uae",
    "united arab emirates",
    "dubai",
    "abu dhabi",
    "kuwait",
    "bahrain",
    "oman",
    "muscat",
]

BANKING_TERMS = [
    "bank",
    "banking",
    "payments",
    "payment",
    "transaction banking",
    "cash management",
    "treasury",
    "trade finance",
    "project finance",
    "corporate banking",
    "wholesale banking",
    "deposit",
    "deposits",
    "loan",
    "loans",
    "credit",
    "liquidity",
    "financing",
    "funding",
    "fintech",
    "open banking",
    "digital banking",
    "blockchain",
    "wallet",
    "merchant",
    "acquiring",
    "wealth",
    "asset management",
    "sukuk",
    "bond",
    "capital markets",
    "remittance",
    "cross-border",
    "api",
    "artificial intelligence",
    " ai ",
]

FINANCIAL_TRANSMISSION_TERMS = [
    "lending",
    "loan",
    "loans",
    "credit",
    "deposit",
    "deposits",
    "funding",
    "liquidity",
    "interest rate",
    "policy rate",
    "margin",
    "nim",
    "fee income",
    "fees",
    "payments",
    "trade finance",
    "project finance",
    "working capital",
    "cash management",
    "treasury",
    "foreign exchange",
    "fx",
    "sukuk",
    "bond",
    "capital",
    "npl",
    "credit risk",
    "asset quality",
    "mortgage",
    "real estate",
    "investment",
    "contract",
    "project",
]

COMMERCIAL_TERMS = [
    "partnership",
    "agreement",
    "launch",
    "launches",
    "launched",
    "go live",
    "goes live",
    "expansion",
    "investment",
    "project",
    "contract",
    "awarded",
    "acquisition",
    "joint venture",
    "financing",
    "facility",
    "platform",
    "solution",
    "market entry",
    "new entrant",
    "new product",
    "new service",
]

GEOPOLITICAL_SHOCK_TERMS = [
    "iran", "strait of hormuz", "red sea", "military escalation", "airstrikes",
    "missile attack", "shipping disruption", "shipping routes", "sanctions",
    "regional conflict", "oil supply", "lng supply", "energy supply",
    "war", "geopolitical", "trade disruption", "blockade",
]
GEOPOLITICAL_TRANSMISSION_TERMS = [
    "oil", "lng", "gas", "energy", "shipping", "tanker", "freight",
    "insurance", "trade", "supply", "market", "price", "export",
    "funding", "liquidity", "bank", "financial", "qatar", "gulf",
    "hormuz", "sanctions", "aviation", "port", "currency",
]

GLOBAL_SIGNIFICANCE_TERMS = [
    "stablecoin",
    "tokenized deposit",
    "tokenised deposit",
    "cross-border payments",
    "swift",
    "basel",
    "capital requirement",
    "liquidity requirement",
    "cyber attack",
    "cyberattack",
    "instant payments",
    "central bank rate",
    "interest rate decision",
    "systemic",
    "global banks",
    "strait of hormuz", "shipping disruption", "oil supply", "lng supply",
    "sanctions", "military escalation", "geopolitical", "energy supply",
]

# Geopolitical relevance is determined from the event itself, not whether
# the publisher explicitly mentions banking, Qatar or Doha Bank.
GEOPOLITICAL_HEADLINE_TERMS = [
    "iran", "israel", "hormuz", "trump", "us election", "u.s. election",
    "midterm", "white house", "pentagon", "sanctions", "tariff",
    "ceasefire", "missile", "airstrike", "military strike", "gulf war",
]
GEOPOLITICAL_EVENT_TERMS = [
    "war", "attack", "strike", "conflict", "tension", "escalat",
    "election", "vote", "sanction", "tariff", "policy", "military",
    "shipping", "hormuz", "oil", "lng", "market", "trade",
]

def is_priority_geopolitical(item):
    title = clean_text(item.get("title", "")).lower()
    summary = clean_text(item.get("summary", "")).lower()
    return (contains_any(title, GEOPOLITICAL_HEADLINE_TERMS)
            and contains_any(title + " " + summary, GEOPOLITICAL_EVENT_TERMS))

def is_us_iran_escalation_context(item):
    """Identify a geopolitical trigger, not an isolated shipping incident."""
    text = (clean_text(item.get("title", "")) + " " + clean_text(item.get("summary", ""))).lower()
    iran = "iran" in text or "tehran" in text
    actors = any(x in text for x in ("trump", "israel", "united states", "u.s.", "us-iran", "us iran", "washington"))
    escalation = any(x in text for x in ("war", "strike", "attack", "military", "escalat", "conflict", "tension", "sanction", "threat", "nuclear"))
    return iran and actors and escalation


def is_incident_only(item):
    title = clean_text(item.get("title", "")).lower()
    return any(x in title for x in ("tanker hit", "tanker struck", "ship hit", "vessel attacked", "tanker attacked")) and not is_us_iran_escalation_context(item)

def geopolitical_rank(item):
    source = clean_text(item.get("source", "")).lower()
    title = clean_text(item.get("title", "")).lower()
    return (
        1 if is_us_iran_escalation_context(item) else 0,
        0 if is_incident_only(item) else 1,
        1 if is_priority_geopolitical(item) else 0,
        1 if "reuters" in source or "reuters" in title else 0,
        item.get("relevance_score", 0),
    )

LOW_VALUE_TERMS = [
    "award",
    "awards",
    "sponsorship",
    "csr",
    "charity",
    "community",
    "campaign",
    "promotion",
    "prize",
    "celebrity",
    "weather",
    "recipe",
    "podcast",
]

# Hard exclusion for sports. Qatar general-news RSS feeds often contain a large
# sports section, so these items must be blocked BEFORE Qatar relevance scoring.
SPORTS_TERMS = [
    "football",
    "soccer",
    "fifa",
    "afc ",
    "afc champions",
    "qatar stars league",
    "qsl",
    "stars league",
    "world cup",
    "asian cup",
    "arab cup",
    "champions league",
    "premier league",
    "la liga",
    "serie a",
    "bundesliga",
    "ligue 1",
    "match",
    "fixture",
    "tournament",
    "semi-final",
    "semifinal",
    "quarter-final",
    "quarterfinal",
    "final clash",
    "penalty shootout",
    "kick-off",
    "kickoff",
    "goalkeeper",
    "striker",
    "midfielder",
    "defender",
    "coach",
    "manager said after the game",
    "stadium",
    "al sadd",
    "al rayyan",
    "al duhail",
    "al gharafa",
    "al arabi club",
    "umm salal",
    "al wakrah",
    "al shamal",
    "al ahli sports club",
    "sports club",
    "formula 1",
    "formula one",
    "grand prix",
    "motogp",
    "tennis",
    "atp ",
    "wta ",
    "basketball",
    "volleyball",
    "handball",
    "cricket",
    "athletics",
]

SPORTS_URL_TERMS = [
    "/sport",
    "/sports",
    "/football",
    "/soccer",
    "/tennis",
    "/cricket",
]

# A Qatar story must also contain an actual business/economic/banking signal.
# This prevents general local news from qualifying simply because it says Qatar.
ECONOMIC_SIGNAL_TERMS = [
    "bank",
    "banking",
    "central bank",
    "qcb",
    "loan",
    "lending",
    "credit",
    "deposit",
    "deposits",
    "liquidity",
    "funding",
    "finance",
    "financing",
    "investment",
    "investor",
    "economy",
    "economic",
    "gdp",
    "inflation",
    "interest rate",
    "policy rate",
    "trade",
    "export",
    "import",
    "project",
    "contract",
    "infrastructure",
    "real estate",
    "property",
    "mortgage",
    "sme",
    "private sector",
    "qatarenergy",
    "lng",
    "energy",
    "capital market",
    "stock exchange",
    "qse",
    "sukuk",
    "bond",
    "payments",
    "fintech",
    "digital banking",
    "cash management",
    "treasury",
    "wealth",
    "asset management",
    "corporate",
    "company",
    "companies",
    "business",
    "revenue",
    "profit",
    "earnings",
    "acquisition",
    "merger",
]


# ---------------------------------------------------------------------
# 2. BASIC HELPERS
# ---------------------------------------------------------------------

def clean_text(value):
    value = str(value or "")
    value = html.unescape(value)
    value = value.replace("\n", " ").replace("\r", " ").replace("\t", " ")
    return " ".join(value.split()).strip()


def format_source_date(raw):
    raw = clean_text(raw)
    if not raw:
        return ""

    try:
        dt = parsedate_to_datetime(raw)
        return dt.strftime("%d %B %Y").lstrip("0")
    except Exception:
        return raw


def source_name_from_url(url):
    try:
        domain = urlparse(url).netloc.replace("www.", "")
        return domain or "News source"
    except Exception:
        return "News source"


def dedupe_key(link, title):
    link = clean_text(link).lower()
    if link:
        return link.split("?")[0].rstrip("/")
    return clean_text(title).lower()


def clean_google_news_title(title, source_name=""):
    title = clean_text(title)
    source_name = clean_text(source_name)

    if source_name:
        for separator in (" - ", " – ", " — "):
            suffix = separator + source_name
            if title.lower().endswith(suffix.lower()):
                title = title[: -len(suffix)].strip()

    return title


def article_excerpt(value, max_chars=420):
    text = clean_text(value)

    if not text:
        return ""

    if len(text) <= max_chars:
        return text

    excerpt = text[:max_chars]
    last_period = excerpt.rfind(".")

    if last_period > 180:
        return excerpt[: last_period + 1]

    return excerpt.rstrip() + "..."


def load_rss_sources(path="news_sources.json"):
    if not os.path.exists(path):
        return DEFAULT_RSS_SOURCES

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict) and isinstance(data.get("sources"), list):
            result = []
            for item in data["sources"]:
                if not isinstance(item, dict) or not item.get("rss"):
                    continue
                result.append({
                    "name": clean_text(item.get("name")) or source_name_from_url(item["rss"]),
                    "rss": clean_text(item["rss"]),
                    "region": clean_text(item.get("region", "Global")).title(),
                    "priority": int(item.get("priority", 0) or 0),
                })
            return result or DEFAULT_RSS_SOURCES

    except Exception as e:
        print(f"WARNING: Could not read {path}; using built-in RSS sources. Error: {e}")

    return DEFAULT_RSS_SOURCES


# ---------------------------------------------------------------------
# 3. GEOGRAPHY / RELEVANCE / SCORING
# ---------------------------------------------------------------------

def contains_any(text, terms):
    return any(term in text for term in terms)


def is_sports_item(item):
    title = clean_text(item.get("title", ""))
    summary = clean_text(item.get("summary", ""))
    link = clean_text(item.get("link", ""))
    combined = f" {title} {summary} ".lower()
    link_lower = link.lower()

    if contains_any(combined, SPORTS_TERMS):
        return True

    if any(term in link_lower for term in SPORTS_URL_TERMS):
        return True

    return False


def is_doha_bank_self_news(item):
    """
    Exclude stories whose underlying event is primarily about Doha Bank itself.

    Opportunity/risk intelligence should start from an EXTERNAL development and
    then assess its transmission to Doha Bank. A passing mention of Doha Bank in
    a broader market story is not automatically excluded.
    """
    title = clean_text(item.get("title", "")).lower()
    summary = clean_text(item.get("summary", "")).lower()

    # A Doha Bank mention in the headline is a strong indication that Doha Bank
    # is the subject of the news rather than the recipient of an external signal.
    if contains_any(title, DOHA_BANK_TERMS):
        return True

    # Also reject common corporate/self-news constructions in the summary.
    if contains_any(summary, DOHA_BANK_TERMS):
        self_news_actions = [
            "doha bank announced", "doha bank launches", "doha bank launched",
            "doha bank signs", "doha bank signed", "doha bank partners",
            "doha bank partnered", "doha bank wins", "doha bank won",
            "doha bank receives", "doha bank received", "doha bank joins",
            "doha bank joined", "doha bank appoints", "doha bank appointed",
            "doha bank reports", "doha bank reported", "doha bank rating",
            "doha bank's rating", "doha bank’s rating",
        ]
        if contains_any(summary, self_news_actions):
            return True

    return False


def classify_geography(title, summary, hinted_region=""):
    """
    Classify based on ARTICLE CONTENT, not publisher location.

    The old logic could label any story from a Qatar publisher as Qatar.
    That is intentionally removed here.
    """
    combined = f"{title} {summary}".lower()

    if contains_any(combined, QATAR_TERMS):
        return "Qatar"

    if contains_any(combined, GCC_TERMS):
        return "GCC"

    return "Global"


def source_priority_bonus(item):
    """
    Converts the configured source priority into a modest ranking bonus.
    Priority helps order similar stories; it does not override relevance.
    """
    try:
        priority = int(item.get("source_priority", 0) or 0)
    except Exception:
        priority = 0

    if priority >= 90:
        return 15
    if priority >= 70:
        return 10
    if priority >= 40:
        return 5
    return 0


def relevance_score(item):
    title = clean_text(item.get("title", ""))
    summary = clean_text(item.get("summary", ""))
    combined = f" {title} {summary} ".lower()

    # Hard reject sports, Doha Bank self-news and other low-value content.
    if is_sports_item(item):
        return -1000

    if is_doha_bank_self_news(item):
        return -1000

    if contains_any(combined, LOW_VALUE_TERMS):
        return -500

    geography = item.get("geography") or classify_geography(
        title,
        summary,
        item.get("hinted_region", ""),
    )

    score = 0

    # Qatar relevance.
    if geography == "Qatar":
        score += 30

    if contains_any(combined, QATAR_SYSTEM_TERMS):
        score += 25

    # Qatar corporate / project / client-pool relevance.
    if geography == "Qatar" and contains_any(combined, COMMERCIAL_TERMS):
        score += 25

    # Qatari competitor move.
    if geography == "Qatar" and contains_any(combined, COMPETITOR_NAMES):
        score += 20

    # Explicit banking transmission.
    transmission_hits = sum(
        1 for term in FINANCIAL_TRANSMISSION_TERMS if term in combined
    )
    score += min(transmission_hits, 4) * 5

    # General banking relevance.
    banking_hits = sum(1 for term in BANKING_TERMS if term in combined)
    score += min(banking_hits, 4) * 4

    # GCC stories must work harder.
    if geography == "GCC":
        score += 8

    # Global stories start with a penalty and need exceptional materiality.
    if geography == "Global":
        score -= 10
        global_hits = sum(
            1 for term in GLOBAL_SIGNIFICANCE_TERMS if term in combined
        )
        score += min(global_hits, 4) * 10

    if geography == "Global" and is_priority_geopolitical(item):
        score += 45

    # Use source priority only as a secondary ranking signal.
    score += source_priority_bonus(item)

    return score


def infer_theme(item):
    combined = f"{clean_text(item.get('title', ''))} {clean_text(item.get('summary', ''))}".lower()

    if contains_any(combined, COMPETITOR_NAMES):
        return "competitor"
    if any(x in combined for x in [
        "project", "contract", "awarded", "investment", "expansion",
        "financing", "facility", "joint venture", "infrastructure"
    ]):
        return "deal_market"
    if any(x in combined for x in [
        "payments", "open banking", "embedded finance", "supply chain finance",
        "transaction banking", "cash management", "fintech", "digital banking",
        "blockchain", " ai "
    ]):
        return "solution"
    if any(x in combined for x in [
        "qfc", "new firms", "new companies", "sme", "manufacturing",
        "logistics", "healthcare", "tourism", "aviation", "wealth",
        "capital markets", "sukuk", "bond issuance", "real estate",
        "mortgage", "lng", "qatarenergy"
    ]):
        return "market"
    return "other"


def has_minimum_transmission_signal(item):
    combined = f" {clean_text(item.get('title', ''))} {clean_text(item.get('summary', ''))} ".lower()

    # Sports is never eligible, even if the article mentions sponsorship,
    # investment, contracts or a bank.
    if is_sports_item(item):
        return False

    # Doha Bank self-news is not an opportunity/risk input.
    if is_doha_bank_self_news(item):
        return False

    # Qatar stories must contain an actual economic/business/banking signal.
    # Merely mentioning Qatar/Doha is not enough.
    if item.get("geography") == "Qatar":
        return (
            contains_any(combined, ECONOMIC_SIGNAL_TERMS)
            and (
                contains_any(combined, BANKING_TERMS)
                or contains_any(combined, FINANCIAL_TRANSMISSION_TERMS)
                or contains_any(combined, COMMERCIAL_TERMS)
                or contains_any(combined, ["economy", "economic", "gdp", "inflation", "qatarenergy", "lng"])
            )
        )

    if item.get("geography") == "Global" and is_priority_geopolitical(item):
        return True

    # A verified geopolitical shock can transmit through energy, shipping,
    # insurance or trade even if the headline does not explicitly say "bank".
    if item.get("geography") == "Global" and (
        contains_any(combined, GEOPOLITICAL_SHOCK_TERMS)
        and contains_any(combined, GEOPOLITICAL_TRANSMISSION_TERMS)
    ):
        return True

    # Other GCC/global stories need an explicit financial/banking signal.
    return (
        contains_any(combined, FINANCIAL_TRANSMISSION_TERMS)
        and contains_any(combined, BANKING_TERMS + GLOBAL_SIGNIFICANCE_TERMS)
    )


def is_relevant(item):
    if not has_minimum_transmission_signal(item):
        return False

    score = relevance_score(item)

    if item.get("geography") == "Qatar":
        return score >= 45
    if item.get("geography") == "GCC":
        return score >= 35
    return score >= 20


# ---------------------------------------------------------------------
# 4. GOOGLE NEWS RSS SEARCH
# ---------------------------------------------------------------------

def google_news_rss_url(query, days=2):
    q = f"{query} when:{days}d"
    return (
        "https://news.google.com/rss/search?q="
        + quote(q)
        + "&hl=en&gl=QA&ceid=QA:en"
    )


def fetch_google_news():
    items = []
    seen = set()

    for hinted_region, query in STRATEGIC_SEARCHES:
        url = google_news_rss_url(query, days=2)

        try:
            feed = feedparser.parse(requests.get(url, timeout=(5, 12)).content)

            if getattr(feed, "bozo", False):
                print(
                    f"WARNING: Google News feed issue for '{query}': "
                    f"{getattr(feed, 'bozo_exception', '')}"
                )

            for entry in feed.entries[:15]:
                raw_title = clean_text(entry.get("title", ""))
                summary = clean_text(entry.get("summary", ""))
                link = clean_text(entry.get("link", ""))

                if not raw_title or not link:
                    continue

                source_name = "Google News"
                source_obj = entry.get("source")
                if isinstance(source_obj, dict):
                    source_name = clean_text(source_obj.get("title", "")) or source_name

                title = clean_google_news_title(raw_title, source_name)
                key = dedupe_key(link, title)

                if key in seen:
                    continue

                geography = classify_geography(title, summary, hinted_region)

                item = {
                    "title": title,
                    "summary": summary[:380],
                    "link": link,
                    "source": source_name,
                    "source_date": format_source_date(
                        entry.get("published", "") or entry.get("updated", "")
                    ),
                    "geography": geography,
                    "hinted_region": hinted_region,
                    "source_priority": 0,
                    "source_type": "google_news_search",
                    "search_query": query,
                }

                # A geopolitical event remains in the global-risk bucket even
                # when the Reuters story mentions Qatar or Gulf markets.
                if hinted_region == "Global" and is_priority_geopolitical(item):
                    item["geography"] = "Global"
                if not is_relevant(item):
                    continue

                item["relevance_score"] = relevance_score(item)
                item["theme"] = infer_theme(item)

                seen.add(key)
                items.append(item)

        except Exception as e:
            print(f"WARNING: Google News search failed for '{query}'. Error: {e}")

    return items


# ---------------------------------------------------------------------
# 5. STANDARD RSS
# ---------------------------------------------------------------------

def fetch_standard_rss():
    items = []
    seen = set()

    for source_cfg in load_rss_sources():
        url = source_cfg["rss"]
        hinted_region = source_cfg.get("region", "Global")
        source_priority = int(source_cfg.get("priority", 0) or 0)

        try:
            feed = feedparser.parse(requests.get(url, timeout=(5, 12)).content)
            source_name = (
                clean_text(source_cfg.get("name"))
                or clean_text(feed.feed.get("title", ""))
                or source_name_from_url(url)
            )

            for entry in feed.entries[:40]:
                title = clean_text(entry.get("title", ""))
                summary = clean_text(entry.get("summary", ""))
                link = clean_text(entry.get("link", ""))

                if not title or not link:
                    continue

                key = dedupe_key(link, title)
                if key in seen:
                    continue

                # IMPORTANT: publisher region is only metadata.
                # Geography is based on the article text itself.
                geography = classify_geography(title, summary, hinted_region)

                item = {
                    "title": title,
                    "summary": summary[:380],
                    "link": link,
                    "source": source_name,
                    "source_date": format_source_date(
                        entry.get("published", "") or entry.get("updated", "")
                    ),
                    "geography": geography,
                    "hinted_region": hinted_region,
                    "source_priority": source_priority,
                    "source_type": "rss",
                }

                if not is_relevant(item):
                    continue

                item["relevance_score"] = relevance_score(item)
                item["theme"] = infer_theme(item)

                seen.add(key)
                items.append(item)

        except Exception as e:
            print(f"WARNING: RSS source failed: {url}. Error: {e}")

    return items


# ---------------------------------------------------------------------
# 6. MERGE / DEDUPE / RANK
# ---------------------------------------------------------------------

def fetch_news(max_items=60):
    combined = fetch_google_news() + fetch_standard_rss()

    sports_blocked = sum(1 for x in combined if is_sports_item(x))
    if sports_blocked:
        print(f"SPORTS FILTER | blocked={sports_blocked}")

    seen = set()
    deduped = []

    for item in combined:
        key = dedupe_key(item.get("link"), item.get("title"))

        if key in seen:
            continue

        seen.add(key)
        deduped.append(item)

    # Qatar first, then GCC, then Global.
    deduped.sort(
        key=lambda x: (
            2 if x.get("geography") == "Qatar"
            else 1 if x.get("geography") == "GCC"
            else 0,
            x.get("relevance_score", 0),
            x.get("source_priority", 0),
        ),
        reverse=True,
    )

    qatar_count = sum(1 for x in deduped if x.get("geography") == "Qatar")
    gcc_count = sum(1 for x in deduped if x.get("geography") == "GCC")
    global_count = sum(1 for x in deduped if x.get("geography") == "Global")

    print(
        f"DISCOVERY MIX | Qatar={qatar_count} | GCC={gcc_count} | "
        f"Global={global_count} | total={len(deduped)}"
    )

    for item in deduped[:30]:
        print(
            "CANDIDATE | "
            f"{item.get('geography')} | "
            f"score={item.get('relevance_score')} | "
            f"priority={item.get('source_priority', 0)} | "
            f"{item.get('title')}"
        )

    # Reserve discovery capacity for global developments before Qatar-first truncation.
    # A global article must still pass the existing relevance/source checks.
    global_discovered = sorted(
        [x for x in deduped if x.get("geography") == "Global"],
        key=geopolitical_rank, reverse=True,
    )
    if global_discovered and max_items > 1:
        reserved = global_discovered[:min(8, max(1, max_items // 6))]
        reserved_keys = {dedupe_key(x.get("link"), x.get("title")) for x in reserved}
        local = [x for x in deduped if dedupe_key(x.get("link"), x.get("title")) not in reserved_keys]
        return local[:max_items - len(reserved)] + reserved
    return deduped[:max_items]


# ---------------------------------------------------------------------
# 7. CLAUDE TOPIC SELECTION
# ---------------------------------------------------------------------

def ask_claude(prompt, max_tokens=7000):
    response = client.messages.create(
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5"),
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )

    text_parts = []
    for block in response.content:
        if getattr(block, "type", None) == "text":
            value = getattr(block, "text", "")
            if value:
                text_parts.append(value)

    if text_parts:
        return "\n".join(text_parts).strip()

    stop_reason = getattr(response, "stop_reason", "")
    content_types = [
        getattr(block, "type", type(block).__name__)
        for block in getattr(response, "content", [])
    ]

    raise ValueError(
        f"Claude returned no usable text block. "
        f"stop_reason={stop_reason!r}, content_types={content_types}"
    )


def extract_json_array(text):
    text = clean_text(text)

    if text.startswith("```"):
        text = (
            text.replace("```json", "")
            .replace("```JSON", "")
            .replace("```", "")
            .strip()
        )

    start = text.find("[")
    end = text.rfind("]")

    if start == -1 or end == -1 or end <= start:
        raise ValueError(
            f"No complete JSON array found in Claude response. "
            f"Preview: {text[:1200]}"
        )

    return json.loads(text[start : end + 1])


def build_selection_pool(news_items):
    qatar_items = sorted(
        [x for x in news_items if x.get("geography") == "Qatar"],
        key=lambda x: x.get("relevance_score", 0),
        reverse=True,
    )
    gcc_items = sorted(
        [x for x in news_items if x.get("geography") == "GCC"],
        key=lambda x: x.get("relevance_score", 0),
        reverse=True,
    )
    global_items = sorted(
        [x for x in news_items if x.get("geography") == "Global"],
        key=geopolitical_rank, reverse=True,
    )

    qatar_deals = [x for x in qatar_items if x.get("theme") == "deal_market"]
    qatar_markets = [x for x in qatar_items if x.get("theme") == "market"]
    qatar_solutions = [x for x in qatar_items if x.get("theme") == "solution"]
    qatar_competitors = [x for x in qatar_items if x.get("theme") == "competitor"]
    qatar_other = [x for x in qatar_items if x.get("theme") == "other"]

    # Strong Qatar representation without forcing category quotas.
    # GCC/global are only added as alternatives after the best Qatar items.
    candidates = (
        qatar_deals[:10]
        + qatar_markets[:8]
        + qatar_solutions[:5]
        + qatar_competitors[:5]
        + qatar_other[:4]
        + gcc_items[:6]
        + global_items[:10]
    )

    seen = set()
    diversified = []

    for item in candidates:
        key = dedupe_key(item.get("link"), item.get("title"))
        if key in seen:
            continue
        seen.add(key)
        diversified.append(item)

    # Re-rank the merged pool by relevance while preserving enough Qatar breadth.
    diversified.sort(
        key=lambda x: (
            2 if x.get("geography") == "Qatar"
            else 1 if x.get("geography") == "GCC"
            else 0,
            x.get("relevance_score", 0),
        ),
        reverse=True,
    )

    # Explicitly reserve global candidates; Qatar-first sorting otherwise drops them.
    shortlisted = diversified[:30]
    if global_items:
        reserved = global_items[:min(5, len(global_items))]
        reserved_keys = {dedupe_key(x.get("link"), x.get("title")) for x in reserved}
        local = [x for x in shortlisted if dedupe_key(x.get("link"), x.get("title")) not in reserved_keys]
        shortlisted = local[:30 - len(reserved)] + reserved
    return shortlisted


def is_fed_qcb_rate_news(item):
    """Identify actual monetary-policy coverage, not generic market-rate mentions."""
    title = clean_text(item.get("title", "")).lower()
    summary = clean_text(item.get("summary", "")).lower()
    text = title + " " + summary
    authorities = ("federal reserve", "fed ", "fomc", "qatar central bank", "qcb", "musalem", "powell")
    policy = ("interest rate", "rate hike", "rate cut", "rate decision", "rates", "monetary policy", "inflation")
    return any(x in text for x in authorities) and any(x in text for x in policy)


def make_fed_topic(item):
    return {
        "source_url": item["link"],
        "category": "Qatar Macro / Regulatory Development",
        "why_it_matters": "Fed policy could influence QCB policy and Qatar banking-system pricing.",
        "potential_doha_bank_angle": "Assess conditional lending yield, deposit costs, margin, liquidity and customer demand effects.",
        "what_is_new": clean_text(item.get("title", "")),
        "named_rival_or_actor": "Federal Reserve / Qatar Central Bank",
        "target_client_or_market": "Qatar borrowers, depositors and bank treasury",
        "revenue_pool": "Net interest income and funding costs",
        "recommended_strategy_test": "Treasury and ALM to model QCB unchanged, half-step and full-step responses using verified rate decisions and actual repricing data.",
        "transmission_channel_to_doha_bank": "Potential QCB policy transmission to asset yields, deposit pricing and net interest margin.",
        "transmission_strength": "INDIRECT",
        "monetary_policy_assessment": True,
        "scenario_assessment": False,
        "title": clean_text(item.get("title", "")),
        "source_title": clean_text(item.get("title", "")),
        "source_name": clean_text(item.get("source", "News source")),
        "source_date": clean_text(item.get("source_date", "")) or TODAY,
        "source_excerpt": article_excerpt(item.get("summary") or item.get("title")),
        "geography": item.get("geography", "Global"),
        "relevance_score": item.get("relevance_score", 0),
    }


def ai_select_topics(news_items, bank_name):
    if not news_items:
        raise ValueError(
            f"Only {len(news_items)} relevant real stories were found. "
            "The workflow will not create synthetic fallback articles."
        )

    selection_pool = build_selection_pool(news_items)

    print(
        "SELECTION POOL MIX | "
        f"Qatar={sum(1 for x in selection_pool if x.get('geography') == 'Qatar')} | "
        f"GCC={sum(1 for x in selection_pool if x.get('geography') == 'GCC')} | "
        f"Global={sum(1 for x in selection_pool if x.get('geography') == 'Global')} | "
        f"Total={len(selection_pool)}"
    )

    compact_pool = []
    for item in selection_pool:
        compact_pool.append({
            "title": clean_text(item.get("title", "")),
            "summary": article_excerpt(item.get("summary", ""), 300),
            "link": clean_text(item.get("link", "")),
            "source": clean_text(item.get("source", "")),
            "source_date": clean_text(item.get("source_date", "")),
            "geography": clean_text(item.get("geography", "")),
            "theme": clean_text(item.get("theme", "")),
            "relevance_score": item.get("relevance_score", 0),
            "source_priority": item.get("source_priority", 0),
        })

    prompt = f"""
You are the competitive-intelligence analyst for the Chief Strategy Officer of {bank_name}.

Select up to 3 distinct REAL developments from the candidate list.

PRIMARY OBJECTIVE:
Produce a Qatar-market intelligence briefing of EXTERNAL opportunities and risks for Doha Bank, not a digest of Doha Bank news and not a generic GCC/global banking digest.

MANDATORY SELECTION RULES:
1. A credible transmission channel to Doha Bank is mandatory, but the underlying news event must be EXTERNAL to Doha Bank.
2. Qatar-specific developments should dominate the three whenever sufficient material Qatar stories exist.
3. Prefer Qatar-specific external developments when material, but never sacrifice materiality or diversity merely to fill a Qatar quota.
4. There is NO required quota for competitor stories.
5. There is NO required quota for GCC stories.
6. When a recent credible Fed or QCB policy development exists, reserve one of the three articles for it. Distinguish an official decision from a policymaker speech or market expectation. Select AT LEAST ONE verified Global development among the three, provided an eligible global candidate exists. PRIORITIZE Reuters coverage of US/Israel decisions about potential renewed strikes on Iran, US-Iran war risks, Trump foreign policy and US election developments. Prefer strategic escalation signals over incident-specific tanker or vessel stories. Do not treat hypothetical strikes as confirmed.
7. For a US-Iran escalation story, frame the article as a FORWARD-LOOKING SCENARIO: What if the US and/or Israel strike Iran again? Evaluate limited strikes, sustained escalation and wider regional conflict. Assess Qatar LNG exports, shipping, energy revenue, sovereign finances, corporate borrowers, deposits, funding/liquidity, treasury and Doha Bank watchpoints. The triggering Reuters article supplies VERIFIED CONTEXT, not proof that a hypothetical war has occurred. Do not center the article on a tanker incident. Separate observed facts, conditional assumptions and potential bank impacts.
8. A GCC development may replace a Qatar development only when its Doha Bank transmission is stronger.
9. Prefer developments from the last 24 hours; use the preceding 48 hours only if necessary.
10. Prefer developments affecting Qatar lending, deposits, funding, liquidity, margins, fees, payments, trade finance, project finance, asset quality, capital, client activity or competitive positioning.
11. Reject generic macro commentary, awards, sponsorships, CSR, lifestyle stories and weak technology announcements.
12. HARD RULE: Do not select news whose main subject is Doha Bank itself, including Doha Bank awards, ratings, appointments, sponsorships, product launches, partnerships, events, financial announcements or corporate PR.
13. A story may mention Doha Bank only incidentally within a broader external market/industry development.
14. Do not create fallback topics.
15. Do not invent sources, companies, projects or facts.

DOHA BANK TRANSMISSION TEST:
Before selecting an item, internally answer:
- What changed?
- Why does it matter specifically to Qatar?
- Through what channel could it affect Doha Bank?
- Which Doha Bank business area or financial metric could plausibly be affected?
If the Qatar relevance or Doha Bank transmission is weak, DO NOT select it.

For every candidate, distinguish:
- DIRECT: an external development with an immediate, concrete Doha Bank exposure/channel (for example a system-wide QCB action or directly affected client/market).
- INDIRECT: an external Qatar/GCC/global development with a credible banking transmission.
- SPECULATIVE: weak or generic connection.

DIRECT does NOT mean news about Doha Bank itself. Doha Bank self-news must be rejected.

Do not select SPECULATIVE items.

For each selected item return ONLY these fields:
- source_url
- category
- why_it_matters
- potential_doha_bank_angle
- what_is_new
- named_rival_or_actor
- target_client_or_market
- revenue_pool
- recommended_strategy_test
- transmission_channel_to_doha_bank
- transmission_strength

Allowed categories:
- Competitor Move
- New Solution / Capability
- New Market / Client Pool
- Major Client / Deal Opportunity
- Strategic Threat / Disruption
- White-Space Opportunity
- Qatar Macro / Regulatory Development

Allowed transmission_strength:
- DIRECT
- INDIRECT

Keep every text field concise: maximum 25 words.
Return ONLY a valid JSON array of 0 to 3 objects. Never repeat the same event across different sources. Return fewer if necessary.
No markdown. No explanation.

Candidate intelligence:
{json.dumps(compact_pool, ensure_ascii=False)}
"""

    try:
        raw = ask_claude(prompt, max_tokens=5000)
        topics = extract_json_array(raw)
    except Exception as first_error:
        print(f"WARNING: First Claude selection attempt failed: {first_error}")
        print("Retrying Claude with a smaller top-16 candidate pool.")

        # Retain global articles in retry even when Qatar dominates the ranking.
        retry_global = [x for x in compact_pool if x.get("geography") == "Global"][:3]
        retry_local = [x for x in compact_pool if x.get("geography") != "Global"]
        retry_pool = retry_local[:max(0, 16 - len(retry_global))] + retry_global
        retry_prompt = prompt.rsplit("Candidate intelligence:\n", 1)[0] + (
            "Candidate intelligence:\n"
            + json.dumps(retry_pool, ensure_ascii=False)
        )

        try:
            raw = ask_claude(retry_prompt, max_tokens=4500)
            topics = extract_json_array(raw)
        except Exception as retry_error:
            print(f"WARNING: Claude retry also failed: {retry_error}")
            print("Using deterministic Qatar-first selection from real candidates.")

            # Deterministic backup: take best real items, then enforce global slot.
            backup = sorted(
                selection_pool,
                key=lambda x: (
                    2 if x.get("geography") == "Qatar"
                    else 1 if x.get("geography") == "GCC"
                    else 0,
                    x.get("relevance_score", 0),
                ),
                reverse=True,
            )

            topics = []
            used_backup_urls = set()

            for item in backup:
                if len(topics) >= 3:
                    break

                url = clean_text(item.get("link", ""))
                key = url.split("?")[0].rstrip("/").lower()
                if not url or key in used_backup_urls:
                    continue

                used_backup_urls.add(key)

                theme = item.get("theme", "")
                if theme == "competitor":
                    category = "Competitor Move"
                elif theme == "solution":
                    category = "New Solution / Capability"
                elif theme == "deal_market":
                    category = "Major Client / Deal Opportunity"
                elif theme == "market":
                    category = "New Market / Client Pool"
                else:
                    category = "White-Space Opportunity"

                topics.append({
                    "source_url": url,
                    "category": category,
                    "why_it_matters": "High-ranked real development with a credible Qatar and Doha Bank banking transmission.",
                    "potential_doha_bank_angle": "Assess impact on relevant client activity, lending, deposits, fees, funding or competitive positioning.",
                    "what_is_new": clean_text(item.get("title", "")),
                    "named_rival_or_actor": "",
                    "target_client_or_market": "Relevant Qatar clients and sectors",
                    "revenue_pool": "Lending, deposits, payments, treasury, trade finance, project finance or fee income as applicable.",
                    "recommended_strategy_test": "Validate the commercial impact with the relevant business owner and priority client segments.",
                    "transmission_channel_to_doha_bank": "Qatar market transmission through client activity, balance-sheet demand, fees, funding, risk or competitive positioning.",
                    "transmission_strength": "INDIRECT",
                })

    valid = []
    used_urls = set()

    def accept(candidates):
        for t in candidates:
            if not isinstance(t, dict):
                continue
            if len(valid) >= 3:
                break

            url = clean_text(t.get("source_url", ""))
            transmission_strength = clean_text(t.get("transmission_strength", "")).upper()

            if not url or url == "#":
                continue

            if transmission_strength not in ("DIRECT", "INDIRECT"):
                continue

            url_key = url.split("?")[0].rstrip("/").lower()

            if url_key in used_urls:
                continue

            matched = next(
                (
                    item
                    for item in selection_pool
                    if clean_text(item.get("link", "")).split("?")[0].rstrip("/").lower()
                    == url_key
                ),
                None,
            )

            if not matched:
                continue

            # Final safety gate: Claude/fallback can never reintroduce Doha Bank self-news.
            if is_doha_bank_self_news(matched):
                print(f"SELF-NEWS FILTER | rejected selected item: {matched.get('title', '')}")
                continue

            used_urls.add(url_key)

            t["topic_id"] = str(len(valid) + 1)
            t["scenario_assessment"] = is_us_iran_escalation_context(matched)
            t["title"] = clean_text(matched.get("title", ""))
            t["source_title"] = clean_text(matched.get("title", ""))
            t["source_name"] = clean_text(matched.get("source", "News source"))
            t["source_date"] = clean_text(matched.get("source_date", "")) or TODAY
            t["source_excerpt"] = article_excerpt(
                matched.get("summary") or matched.get("title")
            )
            t["geography"] = matched.get("geography", "")
            t["relevance_score"] = matched.get("relevance_score", 0)

            valid.append(t)


    accept(topics)
    if len(valid) < 3:
        remaining = [x for x in compact_pool if x["link"].split("?")[0].rstrip("/").lower() not in used_urls]
        if remaining:
            try:
                retry_prompt = prompt.rsplit("Candidate intelligence:\n", 1)[0] + (
                    f"\nSelect at most {3-len(valid)} additional distinct developments. "
                    "Do not repeat these already selected events: " + json.dumps([t["title"] for t in valid])
                    + "\nCandidate intelligence:\n" + json.dumps(remaining, ensure_ascii=False))
                accept(extract_json_array(ask_claude(retry_prompt, max_tokens=4500)))
            except Exception as exc:
                print(f"WARNING: Additional topic selection failed: {exc}")
        print(f"Usable topics after retry: {len(valid)}")
    if not valid:
        raise ValueError("No usable sourced topics; no approval email sent.")

    # Deterministic final safeguard: Claude may ignore the global instruction.
    # Only insert an actual discovered, filtered and sourced story. Never invent news.
    if len(valid) == 3 and not any(t.get("geography") == "Global" for t in valid):
        global_candidates = sorted(
            (x for x in selection_pool if x.get("geography") == "Global"
             and has_minimum_transmission_signal(x)
             and not is_doha_bank_self_news(x)
             and clean_text(x.get("link", ""))),
            key=geopolitical_rank, reverse=True,
        )
        global_item = next((x for x in global_candidates
            if x.get("link", "").split("?")[0].rstrip("/").lower() not in used_urls), None)
        if global_item is None:
            print("WARNING: No eligible sourced global development this run; retaining the selected Qatar/GCC articles instead.")
        else:
            replacement = {
            "source_url": global_item["link"],
            "scenario_assessment": is_us_iran_escalation_context(global_item),
            "category": "Strategic Threat / Disruption",
            "why_it_matters": "Global development with a plausible transmission to Qatar's economy and banking sector.",
            "potential_doha_bank_angle": "Assess conditional effects on funding, liquidity, clients, trade finance and asset quality; confirm actual exposures internally.",
            "what_is_new": clean_text(global_item.get("title", "")),
            "named_rival_or_actor": "",
            "target_client_or_market": "Qatar corporate clients and financial markets",
            "revenue_pool": "Funding, lending, trade finance, treasury and fees, where relevant.",
            "recommended_strategy_test": "Validate affected sectors and bank exposures; distinguish observed facts from hypothetical scenarios.",
            "transmission_channel_to_doha_bank": "Potential indirect effects through energy, trade, liquidity, rates or client cash flows; not a confirmed bank impact.",
            "transmission_strength": "INDIRECT",
            "topic_id": str(len(valid)),
            "title": clean_text(global_item.get("title", "")),
            "source_title": clean_text(global_item.get("title", "")),
            "source_name": clean_text(global_item.get("source", "News source")),
            "source_date": clean_text(global_item.get("source_date", "")) or TODAY,
            "source_excerpt": article_excerpt(global_item.get("summary") or global_item.get("title")),
            "geography": "Global",
            "relevance_score": global_item.get("relevance_score", 0),
        }
            # Replace the lowest-ranked non-global story, retaining three articles.
            replace_idx = min(range(len(valid)), key=lambda i: valid[i].get("relevance_score", 0))
            valid[replace_idx] = replacement
            print(f"GLOBAL SLOT ENFORCED | {replacement['title']}")

    # Deterministic monetary-policy slot: a verified discovered article, never synthetic.
    # Avoid replacing the only global story when the Fed item is Qatar-specific.
    if len(valid) == 3 and not any(t.get("monetary_policy_assessment") or is_fed_qcb_rate_news(t) for t in valid):
        fed_candidates = [x for x in selection_pool
            if is_fed_qcb_rate_news(x) and has_minimum_transmission_signal(x)
            and not is_doha_bank_self_news(x) and clean_text(x.get("link", ""))]
        fed_candidates.sort(key=lambda x: (
            int("federal reserve" in clean_text(x.get("title", "")).lower()
                or "qatar central bank" in clean_text(x.get("title", "")).lower()),
            x.get("relevance_score", 0), x.get("source_priority", 0)), reverse=True)
        if fed_candidates:
            fed = make_fed_topic(fed_candidates[0])
            replaceable = [i for i, t in enumerate(valid)
                if t.get("geography") != "Global" or
                sum(v.get("geography") == "Global" for v in valid) > 1]
            if not replaceable and fed.get("geography") == "Global":
                replaceable = list(range(len(valid)))
            if replaceable:
                replace_idx = min(replaceable, key=lambda i: valid[i].get("relevance_score", 0))
                valid[replace_idx] = fed
                print(f"FED/QCB SLOT ENFORCED | {fed['title']}")
        else:
            print("FED/QCB SLOT | No eligible discovered monetary-policy story; no article fabricated.")

    for topic in valid:
        if is_fed_qcb_rate_news(topic):
            topic["monetary_policy_assessment"] = True
            topic["scenario_assessment"] = False

    for i, topic in enumerate(valid, 1):
        topic["topic_id"] = str(i)

    print(
        "FINAL TOPIC MIX | "
        f"Qatar={sum(1 for x in valid if x.get('geography') == 'Qatar')} | "
        f"GCC={sum(1 for x in valid if x.get('geography') == 'GCC')} | "
        f"Global={sum(1 for x in valid if x.get('geography') == 'Global')} | "
        f"Direct={sum(1 for x in valid if x.get('transmission_strength') == 'DIRECT')}"
    )

    for t in valid:
        print(
            f"SELECTED {t['topic_id']} | "
            f"{t.get('geography')} | "
            f"{t.get('transmission_strength')} | "
            f"{t.get('category')} | "
            f"{t.get('title')}"
        )

    return valid


# ---------------------------------------------------------------------
# 8. APPROVAL EMAIL
# ---------------------------------------------------------------------

def strip_outer_html(full_html):
    lower = full_html.lower()
    body_start = lower.find("<body")

    if body_start != -1:
        body_start = lower.find(">", body_start)
        body_end = lower.rfind("</body>")

        if body_start != -1 and body_end != -1:
            return full_html[body_start + 1 : body_end]

    return full_html


def prepare_approval_preview(article_html):
    """Fluid preview only; never modify the final distribution HTML."""
    article_html = re.sub(r'<div\b[^>]*mso-hide:all[^>]*>.*?</div>', '', article_html, flags=re.I | re.S)
    article_html = article_html.replace('width="720"', 'width="100%"').replace('width:720px; max-width:100%', 'width:100%; max-width:100%; table-layout:fixed')
    article_html = article_html.replace('padding:40px 20px', 'padding:0')
    article_html = article_html.replace('44px', '16px')
    article_html = article_html.replace('padding:26px 16px 18px 16px', 'padding:8px 16px')
    article_html = article_html.replace('padding:32px 16px 4px 16px', 'padding:12px 16px 4px')
    article_html = article_html.replace('font-size:35px', 'font-size:27px')
    article_html = article_html.replace('padding:20px 24px', 'padding:12px 10px')
    article_html = article_html.replace('padding:11px 14px', 'padding:7px 4px').replace('padding:12px 16px', 'padding:7px 4px')
    article_html = article_html.replace('white-space:nowrap;', 'white-space:normal;')
    article_html = article_html.replace('width="180"', 'width="120"').replace('width:180px', 'width:120px; max-width:100%')
    # Constrain every full-width table, including the four-column impact table.
    article_html = re.sub(r'(<table\b[^>]*width="100%"[^>]*style=")', r'\1table-layout:fixed; width:100%; ', article_html, flags=re.I)
    article_html = re.sub(r'(<td\b[^>]*style=")', r'\1overflow-wrap:anywhere; word-wrap:break-word; ', article_html, flags=re.I)
    # Keep the risk/opportunity panels stacked even if mobile CSS is ignored.
    article_html = article_html.replace('width="49%"', 'width="100%"')
    article_html = re.sub(r'</td>\s*<td width="2%" class="spacer"[^>]*>.*?</td>\s*<td width="100%"', '</td></tr><tr><td width="100%"', article_html, flags=re.S)
    # Four columns are a common source of auto-fit shrinkage. Use a compact
    # two-column metric/value layout on all clients, preserving every value.
    pattern = r'(<table\b[^>]*border-collapse:collapse;[^>]*>)(.*?)(</table>)'
    def impact_table(match):
        rows = re.findall(r'<tr\b[^>]*>(.*?)</tr>', match.group(2), flags=re.S|re.I)
        cells = [re.findall(r'<td\b[^>]*>(.*?)</td>', row, flags=re.S|re.I) for row in rows]
        if not cells or any(len(row) != 4 for row in cells) or cells[0][0].strip() != 'Metric':
            return match.group(0)
        labels = cells[0][1:]
        result = []
        for row in cells[1:]:
            result.append(f'<tr><td colspan="2" style="padding:8px 6px; background:#eef2f6; font-size:14px; font-weight:bold; word-wrap:break-word;">{row[0]}</td></tr>')
            for label, value in zip(labels, row[1:]):
                result.append(f'<tr><td width="44%" style="padding:5px 6px; font-size:13px; color:#526174; word-wrap:break-word;">{label}</td><td width="56%" style="padding:5px 6px; font-size:14px; color:#102c52; font-weight:bold; word-wrap:break-word;">{value}</td></tr>')
        return match.group(1) + ''.join(result) + match.group(3) if result else match.group(0)
    return re.sub(pattern, impact_table, article_html, flags=re.S|re.I)


def outlook_desktop_tables(markup):
    """Give Word/Outlook explicit widths; leave other clients' tags intact."""
    depth = 0
    def replace(match):
        nonlocal depth
        tag = match.group(0)
        if tag.lower().startswith('</table'):
            depth = max(0, depth - 1)
            return tag
        depth += 1
        if not re.search(r'\bwidth="100%"', tag, re.I):
            return tag
        # Reserve room for cell padding at each nesting level.
        width = max(400, 600 - (depth - 1) * 24)
        desktop = re.sub(r'\bwidth="100%"', f'width="{width}"', tag, count=1, flags=re.I)
        desktop = re.sub(r'(?<![-\w])width\s*:\s*[^;" ]+\s*;?', '', desktop, flags=re.I)
        desktop = re.sub(r'max-width\s*:\s*[^;" ]+\s*;?', '', desktop, flags=re.I)
        css = f'width:{width * 0.75:g}pt; table-layout:fixed; mso-table-lspace:0pt; mso-table-rspace:0pt;'
        if re.search(r'\bstyle="', desktop, re.I):
            desktop = re.sub(r'\bstyle="', lambda m: m.group(0) + css, desktop, count=1, flags=re.I)
        else:
            desktop = desktop[:-1] + f' style="{css}">'
        return '<!--[if mso]>' + desktop + '<![endif]--><!--[if !mso]><!-->' + tag + '<!--<![endif]-->'
    return re.sub(r'</?table\b[^>]*>', replace, markup, flags=re.I)


def build_mobile_approval_email(drafts, approval_webhook_url, day):
    sections = ""

    for draft in drafts:
        t = draft["topic"]
        topic_id = str(t.get("topic_id", ""))
        category = str(t.get("category", ""))
        geography = str(t.get("geography", ""))
        transmission_strength = str(t.get("transmission_strength", ""))
        article_html = strip_outer_html(draft["html_file_content"])
        article_html = prepare_approval_preview(article_html)

        source_name = html.escape(str(t.get("source_name", "")))
        source_date = html.escape(str(t.get("source_date", "")))

        approval_url = html.escape(approval_webhook_url + "?" + urlencode({"run_id": os.environ["GITHUB_RUN_ID"], "topic_id": topic_id, "day": day, "token": token(os.environ["GITHUB_RUN_ID"], topic_id, day)}), quote=True)
        sections += f"""
<tr>
<td style="padding:8px 10px 2px; border-top:2px solid #dbe5f0; background:#ffffff;">
  <p style="margin:0 0 8px 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; letter-spacing:2px; text-transform:uppercase; color:{BLUE}; font-weight:bold;">
    Full article option {html.escape(topic_id)}
  </p>

</td>
</tr>
<tr>
<td valign="top" style="padding:0; background:#ffffff;">
{article_html}
</td>
</tr>
<tr>
<td valign="top" style="padding:10px 12px 16px; background:#ffffff;">
  <p style="margin:0 0 8px 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; color:{SLATE}; font-weight:bold;">
    {html.escape(category)}
    {" · " + html.escape(geography) if geography else ""}
    {" · " + html.escape(transmission_strength) if transmission_strength else ""}
  </p>

  <h2 style="margin:0 0 14px 0; font-family:Georgia,serif; font-size:20px; line-height:1.25; color:{NAVY};">
    {html.escape(t.get('title', ''))}
  </h2>

  <p style="margin:0 0 7px 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; line-height:1.55; color:{SLATE};">
    <strong>What is new:</strong> {html.escape(t.get('what_is_new', ''))}
  </p>

  <p style="margin:0 0 7px 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; line-height:1.55; color:{SLATE};">
    <strong>Rival / actor:</strong> {html.escape(t.get('named_rival_or_actor', ''))}
  </p>

  <p style="margin:0 0 7px 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; line-height:1.55; color:{SLATE};">
    <strong>Revenue pool / market:</strong> {html.escape(t.get('revenue_pool', ''))}
  </p>

  <p style="margin:0 0 7px 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; line-height:1.55; color:{SLATE};">
    <strong>Doha Bank transmission:</strong> {html.escape(t.get('transmission_channel_to_doha_bank', ''))}
  </p>

  <p style="margin:0 0 12px 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; line-height:1.55; color:{SLATE};">
    <strong>Strategy test:</strong> {html.escape(t.get('recommended_strategy_test', ''))}
  </p>

  <p dir="ltr" style="margin:0 0 12px 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; line-height:1.55; color:{MUTED};">
    <span dir="auto" style="unicode-bidi:isolate;">{source_name}</span>
    <span dir="ltr" style="unicode-bidi:isolate;"> &middot; </span>
    <span dir="ltr" style="unicode-bidi:isolate; white-space:nowrap;">{source_date}</span>
  </p>

  <p style="margin:0 0 12px 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; line-height:1.55; color:{SLATE};">
    <strong>Source excerpt:</strong> {html.escape(t.get('source_excerpt', ''))}
  </p>

  <a href="{approval_url}"
     style="display:block; text-align:center; background-color:{BLUE}; color:#ffffff; text-decoration:none; padding:13px 14px; border-radius:5px; font-family:Arial,Helvetica,sans-serif; font-size:14px; font-weight:bold;">
    Select article — confirm approval
  </a>

</td>
</tr>
"""

    return f"""
<!DOCTYPE html>
<html lang="en" xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Doha Bank Strategic Business Opportunities &amp; Risks</title>
<!--[if gte mso 9]><xml><o:OfficeDocumentSettings><o:PixelsPerInch>96</o:PixelsPerInch></o:OfficeDocumentSettings></xml><![endif]-->

<style>
@media only screen and (max-width:620px) {{
 .container {{width:100% !important;}}
 .body-text, .source-summary {{font-size:16px !important; line-height:1.6 !important;}}
 .cell {{font-size:13px !important; padding:7px 3px !important; overflow-wrap:anywhere;}}
 .pad {{padding-left:12px !important; padding-right:12px !important;}}
 .masthead-date {{white-space:normal !important; letter-spacing:0 !important;}}
}}
</style>
</head>

<body style="margin:0; padding:0; background-color:#eef2f6; font-family:Arial,Helvetica,sans-serif; -webkit-text-size-adjust:100%;">

<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#eef2f6; padding:0;">
<tr>
<td align="center" valign="top">

<table class="approval-shell" role="presentation" width="100%" cellpadding="0" cellspacing="0" style="width:100%; max-width:620px; table-layout:fixed; background:#ffffff;">

<tr>
<td style="height:3px; font-size:0; line-height:0; background:{NAVY};">&nbsp;</td>
</tr>

<tr>
<td style="padding:8px 10px;">
  <p style="margin:0 0 4px 0; font-family:Arial,Helvetica,sans-serif; font-size:12px; letter-spacing:1px; color:{BLUE}; font-weight:bold;">
    APPROVAL REQUIRED
  </p>

  <h1 style="margin:0; font-family:Georgia,serif; font-size:20px; font-weight:normal; color:{NAVY};">
    Doha Bank Strategic Business Opportunities &amp; Risks
  </h1>

  <p style="margin:8px 0 0 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; color:{MUTED};">
    {datetime.date.fromisoformat(day).strftime("%d %B %Y")} · Select only one of the {len(drafts)} strongest Qatar-first strategic developments identified this cycle.
  </p>
</td>
</tr>

{sections}

<tr>
<td style="padding:18px 12px; border-top:1px solid #e2e8f0;">
  <p style="margin:0; font-family:Arial,Helvetica,sans-serif; font-size:11px; color:{MUTED};">
    Generated from public sources with Qatar-first relevance screening and Doha Bank transmission testing. Review before distribution.
  </p>
</td>
</tr>

</table>
</td>
</tr>
</table>

</body>
</html>
"""


def build_desktop_approval_email(drafts, approval_webhook_url, day):
    sections = ""

    for draft in drafts:
        t = draft["topic"]
        topic_id = str(t.get("topic_id", ""))
        category = str(t.get("category", ""))
        geography = str(t.get("geography", ""))
        transmission_strength = str(t.get("transmission_strength", ""))
        article_html = strip_outer_html(draft["html_file_content"])

        source_name = html.escape(str(t.get("source_name", "")))
        source_date = html.escape(str(t.get("source_date", "")))

        approval_url = html.escape(approval_webhook_url + "?" + urlencode({"run_id": os.environ["GITHUB_RUN_ID"], "topic_id": topic_id, "day": day, "token": token(os.environ["GITHUB_RUN_ID"], topic_id, day)}), quote=True)
        sections += f"""
<tr>
<td style="padding:24px 24px 10px 24px; border-top:2px solid #dbe5f0; background:#ffffff;">
  <p style="margin:0 0 8px 0; font-family:Arial,Helvetica,sans-serif; font-size:12px; letter-spacing:2px; text-transform:uppercase; color:{BLUE}; font-weight:bold;">
    Full article option {html.escape(topic_id)}
  </p>

  <p style="margin:0 0 8px 0; font-family:Arial,Helvetica,sans-serif; font-size:12px; color:{SLATE}; font-weight:bold;">
    {html.escape(category)}
    {" · " + html.escape(geography) if geography else ""}
    {" · " + html.escape(transmission_strength) if transmission_strength else ""}
  </p>

  <h2 style="margin:0 0 14px 0; font-family:Georgia,serif; font-size:24px; line-height:1.25; color:{NAVY};">
    {html.escape(t.get('title', ''))}
  </h2>

  <p style="margin:0 0 7px 0; font-family:Arial,Helvetica,sans-serif; font-size:13px; line-height:1.55; color:{SLATE};">
    <strong>What is new:</strong> {html.escape(t.get('what_is_new', ''))}
  </p>

  <p style="margin:0 0 7px 0; font-family:Arial,Helvetica,sans-serif; font-size:13px; line-height:1.55; color:{SLATE};">
    <strong>Rival / actor:</strong> {html.escape(t.get('named_rival_or_actor', ''))}
  </p>

  <p style="margin:0 0 7px 0; font-family:Arial,Helvetica,sans-serif; font-size:13px; line-height:1.55; color:{SLATE};">
    <strong>Revenue pool / market:</strong> {html.escape(t.get('revenue_pool', ''))}
  </p>

  <p style="margin:0 0 7px 0; font-family:Arial,Helvetica,sans-serif; font-size:13px; line-height:1.55; color:{SLATE};">
    <strong>Doha Bank transmission:</strong> {html.escape(t.get('transmission_channel_to_doha_bank', ''))}
  </p>

  <p style="margin:0 0 12px 0; font-family:Arial,Helvetica,sans-serif; font-size:13px; line-height:1.55; color:{SLATE};">
    <strong>Strategy test:</strong> {html.escape(t.get('recommended_strategy_test', ''))}
  </p>

  <p dir="ltr" style="margin:0 0 12px 0; font-family:Arial,Helvetica,sans-serif; font-size:12px; line-height:1.55; color:{MUTED};">
    <span dir="auto" style="unicode-bidi:isolate;">{source_name}</span>
    <span dir="ltr" style="unicode-bidi:isolate;"> &middot; </span>
    <span dir="ltr" style="unicode-bidi:isolate; white-space:nowrap;">{source_date}</span>
  </p>

  <p style="margin:0 0 12px 0; font-family:Arial,Helvetica,sans-serif; font-size:13px; line-height:1.55; color:{SLATE};">
    <strong>Source excerpt:</strong> {html.escape(t.get('source_excerpt', ''))}
  </p>

</td>
</tr>

<tr>
<td style="padding:0 0 34px 0; background:#e7ecf3;">
{article_html}
</td>
</tr>
<tr><td style="padding:12px 24px 24px; background:#ffffff;">
  <a href="{approval_url}"
     style="display:inline-block; background-color:{BLUE}; color:#ffffff; text-decoration:none; padding:11px 18px; border-radius:5px; font-family:Arial,Helvetica,sans-serif; font-size:13px; font-weight:bold;">
    Select article — confirm approval
  </a>

  <p style="margin:12px 0 0 0; font-family:Arial,Helvetica,sans-serif; font-size:12px; color:{MUTED};">
    The article above is the same stored HTML file that final send will use.
  </p>
</td></tr>
"""

    return f"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Doha Bank Strategic Business Opportunities &amp; Risks</title>
</head>

<body style="margin:0; padding:0; background-color:#eef2f6; font-family:Arial,Helvetica,sans-serif;">

<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#eef2f6; padding:28px 12px;">
<tr>
<td align="center">

<table role="presentation" width="760" cellpadding="0" cellspacing="0" style="width:760px; max-width:100%; background:#ffffff; border-radius:6px; overflow:hidden;">

<tr>
<td style="height:4px; background:{NAVY};">&nbsp;</td>
</tr>

<tr>
<td style="padding:30px 34px 22px 34px;">
  <p style="margin:0 0 12px 0; font-family:Arial,Helvetica,sans-serif; font-size:13px; letter-spacing:3px; color:{BLUE}; font-weight:bold;">
    APPROVAL REQUIRED
  </p>

  <h1 style="margin:0; font-family:Georgia,serif; font-size:30px; font-weight:normal; color:{NAVY};">
    Doha Bank Strategic Business Opportunities &amp; Risks
  </h1>

  <p style="margin:8px 0 0 0; font-family:Arial,Helvetica,sans-serif; font-size:14px; color:{MUTED};">
    {datetime.date.fromisoformat(day).strftime("%d %B %Y")} · Select only one of the {len(drafts)} strongest Qatar-first strategic developments identified this cycle.
  </p>
</td>
</tr>

{sections}

<tr>
<td style="padding:18px 34px 26px 34px; border-top:1px solid #e2e8f0;">
  <p style="margin:0; font-family:Arial,Helvetica,sans-serif; font-size:11px; color:{MUTED};">
    Generated from public sources with Qatar-first relevance screening and Doha Bank transmission testing. Review before distribution.
  </p>
</td>
</tr>

</table>
</td>
</tr>
</table>

</body>
</html>
"""

def build_approval_email(drafts, approval_webhook_url, day):
    desktop = build_desktop_approval_email(drafts, approval_webhook_url, day)
    mobile = build_mobile_approval_email(drafts, approval_webhook_url, day)
    # One document, with mutually exclusive body layouts for Word-based Outlook.
    match = re.search(r"<body\b[^>]*>", mobile, flags=re.I)
    return (mobile[:match.end()] + "\n<!--[if mso]>\n" + strip_outer_html(desktop)
            + "\n<![endif]-->\n<!--[if !mso]><!-->\n" + strip_outer_html(mobile)
            + "\n<!--<![endif]-->\n</body></html>")

# ---------------------------------------------------------------------
# 9. MAIN
# ---------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="drafts.html")
    parser.add_argument("--json-out", default="drafts.json")
    parser.add_argument("--bank", default="Doha Bank Q.P.S.C.")
    parser.add_argument("--impact-rules", default="impact_rules.json")
    args = parser.parse_args()

    approval_webhook_url = os.environ["APPROVAL_WEBHOOK_URL"]

    started = time.monotonic()
    print("Starting news retrieval", flush=True)
    news = fetch_news()
    print(f"News retrieval elapsed: {time.monotonic()-started:.1f}s", flush=True)
    print(f"Fetched {len(news)} strategically relevant real stories.")

    stage = time.monotonic()
    topics = ai_select_topics(news, args.bank)
    print(f"Topic selection elapsed: {time.monotonic()-stage:.1f}s", flush=True)

    metrics = weekly.get_doha_bank_metrics(args.bank)
    impact_rules = weekly.load_impact_rules(args.impact_rules)

    drafts = []
    topics_for_json = []

    for topic in topics:
        topic_id = str(topic.get("topic_id"))

        stage = time.monotonic()
        article = weekly.ai_write_article(
            topic,
            metrics,
            args.bank,
            impact_rules,
        )

        print(f"Article {topic_id} elapsed: {time.monotonic()-stage:.1f}s", flush=True)
        html_body = weekly.build_final_email(topic, article)
        html_file = f"strategy_weekly_option_{topic_id}.html"

        with open(html_file, "w", encoding="utf-8") as f:
            f.write(html_body)

        record = dict(topic)
        record["html_file"] = html_file
        record["article_title"] = article.get(
            "article_title",
            topic.get("title", ""),
        )

        topics_for_json.append(record)

        drafts.append({
            "topic": record,
            "html_file": html_file,
            "html_file_content": html_body,
        })

    # One generation timestamp for all options, after article generation finishes.
    from zoneinfo import ZoneInfo
    generated_at = datetime.datetime.now(datetime.timezone.utc)
    brief_day = generated_at.astimezone(ZoneInfo("Asia/Qatar")).date().isoformat()
    for record in topics_for_json:
        record["generated_at"] = generated_at.isoformat()

    with open(args.json_out, "w", encoding="utf-8") as f:
        json.dump(
            topics_for_json,
            f,
            ensure_ascii=False,
            indent=2,
        )

    approval_html = build_approval_email(
        drafts,
        approval_webhook_url,
        brief_day,
    )

    with open(args.out, "w", encoding="utf-8") as f:
        f.write(approval_html)

    print(f"Generated approval email: {args.out}")
    print(
        "Generated exact final article files:",
        ", ".join(d["html_file"] for d in drafts),
    )


if __name__ == "__main__":
    main()

    

    

    

    

    

    
