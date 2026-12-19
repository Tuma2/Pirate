"""
scraper.py - Downloads web pages and pulls data out of them.

Uses two libraries:
  - requests:       downloads the page (like a browser would)
  - BeautifulSoup:  reads the HTML so we can find titles, links, etc.

Every scraped item is turned into the same simple shape:

    {"type": "link", "text": "About us", "url": "https://example.com/about"}

Using one shape for everything makes printing and saving (JSON/CSV) easy.
"""

import csv
import json
import os
import re
from datetime import datetime
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from banner import BOLD, CYAN, RESET, YELLOW

# Pretend to be a normal web browser. Some sites block requests that
# don't send a User-Agent, or that send Python's default one.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}

# Give up on a website if it takes longer than this many seconds.
TIMEOUT = 10

# Results are saved in a "results" folder next to this file.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(BASE_DIR, "results")

# When printing, show at most this many items per section so a huge page
# doesn't flood the terminal. Saved files always contain everything.
MAX_PRINT = 50


class ScrapeError(Exception):
    """Raised when a page can't be downloaded. The message is friendly
    enough to show straight to the user."""


def is_valid_url(url):
    """Check that a URL starts with http:// or https:// and has a domain."""
    if not url.lower().startswith(("http://", "https://")):
        return False
    return bool(urlparse(url).netloc)


def check_robots(url):
    """Check the site's robots.txt to see if we're allowed to scrape url.

    Returns:
        True  - allowed (or the site has no robots.txt)
        False - robots.txt says this page should not be scraped
        None  - robots.txt couldn't be checked (e.g. site unreachable)
    """
    parts = urlparse(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        response = requests.get(robots_url, headers=HEADERS, timeout=TIMEOUT)
    except requests.RequestException:
        return None

    # No robots.txt (404 etc.) means there are no rules, so it's allowed.
    if response.status_code >= 400:
        return True

    parser = RobotFileParser()
    parser.parse(response.text.splitlines())
    return parser.can_fetch(HEADERS["User-Agent"], url)


def fetch_page(url):
    """Download url and return it as a BeautifulSoup object.

    Any network problem is turned into a ScrapeError with a clear message,
    so the caller can show a red [-] line instead of crashing.
    """
    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        # raise_for_status() raises an HTTPError for 404, 500 and so on.
        response.raise_for_status()
    except requests.exceptions.Timeout:
        raise ScrapeError(f"Timed out after {TIMEOUT} seconds.")
    except requests.exceptions.ConnectionError:
        raise ScrapeError("Could not connect. Check your internet connection and the URL.")
    except requests.exceptions.HTTPError as e:
        code = e.response.status_code
        reason = e.response.reason or ""
        if code == 404:
            raise ScrapeError("404 Not Found: that page doesn't exist.")
        raise ScrapeError(f"The server answered with an error: {code} {reason}".strip())
    except requests.exceptions.InvalidURL:
        raise ScrapeError("That URL is not valid.")
    except requests.RequestException as e:
        raise ScrapeError(f"Request failed: {e}")

    # Give BeautifulSoup the raw bytes: it reads the page's own <meta charset>
    # and decodes accents and curly quotes correctly.
    return BeautifulSoup(response.content, "html.parser")


def clean(text):
    """Squash runs of spaces/newlines into single spaces and trim the ends."""
    return re.sub(r"\s+", " ", text or "").strip()


# ---------- one function per scrape option ----------

def scrape_title(soup, base_url):
    title = clean(soup.title.get_text()) if soup.title else ""
    return [{"type": "title", "text": title, "url": ""}] if title else []


def scrape_links(soup, base_url):
    items = []
    for a in soup.find_all("a", href=True):
        # urljoin turns relative links like "/about" into full URLs.
        items.append({
            "type": "link",
            "text": clean(a.get_text()),
            "url": urljoin(base_url, a["href"]),
        })
    return items


def scrape_headings(soup, base_url):
    items = []
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        text = clean(tag.get_text())
        if text:
            items.append({"type": f"heading ({tag.name})", "text": text, "url": ""})
    return items


def scrape_images(soup, base_url):
    items = []
    for img in soup.find_all("img"):
        # Many sites lazy-load images and keep the real address in data-src.
        src = img.get("src") or img.get("data-src")
        if src:
            items.append({
                "type": "image",
                "text": clean(img.get("alt", "")),
                "url": urljoin(base_url, src),
            })
    return items


def scrape_text(soup, base_url):
    # Work on a copy so removing tags doesn't affect the other options.
    copy = BeautifulSoup(str(soup), "html.parser")
    # Scripts and styles contain code, not readable text, so drop them.
    for tag in copy(["script", "style", "noscript"]):
        tag.decompose()
    items = []
    for line in copy.get_text(separator="\n").splitlines():
        line = clean(line)
        if line:
            items.append({"type": "text", "text": line, "url": ""})
    return items


def scrape_css(soup, base_url, selector):
    items = []
    for element in soup.select(selector):
        # If the element has a link or image address, keep that too.
        link = element.get("href") or element.get("src") or ""
        items.append({
            "type": f"css ({selector})",
            "text": clean(element.get_text()),
            "url": urljoin(base_url, link) if link else "",
        })
    return items


# Map each option name to the function that handles it.
SCRAPERS = {
    "title": scrape_title,
    "links": scrape_links,
    "headings": scrape_headings,
    "images": scrape_images,
    "text": scrape_text,
}


def run_payload(payload):
    """Download the payload's page and scrape everything it asks for.

    Returns a dictionary like {"links": [...], "title": [...]}.
    Raises ScrapeError if the page can't be downloaded, or if the custom
    CSS selector is invalid.
    """
    url = payload["url"]
    soup = fetch_page(url)

    results = {}
    for option in payload["options"]:
        if option == "css":
            try:
                results["css"] = scrape_css(soup, url, payload["selector"])
            except Exception as e:  # soupsieve raises its own error type
                # Keep only the first line of the error; the rest is a diagram.
                reason = str(e).splitlines()[0]
                raise ScrapeError(f"Invalid CSS selector '{payload['selector']}': {reason}")
        elif option in SCRAPERS:
            results[option] = SCRAPERS[option](soup, url)
    return results


def count_items(results):
    """Total number of items across all sections."""
    return sum(len(items) for items in results.values())


def print_results(results, labels):
    """Print the results neatly, one section per scrape option.

    labels maps option names to friendly names, e.g. "links" -> "All links".
    """
    for option, items in results.items():
        title = labels.get(option, option)
        print()
        print(f"{BOLD}{CYAN}{title}{RESET} ({len(items)} found)")
        print(f"{CYAN}{'=' * (len(title) + 12)}{RESET}")

        if not items:
            print("  (nothing found)")
            continue

        for number, item in enumerate(items[:MAX_PRINT], start=1):
            text = item["text"] or "(no text)"
            # Show the heading level, e.g. [h2], so the structure is visible.
            if item["type"].startswith("heading"):
                text = f"[{item['type'][9:-1]}] {text}"
            # Cut very long lines so the table stays readable.
            if len(text) > 100:
                text = text[:97] + "..."
            print(f"  {number:>3}. {text}")
            if item["url"]:
                print(f"       {YELLOW}{item['url']}{RESET}")

        hidden = len(items) - MAX_PRINT
        if hidden > 0:
            print(f"  ... and {hidden} more (save the results to see them all)")
    print()


def save_results(results, payload_name, file_format):
    """Save results to results/<payload>_<date-time>.<json|csv>.

    Returns the path of the saved file.
    """
    os.makedirs(RESULTS_DIR, exist_ok=True)

    # Keep only safe characters in the filename (no spaces, slashes, etc.).
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", payload_name).strip("_") or "payload"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(RESULTS_DIR, f"{safe_name}_{stamp}.{file_format}")

    if file_format == "json":
        with open(path, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=4, ensure_ascii=False)
    else:
        # CSV: one row per item. "utf-8-sig" makes Excel read accents properly.
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=["type", "text", "url"])
            writer.writeheader()
            for items in results.values():
                writer.writerows(items)
    return path
