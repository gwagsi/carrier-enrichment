"""
Website discovery and contact scraper.
Finds company website via Google, then scrapes for emails + contact names.
"""
import re
import time
import random
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

EMAIL_RE    = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
SKIP_EMAILS = {"@example.com", "@sentry", "@gmail.com", "@yahoo.com",
               "@hotmail.com", "@outlook.com", "noreply", "no-reply",
               "donotreply", "webmaster", "postmaster", "support@"}

CONTACT_PATHS = ["/contact", "/contact-us", "/about", "/about-us",
                 "/team", "/our-team", "/leadership", "/management",
                 "/company", "/staff"]

TITLE_KEYWORDS = [
    "chief executive", "ceo", "president", "owner",
    "vice president", "vp", "director", "head of",
    "manager", "operations", "safety", "fleet",
    "logistics", "transportation", "dispatch"
]


def google_find_website(company_name: str, state: str, delay: float = 4.0) -> str | None:
    """
    Use Google to find a company's website.
    Returns URL string or None.
    """
    query = f'"{company_name}" {state} trucking OR freight site:*.com'
    url   = f"https://www.google.com/search?q={requests.utils.quote(query)}&num=5"
    try:
        time.sleep(delay + random.uniform(0, 1.5))
        resp = requests.get(url, headers=HEADERS, timeout=12)
        if resp.status_code != 200:
            return None
        soup  = BeautifulSoup(resp.text, "lxml")
        # Extract organic result links
        for a in soup.select("a[href]"):
            href = a["href"]
            if href.startswith("/url?q="):
                actual = href.split("/url?q=")[1].split("&")[0]
                domain = urlparse(actual).netloc.lower()
                # Skip Google domains, social media, FMCSA etc
                skip = ["google", "yelp", "facebook", "linkedin",
                        "dot.gov", "fmcsa", "yellowpages", "bizapedia",
                        "dnb.com", "manta.com", "zoominfo"]
                if not any(s in domain for s in skip) and domain:
                    return actual
    except Exception:
        pass
    return None


def scrape_emails_from_page(html: str, base_domain: str) -> list[str]:
    """Extract valid business emails from HTML."""
    emails = EMAIL_RE.findall(html)
    clean  = []
    for e in emails:
        el = e.lower()
        if base_domain in el:
            clean.append(e.lower())
        elif not any(s in el for s in SKIP_EMAILS):
            clean.append(e.lower())
    return list(dict.fromkeys(clean))  # dedupe preserving order


def scrape_contacts_from_page(html: str) -> list[dict]:
    """
    Try to find name + title pairs from contact/about/team pages.
    Returns list of {"name": ..., "title": ...}
    """
    soup    = BeautifulSoup(html, "lxml")
    results = []

    # Strategy 1: look for structured team cards / bios
    for el in soup.find_all(["div", "article", "section", "li"],
                             class_=re.compile(r"team|staff|member|person|bio|leader",
                                               re.I)):
        text = el.get_text(" ", strip=True)
        # Look for title keywords
        if any(kw in text.lower() for kw in TITLE_KEYWORDS):
            lines = [l.strip() for l in text.split("\n") if l.strip()]
            if lines:
                results.append({"name": lines[0], "title": " ".join(lines[1:3])[:80]})

    # Strategy 2: look for headings followed by title text
    for heading in soup.find_all(["h2", "h3", "h4", "strong", "b"]):
        text = heading.get_text(strip=True)
        if 2 < len(text.split()) <= 5:  # likely a name
            sibling = heading.find_next_sibling()
            if sibling:
                title = sibling.get_text(strip=True)
                if any(kw in title.lower() for kw in TITLE_KEYWORDS):
                    results.append({"name": text, "title": title[:80]})

    return results[:5]  # cap at 5 results


def scrape_website(website_url: str, delay: float = 2.0) -> dict:
    """
    Visit a carrier's website and extract emails + contacts.
    Returns: {emails: [...], contacts: [{name, title}], pages_checked: int}
    """
    result = {"emails": [], "contacts": [], "pages_checked": 0, "error": None}
    if not website_url:
        return result

    base = urlparse(website_url)
    base_domain = base.netloc.replace("www.", "")

    pages_to_check = [website_url] + [
        urljoin(website_url, path) for path in CONTACT_PATHS[:5]
    ]

    for page_url in pages_to_check:
        try:
            time.sleep(delay + random.uniform(0, 1))
            resp = requests.get(page_url, headers=HEADERS, timeout=12,
                                allow_redirects=True)
            if resp.status_code != 200:
                continue
            html = resp.text
            result["pages_checked"] += 1

            emails   = scrape_emails_from_page(html, base_domain)
            contacts = scrape_contacts_from_page(html)

            result["emails"].extend(emails)
            result["contacts"].extend(contacts)

            # Stop early if we found what we need
            if result["emails"] and result["contacts"]:
                break

        except Exception as e:
            result["error"] = str(e)
            continue

    # Dedupe
    result["emails"]   = list(dict.fromkeys(result["emails"]))[:5]
    result["contacts"] = result["contacts"][:3]
    return result
