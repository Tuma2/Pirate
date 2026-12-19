"""
scraper.py - Downloads web pages and pulls data out of them.

Uses three libraries:
  - requests:       downloads pages and files (like a browser would)
  - BeautifulSoup:  reads the HTML so we can find titles, links, etc.
  - Selenium:       drives a real (headless) Chrome/Edge, only when a page
                    needs clicking or JavaScript - requests can't do that

Every scraped item is turned into the same simple shape:

    {"type": "link", "text": "About us", "url": "https://example.com/about"}

Using one shape for everything makes printing and saving (JSON/CSV) easy.

Sections in this file, top to bottom:
  1. Settings and downloading pages with requests
  2. Browser helpers (Selenium): start, click, search inside iframes
  3. One function per scrape option (title, links, headings, ...)
  4. Video: find a video's address (with and without a browser)
  5. run_payload() - runs every option of a payload
  6. Printing results, downloading videos, saving JSON/CSV
"""

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from banner import BLUE, BOLD, CYAN, RESET, YELLOW, error, good, info, warning

# ====================================================================
# 1. Settings and downloading pages with requests
# ====================================================================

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


def make_session():
    """Create a requests "session": it sends our browser-like User-Agent on
    every request and remembers cookies between requests, like a browser."""
    session = requests.Session()
    session.headers.update(HEADERS)
    return session


def get(session, url, referer=None, stream=False):
    """Download url with the session and return the response.

    referer tells the site which page we came from. Embedded video players
    often refuse requests that don't say they came from the parent page.

    Any network problem is turned into a ScrapeError with a clear message,
    so the caller can show a red [-] line instead of crashing.

    stream=True starts the download without reading it all into memory
    (used for big files like videos).
    """
    extra_headers = {"Referer": referer} if referer else {}
    try:
        response = session.get(url, headers=extra_headers, timeout=TIMEOUT, stream=stream)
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
    return response


def fetch_page(url):
    """Download url and return it as a BeautifulSoup object."""
    response = get(make_session(), url)
    # Give BeautifulSoup the raw bytes: it reads the page's own <meta charset>
    # and decodes accents and curly quotes correctly.
    return BeautifulSoup(response.content, "html.parser")


# ====================================================================
# 2. Browser helpers (Selenium)
#    Selenium is imported inside each function, so Maphinga still runs
#    without it as long as no browser feature is used.
# ====================================================================

def start_browser(show_browser):
    """Start Chrome, or Edge if Chrome isn't available, and return it.

    Selenium downloads the matching "driver" program automatically the
    first time (and, on Linux, Chrome itself if it's missing), so this
    also works on a server.

    "Headless" means the browser runs with no window at all, so it needs
    no screen or desktop: that's how it runs on a server without a GUI.
    """
    # Imported here so Maphinga still runs without Selenium installed,
    # as long as you don't use a browser feature.
    try:
        from selenium import webdriver
        from selenium.common.exceptions import WebDriverException
    except ImportError:
        raise ScrapeError("Selenium is not installed. Run: pip install -r requirements.txt")

    # Try Chrome first, then Edge (always present on Windows 10/11).
    browsers = [
        ("Chrome", webdriver.ChromeOptions, webdriver.Chrome),
        ("Edge", webdriver.EdgeOptions, webdriver.Edge),
    ]
    for name, make_options, make_driver in browsers:
        options = make_options()
        if not show_browser:
            options.add_argument("--headless=new")        # run without a window
            options.add_argument("--window-size=1920,1080")  # act like a normal screen
        if sys.platform.startswith("linux"):
            # Needed on most Linux servers and in Docker: Chrome's sandbox
            # can't start as root, and /dev/shm is often too small.
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
        # Same User-Agent as requests, so the site sees one consistent visitor.
        options.add_argument(f"--user-agent={HEADERS['User-Agent']}")
        options.add_argument("--mute-audio")
        # Let videos load without a real person pressing play first.
        options.add_argument("--autoplay-policy=no-user-gesture-required")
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


def run_in_browser(url, show_browser, task):
    """Open url in a browser, run task(driver) on it, and return task's
    result. Takes care of starting/closing the browser and turning browser
    errors into friendly ScrapeErrors.

    task is a small function that receives the open browser ("driver") and
    does the actual work, e.g. clicking and reading the page.
    """
    from selenium.common.exceptions import TimeoutException, WebDriverException
    from selenium.webdriver.common.by import By

    driver = start_browser(show_browser)
    try:
        driver.set_page_load_timeout(BROWSER_PAGE_TIMEOUT)
        driver.get(url)  # waits until the page has loaded

        # If the site can't be reached, the browser shows its own error page
        # (the "This site can't be reached" one) instead of raising an error.
        # That page has an element with the id "main-frame-error".
        if driver.find_elements(By.ID, "main-frame-error"):
            raise ScrapeError("Could not connect. Check your internet connection and the URL.")

        return task(driver)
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


# How many iframes-inside-iframes the browser searches. Video players are
# often embedded in an iframe, sometimes inside another iframe.
BROWSER_FRAME_DEPTH = 3


def locate_in_frames(driver, by, value, depth=0):
    """Find the first element matching (by, value) on the page OR inside
    any of its iframes, nested ones included.

    Why: an XPath copied from Chrome's DevTools counts from the start of
    the document the element lives in. If that's an embedded player
    (an iframe), the XPath doesn't exist on the main page at all.

    If found, the element is returned and the driver is left "inside" the
    iframe that contains it (Selenium can only use an element from inside
    its own frame). If not found, returns None and the driver is back where
    it started. Call driver.switch_to.default_content() when finished.
    """
    from selenium.common.exceptions import WebDriverException
    from selenium.webdriver.common.by import By

    # Look on the current page first.
    matches = driver.find_elements(by, value)
    if matches:
        return matches[0]
    if depth >= BROWSER_FRAME_DEPTH:
        return None
    # Not here: step into each iframe and search it the same way
    # (this function calls itself, which handles iframes inside iframes).
    # MAX_IFRAMES is defined further down, in the video section.
    for frame in driver.find_elements(By.TAG_NAME, "iframe")[:MAX_IFRAMES]:
        try:
            driver.switch_to.frame(frame)
        except WebDriverException:
            continue  # the iframe vanished or can't be entered
        element = locate_in_frames(driver, by, value, depth + 1)
        if element is not None:
            return element  # found: stay inside this iframe
        driver.switch_to.parent_frame()  # not in this iframe: step back out
    return None


def element_xpath(xpath):
    """Turn an XPath that ends on an attribute into one that ends on the
    element, e.g.  .../td[2]/a/@href  ->  .../td[2]/a

    Selenium can only find elements. An XPath ending in /@href points at
    the href *attribute*, and Chrome rejects it with "invalid selector".
    """
    return re.sub(r"/@[\w:.-]+\s*$", "", xpath.strip())


def wait_for_page(driver, timeout=BROWSER_PAGE_TIMEOUT):
    """Wait until the current page has finished loading."""
    from selenium.common.exceptions import TimeoutException
    from selenium.webdriver.support.ui import WebDriverWait
    try:
        WebDriverWait(driver, timeout).until(
            lambda d: d.execute_script("return document.readyState") == "complete")
    except TimeoutException:
        warning("The page after the click is still loading; using it as it is.")


def wait_and_click(driver, xpath, wait, follow_href=False):
    """Wait `wait` seconds, then click the element at xpath (on the page or
    inside an iframe). Works for buttons and for links (<a href>).

    An XPath ending in /@href (as Chrome's "Copy XPath" gives when the
    attribute is selected) is accepted: the link element is used instead.

    follow_href=True opens the link's address directly instead of clicking.
    Use it when the click opens a popup, a new tab, or only changes an
    iframe - opening the href always lands the whole browser on the page.

    After a click that opens a new tab, the browser switches to that tab,
    so the page that's read afterwards is the one the link opened.

    Returns True if clicked. If the element isn't there we warn and return
    False, so the caller can carry on with the page as it is.
    """
    from selenium.common.exceptions import (InvalidSelectorException,
                                            TimeoutException, WebDriverException)
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    xpath = element_xpath(xpath)
    countdown(wait)

    # Keep looking for the element for up to BUTTON_FIND_TIMEOUT seconds,
    # in case the page adds it a little late.
    button = None
    deadline = time.time() + BUTTON_FIND_TIMEOUT
    while time.time() < deadline:
        driver.switch_to.default_content()
        try:
            button = locate_in_frames(driver, By.XPATH, xpath)
        except InvalidSelectorException:
            driver.switch_to.default_content()
            raise ScrapeError(f"'{xpath}' is not a valid XPath for an element.")
        if button is not None:
            break
        time.sleep(0.5)
    if button is None:
        driver.switch_to.default_content()
        warning(f"Nothing found at {xpath} (page or iframes). Carrying on with the page as it is.")
        return False

    # The browser's .href is already a full address, even if the HTML has
    # a relative one like "view.php?id=7".
    href = button.get_attribute("href") or ""
    if follow_href and href.lower().startswith(("http://", "https://")):
        driver.switch_to.default_content()
        driver.get(href)  # waits for the page to load
        good(f"Opened the link at {xpath}: {href}")
        return True
    if follow_href:
        warning("That element has no usable href; clicking it instead.")

    old_tabs = set(driver.window_handles)
    old_url = driver.current_url
    try:
        button.click()
    except WebDriverException:
        # Something (like a popup) is covering the element, or it isn't
        # "visible" yet: click it with JavaScript, which ignores that.
        driver.execute_script("arguments[0].click();", button)
    driver.switch_to.default_content()  # back to the main page
    good(f"Clicked the element at {xpath}")

    # Wait (up to AFTER_CLICK_WAIT seconds) for the click to do something:
    # open a new tab or move to a new address.
    try:
        WebDriverWait(driver, AFTER_CLICK_WAIT).until(
            lambda d: len(d.window_handles) > len(old_tabs) or d.current_url != old_url)
    except TimeoutException:
        pass  # same page (e.g. a button that only changes the page): fine
    new_tabs = [tab for tab in driver.window_handles if tab not in old_tabs]
    if new_tabs:
        driver.switch_to.window(new_tabs[-1])
        info("The click opened a new tab; reading that tab.")
    wait_for_page(driver)
    return True


def fetch_page_with_browser(url, click):
    """Open url in a real browser, wait, click a button or link, then
    return (page as a BeautifulSoup object, address of that page).

    The address matters: if the click moved to another page, relative
    links on it must be completed with the new address, not the old one.

    click is the payload's click step, e.g.
        {"xpath": "/html/body/div[2]/div[2]/button", "wait": 12, "show_browser": False}
        {"xpath": '//*[@id="content"]/.../td[2]/a/@href', "wait": 0, "follow_href": True}
    """
    def task(driver):
        wait_and_click(driver, click["xpath"], click.get("wait", 0),
                       follow_href=click.get("follow_href", False))
        # The HTML and address as they are after the click.
        return driver.page_source, driver.current_url

    html, final_url = run_in_browser(url, click.get("show_browser", False), task)
    return BeautifulSoup(html, "html.parser"), final_url


def clean(text):
    """Squash runs of spaces/newlines into single spaces and trim the ends."""
    return re.sub(r"\s+", " ", text or "").strip()


# ====================================================================
# 3. One function per scrape option
#    Each takes the page (soup) and its URL, and returns a list of items.
#    base_url turns relative addresses like "/about" into full ones.
# ====================================================================

def scrape_title(soup, base_url):
    """The text inside the page's <title> tag."""
    title = clean(soup.title.get_text()) if soup.title else ""
    return [{"type": "title", "text": title, "url": ""}] if title else []


def scrape_links(soup, base_url):
    """Every <a href="..."> link: its text and full address."""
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
    """Every heading, h1 to h6, in page order."""
    items = []
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        text = clean(tag.get_text())
        if text:
            items.append({"type": f"heading ({tag.name})", "text": text, "url": ""})
    return items


def scrape_images(soup, base_url):
    """Every <img>: its alt text and full image address."""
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
    """All the readable text on the page, one item per line."""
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
    """Every element matching the user's CSS selector, e.g. "div.price"."""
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


# ====================================================================
# 4. Video: find a video's address
#    grab_video()  - the main way: headless browser, wait, click, read
#    find_videos() - the backup: no browser, just the page's HTML
# ====================================================================

# Matches full video URLs written anywhere in a page, e.g. inside a video
# player's settings: https://cdn.example.com/files/movie.mp4?token=abc
MEDIA_URL_RE = re.compile(
    r"https?://[^\s\"'<>()\\]+?\.(?:mp4|m3u8|webm|mkv|mpd)(?:\?[^\s\"'<>\\]*)?",
    re.IGNORECASE,
)

# ---- The video option's fixed settings (edit these to change them) ----
VIDEO_WAIT = 12                                            # seconds after landing
VIDEO_BUTTON_XPATH = "/html/body/div[2]/div[2]/button"     # button to click
VIDEO_XPATH = "/html/body/div[1]/div[2]/div/div/div[1]/div/video"  # the video
VIDEO_FIND_TIMEOUT = 15  # seconds to wait for the video element to appear
VIDEO_SRC_TIMEOUT = 10   # seconds to wait for the video to get its address

# JavaScript run inside the browser to read a video's address, like the
# browser itself sees it (currentSrc is the file actually being played).
VIDEO_SRC_JS = """
const el = arguments[0];
return el.currentSrc || el.src ||
       (el.querySelector('source') && el.querySelector('source').src) || '';
"""

# JavaScript that lists every video on the current page, plus every file
# the page has downloaded so far (to spot .m3u8/.mp4 streams).
COLLECT_MEDIA_JS = """
const videos = [];
document.querySelectorAll('video').forEach(v => {
    videos.push(v.currentSrc || v.src || '');
    v.querySelectorAll('source').forEach(s => videos.push(s.src));
});
const files = performance.getEntriesByType('resource').map(e => e.name);
return {videos: videos.filter(Boolean), files: files};
"""

MAX_IFRAMES = 5      # how many iframes to look inside on each page
MAX_IFRAME_DEPTH = 2  # find_videos (no browser): iframes-inside-iframes to follow


def resolve_xpath(soup, xpath):
    """Find the element at a simple absolute XPath, like the ones Chrome's
    "Copy full XPath" gives: /html/body/div[1]/div[2]/video

    Each step "tag[n]" means "the n-th child with that tag name" (counting
    from 1), and "tag" alone means the first one. Returns the element, or
    None if any step doesn't exist in the HTML.
    """
    element = soup
    for step in xpath.strip().strip("/").split("/"):
        match = re.fullmatch(r"([a-zA-Z][\w-]*)(?:\[(\d+)\])?", step)
        if not match:
            return None  # not a simple step (e.g. uses @id) - can't follow it
        tag, number = match.group(1).lower(), int(match.group(2) or 1)
        children = element.find_all(tag, recursive=False)
        if number > len(children):
            return None
        element = children[number - 1]
    return element


def media_url(element):
    """Get the address a media element points to, like a browser's
    video.currentSrc: its src, then data-src, then its first <source>."""
    src = element.get("src") or element.get("data-src")
    if not src:
        source = element.find("source", src=True)
        src = source["src"] if source else ""
    return src.strip()


def human_size(num_bytes):
    """Turn a number of bytes into something readable, e.g. 245.3 MB."""
    # Divide by 1024 until the number is small enough for the unit.
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024 or unit == "GB":
            return f"{num_bytes:.0f} {unit}" if unit == "B" else f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024


def describe_video(session, video_url, referer):
    """Ask the server what the video is (type and size) without downloading
    it, and return a short description for the results."""
    details = []
    headers = {"Referer": referer}
    try:
        # HEAD asks for just the headers, not the file itself.
        response = session.head(video_url, headers=headers, timeout=TIMEOUT,
                                allow_redirects=True)
        if response.status_code >= 400:
            # Some servers don't allow HEAD, so ask for only the first byte.
            response = session.get(video_url, headers={**headers, "Range": "bytes=0-0"},
                                   timeout=TIMEOUT, stream=True)
            response.close()
        if response.status_code >= 400:
            details.append(f"server answered {response.status_code}")
        else:
            content_type = response.headers.get("Content-Type", "").split(";")[0]
            if content_type:
                details.append(content_type)
            # "Content-Range: bytes 0-0/12345" holds the full size of a
            # 1-byte request; otherwise Content-Length is the size.
            total = response.headers.get("Content-Range", "").rpartition("/")[2]
            size = total if total.isdigit() else response.headers.get("Content-Length", "")
            if size.isdigit() and int(size) > 1:
                details.append(human_size(int(size)))
    except requests.RequestException:
        details.append("couldn't check type/size")
    details.append(f"found on {referer}")
    return " · ".join(details)


def find_videos(url, xpath=None):
    """Find video URLs on a page, using only requests + BeautifulSoup.

    Looks in this order:
      1. the element at xpath (following it if it's an <iframe>)
      2. any <video> / <source> tags on the page
      3. video URLs written inside the page's scripts (player settings)
      4. the same inside iframes (embedded players), up to 2 levels deep

    Without a browser, JavaScript never runs: a video that the page's
    JavaScript creates or fetches later can't be found this way.

    Returns a list of result items: {"type": "video", "text": ..., "url": ...}
    """
    session = make_session()
    found = {}  # video URL -> the page it was found on (used as Referer)
    skipped_blob = False

    def add(src, page_url):
        """Remember one video URL (made absolute), ignoring duplicates."""
        nonlocal skipped_blob
        if src.startswith("blob:"):
            # blob: URLs only exist inside the browser that made them.
            skipped_blob = True
            return
        full = urljoin(page_url, src)
        if full.startswith(("http://", "https://")) and full not in found:
            found[full] = page_url

    def search_page(page_url, soup, html, depth):
        """Steps 2-4 on one page."""
        before = len(found)
        # 2. <video> and <source> tags.
        for tag in soup.find_all(["video", "source"]):
            src = media_url(tag)
            if src:
                add(src, page_url)
        # 3. URLs inside scripts. JSON often writes "/" as "\/", so undo that.
        for match in MEDIA_URL_RE.findall(html.replace("\\/", "/")):
            add(match, page_url)
        # 4. If this page had nothing, look inside its iframes.
        if len(found) == before and depth < MAX_IFRAME_DEPTH:
            for iframe in soup.find_all("iframe")[:MAX_IFRAMES]:
                src = media_url(iframe)
                if src:
                    open_page(urljoin(page_url, src), page_url, depth + 1)

    def open_page(page_url, referer, depth):
        """Download an iframe's page (saying which page it's embedded in)
        and search it. A broken iframe is skipped, not fatal."""
        if not page_url.startswith(("http://", "https://")):
            return
        try:
            response = get(session, page_url, referer=referer)
        except ScrapeError as e:
            warning(f"Skipped iframe {page_url}: {e}")
            return
        soup = BeautifulSoup(response.content, "html.parser")
        search_page(page_url, soup, response.text, depth)

    # Download the main page. Errors here stop the whole run.
    response = get(session, url)
    soup = BeautifulSoup(response.content, "html.parser")

    # 1. The element at the XPath, if one was given.
    if xpath:
        element = resolve_xpath(soup, xpath)
        if element is None:
            warning("XPath not found in the page's HTML (it may be built by JavaScript); "
                    "searching the page instead.")
        else:
            src = media_url(element)
            if element.name == "iframe" and src:
                open_page(urljoin(url, src), url, 1)
            elif src:
                add(src, url)
            else:
                warning(f"The <{element.name}> at that XPath has no video address in the HTML; "
                        "searching the page instead.")

    # Steps 2-4, if the XPath didn't give us anything.
    if not found:
        search_page(url, soup, response.text, 0)

    if skipped_blob:
        warning("Skipped a blob: video URL: those only work inside the browser that made them.")
    if not found:
        error("No video URL found on the page.")

    return video_items(session, found)


# The session (user agent + cookies) used to find the last videos. The
# download reuses it, because video links often only work for the same
# "visitor" that found them.
LAST_VIDEO_SESSION = None


def video_items(session, found):
    """Turn {video URL: page it was found on} into result items, and keep
    the session so download_video can act like the same visitor."""
    global LAST_VIDEO_SESSION
    LAST_VIDEO_SESSION = session
    return [
        {
            "type": "video",
            "text": describe_video(session, video, page),
            "url": video,
            "referer": page,  # send this as Referer when downloading
        }
        for video, page in found.items()
    ]


def grab_video(url):
    """The video option: open url in a headless browser, wait VIDEO_WAIT
    seconds, click VIDEO_BUTTON_XPATH, then read the video at VIDEO_XPATH.

    If the video isn't at that XPath, it looks at every <video> on the
    page and inside its iframes, and at the files the page downloaded
    (players that stream .m3u8 show up there). If the browser finds
    nothing, it falls back to the no-browser search (find_videos).

    Returns a list of result items: {"type": "video", "text": ..., "url": ...}
    """
    from selenium.webdriver.common.by import By

    found = {}  # video URL -> page it was found on (used as Referer)
    browser_info = {}
    skipped_blob = False

    def add(src, page_url):
        """Remember one video URL (made absolute), ignoring duplicates."""
        nonlocal skipped_blob
        if src.startswith("blob:"):
            # A blob: address only exists inside this browser (the player
            # builds the video from a stream). The stream's real address
            # usually shows up in the downloaded files instead.
            skipped_blob = True
            return
        full = urljoin(page_url, src)
        if full.startswith(("http://", "https://")) and full not in found:
            found[full] = page_url

    def collect_here(driver, page_url):
        """Add the videos and streamed media files of the current page."""
        media = driver.execute_script(COLLECT_MEDIA_JS)
        for src in media["videos"]:
            add(src, page_url)
        for file_url in media["files"]:
            if MEDIA_URL_RE.fullmatch(file_url):
                add(file_url, page_url)

    def collect_all(driver, page_url, depth):
        """collect_here on this page, then on each iframe inside it."""
        from selenium.common.exceptions import WebDriverException
        collect_here(driver, page_url)
        if depth >= BROWSER_FRAME_DEPTH:
            return
        for frame in driver.find_elements(By.TAG_NAME, "iframe")[:MAX_IFRAMES]:
            frame_url = urljoin(page_url, frame.get_attribute("src") or "")
            try:
                driver.switch_to.frame(frame)
            except WebDriverException:
                continue
            collect_all(driver, frame_url, depth + 1)
            driver.switch_to.parent_frame()

    def task(driver):
        """Runs inside the open browser: wait, click, then find the video."""
        wait_and_click(driver, VIDEO_BUTTON_XPATH, VIDEO_WAIT)

        # 1. The video: at the fixed XPath, else a video.js player
        #    (class "vjs-tech"), else any <video>. Each is looked for on the
        #    page and inside iframes. Keep trying for VIDEO_FIND_TIMEOUT
        #    seconds, because players often add the video a bit later.
        lookups = [
            (By.XPATH, VIDEO_XPATH),
            (By.CSS_SELECTOR, "video.vjs-tech"),
            (By.TAG_NAME, "video"),
        ]
        deadline = time.time() + VIDEO_FIND_TIMEOUT
        video = None
        while video is None and time.time() < deadline:
            # Try each way in order; after this loop, `value` says which
            # one found the video (used in the warning below).
            for by, value in lookups:
                driver.switch_to.default_content()
                video = locate_in_frames(driver, by, value)
                if video is not None:
                    break
            if video is None:
                time.sleep(0.5)

        if video is None:
            warning(f"No <video> found at {VIDEO_XPATH} or anywhere on the page.")
        else:
            if value != VIDEO_XPATH:
                warning(f"No video at {VIDEO_XPATH}; using the <video> found by '{value}'.")
            # The page the video lives in (the iframe, if it's in one) is
            # the Referer its server expects.
            frame_url = driver.execute_script("return location.href")
            # A video often gets its address a moment after it appears.
            src = ""
            src_deadline = time.time() + VIDEO_SRC_TIMEOUT
            while not src and time.time() < src_deadline:
                src = driver.execute_script(VIDEO_SRC_JS, video)
                if not src:
                    time.sleep(0.5)
            if src:
                add(src, frame_url)
                # Cookies of the player's own site, for checking the video.
                browser_info["frame_cookies"] = driver.get_cookies()
            else:
                warning("The <video> has no address yet.")
        driver.switch_to.default_content()

        # 2. Still nothing: streamed .mp4/.m3u8 files the page downloaded,
        #    on the page and in its iframes.
        if not found:
            collect_all(driver, driver.current_url, 0)

        # Keep what's needed to check the video's type and size afterwards
        # with requests: the same cookies and user agent as the browser.
        browser_info["cookies"] = driver.get_cookies()
        browser_info["user_agent"] = driver.execute_script("return navigator.userAgent")

    # False = headless: no window, so this also works on a server.
    run_in_browser(url, False, task)

    if skipped_blob and not found:
        warning("The player uses a blob: address, which only works inside the browser.")
    if not found:
        info("Nothing found in the browser; trying the page's HTML instead.")
        return find_videos(url, VIDEO_XPATH)

    # Check each video's type and size with requests, acting like the
    # browser did (same user agent and cookies).
    session = make_session()
    session.headers["User-Agent"] = browser_info.get("user_agent") or HEADERS["User-Agent"]
    for cookie in browser_info.get("cookies", []) + browser_info.get("frame_cookies", []):
        session.cookies.set(cookie["name"], cookie["value"], domain=cookie.get("domain"))
    return video_items(session, found)


# The "next episode" link on a video page. After a video from a page is
# downloaded, Maphinga clicks this link and downloads the video on the
# page it leads to, and so on. Set it to None to turn this off.
NEXT_EPISODE_XPATH = ('//*[@id="content"]/table/tbody/tr/td[1]/table/tbody/tr/td'
                      '/table[2]/tbody/tr[2]/td[2]/a/@href')


def next_episode_url(url):
    """Open url in a headless browser, click the next-episode link and
    return the address of the page it leads to.

    Returns None if there's no such link (e.g. the last episode), or if
    clicking it doesn't lead to a different page.
    """
    if not NEXT_EPISODE_XPATH:
        return None

    def task(driver):
        if not wait_and_click(driver, NEXT_EPISODE_XPATH, 0):
            return None
        return driver.current_url  # where the click took us

    new_url = run_in_browser(url, False, task)
    if not new_url or new_url.rstrip("/") == url.rstrip("/"):
        return None
    return new_url


# ====================================================================
# 5. Running a payload
# ====================================================================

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
    results = {}

    # The video option downloads pages itself (see find_videos), so we
    # only fetch the page here if another option needs it.
    page_options = [o for o in payload["options"] if o != "video"]
    soup = None
    page_url = url  # the address relative links are completed with
    if page_options:
        # Payloads with a click step need a real browser; the rest use requests.
        if payload.get("click"):
            soup, page_url = fetch_page_with_browser(url, payload["click"])
        else:
            soup = fetch_page(url)

    # Run each chosen option; its items go under the option's name.
    for option in payload["options"]:
        if option == "video":
            results["video"] = grab_video(url)
        elif option == "css":
            try:
                results["css"] = scrape_css(soup, page_url, payload["selector"])
            except Exception as e:  # soupsieve raises its own error type
                # Keep only the first line of the error; the rest is a diagram.
                reason = str(e).splitlines()[0]
                raise ScrapeError(f"Invalid CSS selector '{payload['selector']}': {reason}")
        elif option in SCRAPERS:
            results[option] = SCRAPERS[option](soup, page_url)
    return results


# ====================================================================
# 6. Printing results, downloading videos, saving JSON/CSV
# ====================================================================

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


# File extension to use for each kind of video the server says it sends.
VIDEO_EXTENSIONS = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/ogg": ".ogv",
    "video/x-matroska": ".mkv",
    "video/quicktime": ".mov",
}
# Content types that mean "HLS stream" (a playlist of small pieces).
HLS_TYPES = ("application/vnd.apple.mpegurl", "application/x-mpegurl", "audio/mpegurl")


def safe_filename(name):
    """Keep only safe characters for a filename (no spaces, slashes, etc.)."""
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "payload"


def next_video_path(folder, template, extension):
    """Work out the next file name in a numbered series.

    template is the user's naming convention with {n} where the number
    goes, e.g. "Show - {n}". We look at the files already in the folder
    ("Show - 01.mp4", "Show - 07.mkv", ...), take the highest number and
    add 1, so numbering carries on across runs. Numbers are padded to two
    digits (01, 02, ...) so files sort in the right order.
    """
    # Build a pattern from the template: everything matched literally,
    # except {n}, which matches any number.
    prefix, _, suffix = template.partition("{n}")
    pattern = re.compile(re.escape(prefix) + r"(\d+)" + re.escape(suffix) + r"\.\w+", re.IGNORECASE)

    highest = 0
    for filename in os.listdir(folder):
        match = pattern.fullmatch(filename)
        if match:
            highest = max(highest, int(match.group(1)))

    name = template.replace("{n}", f"{highest + 1:02d}")
    return os.path.join(folder, name + extension)


# The first bytes ("signature") of common video files. Every real video
# file starts with one of these, so we can tell a video from, say, an
# error page that was saved by mistake.
def video_format(head):
    """Name the video format from a file's first bytes, or None if they
    don't look like any video format we know."""
    if head[4:8] == b"ftyp":
        return "MP4"                       # also .mov / .m4v
    if head[4:8] in (b"moov", b"mdat", b"free", b"wide"):
        return "QuickTime"                 # older .mov files
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "WebM/MKV"
    if head.startswith(b"OggS"):
        return "Ogg"
    if head.startswith(b"FLV"):
        return "FLV"
    if head.startswith(b"RIFF") and head[8:11] == b"AVI":
        return "AVI"
    if head[:1] == b"\x47" and len(head) > 188 and head[188:189] == b"\x47":
        return "MPEG-TS"                   # stream pieces start with 0x47
    return None


def verify_download(path, expected_size=0):
    """Success check, run after a download finishes.

    Checks that the file:
      1. isn't empty,
      2. is as big as the server said it would be (when it said),
      3. starts like a real video file.
    Returns a short description, e.g. "MP4, 245.3 MB". Raises ScrapeError
    (and deletes the file) if the download is incomplete or not a video.
    """
    size = os.path.getsize(path)

    def fail(reason):
        os.remove(path)  # don't keep a broken file around
        raise ScrapeError(f"Download check failed: {reason}")

    # 1. Empty file: nothing was downloaded.
    if size == 0:
        fail("the file is empty.")
    # 2. Smaller than announced: the connection ended early.
    if expected_size and size < expected_size:
        fail(f"incomplete, got {human_size(size)} of {human_size(expected_size)}. "
             "Run the payload again.")

    # 3. Read the first bytes and compare them with known video signatures.
    with open(path, "rb") as f:
        head = f.read(512)
    kind = video_format(head)
    if kind is None:
        if head.lstrip().startswith(b"<"):
            fail("the server sent a web page, not a video. The link has "
                 "probably expired: run the payload again.")
        # Unknown, but not obviously wrong: keep it and tell the user.
        warning("Couldn't recognise the video format; the file was kept, "
                "but check that it plays.")
        return human_size(size)
    return f"{kind}, {human_size(size)}"


def download_video(item, payload_name, number=None, folder=None, template=None):
    """Download one video result.

    item is a result from the video option. If folder and template (the
    naming convention, e.g. "Show - {n}") are given, the video is saved
    there with the next number in the series. Otherwise it goes in the
    results folder, with number added to the name when a payload found
    several videos. Returns the saved path. Raises ScrapeError on failure.
    """
    # Reuse the session that found the video (same cookies and User-Agent).
    session = LAST_VIDEO_SESSION or make_session()
    url, referer = item["url"], item.get("referer")
    # Old-style name, used when the payload has no folder/template.
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = os.path.join(RESULTS_DIR, f"{safe_filename(payload_name)}_{stamp}")
    if number is not None:
        base += f"_{number}"

    def target(extension):
        """Where to save the file, now that we know its extension."""
        if folder and template:
            os.makedirs(folder, exist_ok=True)
            return next_video_path(folder, template, extension)
        os.makedirs(RESULTS_DIR, exist_ok=True)
        return base + extension

    # HLS streams (.m3u8) are playlists of many small pieces, not one file.
    if urlparse(url).path.lower().endswith(".m3u8"):
        return download_hls(url, referer, session, target(".mp4"))

    # Start the download, then check what the server is actually sending.
    response = get(session, url, referer=referer, stream=True)
    content_type = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
    if content_type in HLS_TYPES:
        response.close()
        return download_hls(url, referer, session, target(".mp4"))
    if content_type.startswith("text/"):
        response.close()
        raise ScrapeError("The server sent a web page instead of a video. "
                          "The link has probably expired: run the payload again.")

    # Pick the file extension from the type, else from the URL, else .mp4.
    extension = VIDEO_EXTENSIONS.get(content_type)
    if not extension:
        url_ext = os.path.splitext(urlparse(url).path)[1].lower()
        extension = url_ext if url_ext in VIDEO_EXTENSIONS.values() else ".mp4"
    path = target(extension)

    total = int(response.headers.get("Content-Length", 0) or 0)  # 0 = size unknown
    done = 0  # bytes saved so far, for the progress line
    try:
        with open(path, "wb") as f:
            # Save the video 1 MB at a time instead of loading it all into memory.
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
                done += len(chunk)
                if total:
                    progress = f"{human_size(done)} / {human_size(total)} ({done * 100 // total}%)"
                else:
                    progress = human_size(done)
                print(f"\r{BLUE}[*]{RESET} Downloading {progress}   ", end="", flush=True)
        print()
    except (requests.RequestException, OSError, KeyboardInterrupt) as e:
        print()
        response.close()
        # Don't leave a half-downloaded file behind.
        if os.path.exists(path):
            os.remove(path)
        if isinstance(e, KeyboardInterrupt):
            raise  # let main.py show "Cancelled."
        if isinstance(e, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)):
            # No data arrived for TIMEOUT seconds, or the connection dropped.
            raise ScrapeError(f"Download stalled or the connection dropped after "
                              f"{human_size(done)}. Run the payload again.")
        raise ScrapeError(f"Download failed: {e}")

    # Success check: complete, and really a video?
    good(f"Download check passed ({verify_download(path, total)})")
    return path


def download_hls(url, referer, session, path):
    """Save an HLS stream (.m3u8) as one .mp4 using ffmpeg, a free program
    that joins the stream's pieces together. It must be installed."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ScrapeError("This video is an HLS stream (.m3u8). Install ffmpeg "
                          "(https://ffmpeg.org) to save it as .mp4.")
    # Build the ffmpeg command line, sending the same Referer and
    # User-Agent as the browser so the stream's server accepts it.
    headers = f"Referer: {referer}\r\n" if referer else ""
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-stats",
        "-user_agent", session.headers.get("User-Agent", HEADERS["User-Agent"]),
    ]
    if headers:
        command += ["-headers", headers]
    command += ["-i", url, "-c", "copy", path]  # -c copy: no re-encoding
    info("Downloading the stream with ffmpeg...")
    if subprocess.run(command).returncode != 0:
        if os.path.exists(path):
            os.remove(path)
        raise ScrapeError("ffmpeg could not download the stream.")
    if not os.path.exists(path):
        raise ScrapeError("ffmpeg finished but didn't create the file.")
    # Success check (ffmpeg doesn't tell us the size in advance).
    good(f"Download check passed ({verify_download(path)})")
    return path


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
            # extrasaction="ignore" skips extra fields like a video's referer.
            writer = csv.DictWriter(f, fieldnames=["type", "text", "url"], extrasaction="ignore")
            writer.writeheader()
            for items in results.values():
                writer.writerows(items)
    return path4