"""
scraper.py - Downloads web pages and pulls data out of them.

Uses two libraries:
  - requests:       downloads the page (like a browser would)
  - BeautifulSoup:  reads the HTML so we can find titles, links, etc.

If a payload has a "click" step (click a button after waiting a few
seconds), the page is opened in a real browser with Selenium instead,
because requests can only download HTML - it can't click anything.

Every scraped item is turned into the same simple shape:

    {"type": "link", "text": "About us", "url": "https://example.com/about"}

Using one shape for everything makes printing and saving (JSON/CSV) easy.
"""

import csv
import json
import os
import re
import time
from datetime import datetime
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from banner import BLUE, BOLD, CYAN, RESET, YELLOW, good, warning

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


# Browser settings (only used by payloads with a click step).
BROWSER_PAGE_TIMEOUT = 30   # seconds to wait for the page to load
BUTTON_FIND_TIMEOUT = 10    # seconds to look for the button after waiting
AFTER_CLICK_WAIT = 3        # seconds to let the page update after the click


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


def start_browser(show_browser):
    """Start Chrome, or Edge if Chrome isn't available, and return it.

    Selenium downloads the matching "driver" program automatically the
    first time, so all you need is Chrome or Edge installed.
    """
    # Imported here so Maphinga still runs without Selenium installed,
    # as long as you don't use a click step.
    try:
        from selenium import webdriver
        from selenium.common.exceptions import WebDriverException
    except ImportError:
        raise ScrapeError("Selenium is not installed. Run: pip install -r requirements.txt")

    browsers = [
        ("Chrome", webdriver.ChromeOptions, webdriver.Chrome),
        ("Edge", webdriver.EdgeOptions, webdriver.Edge),
    ]
    for name, make_options, make_driver in browsers:
        options = make_options()
        if not show_browser:
            options.add_argument("--headless=new")   # run without a window
        options.add_argument(f"--user-agent={HEADERS['User-Agent']}")
        options.add_argument("--log-level=3")         # keep the terminal quiet
        options.add_experimental_option("excludeSwitches", ["enable-logging"])
        try:
            return make_driver(options=options)
        except WebDriverException:
            continue  # this browser didn't start; try the next one
    raise ScrapeError("Could not start Chrome or Edge. Make sure one of them is installed.")


def countdown(seconds):
    """Show a live countdown on one line, e.g. "[*] Clicking in 12s"."""
    for remaining in range(int(seconds), 0, -1):
        print(f"\r{BLUE}[*]{RESET} Clicking the button in {remaining:>3}s ", end="", flush=True)
        time.sleep(1)
    time.sleep(seconds - int(seconds))  # any leftover fraction, e.g. 0.5s
    print("\r" + " " * 45 + "\r", end="")  # wipe the countdown line


def fetch_page_with_browser(url, click):
    """Open url in a real browser, wait, click a button, then return the
    page as a BeautifulSoup object.

    click is the payload's click step, e.g.
        {"xpath": "/html/body/div[2]/div[2]/button", "wait": 12, "show_browser": False}

    If the button can't be found or clicked we show a warning and still
    scrape the page as it is, rather than giving up.
    """
    from selenium.common.exceptions import (
        ElementClickInterceptedException,
        TimeoutException,
        WebDriverException,
    )
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait

    driver = start_browser(click.get("show_browser", False))
    try:
        driver.set_page_load_timeout(BROWSER_PAGE_TIMEOUT)
        driver.get(url)  # waits until the page has loaded

        # If the site can't be reached, the browser shows its own error page
        # (the "This site can't be reached" one) instead of raising an error.
        # That page has an element with the id "main-frame-error".
        if driver.find_elements(By.ID, "main-frame-error"):
            raise ScrapeError("Could not connect. Check your internet connection and the URL.")

        # 1. Wait the chosen number of seconds after landing on the page.
        countdown(click.get("wait", 0))

        # 2. Find the button by its XPath and click it.
        xpath = click["xpath"]
        try:
            button = WebDriverWait(driver, BUTTON_FIND_TIMEOUT).until(
                EC.element_to_be_clickable((By.XPATH, xpath))
            )
            try:
                button.click()
            except ElementClickInterceptedException:
                # Something (like a popup) is covering the button, so we
                # click it with JavaScript instead, which ignores overlays.
                driver.execute_script("arguments[0].click();", button)
            good(f"Clicked the button at {xpath}")
            # 3. Give the page a moment to react to the click.
            time.sleep(AFTER_CLICK_WAIT)
        except TimeoutException:
            warning(f"No clickable button found at {xpath}. Scraping the page as it is.")

        html = driver.page_source
    except TimeoutException:
        raise ScrapeError(f"The page took longer than {BROWSER_PAGE_TIMEOUT} seconds to load.")
    except WebDriverException as e:
        # Browser errors can be very long; the first line is enough.
        message = (e.msg or str(e)).splitlines()[0]
        if "ERR_NAME_NOT_RESOLVED" in message or "ERR_INTERNET_DISCONNECTED" in message:
            raise ScrapeError("Could not connect. Check your internet connection and the URL.")
        raise ScrapeError(f"Browser error: {message}")
    finally:
        driver.quit()  # always close the browser, even after an error

    return BeautifulSoup(html, "html.parser")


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
    # Payloads with a click step need a real browser; the rest use requests.
    if payload.get("click"):
        soup = fetch_page_with_browser(url, payload["click"])
    else:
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
