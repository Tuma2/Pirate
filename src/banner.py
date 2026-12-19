"""
banner.py - Startup banner, colours and message helpers for Maphinga.

Everything that prints colour lives here, so the other files can just call
info(), good() and error() without worrying about ANSI codes.

No extra libraries are needed: colours are plain ANSI escape codes, which
work in Linux/macOS terminals and in Windows 10+ terminals.
"""

import os
import random
import sys

# ---------- edit these for your tool ----------
TOOL_NAME = "Maphinga"
VERSION = "1.0.0"
AUTHOR = "Tuma"

TIPS = [
    "Type 'help' to see all commands.",
    "Type 'create payload' to set up a new scrape job.",
    "Use 'show payloads' to list everything you have saved.",
    "You can 'use' a payload by its number, e.g. 'use 1'.",
    "Press Ctrl+C while answering questions to cancel them.",
    "Run with --quiet to skip this banner.",
    "Results are saved in the 'results' folder.",
]
# ----------------------------------------------

# ANSI colour codes. Printing one of these changes the colour of the text
# that follows it; RESET puts the terminal back to normal.
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
MAGENTA = "\033[95m"
CYAN = "\033[96m"
WHITE = "\033[97m"
BOLD = "\033[1m"
RESET = "\033[0m"

# The three ASCII-art styles. One is picked at random each time.
# The r"""...""" means "raw string", so backslashes are printed as-is.
BANNERS = [
r"""
 ███╗   ███╗ █████╗ ██████╗ ██╗  ██╗██╗███╗   ██╗ ██████╗  █████╗
 ████╗ ████║██╔══██╗██╔══██╗██║  ██║██║████╗  ██║██╔════╝ ██╔══██╗
 ██╔████╔██║███████║██████╔╝███████║██║██╔██╗ ██║██║  ███╗███████║
 ██║╚██╔╝██║██╔══██║██╔═══╝ ██╔══██║██║██║╚██╗██║██║   ██║██╔══██║
 ██║ ╚═╝ ██║██║  ██║██║     ██║  ██║██║██║ ╚████║╚██████╔╝██║  ██║
 ╚═╝     ╚═╝╚═╝  ╚═╝╚═╝     ╚═╝  ╚═╝╚═╝╚═╝  ╚═══╝ ╚═════╝ ╚═╝  ╚═╝
""",
r"""
                        _     _
  _ __ ___   __ _ _ __ | |__ (_)_ __   __ _  __ _
 | '_ ` _ \ / _` | '_ \| '_ \| | '_ \ / _` |/ _` |
 | | | | | | (_| | |_) | | | | | | | | (_| | (_| |
 |_| |_| |_|\__,_| .__/|_| |_|_|_| |_|\__, |\__,_|
                 |_|                  |___/
""",
r"""
     __  ___            __    _
    /  |/  /___ _____  / /_  (_)___  ____ _____ _
   / /|_/ / __ `/ __ \/ __ \/ / __ \/ __ `/ __ `/
  / /  / / /_/ / /_/ / / / / / / / / /_/ / /_/ /
 /_/  /_/\__,_/ .___/_/ /_/_/_/ /_/\__, /\__,_/
             /_/                  /____/
""",
]


def setup_terminal():
    """Prepare the terminal so colours and the banner's symbols display.

    - On Windows, running an empty system command switches on ANSI colour
      support in the console (a well-known trick).
    - We also make sure printing unusual characters (like the block letters
      in the first banner) never crashes the program.
    """
    if os.name == "nt":
        os.system("")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass  # Very old Python or an unusual stdout: just carry on.


# ---------- msf-style message helpers ----------

def info(message):
    """Print an information message:  [*] message  (blue)."""
    print(f"{BLUE}[*]{RESET} {message}")


def good(message):
    """Print a success message:  [+] message  (green)."""
    print(f"{GREEN}[+]{RESET} {message}")


def error(message):
    """Print an error message:  [-] message  (red)."""
    print(f"{RED}[-]{RESET} {message}")


def warning(message):
    """Print a warning message:  [!] message  (yellow)."""
    print(f"{YELLOW}[!]{RESET} {message}")


# ---------- the banner itself ----------

def print_banner(payload_count=0):
    """Print a random ASCII banner, the info lines and a random tip.

    payload_count is the number of saved payloads, shown in the info lines.
    """
    colour = random.choice([RED, GREEN, CYAN, MAGENTA, BLUE, YELLOW])
    print(colour + BOLD + random.choice(BANNERS) + RESET)

    # Info lines in the style of msfconsole's  =[ ... ]  box.
    # Each line is padded to the same width so the closing ] lines up.
    width = 32
    word = "payload" if payload_count == 1 else "payloads"
    print(f"       =[ {BOLD}{(TOOL_NAME + ' v' + VERSION):<{width}}{RESET}]")
    print(f"+ -- --=[ {(str(payload_count) + ' ' + word + ' saved'):<{width}}]")
    print(f"+ -- --=[ {('by ' + AUTHOR):<{width}}]")
    print()

    info(f"Tip: {random.choice(TIPS)}")
    print()
