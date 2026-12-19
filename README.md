# Maphinga

A command-line web scraper with a Metasploit-style interface. You save scrape
jobs called **payloads** (a URL plus what to scrape), then select one and run it.

## Install

You need Python 3.8 or newer.

```bash
# (optional) create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows
source .venv/bin/activate     # Linux / macOS

# install the two libraries Maphinga uses
pip install -r requirements.txt
```

## Run

```bash
cd src
python main.py            # start with the banner
python main.py --quiet    # start without the banner
```

## How to use it

When Maphinga starts it shows a numbered menu. Type a number and press Enter:

```
Main Menu
=========
    1) Create payload
    2) Show payloads
    3) Use (select) a payload
    4) Execute selected payload
    5) Delete a payload
    6) Show banner
    7) Help
    0) Exit

Maphinga >
```

A typical first run:

1. **Choose 1** (Create payload). Paste the website address when asked
   (it must start with `http://` or `https://`), pick what to scrape by
   number (e.g. `1,2`), and give the payload a name.
2. **Choose 4** (Execute). Pick your payload from the list. Maphinga
   connects to the site, scrapes it and prints the results.
3. When asked **Save results?**, type `json` or `csv` to save them in the
   `results` folder, or `n` to skip.

Payloads are saved, so next time you can go straight to 4.

### Clicking a button before scraping

Some pages only show their content after you click something (a
"Continue" button, a cookie banner, "Load more"...). When creating a payload,
answer **y** to *Click a button on the page before scraping?* and give:

- the button's **XPath**, e.g. `/html/body/div[2]/div[2]/button`
  (in Chrome: right-click the button → Inspect → right-click the
  highlighted code → Copy → Copy full XPath)
- how many **seconds to wait** after the page loads (default 12)
- whether to **show the browser window** while it runs

Payloads with a click step open the page in a real browser (Chrome, or Edge
if Chrome isn't installed) using Selenium, so you need one of those
installed. If the button isn't found, Maphinga warns you and scrapes the
page as it is.

### Getting a video URL

Choose scrape option **7) Video** when creating a payload: it only asks for
the URL and a name. When you execute it, Maphinga:

1. opens the page in a headless Chrome (no window, so it also works on a
   server without a GUI),
2. waits **12 seconds**,
3. clicks the button at `/html/body/div[2]/div[2]/button`,
4. reads the video at `/html/body/div[1]/div[2]/div/div/div[1]/div/video`.

If the video isn't at that XPath it checks every `<video>` on the page and in
its iframes, plus any `.mp4`/`.m3u8` files the player downloaded. If the
browser finds nothing, it tries the page's HTML without a browser.

The wait and both XPaths are set at the top of the video section in
`src/scraper.py` (`VIDEO_WAIT`, `VIDEO_BUTTON_XPATH`, `VIDEO_XPATH`).

Each video found is listed with its type and size, e.g.

```
1. video/mp4 · 770.0 KB · found on https://example.com/watch/1
   https://cdn.example.com/videos/1.mp4
```

"found on" is the page the video came from; some servers only serve the video
to requests that send that page as the `Referer` header.

When you create a video payload, Maphinga also asks where to save videos and
how to name them:

```
[?] Download folder (e.g. D:\Videos\Show): D:\Videos\Clips
[?] File name, use {n} for the number (e.g. Show - {n}): Clip {n}
[*] Videos will be saved as 'Clip 01.mp4', 'Clip 02.mp4', ...
```

The folder is created if it doesn't exist. When you run a video payload,
Maphinga asks **once, at the start**, *Download the video(s) this run finds?*
(Enter = yes); after that the run needs no more answers. Each video is saved
with the next free number:
it looks at the files already in the folder, so the first run saves
`Clip 01.mp4`, the next `Clip 02.mp4`, and so on, even after a restart. It
uses the same Referer, cookies and user agent as the browser.

Video payloads don't ask to save JSON/CSV results; instead each run ends with
a mini summary:

```
Summary
=======
  Payload   clips
  Page      https://www.w3schools.com/html/html5_video.asp
  Videos    1 found, 1 downloaded
  Saved     D:\Videos\Clips\Clip 03.mp4 (770.0 KB)
  Time      31s
``` (Video payloads
made before this feature save to `src/results/<payload>_<date>.mp4`.) Video links often expire after a few minutes, so
download straight away rather than saving the URL for later. HLS streams
(`.m3u8`) need [ffmpeg](https://ffmpeg.org) installed to be saved as `.mp4`.

#### Running on a server (no GUI)

Chrome runs headless, so no screen is needed, but Chrome itself must be able
to run. On Debian/Ubuntu:

```bash
sudo apt install -y chromium      # or Google Chrome
pip install -r requirements.txt
```

Selenium downloads the matching driver automatically (and Chrome itself if
none is installed). On Linux Maphinga adds `--no-sandbox` and
`--disable-dev-shm-usage` so Chrome starts as root and inside Docker.

### Typed commands (optional)

If you prefer Metasploit-style commands, they work too:

| Menu | Command                           | What it does                     |
|------|-----------------------------------|----------------------------------|
| 1    | `create payload`                  | Create and save a new payload    |
| 2    | `show payloads`                   | List all saved payloads          |
| 3    | `use <name or number>`            | Select a payload                 |
| 4    | `execute`                         | Run the selected payload         |
| 5    | `delete payload <name or number>` | Delete a saved payload           |
| 6    | `banner`                          | Show the banner again            |
| 7    | `help`                            | List all commands                |
| 0    | `exit` / `quit`                   | Close Maphinga (Ctrl+C also works) |

Pressing Ctrl+C while answering questions cancels that step and returns to
the menu.

## Files

| File          | Purpose                                        |
|---------------|------------------------------------------------|
| `main.py`     | The menu, prompt loop and commands             |
| `banner.py`   | Banner, colours and `[*] [+] [-]` messages     |
| `payloads.py` | Saving and loading payloads (`payloads.json`)  |
| `scraper.py`  | Downloading pages, scraping, saving results    |

Payloads are stored in `src/payloads.json` and results in `src/results/`.

## Be a good scraper

Maphinga checks each site's `robots.txt` and warns you if the page is not
meant to be scraped. Respect that, and the site's terms of use, and don't
run payloads in a fast loop against the same site.
