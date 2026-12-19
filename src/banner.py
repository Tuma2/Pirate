#!/usr/bin/env python3
"""
Metasploit-style startup banner for your Python tool.

- Picks a random ASCII-art banner each run (like msfconsole does)
- Prints a coloured info box with version / module counts
- Shows a random tip
- No dependencies (uses ANSI colour codes). Works on Linux/macOS and
  Windows 10+ terminals.
"""

import os
import random
import sys

# ---------- edit these for your tool ----------
TOOL_NAME = "Maphinga"
VERSION = "1.0.0"
AUTHOR = "you"
STATS = {
    "modules": 42,
    "payloads": 13,
    "scanners": 7,
}
TIPS = [
    "Type 'help' to see all available commands.",
    "Use 'search <keyword>' to find a module quickly.",
    "Press Ctrl+C to cancel a running task.",
    "Run with --quiet to hide this banner.",
]
# ----------------------------------------------

# ANSI colours
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
MAGENTA = "\033[95m"
CYAN = "\033[96m"
WHITE = "\033[97m"
BOLD = "\033[1m"
RESET = "\033[0m"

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


def enable_windows_colours():
    """Turn on ANSI colour support in older Windows consoles."""
    if os.name == "nt":
        os.system("")


def print_banner():
    enable_windows_colours()

    colour = random.choice([RED, GREEN, CYAN, MAGENTA, BLUE, YELLOW])
    print(colour + BOLD + random.choice(BANNERS) + RESET)

    # Info box, in the style of msfconsole's  =[ ... ]  lines
    print(f"       =[ {BOLD}{TOOL_NAME} v{VERSION}{RESET}{' ' * 20}]")
    for i, (label, count) in enumerate(STATS.items()):
        prefix = "+ -- --=[" if i == 0 else "+ -- --=["
        print(f"{YELLOW}{prefix}{RESET} {count:>4} {label:<25}]")
    print(f"+ -- --=[ by {AUTHOR:<29}]")
    print()

    print(f"{GREEN}[*]{RESET} Tip: {random.choice(TIPS)}")
    print()


def main():
    if "--quiet" not in sys.argv:
        print_banner()

    # ---- your script starts here ----
    # Simple msf-style prompt loop
    while True:
        try:
            cmd = input(f"{BOLD}{TOOL_NAME}{RESET} > ").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            break
        if cmd in ("exit", "quit"):
            break
        elif cmd == "help":
            print("Commands: help, banner, exit")
        elif cmd == "banner":
            print_banner()
        elif cmd:
            print(f"{RED}[-]{RESET} Unknown command: {cmd}")


