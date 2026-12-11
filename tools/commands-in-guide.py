#!/usr/bin/env python3
"""Writes Sona Studio's list of commands (sonastudio/commands.py) into the
guide, section 17, between its two markers. Run it after changing a
command; checks/studio-menus-test.py fails until the guide has the list
as it is now.

    python3 sona-studio/tools/commands-in-guide.py
"""

import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
STUDIO = os.path.join(HERE, "..")
sys.path.insert(0, STUDIO)
from sonastudio import commands  # noqa: E402

path = os.path.join(STUDIO, "guide.html")
with open(path, encoding="utf-8") as f:
    text = f.read()
if commands.GUIDE_START not in text or commands.GUIDE_END not in text:
    sys.exit("The guide has no place for the list of commands (its two markers).")
before, rest = text.split(commands.GUIDE_START, 1)
_old, after = rest.split(commands.GUIDE_END, 1)
text = before + commands.GUIDE_START + "\n" + commands.guide_html() + "\n" + commands.GUIDE_END + after
with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("The guide's list of commands is written.")
