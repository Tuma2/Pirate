"""
payloads.py - Saving, loading, finding and deleting payloads.

A "payload" is a saved scrape job. It is stored as a small dictionary:

    {
        "name": "news",
        "url": "https://example.com",
        "options": ["title", "links"],     # what to scrape
        "selector": null,                   # CSS selector, only for "css"
        "click": {                          # optional: click a button first
            "xpath": "/html/body/div[2]/div[2]/button",
            "wait": 12,                     # seconds to wait before clicking
            "show_browser": false
        },
        "download_dir": null,               # video option: folder for downloads
        "name_template": null,              # video option: e.g. "Show - {n}"
        "created": "2026-12-19 21:30:00"
    }

Older payloads may lack some of these keys, so the code reads optional
ones with payload.get(...), which gives None instead of crashing.

All payloads are kept in a list inside payloads.json, so they are still
there the next time you start Maphinga.
"""

import json
import os
from datetime import datetime

# payloads.json lives in the same folder as this file, no matter which
# folder you run the program from.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PAYLOADS_FILE = os.path.join(BASE_DIR, "payloads.json")

# The things a payload can scrape. The key is what we store in the file;
# the value is the friendly label shown to the user.
SCRAPE_OPTIONS = {
    "title": "Page title",
    "links": "All links",
    "headings": "All headings",
    "images": "All images",
    "text": "All text",
    "css": "Custom CSS selector",
    "video": "Video (click button, grab video)",
}


def load_payloads():
    """Read all payloads from payloads.json and return them as a list.

    If the file does not exist yet (first run) or is broken, we return an
    empty list instead of crashing.
    """
    if not os.path.exists(PAYLOADS_FILE):
        return []
    try:
        with open(PAYLOADS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Only accept a list; anything else means the file was edited badly.
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_payloads(payloads):
    """Write the full list of payloads back to payloads.json."""
    with open(PAYLOADS_FILE, "w", encoding="utf-8") as f:
        # indent=4 makes the file easy for humans to read too.
        json.dump(payloads, f, indent=4)


def add_payload(name, url, options, selector=None, click=None,
                download_dir=None, name_template=None):
    """Create a new payload, save it, and return it.

    The optional arguments are None when the payload doesn't use them.
    """
    payload = {
        "name": name,
        "url": url,
        "options": options,
        "selector": selector,
        "click": click,
        "download_dir": download_dir,      # video option: where videos are saved
        "name_template": name_template,    # video option: e.g. "Show - {n}"
        "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    # Load the list, add the new one, write it all back.
    payloads = load_payloads()
    payloads.append(payload)
    save_payloads(payloads)
    return payload


def name_exists(name):
    """Return True if a payload with this name is already saved."""
    return any(p["name"].lower() == name.lower() for p in load_payloads())


def find_payload(identifier):
    """Find a payload by its number in the list (1, 2, 3...) or its name.

    Returns the payload dictionary, or None if nothing matches.
    """
    payloads = load_payloads()
    identifier = identifier.strip()

    # If the user typed a number, treat it as a position in the list.
    # Numbers shown to the user start at 1, but Python lists start at 0.
    if identifier.isdigit():
        index = int(identifier) - 1
        if 0 <= index < len(payloads):
            return payloads[index]
        return None

    # Otherwise look for a matching name (ignoring upper/lower case).
    for payload in payloads:
        if payload["name"].lower() == identifier.lower():
            return payload
    return None


def delete_payload(identifier):
    """Delete a payload by number or name.

    Returns the deleted payload, or None if nothing matched.
    """
    target = find_payload(identifier)
    if target is None:
        return None
    # Keep every payload except the one being deleted.
    payloads = [p for p in load_payloads() if p["name"] != target["name"]]
    save_payloads(payloads)
    return target


def describe_options(payload):
    """Turn a payload's options into a short readable string,
    e.g. "Page title, All links, CSS: div.price"."""
    parts = []
    for option in payload.get("options", []):
        if option == "css":
            parts.append(f"CSS: {payload.get('selector')}")
        elif option == "video":
            folder = payload.get("download_dir")
            parts.append(f"Video -> {folder}" if folder else "Video")
        else:
            parts.append(SCRAPE_OPTIONS.get(option, option))
    # The click step isn't a scrape option, but it's worth showing.
    click = payload.get("click")
    if click:
        parts.append(f"click after {click.get('wait', 0):g}s")
    return ", ".join(parts)
