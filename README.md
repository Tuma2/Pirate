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
