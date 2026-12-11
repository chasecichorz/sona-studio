#!/usr/bin/env python3
"""Makes the list of files of a collection of sampled instruments that is
downloaded file by file from a git repository (sonastudio/samples.py,
"manifest"): one line a file, "SIZE GIT-SHA1 PATH", read from the
repository's own tree at one commit, so that every file is checked against
git's own check when it comes (library.download, check="git").

    make-manifest.py OWNER/REPO COMMIT OUT [--sfz FILE.sfz ...] [--skip FOLDER ...]

With --sfz, only those SFZ files and the recordings they name (sample=,
under default_path=) are listed: for a big collection of which only some
instruments are offered (VCSL). Without it, every file but those in the
--skip folders (a collection made for Sona Studio as it is: Karoryfer's).
Needs the GitHub command (gh) for the tree, and reads the SFZ files from
raw.githubusercontent.com. Not used by Sona Studio itself; kept here so the
lists can be made again for a newer commit.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request


def tree(repo, commit):
    out = subprocess.run(["gh", "api", f"repos/{repo}/git/trees/{commit}?recursive=1"],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    if data.get("truncated"):
        sys.exit("the tree is too big for one answer")
    return {x["path"]: x for x in data["tree"] if x["type"] == "blob"}


def referenced(repo, commit, sfz):
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/{urllib.parse.quote(sfz)}"
    text = urllib.request.urlopen(url, timeout=60).read().decode("utf-8", "replace")
    found, default = set(), ""
    for m in re.finditer(r"(default_path|sample)=([^\n]+?\.(?:wav|flac|ogg)\b|[^\s\n]+)", text, re.I):
        key, value = m.group(1).lower(), m.group(2).strip().replace("\\", "/")
        if key == "default_path":
            default = value
        elif value.lower().endswith((".wav", ".flac", ".ogg")):
            found.add(os.path.normpath(os.path.join(os.path.dirname(sfz), default, value)))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("commit")
    ap.add_argument("out")
    ap.add_argument("--sfz", nargs="*", default=[])
    ap.add_argument("--skip", nargs="*", default=[])
    a = ap.parse_args()
    blobs = tree(a.repo, a.commit)
    if a.sfz:
        want = set(a.sfz)
        for s in a.sfz:
            want |= referenced(a.repo, a.commit, s)
        missing = sorted(p for p in want if p not in blobs)
        if missing:
            sys.exit(f"named but not in the repository: {missing[:5]}")
    else:
        skip = tuple(s.rstrip("/") + "/" for s in a.skip)
        want = {p for p in blobs if not p.startswith(skip) and not os.path.basename(p).startswith(".")}
    with open(a.out, "w", encoding="utf-8") as f:
        for p in sorted(want):
            f.write(f"{blobs[p]['size']} {blobs[p]['sha']} {p}\n")
    print(f"{len(want)} files, {sum(blobs[p]['size'] for p in want):,} bytes")


if __name__ == "__main__":
    main()
