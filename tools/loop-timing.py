#!/usr/bin/env python3
"""The timing check of the loop library: is each recorded loop on the beat?

Every loop of the Freesound Loop Dataset comes with a tempo (heard by the
dataset's experts, or given by its maker). Sona Studio stretches a loop to
the song's tempo from that tempo and the file's length (library.py,
beats_and_fit), and starts it at the first sample of its file. That goes
wrong when the tempo is a little off (the loop drifts away from the click
within each time round), when the loop does not begin on its first beat
(a moment of silence first: it comes in late), or when its file is not
cut on whole beats.

This listens to every loop: where its sounds begin (the onsets), how far
apart its beats are, and where the first beat falls. It compares that
with how Sona Studio plays the loop, and sorts each loop:

    ok         its beats fall within 15 ms of the click as it is played
    late       it comes in late (or early) by more than 15 ms
    tempo      its beats drift by more than 15 ms over one time round: the
               tempo it was given (or its length) is off
    length     on the beat, but not cut on one (a tail after the last bar),
               so it went round after an odd number of beats
    uncertain  no clear beat (pads, ambience, speech, a sound that swells)
               or the analysis does not agree with itself

and writes sonastudio/loop-timing.json, which Sona Studio reads
(library.py, timing): the corrections for loops it is sure of, and which
loops were checked. Where it is not sure, nothing is changed.

    python3 loop-timing.py LIBRARY-FOLDER OUT.json [--report REPORT.txt]
                           [--only ID,ID] [--workers N]

LIBRARY-FOLDER is a loop library made by Sona Studio (index.json and the
FLAC files; "python3 -m sonastudio.library build FSL10K.zip
annotations.zip FOLDER" makes one from the download). It only reads it.
Needs numpy and ffmpeg:

    nix shell nixpkgs#ffmpeg-headless --impure --expr \
      '(builtins.getFlake "nixpkgs").legacyPackages.x86_64-linux.python3.withPackages (ps: [ps.numpy])' \
      -c python3 sona-studio/tools/loop-timing.py ~/.local/share/sona-studio/loops loop-timing.json

The same input gives the same file.
"""

import json
import os
import subprocess
import sys

import numpy as np

RATE = 22050
HOP = 64                    # 2.9 ms
FFT = 256
# Thresholds (see the README, "The timing check of the loop library").
OK_MS = 15.0                # an error a person does not hear as late
MAX_SHIFT_MS = 120.0        # a later start than this is not "a moment of silence" but a pickup or a syncopation
MAX_SHIFT_PART = 0.2        # nor is one of more than a fifth of a beat
MIN_CLARITY = 2.2           # the beat profile's peak over its mean, below which there is no clear beat
MAX_HALVES_MS = 8.0         # the two halves of a loop must put the beat within this of each other
MAX_SPREAD_MS = 25.0        # the beats' onsets may be this loose around the grid (weighted); looser is no beat
FIX_SPREAD_MS = 15.0        # a loop is only put right when its beats are this tight
MAX_ERROR_MS = 4.0          # and where the beat is must be known this well (the spread over the root of the onsets used)
TEMPO_EVIDENCE = 0.85      # the tempo as played is kept if its beats explain this much of what the found one does
TEMPO_SEARCH = 0.12         # a tempo up to 12 % away from the one given is looked for
# The onset envelope's peak comes a little after a sound begins; measured on
# made-up loops of clicks and of drum hits (the timing check's tests) and
# taken away from every place found.
LATENCY = -0.0022


def decode(path, ffmpeg="ffmpeg"):
    """A sound file as mono samples at RATE."""
    out = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", path, "-ac", "1", "-ar", str(RATE),
                          "-f", "f32le", "-"], stdout=subprocess.PIPE, check=True).stdout
    return np.frombuffer(out, dtype="<f4").astype(np.float64)


def envelope(x, rate=RATE):
    """How much new sound begins at each moment: the rise of the loudness
    in a few bands (lows, middles, highs), from short frames. The loop is
    taken as going round, so a sound at its very start counts. Returns
    (times of the frames in seconds, envelope)."""
    n = len(x)
    pad = FFT
    if n < 2 * FFT:
        return np.zeros(0), np.zeros(0)
    xp = np.concatenate([x[-pad:], x, x[:pad]])
    frames = 1 + (len(xp) - FFT) // HOP
    idx = np.arange(FFT)[None, :] + HOP * np.arange(frames)[:, None]
    spec = np.abs(np.fft.rfft(xp[idx] * np.hanning(FFT), axis=1)) ** 2
    hz = np.fft.rfftfreq(FFT, 1.0 / rate)
    edges = [0, 150, 400, 1500, 5000, rate]
    bands = np.stack([spec[:, (hz >= a) & (hz < b)].sum(axis=1) for a, b in zip(edges, edges[1:])], axis=1)
    top = bands.max(axis=0, keepdims=True) + 1e-12
    level = np.log10(1e-4 + bands / top)
    rise = np.maximum(0.0, np.diff(level, axis=0)).sum(axis=1)
    rise = np.concatenate([[0.0], rise])
    t = (HOP * np.arange(frames) + FFT / 2 - pad) / rate
    keep = (t >= 0) & (t < n / rate)
    e = rise[keep]
    k = max(1, min(len(e), int(0.1 * rate / HOP)))
    floor = np.convolve(e, np.ones(k) / k, mode="same")
    e = np.maximum(0.0, e - floor)
    return t[keep], e


def profile(t, e, period, bins=None):
    """The envelope folded at one period: (bins, the mean of each)."""
    bins = bins or max(8, int(round(period / (HOP / RATE))))
    pos = np.floor((t % period) / period * bins).astype(int) % bins
    total = np.bincount(pos, weights=e, minlength=bins)
    count = np.bincount(pos, minlength=bins)
    return total / np.maximum(1, count)


def sharpness(t, e, period, bins=48):
    p = profile(t, e, period, bins)
    p = (p + np.roll(p, 1) + np.roll(p, -1)) / 3
    return float(p.max() / (p.mean() + 1e-12))


def phase(t, e, period):
    """Where in each beat the beat falls, in seconds (0 to the period),
    and how clearly: the folded envelope's peak, found to a fraction of a
    frame."""
    p = profile(t, e, period)
    bins = len(p)
    sm = (np.roll(p, 1) + 2 * p + np.roll(p, -1)) / 4
    i = int(np.argmax(sm))
    a, b, c = sm[(i - 1) % bins], sm[i], sm[(i + 1) % bins]
    d = (a - c) / (2 * (a - 2 * b + c)) if (a - 2 * b + c) != 0 else 0.0
    d = max(-0.5, min(0.5, d))
    at = ((i + 0.5 + d) / bins * period - LATENCY) % period
    clarity = float(sm.max() / (sm.mean() + 1e-12))
    return at, clarity


def best_period(t, e, around, spread):
    """The beat's period near "around" (seconds), within +-spread (a part
    of it): searched coarsely, then finely."""
    lo, hi = around * (1 - spread), around * (1 + spread)
    cands = np.linspace(lo, hi, 241)
    scores = np.array([sharpness(t, e, p) for p in cands])
    best = cands[int(np.argmax(scores))]
    step = cands[1] - cands[0]
    fine = np.linspace(best - step, best + step, 41)
    fs = np.array([sharpness(t, e, p, bins=96) for p in fine])
    return float(fine[int(np.argmax(fs))]), float(scores.max())


def wrap(x, period):
    """A place in a beat as an error: -period/2 to period/2."""
    return (x + period / 2) % period - period / 2


def onsets(t, e):
    """The moments sounds begin: peaks of the envelope, each placed to a
    fraction of a frame. (times, strengths)."""
    if len(e) < 3 or e.max() <= 0:
        return np.zeros(0), np.zeros(0)
    peak = (e[1:-1] > e[:-2]) & (e[1:-1] >= e[2:]) & (e[1:-1] > 0.08 * e.max())
    i = np.nonzero(peak)[0] + 1
    a, b, c = e[i - 1], e[i], e[i + 1]
    den = a - 2 * b + c
    d = np.where(den != 0, (a - c) / (2 * np.where(den != 0, den, 1)), 0.0)
    d = np.clip(d, -0.5, 0.5)
    step = t[1] - t[0]
    return t[i] + d * step - LATENCY, b


def fit_grid(ons, w, period, at, fixed=False, rounds=4):
    """The beat grid at + k * period that the onsets near it fit best
    (least squares, weighted by strength). Onsets between the beats are
    left out. With fixed, only "at" moves. Returns (period, at, the
    onsets used (a mask), the weighted spread of what was used, in
    seconds)."""
    used = np.zeros(len(ons), bool)
    spread = 1.0
    for _ in range(rounds):
        k = np.round((ons - at) / period)
        r = ons - at - k * period
        used = np.abs(r) < min(0.035, period / 8)
        if used.sum() < 3:
            return period, at, used, 1.0
        ww = w[used]
        if fixed or len(set(k[used])) < 2:
            at = at + float(np.average(r[used], weights=ww))
        else:
            A = np.stack([np.ones(used.sum()), k[used]], axis=1) * np.sqrt(ww)[:, None]
            y = ons[used] * np.sqrt(ww)
            sol = np.linalg.lstsq(A, y, rcond=None)[0]
            at, period = float(sol[0]), float(sol[1])
        k = np.round((ons - at) / period)
        r = ons - at - k * period
        spread = float(np.sqrt(np.average(r[used] ** 2, weights=ww)))
    return period, at, used, spread


def analyse(x, rate, stated_bpm, beats, file_bpm):
    """One loop. x: its samples (mono, at rate); stated_bpm: the tempo it
    was given; beats, file_bpm: how Sona Studio plays it now (library.py).
    Returns what was found, its class and, when sure, the correction:
    {"class", "clarity", "tempo" (found), "late_ms" (+ late, - early),
     "drift_ms" (over one time round), "error_ms" (the worst), "fix":
     {"file_bpm", "beats", "start"} or None, "half_or_double"}."""
    seconds = len(x) / rate
    t, e = envelope(x, rate)
    out = {"seconds": round(seconds, 4), "fix": None, "half_or_double": False}
    if len(e) < 32 or not stated_bpm or not beats or not file_bpm or e.sum() <= 0:
        out.update({"class": "uncertain", "why": "too short or silent", "clarity": 0.0})
        return out
    p0 = 60.0 / file_bpm                     # the beat as it is played now
    # A first guess, near the tempo it was given: the period at which the
    # envelope folds most sharply, and where its peak is.
    p_guess, _score = best_period(t, e, 60.0 / stated_bpm, TEMPO_SEARCH)
    at_guess, clarity = phase(t, e, p_guess)
    out["clarity"] = round(clarity, 2)
    ons, w = onsets(t, e)
    p_found, at, used, spread = fit_grid(ons, w, p_guess, at_guess)
    if not (0.85 * p_guess < p_found < 1.15 * p_guess):
        p_found, at, used, spread = p_guess, at_guess, used, 1.0
    out["tempo"] = round(60.0 / p_found, 3)
    # Is the found tempo a whole number of beats in the file? Then it is
    # cut cleanly at that tempo, and the file's length gives it exactly.
    exact = seconds / p_found
    n_found = max(1, int(round(exact)))
    clean = abs(exact - n_found) <= max(0.06, 0.004 * n_found)
    p_true = seconds / n_found if clean else p_found
    p_true, at, used, spread = fit_grid(ons, w, p_true, at, fixed=True)
    # The tempo as it is played now is kept unless the found one fits the
    # onsets clearly better: a loop is not made faster or slower on a
    # hunch.
    if abs(p_true - p0) > 1e-9:
        p_k, at_k, used_k, spread_k = fit_grid(ons, w, p0, phase(t, e, p0)[0], fixed=True)
        whole_bars = clean and (n_found % 4 == 0 or n_found <= 2) and abs(exact - n_found) <= 0.03
        fine_tune = not clean and abs(p_found / p0 - 1) <= 0.03
        if used_k.sum() >= 3 and w[used_k].sum() >= TEMPO_EVIDENCE * w[used].sum():
            p_true, at, used, spread = p_k, at_k, used_k, spread_k
            exact, n_found = seconds / p0, beats
            clean = abs(exact - beats) <= max(0.06, 0.004 * beats)
        elif not (whole_bars or fine_tune):
            # The tempo it was given does not fit, and no other tempo
            # fits well enough to be sure of: left as it is.
            out.update({"class": "uncertain", "why": "its tempo is unclear", "clarity": round(clarity, 2),
                        "tempo": round(60.0 / p_found, 3), "length_beats": round(exact, 3)})
            return out
    if abs(wrap(at, p_true)) > p_true / 4:
        # The grid between the beats fits as well? A loop begins on a
        # beat, so the one nearer the start is taken.
        p2, at2, used2, spread2 = fit_grid(ons, w, p_true, at + p_true / 2, fixed=True)
        if used2.sum() >= 4 and w[used2].sum() >= 0.6 * w[used].sum():
            at, used, spread = at2, used2, spread2
    start = wrap(at, p_true)                 # + late, - early
    # The two halves of the loop must put the beat in the same place.
    half = seconds / 2
    agree = None
    if used.sum() >= 4:
        firsts = used & (ons < half)
        seconds_ = used & (ons >= half)
        if firsts.sum() >= 2 and seconds_.sum() >= 2:
            k = np.round((ons - at) / p_true)
            r = ons - at - k * p_true
            agree = abs(float(np.average(r[firsts], weights=w[firsts]) - np.average(r[seconds_], weights=w[seconds_])))
    out["halves_ms"] = None if agree is None else round(agree * 1000, 1)
    out["spread_ms"] = round(spread * 1000, 1)
    out["on_beat"] = int(used.sum())
    # Half or double: the places between the beats as strong as the beats.
    k2 = np.round((ons - at - p_true / 2) / p_true)
    between = np.abs(ons - at - p_true / 2 - k2 * p_true) < min(0.035, p_true / 8)
    if used.any():
        out["half_or_double"] = bool(w[between].sum() > 0.85 * w[used].sum())
    # How Sona Studio plays it now: beat k at k * p0 from the start of
    # the file, for "beats" beats, then round again. Where it really is:
    # start + k * p_true. The worst error over one time round:
    drift = beats * (p_true - p0)
    worst = max(abs(start), abs(start + drift))
    out.update({"late_ms": round(start * 1000, 1), "drift_ms": round(drift * 1000, 1),
                "error_ms": round(worst * 1000, 1), "length_beats": round(exact, 3),
                "clean": bool(clean)})
    known = spread / np.sqrt(max(1, used.sum()))
    out["known_ms"] = round(known * 1000, 2)
    sure = (clarity >= MIN_CLARITY and agree is not None and agree * 1000 <= MAX_HALVES_MS
            and used.sum() >= 4 and spread * 1000 <= MAX_SPREAD_MS and known * 1000 <= MAX_ERROR_MS)
    if not sure:
        out["class"] = "uncertain"
        out["why"] = ("no clear beat" if clarity < MIN_CLARITY or used.sum() < 4 or agree is None
                      else "its beats are loose" if spread * 1000 > MAX_SPREAD_MS or known * 1000 > MAX_ERROR_MS
                      else "its halves do not agree")
        return out
    room = (seconds - max(0.0, start)) / p_true
    if worst * 1000 <= OK_MS:
        if not clean and beats % 4 and room >= 4 and int(room // 4) * 4 != beats:
            # On the beat, but not cut on one: a tail of reverb after the
            # last bar made it go round after an odd number of beats.
            out["class"] = "length"
            out["fix"] = {"file_bpm": round(60.0 / p_true, 4), "beats": int(room // 4) * 4, "start": 0.0}
            return out
        out["class"] = "ok"
        return out
    if spread * 1000 > FIX_SPREAD_MS:
        # Off, but its beats are too loose to say by how much: rendered
        # against the click, such loops were no better put "right".
        out["class"] = "uncertain"
        out["why"] = "its beats are loose"
        return out
    out["class"] = "tempo" if abs(drift) * 1000 > OK_MS else ("late" if start > 0 else "early")
    if abs(start) * 1000 > MAX_SHIFT_MS or abs(start) > MAX_SHIFT_PART * p_true:
        # The beat is far from the start: a pickup, or a loop that begins
        # off the beat on purpose. Not changed.
        out["class"] = "uncertain"
        out["why"] = "its first beat is far from the start"
        return out
    if clean:
        new_beats = n_found
    else:
        # Not cut on a beat (a tail of reverb after the last bar, say):
        # it goes round after its last whole bar.
        new_beats = int(room // 4) * 4 if room >= 4 else max(1, int(room))
    out["fix"] = {"file_bpm": round(60.0 / p_true, 4), "beats": int(new_beats),
                  "start": round(float(start), 4) if abs(start) * 1000 > OK_MS / 3 else 0.0}
    return out


def _one(args):
    path, loop = args
    try:
        x = decode(path)
    except (OSError, subprocess.CalledProcessError):
        return loop["fs_id"], {"class": "uncertain", "why": "could not be read", "fix": None}
    return loop["fs_id"], analyse(x, RATE, loop.get("bpm"), loop.get("beats"), loop.get("file_bpm"))


def table(results, loops):
    """The file Sona Studio reads: loops checked, loops uncertain, and the
    corrections, by Freesound id."""
    ok, uncertain, fixed = [], [], {}
    for lp in loops:
        r = results.get(lp["fs_id"])
        if r is None:
            continue
        if r.get("fix"):
            f = dict(r["fix"])
            f["was"] = r["class"]
            fixed[str(lp["fs_id"])] = f
        elif r["class"] == "ok":
            ok.append(lp["fs_id"])
        else:
            uncertain.append(lp["fs_id"])
    return {"format": "sona-studio-loop-timing", "version": 1,
            "about": "Made by sona-studio/tools/loop-timing.py from the Freesound Loop Dataset loops that "
                     "Sona Studio keeps. ok: on the beat as they are. fixed: tempo (file_bpm), length in "
                     "beats and start (seconds into the file where the first beat is; less than 0: "
                     "before the file ends) found by listening. uncertain: no clear beat; left as they are.",
            "thresholds": {"ok_ms": OK_MS, "max_shift_ms": MAX_SHIFT_MS, "max_shift_part": MAX_SHIFT_PART,
                           "min_clarity": MIN_CLARITY, "max_halves_ms": MAX_HALVES_MS,
                           "max_spread_ms": MAX_SPREAD_MS, "fix_spread_ms": FIX_SPREAD_MS, "max_error_ms": MAX_ERROR_MS, "tempo_evidence": TEMPO_EVIDENCE,
                           "tempo_search": TEMPO_SEARCH},
            "ok": sorted(ok), "uncertain": sorted(uncertain),
            "fixed": dict(sorted(fixed.items(), key=lambda kv: int(kv[0])))}


def report(results, loops):
    """A plain summary of what was found."""
    classes = {}
    for r in results.values():
        classes[r["class"]] = classes.get(r["class"], 0) + 1
    fixed = [r for r in results.values() if r.get("fix")]
    late = [r["late_ms"] for r in fixed if r["class"] in ("late", "early")]
    drift = [abs(r["drift_ms"]) for r in fixed if r["class"] == "tempo"]
    hd = sum(1 for r in results.values() if r.get("half_or_double") and r["class"] != "uncertain")
    lines = [f"Loops checked: {len(results)}"]
    for k in ("ok", "late", "early", "tempo", "length", "uncertain"):
        lines.append(f"  {k}: {classes.get(k, 0)}")
    lines.append(f"Corrected: {len(fixed)}")
    if late:
        lines.append(f"  start moved: {len(late)}, median {np.median(np.abs(late)):.1f} ms, "
                     f"90th percentile {np.percentile(np.abs(late), 90):.1f} ms")
    if drift:
        lines.append(f"  tempo corrected: {len(drift)}, drift over one time round before: median "
                     f"{np.median(drift):.1f} ms, 90th percentile {np.percentile(drift, 90):.1f} ms")
    whys = {}
    for r in results.values():
        if r["class"] == "uncertain":
            whys[r.get("why", "")] = whys.get(r.get("why", ""), 0) + 1
    for k, v in sorted(whys.items(), key=lambda kv: -kv[1]):
        lines.append(f"  uncertain because {k}: {v}")
    lines.append(f"Beats between the beats as strong as the beats (the tempo may be half or double; "
                 f"not changed): {hd}")
    return "\n".join(lines) + "\n"


def main(argv):
    import argparse
    import multiprocessing
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("library")
    ap.add_argument("out")
    ap.add_argument("--report")
    ap.add_argument("--details", help="every loop's findings, as JSON lines")
    ap.add_argument("--only")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    a = ap.parse_args(argv)
    with open(os.path.join(a.library, "index.json"), encoding="utf-8") as f:
        loops = json.load(f)["loops"]
    if a.only:
        want = {int(x) for x in a.only.split(",")}
        loops = [lp for lp in loops if lp["fs_id"] in want]
    jobs = [(os.path.join(a.library, lp["file"]), lp) for lp in loops]
    results = {}
    with multiprocessing.Pool(a.workers) as pool:
        for n, (fs_id, r) in enumerate(pool.imap_unordered(_one, jobs, chunksize=8), 1):
            results[fs_id] = r
            if n % 500 == 0:
                print(f"{n} of {len(jobs)}", file=sys.stderr)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(table(results, loops), f, separators=(",", ":"))
        f.write("\n")
    text = report(results, loops)
    print(text, end="")
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(text)
    if a.details:
        with open(a.details, "w", encoding="utf-8") as f:
            for lp in loops:
                if lp["fs_id"] in results:
                    f.write(json.dumps({"id": lp["fs_id"], "name": lp["name"], "bpm": lp.get("bpm"),
                                        "beats": lp.get("beats"), "file_bpm": lp.get("file_bpm"),
                                        "category": lp.get("category"), **results[lp["fs_id"]]}) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
