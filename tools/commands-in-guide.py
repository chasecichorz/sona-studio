#!/usr/bin/env python3
"""Writes Sona Studio's list of commands (sonastudio/commands.py) into the
guide, section 17, between its two markers, and Sona Sound Editor's
(sonastudio/soundeditor.py) into its guide. Run it after changing a
command; checks/studio-menus-test.py and checks/sound-editor-test.py fail
until the guides have the lists as they are now.

    python3 sona-studio/tools/commands-in-guide.py
"""

import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
STUDIO = os.path.join(HERE, "..")
sys.path.insert(0, STUDIO)
from sonastudio import commands, soundeditor  # noqa: E402


def write(name, module):
    path = os.path.join(STUDIO, name)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if module.GUIDE_START not in text or module.GUIDE_END not in text:
        sys.exit(f"{name} has no place for the list of commands (its two markers).")
    before, rest = text.split(module.GUIDE_START, 1)
    _old, after = rest.split(module.GUIDE_END, 1)
    text = before + module.GUIDE_START + "\n" + module.guide_html() + "\n" + module.GUIDE_END + after
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


write("guide.html", commands)
write("sound-editor-guide.html", soundeditor)
print("The guides' lists of commands are written.")
