"""
LinkedIn profile discovery via Google dorking.
Zero cost — uses Google's index of public LinkedIn profiles.
No LinkedIn account or API needed.
"""
import re
import time
import random
import requests
from bs4 import BeautifulSoup
from urllib.parse import quote

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

# Titles most likely to be the buyer at a freight/trucking company
BUYER_TITLES = [
    "director of safety",
    "safety director",
    "vp of operations",
    "vice president of operations",
    "director of operations",
    "fleet manager",
    "operations manager",
    "chief operating officer",
    "coo",
    "president",
    "owner",
    "ceo",
    "chief executive",
]

LINKEDIN_URL_RE = re.compile(r"linkedin\.com/in/[a-zA-Z0-9\-_%]+")


def find_linkedin_contacts(company_name: str, state: str,
                            delay: float = 4.5) -> list[dict]:
    """
    Google dork to find LinkedIn profiles for decision makers at a company.
    Returns list of {name, title, linkedin_url, raw_snippet}
    """
    results = []

    # Build targeted search query
    title_query = " OR ".join(f'"{t}"' for t in BUYER_TITLES[:6])
    query = (
        f'site:linkedin.com/in "{company_name}" '
        f'({title_query})'
    )
    url = f"https://www.google.com/search?q={quote(query)}&num=10"

    try:
        time.sleep(delay + random.uniform(0, 2))
        resp = requests.get(url, headers=HEADERS, timeout=15)

        if resp.status_code == 429:
            # Rate limited — wait and return empty
            time.sleep(30)
            return results

        if resp.status_code != 200:
            return results

        soup = BeautifulSoup(resp.text, "lxml")

        for result_div in soup.select("div.g, div[data-sokoban-container]"):
            try:
                # Get the link
                a_tag  = result_div.find("a", href=True)
                if not a_tag:
                    continue
                href = a_tag["href"]
                if "linkedin.com/in/" not in href:
                    continue

                # Extract linkedin URL
                match = LINKEDIN_URL_RE.search(href)
                if not match:
                    continue
                li_url = "https://www." + match.group(0)

                # Get title and name from snippet
                snippet_el = result_div.find(["span", "div"],
                                              class_=re.compile(r"VwiC3b|st|IsZvec"))
                snippet = snippet_el.get_text(" ", strip=True) if snippet_el else ""

                # Get heading (usually Name - Title - Company)
                heading_el = result_div.find(["h3", "h2"])
                heading    = heading_el.get_text(" ", strip=True) if heading_el else ""

                # Parse name + title from heading (format: "Name - Title - Company | LinkedIn")
                name  = ""
                title = ""
                parts = re.split(r"\s*[-–|]\s*", heading)
                if len(parts) >= 2:
                    name  = parts[0].strip()
                    title = parts[1].strip() if len(parts) > 1 else ""

                # Only keep if title looks like a buyer
                combined = (title + " " + snippet).lower()
                is_buyer  = any(kw in combined for kw in BUYER_TITLES)

                if li_url and (is_buyer or not results):
                    results.append({
                        "name":        name,
                        "title":       title,
                        "linkedin_url": li_url,
                        "snippet":     snippet[:200]
                    })

            except Exception:
                continue

        # If no buyer-title match, try a broader search
        if not results:
            results = _fallback_search(company_name, delay)

    except Exception:
        pass

    return results[:3]  # Return top 3 matches


def _fallback_search(company_name: str, delay: float = 3.0) -> list[dict]:
    """Broader search if no decision maker found."""
    query = f'site:linkedin.com/in "{company_name}" trucking OR freight OR fleet'
    url   = f"https://www.google.com/search?q={quote(query)}&num=5"
    results = []

    try:
        time.sleep(delay + random.uniform(0, 1.5))
        resp = requests.get(url, headers=HEADERS, timeout=12)
        if resp.status_code != 200:
            return results

        soup = BeautifulSoup(resp.text, "lxml")
        for a in soup.find_all("a", href=True):
            href = a["href"]
            match = LINKEDIN_URL_RE.search(href)
            if match:
                li_url = "https://www." + match.group(0)
                heading = a.get_text(strip=True)
                parts   = re.split(r"\s*[-–|]\s*", heading)
                results.append({
                    "name":         parts[0].strip() if parts else "",
                    "title":        parts[1].strip() if len(parts) > 1 else "",
                    "linkedin_url": li_url,
                    "snippet":      ""
                })
                if len(results) >= 2:
                    break
    except Exception:
        pass

    return results


def guess_email_patterns(name: str, domain: str) -> list[str]:
    """
    Generate common email patterns from a name + domain.
    e.g. John Smith → john.smith@company.com, jsmith@company.com, etc.
    """
    if not name or not domain:
        return []

    parts = name.lower().strip().split()
    if len(parts) < 2:
        return [f"{parts[0]}@{domain}"] if parts else []

    first, last = parts[0], parts[-1]
    # Remove non-alpha
    first = re.sub(r"[^a-z]", "", first)
    last  = re.sub(r"[^a-z]", "", last)

    if not first or not last:
        return []

    patterns = [
        f"{first}.{last}@{domain}",
        f"{first[0]}{last}@{domain}",
        f"{first}@{domain}",
        f"{first}_{last}@{domain}",
        f"{last}@{domain}",
        f"{first[0]}.{last}@{domain}",
    ]
    return patterns
