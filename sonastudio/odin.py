"""Odin 2's own sounds, made into VST3 preset files when Sona Studio is built.

Odin 2 (the synthesizer, GPL 3) comes with about 260 sounds of its own, in
its source ("assets/Soundbanks/Factory Presets/CATEGORY/NAME.odin"). Its
plugin has no programs, and its own browser for those files is on its
screen, which the screen reader cannot use. So each file is made, once,
into a .vstpreset file (Steinberg's own preset format), in

    DEST/TheWaveWarden/Odin2/CATEGORY/NAME.vstpreset

which is where the Sounds window looks for a VST3 plugin's presets
(sounds.vst3_presets; package.nix names DEST in SONA_STUDIO_VST3_PRESETS).

A .odin file is JUCE's ValueTree, written as binary. Odin 2 keeps its whole
state as the same tree written as XML (copyXmlToBinary, "VC2!"), and a
VST3 plugin made with JUCE takes exactly that as its own state ("Comp" in
the preset file). So nothing about the sound is changed on the way.

    python3 -m sonastudio.odin SOURCE-FOLDER DEST-FOLDER

No window here.
"""

import os
import re
import struct
import sys
from xml.sax.saxutils import quoteattr

MAKER = "TheWaveWarden"
PLUGIN = "Odin2"


def _compressed_int(f):
    head = f.read(1)
    if not head:
        raise ValueError("the file ends too soon")
    n = head[0] & 0x7F
    if n > 4:
        raise ValueError("not a ValueTree")
    value = int.from_bytes(f.read(n), "little") if n else 0
    return -value if head[0] & 0x80 else value


def _string(f):
    out = bytearray()
    while True:
        c = f.read(1)
        if not c:
            raise ValueError("the file ends too soon")
        if c == b"\0":
            return out.decode("utf-8")
        out += c


def _value(f):
    """One of JUCE's var values, as the text an XML attribute has."""
    size = _compressed_int(f)
    if size <= 0:
        return ""
    tag = f.read(1)[0]
    data = f.read(size - 1)
    if tag == 1:
        return str(struct.unpack("<i", data)[0])
    if tag == 2:
        return "1"
    if tag == 3:
        return "0"
    if tag == 4:
        return repr(struct.unpack("<d", data)[0])
    if tag == 5:
        return data.rstrip(b"\0").decode("utf-8")
    if tag == 6:
        return str(struct.unpack("<q", data)[0])
    if tag == 9:
        return ""
    raise ValueError(f"a value of a kind Odin 2 does not use ({tag})")


def _tree(f, depth=0):
    if depth > 32:
        raise ValueError("not a ValueTree")
    kind = _string(f)
    props = [(_string(f), _value(f)) for _ in range(_compressed_int(f))]
    kids = [_tree(f, depth + 1) for _ in range(_compressed_int(f))]
    return kind, props, kids


def _xml(node):
    kind, props, kids = node
    attrs = "".join(f" {k}={quoteattr(v)}" for k, v in props)
    if not kids:
        return f"<{kind}{attrs}/>"
    return f"<{kind}{attrs}>" + "".join(_xml(k) for k in kids) + f"</{kind}>"


def odin_xml(path):
    """A .odin file as the XML Odin 2 keeps its state in."""
    with open(path, "rb") as f:
        node = _tree(f)
    if node[0] != "Odin" or not any(k[0] == "misc" for k in node[2]):
        raise ValueError("not an Odin 2 sound")
    return _xml(node)


def component_state(xml):
    """What JUCE's copyXmlToBinary makes of it: "VC2!", the length, the text."""
    text = xml.encode("utf-8")
    return b"VC2!" + struct.pack("<I", len(text) + 1) + text + b"\0"


def vstpreset(component, class_id="0" * 32):
    """A .vstpreset file: the plugin's state as the chunk "Comp", and the
    list of chunks at the end."""
    head = b"VST3" + struct.pack("<i", 1) + class_id.encode("ascii")
    at = len(head) + 8
    data = head + struct.pack("<q", at + len(component)) + component
    return data + b"List" + struct.pack("<i", 1) + b"Comp" + struct.pack("<qq", at, len(component))


_TAG = re.compile(r"\s*[\[(][^\])]*[\])]\s*")


def plain_name(stem):
    """'Arp Charger [RM]' -> 'Arp Charger': the makers' short marks read
    badly aloud ("left bracket R M")."""
    name = _TAG.sub(" ", stem).strip()
    return re.sub(r"\s+", " ", name) or stem


def convert(source, dest):
    """Every sound under source into dest. Returns (made, skipped)."""
    made, skipped = 0, []
    top = os.path.join(dest, MAKER, PLUGIN)
    for where, dirs, files in os.walk(source):
        dirs.sort()
        category = os.path.relpath(where, source)
        taken = set()
        # (One with no maker's mark first, so that it keeps the plain name.)
        for f in sorted(files, key=lambda f: (plain_name(f[:-5]).lower(), len(f), f)):
            if not f.endswith(".odin"):
                continue
            try:
                data = vstpreset(component_state(odin_xml(os.path.join(where, f))))
            except (ValueError, OSError, IndexError, UnicodeDecodeError, struct.error):
                skipped.append(os.path.join(category, f))
                continue
            name = base = plain_name(f[:-5])
            n = 2
            while name.lower() in taken:
                name = f"{base} {n}"        # two of one name once the marks are gone
                n += 1
            taken.add(name.lower())
            folder = top if category == "." else os.path.join(top, category)
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, name.replace("/", "-") + ".vstpreset"), "wb") as out:
                out.write(data)
            made += 1
    return made, skipped


if __name__ == "__main__":
    made, skipped = convert(sys.argv[1], sys.argv[2])
    print(f"{made} Odin 2 sounds made into presets; left out: {skipped or 'none'}")
    if made == 0:
        sys.exit(1)
