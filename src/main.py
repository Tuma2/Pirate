"""
main.py - The Maphinga command prompt.

Run it with:   python main.py           (shows the banner)
          or:  python main.py --quiet   (skips the banner)

This file shows a numbered main menu, reads what you type at the
"Maphinga > " prompt and calls the right function. You can type a menu
number (e.g. 1) or a full command (e.g. "create payload").

The real work is done in the other files:
    banner.py   - colours, messages and the startup banner
    payloads.py - saving / loading / deleting payloads
    scraper.py  - downloading pages and scraping data
"""

import os
import sys
import time

import banner
import payloads
import scraper
from banner import BOLD, RED, RESET, error, good, info, warning

# The payload chosen with "use". None means nothing is selected yet.
selected = None


# ---------- small helpers ----------

def ask(question):
    """Ask the user a question and return their answer without extra spaces."""
    return input(f"{question} ").strip()


def ask_yes_no(question, default=False):
    """Ask a y/n question. Pressing Enter picks the default."""
    hint = "[Y/n]" if default else "[y/N]"
    answer = ask(f"{question} {hint}").lower()
    if not answer:
        return default
    return answer in ("y", "yes")


def pick_payload(action):
    """Show the saved payloads and ask the user to choose one.

    action is a word used in the question, e.g. "use" or "delete".
    Returns the chosen payload, or None if there are none / user cancelled.
    """
    if not payloads.load_payloads():
        info("No payloads saved yet. Choose 1 to create one.")
        return None
    cmd_show_payloads("")
    while True:
        answer = ask(f"[?] Which payload do you want to {action}? (number or name, Enter to cancel):")
        if not answer:
            info("Cancelled.")
            return None
        payload = payloads.find_payload(answer)
        if payload:
            return payload
        error(f"No payload found matching '{answer}'.")


# ---------- the main menu ----------

def show_menu():
    """Print the numbered main menu."""
    print()
    print(f"{BOLD}Main Menu{RESET}")
    print("=========")
    for number, (label, _) in MENU.items():
        print(f"    {number}) {label}")
    print()


# ---------- commands ----------
# Every command function takes one argument, args: whatever was typed
# after the command name (e.g. "news" in "use news"), or "" if nothing.

def cmd_help(args):
    """help - list all commands."""
    commands = [
        ("1  create payload", "Create and save a new scrape payload"),
        ("2  show payloads", "List all saved payloads"),
        ("3  use <name|number>", "Select a payload to work with"),
        ("4  execute", "Run the selected payload and show the results"),
        ("5  delete payload <name|number>", "Delete a saved payload"),
        ("6  banner", "Show the banner again"),
        ("7  help", "Show this help message"),
        ("0  exit / quit", "Close Maphinga"),
    ]
    print()
    print(f"{BOLD}Core Commands{RESET}")
    print("=============")
    print()
    print("You can type the menu number or the full command.")
    print()
    print(f"    {'Menu  Command':<35} Description")
    print(f"    {'----  -------':<35} -----------")
    for name, description in commands:
        # name[0] is the menu number, name[3:] is the command itself.
        print(f"    {name[0]}     {name[3:]:<29} {description}")
    print()


def cmd_banner(args):
    """banner - show the banner again."""
    banner.print_banner(len(payloads.load_payloads()))


def ask_folder():
    """Ask for the folder videos are downloaded into, and create it.

    Accepts things like ~/Videos or %USERPROFILE%\\Videos, which are
    expanded to full paths. Keeps asking until the folder can be used.
    """
    while True:
        # strip('"') removes quotes added by Windows' "Copy as path".
        answer = ask("[?] Download folder (e.g. D:\\Videos\\Show):").strip('"')
        if not answer:
            error("The folder can't be empty.")
            continue
        # ~ -> your home folder, %VAR% -> its value, then a full path.
        folder = os.path.abspath(os.path.expandvars(os.path.expanduser(answer)))
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            error(f"Can't create that folder: {e.strerror or e}")
            continue
        if not os.access(folder, os.W_OK):
            error("That folder can't be written to.")
            continue
        return folder


def ask_name_template():
    """Ask for the naming convention, e.g. "Show - {n}" -> Show - 01.mp4.

    {n} is where the number goes; it's added at the end if missing.
    """
    forbidden = '\\/:*?"<>|'  # characters Windows doesn't allow in filenames
    while True:
        template = ask("[?] File name, use {n} for the number (e.g. Show - {n}):")
        if not template:
            error("The name can't be empty.")
        elif any(ch in forbidden for ch in template):
            error(f"File names can't contain any of these: {' '.join(forbidden)}")
        else:
            if "{n}" not in template:
                template += " {n}"
            example = template.replace("{n}", "01")
            info(f"Videos will be saved as '{example}.mp4', '{template.replace('{n}', '02')}.mp4', ...")
            return template


def cmd_create_payload(args):
    """create payload - ask a few questions and save a new payload."""
    # 1. The URL. Keep asking until it looks valid.
    while True:
        url = ask("[?] Target URL (http:// or https://):")
        if scraper.is_valid_url(url):
            break
        error("The URL must start with http:// or https:// (e.g. https://example.com).")

    # 2. What to scrape. Show a numbered menu; several choices are allowed.
    keys = list(payloads.SCRAPE_OPTIONS.keys())
    print()
    print("What do you want to scrape?")
    for number, key in enumerate(keys, start=1):
        print(f"    {number}) {payloads.SCRAPE_OPTIONS[key]}")
    print()

    # Turn an answer like "1, 3" into option names like ["title", "headings"].
    while True:
        answer = ask("[?] Choose one or more, separated by commas (e.g. 1,2):")
        chosen = []
        valid = bool(answer)
        for part in answer.split(","):
            part = part.strip()
            if part.isdigit() and 1 <= int(part) <= len(keys):
                key = keys[int(part) - 1]
                if key not in chosen:
                    chosen.append(key)
            else:
                valid = False
        if valid and chosen:
            break
        error(f"Please enter numbers between 1 and {len(keys)}.")

    # 3. If they picked "custom CSS selector", ask for the selector.
    selector = None
    if "css" in chosen:
        while not selector:
            selector = ask("[?] CSS selector (e.g. div.price, h2 > a):")
            if not selector:
                error("The selector can't be empty.")

    # 4. The video option: where to save downloads and how to name them.
    download_dir = name_template = None
    if "video" in chosen:
        download_dir = ask_folder()
        name_template = ask_name_template()

    # 5. Optional click step: wait some seconds after the page loads, then
    #    click a button (found by its XPath) before scraping.
    #    Not asked when "Video" is the only choice: the video option already
    #    has its button, XPath and wait built in (see scraper.py).
    click = None
    only_video = chosen == ["video"]
    if not only_video and ask_yes_no("[?] Click a button on the page before scraping?"):
        xpath = ""
        while not xpath:
            xpath = ask("[?] Button XPath (e.g. /html/body/div[2]/div[2]/button):")
            if not xpath:
                error("The XPath can't be empty.")
        while True:
            answer = ask("[?] Seconds to wait after the page loads [12]:") or "12"
            try:
                wait = float(answer)
                if wait >= 0:
                    break
            except ValueError:
                pass
            error("Please enter a number of seconds, e.g. 12.")
        show = ask_yes_no("[?] Show the browser window while it runs?")
        click = {"xpath": xpath, "wait": wait, "show_browser": show}

    # 6. A name. Must be new, and not just a number (numbers are used
    #    by "use 1" to mean "the first payload").
    while True:
        name = ask("[?] Payload name:")
        if not name:
            error("The name can't be empty.")
        elif name.isdigit():
            error("The name can't be only numbers.")
        elif payloads.name_exists(name):
            error(f"A payload called '{name}' already exists.")
        else:
            break

    # 7. Save it to payloads.json.
    payload = payloads.add_payload(name, url, chosen, selector, click,
                                   download_dir, name_template)
    good(f"Payload '{payload['name']}' saved ({payloads.describe_options(payload)}).")
    info("Choose 4 to run it now, or 3 to select it.")


def cmd_show_payloads(args):
    """show payloads - print every saved payload in a numbered table."""
    saved = payloads.load_payloads()
    if not saved:
        info("No payloads saved yet. Type 'create payload' to make one.")
        return

    # Work out how wide each column needs to be so everything lines up.
    rows = []
    for number, p in enumerate(saved, start=1):
        rows.append([str(number), p["name"], p["url"],
                     payloads.describe_options(p), p.get("created", "")])
    headers = ["#", "Name", "URL", "Scrapes", "Created"]
    widths = [max(len(row[i]) for row in rows + [headers]) for i in range(len(headers))]
    # Keep very long URLs / option lists from making the table too wide.
    widths = [min(w, 45) for w in widths]

    def fit(text, width):
        """Cut text that's too long for its column, ending with "..."."""
        return text if len(text) <= width else text[:width - 3] + "..."

    print()
    print(f"{BOLD}Saved Payloads{RESET}")
    print("==============")
    print()
    # Header row, a row of dashes under it, then one row per payload.
    print("  " + "  ".join(h.ljust(w) for h, w in zip(headers, widths)))
    print("  " + "  ".join(("-" * len(h)).ljust(w) for h, w in zip(headers, widths)))
    for row in rows:
        print("  " + "  ".join(fit(c, w).ljust(w) for c, w in zip(row, widths)))
    print()


def cmd_use(args):
    """use <name|number> - select a payload."""
    global selected
    if args:
        payload = payloads.find_payload(args)
        if payload is None:
            error(f"No payload found matching '{args}'. Choose 2 to list them.")
            return
    else:
        # No name given (e.g. picked from the menu): let the user choose.
        payload = pick_payload("use")
        if payload is None:
            return
    selected = payload
    good(f"Using payload '{payload['name']}' -> {payload['url']}")


def cmd_execute(args):
    """execute - run the selected payload."""
    global selected
    if selected is None:
        # Nothing selected yet: ask which payload to run instead of failing.
        info("No payload selected yet.")
        selected = pick_payload("run")
        if selected is None:
            return

    url = selected["url"]

    # 1. Be polite: check robots.txt first and warn if scraping is not allowed.
    allowed = scraper.check_robots(url)
    if allowed is False:
        warning("robots.txt says this page should NOT be scraped.")
        if not ask_yes_no("[?] Continue anyway?"):
            info("Cancelled.")
            return
    elif allowed is None:
        warning("Could not check robots.txt for this site.")

    # 2. Video payloads: ask once, up front, whether to download. After this
    # the run needs no more answers, so you can leave it to work.
    is_video = "video" in selected["options"]
    download = is_video and ask_yes_no("[?] Download the video(s) this run finds?", default=True)
    limit = ask_episode_limit() if download and scraper.NEXT_EPISODE_XPATH else 1

    # 3. Run the payload (this is where the scraping happens).
    started = time.time()  # for the "Time" line of the summary

    # Video payloads: download, click "next episode", repeat.
    if is_video:
        run_episodes(download, limit, started)
        return

    info(f"Connecting to {url}...")
    try:
        results = scraper.run_payload(selected)
    except scraper.ScrapeError as e:
        error(str(e))
        return

    # 4. Show what was found.
    total = scraper.count_items(results)
    good(f"Scraped {total} item{'' if total == 1 else 's'}")
    scraper.print_results(results, payloads.SCRAPE_OPTIONS)

    # 5. Offer to save the results to a file.
    if total == 0:
        return
    while True:
        choice = ask("[?] Save results? (json / csv / n):").lower()
        if choice in ("", "n", "no"):
            return
        if choice in ("json", "csv"):
            break
        error("Please type json, csv or n.")
    try:
        path = scraper.save_results(results, selected["name"], choice)
        good(f"Results saved to {path}")
    except OSError as e:
        error(f"Could not save the file: {e}")


def ask_episode_limit():
    """Ask how many episodes to download at most. 0 means no limit."""
    while True:
        answer = ask("[?] How many episodes at most? (Enter = until the last one):")
        if not answer:
            return 0
        if answer.isdigit() and int(answer) > 0:
            return int(answer)
        error("Please enter a whole number like 5, or press Enter.")


def run_episodes(download, limit, started):
    """Run the selected video payload, then keep going episode by episode.

    For each page: find the video, download it, and once it's saved
    (download_videos added a path to saved), click the next-episode link
    (scraper.NEXT_EPISODE_XPATH) and do the same on the page it opens.

    Stops when there's no next link, a download fails, the limit is
    reached (0 = no limit), or you press Ctrl+C. The summary covers all
    episodes.
    """
    page_url = selected["url"]
    visited = set()  # pages already done, so a link back can't loop forever
    found, saved = 0, []
    episode = 0
    try:
        while True:
            episode += 1
            visited.add(page_url)
            if episode > 1:
                print()
                info(f"{BOLD}Episode {episode}{RESET}")
            info(f"Connecting to {page_url}...")
            try:
                # Same payload, but on this episode's page.
                results = scraper.run_payload({**selected, "url": page_url})
            except scraper.ScrapeError as e:
                error(str(e))
                break

            total = scraper.count_items(results)
            good(f"Scraped {total} item{'' if total == 1 else 's'}")
            scraper.print_results(results, payloads.SCRAPE_OPTIONS)

            videos = results.get("video") or []
            found += len(videos)
            if not (download and videos):
                break
            new = download_videos(videos)
            saved += new

            # Only move on once this episode's video was really saved.
            if not new:
                warning("Nothing was saved from this page, so stopping here.")
                break
            if limit and episode >= limit:
                info(f"Reached the limit of {limit} episode{'' if limit == 1 else 's'}.")
                break

            info("Clicking the next-episode link...")
            try:
                next_url = scraper.next_episode_url(page_url)
            except scraper.ScrapeError as e:
                error(str(e))
                break
            if not next_url:
                info("No next-episode link: that was the last one.")
                break
            if next_url in visited:
                warning(f"The next link goes back to a page already done ({next_url}); stopping.")
                break
            good(f"Next episode: {next_url}")
            page_url = next_url
    except KeyboardInterrupt:
        # Ctrl+C stops the run but still shows what was downloaded so far.
        print()
        info("Stopped.")

    print_summary(selected, found, saved, time.time() - started)


def download_videos(videos):
    """Download every video found into the payload's download folder.
    Returns the list of saved file paths.

    A failed download shows a red [-] message and the others carry on.
    """
    # Number the files only when there is more than one (old-style names).
    chosen = [(None, videos[0])] if len(videos) == 1 else list(enumerate(videos, start=1))

    saved = []
    for number, video in chosen:
        try:
            path = scraper.download_video(
                video, selected["name"], number,
                folder=selected.get("download_dir"),
                template=selected.get("name_template"),
            )
            good(f"Video saved to {path}")
            saved.append(path)
        except scraper.ScrapeError as e:
            error(str(e))
    return saved


def print_summary(payload, found, saved, seconds):
    """Print a mini summary at the end of a video payload run."""
    minutes, secs = divmod(int(seconds), 60)  # e.g. 95s -> 1m 35s
    print()
    print(f"{BOLD}Summary{RESET}")
    print("=======")
    print(f"  {'Payload':<9} {payload['name']}")
    print(f"  {'Page':<9} {payload['url']}")
    print(f"  {'Videos':<9} {found} found, {len(saved)} downloaded")
    for path in saved:
        size = scraper.human_size(os.path.getsize(path))
        print(f"  {'Saved':<9} {path} ({size})")
    print(f"  {'Time':<9} {f'{minutes}m {secs}s' if minutes else f'{secs}s'}")
    print()


def cmd_delete_payload(args):
    """delete payload <name|number> - remove a saved payload."""
    global selected
    if args:
        payload = payloads.find_payload(args)
        if payload is None:
            error(f"No payload found matching '{args}'.")
            return
    else:
        payload = pick_payload("delete")
        if payload is None:
            return
    # Deleting can't be undone, so always confirm first.
    if not ask_yes_no(f"[?] Delete payload '{payload['name']}'?"):
        info("Cancelled.")
        return
    payloads.delete_payload(payload["name"])
    # If we just deleted the selected payload, unselect it.
    if selected and selected["name"] == payload["name"]:
        selected = None
    good(f"Deleted payload '{payload['name']}'.")


# Every command, mapped to the function that runs it. Two-word commands
# like "show payloads" are listed in full.
COMMANDS = {
    "help": cmd_help,
    "?": cmd_help,
    "banner": cmd_banner,
    "create payload": cmd_create_payload,
    "show payloads": cmd_show_payloads,
    "use": cmd_use,
    "execute": cmd_execute,
    "run": cmd_execute,  # msf users often type "run"
    "delete payload": cmd_delete_payload,
}

# The numbered main menu: number -> (label shown, function to run).
# "0" (exit) is handled separately in handle().
MENU = {
    "1": ("Create payload", cmd_create_payload),
    "2": ("Show payloads", cmd_show_payloads),
    "3": ("Use (select) a payload", cmd_use),
    "4": ("Execute selected payload", cmd_execute),
    "5": ("Delete a payload", cmd_delete_payload),
    "6": ("Show banner", cmd_banner),
    "7": ("Help", cmd_help),
    "0": ("Exit", None),
}


def handle(line):
    """Work out which command was typed and run it.

    Returns False when the program should stop, True otherwise.
    """
    words = line.split()
    if not words:
        return True  # empty line: just show the menu again

    first = words[0].lower()
    if first in ("exit", "quit", "0"):
        return False

    # A menu number on its own, e.g. "1" -> create payload.
    if len(words) == 1 and first in MENU:
        MENU[first][1]("")
        return True

    # Try two-word commands first ("show payloads"), then one-word ones ("use").
    # Whatever is left over is passed to the command as its argument.
    two = " ".join(words[:2]).lower()
    if two in COMMANDS:
        COMMANDS[two](" ".join(words[2:]))
    elif first in COMMANDS:
        COMMANDS[first](" ".join(words[1:]))
    else:
        error(f"Unknown command: {line}. Choose a number from the menu, or type 'help'.")
    return True


def prompt_text():
    """The prompt: 'Maphinga > ' or 'Maphinga (payload) > '."""
    if selected:
        return f"{BOLD}Maphinga{RESET} ({RED}{selected['name']}{RESET}) > "
    return f"{BOLD}Maphinga{RESET} > "


def main():
    """Start Maphinga: banner, then the menu loop until the user exits."""
    banner.setup_terminal()

    if "--quiet" not in sys.argv:
        banner.print_banner(len(payloads.load_payloads()))

    # The main loop: show the menu, read a choice, run it. Repeat until
    # the user chooses 0 / exit / quit or presses Ctrl+C.
    while True:
        show_menu()
        try:
            line = input(prompt_text()).strip()
        except (KeyboardInterrupt, EOFError):
            # Ctrl+C (or Ctrl+D / end of input) at the prompt closes the program.
            print()
            break

        try:
            if not handle(line):
                break
        except KeyboardInterrupt:
            # Ctrl+C while a command is asking questions or scraping just
            # cancels that command and returns to the prompt.
            print()
            info("Cancelled.")
        except EOFError:
            print()
            break

    info("Goodbye!")


if __name__ == "__main__":
    main()