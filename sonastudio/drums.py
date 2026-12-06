"""Sona Studio's own drum kit, made from nothing but numbers.

Every sound is worked out here (a falling sine for the kick, filtered
noise for snare and cymbals and so on), so the kit has no licence of
anyone else's and is the same on every computer. The package makes the
files once, when it is built:

    python3 -m sonastudio.drums FOLDER

Each sound sits on the note General MIDI gives it, so loops can say
"kick" and "snare" and any General MIDI drum instrument plays them too.
"""

import math
import os
import random
import struct
import sys
import wave

RATE = 44100

# name: (General MIDI note, spoken name)
KIT = {
    "kick": (36, "kick"),
    "rim": (37, "rim click"),
    "snare": (38, "snare"),
    "clap": (39, "clap"),
    "hat": (42, "closed hi-hat"),
    "tom-low": (45, "low tom"),
    "open-hat": (46, "open hi-hat"),
    "tom-high": (48, "high tom"),
    "crash": (49, "crash cymbal"),
    "ride": (51, "ride cymbal"),
    "shaker": (70, "shaker"),
}


def _noise(seed):
    rnd = random.Random(seed)
    return lambda: rnd.uniform(-1.0, 1.0)


def _env(t, attack, decay):
    if t < attack:
        return t / attack
    return math.exp(-(t - attack) / decay)


def _highpass(samples, amount):
    """A plain one-pole high-pass: the higher "amount" (0 to 1), the
    brighter what is left."""
    out, prev_in, prev_out = [], 0.0, 0.0
    for x in samples:
        y = amount * (prev_out + x - prev_in)
        out.append(y)
        prev_in, prev_out = x, y
    return out


def _lowpass(samples, amount):
    out, y = [], 0.0
    for x in samples:
        y += amount * (x - y)
        out.append(y)
    return out


def kick(n):
    out, phase = [], 0.0
    for i in range(n):
        t = i / RATE
        freq = 48 + 110 * math.exp(-t / 0.045)
        phase += 2 * math.pi * freq / RATE
        click = math.exp(-t / 0.002) * 0.3
        out.append((math.sin(phase) + click) * _env(t, 0.001, 0.28))
    return out


def snare(n):
    noise = _noise(38)
    body, phase = [], 0.0
    for i in range(n):
        t = i / RATE
        phase += 2 * math.pi * 185 / RATE
        body.append(math.sin(phase) * _env(t, 0.001, 0.06) * 0.6)
    hiss = _highpass([noise() * _env(i / RATE, 0.001, 0.13) for i in range(n)], 0.85)
    return [b + h * 0.8 for b, h in zip(body, hiss)]


def clap(n):
    noise = _noise(39)
    out = []
    for i in range(n):
        t = i / RATE
        # three quick hands, then the room
        hit = sum(_env(t - d, 0.0005, 0.008) for d in (0.0, 0.011, 0.022) if t >= d)
        tail = _env(t - 0.022, 0.001, 0.12) if t >= 0.022 else 0.0
        out.append(noise() * (hit * 0.7 + tail * 0.5))
    return _lowpass(_highpass(out, 0.9), 0.5)


def metal(n, decay, seed, brightness=0.96, ring=0.4):
    """Cymbals: noise and six square waves at odd ratios, the way the old
    drum machines made them."""
    noise = _noise(seed)
    ratios = (2.0, 3.0, 4.16, 5.43, 6.79, 8.21)
    out = []
    for i in range(n):
        t = i / RATE
        sq = sum(1.0 if math.sin(2 * math.pi * 40 * r * t) > 0 else -1.0 for r in ratios) / 6
        out.append((noise() * (1 - ring) + sq * ring) * _env(t, 0.0005, decay))
    return _highpass(out, brightness)


def tom(n, high, low):
    out, phase = [], 0.0
    for i in range(n):
        t = i / RATE
        freq = low + (high - low) * math.exp(-t / 0.08)
        phase += 2 * math.pi * freq / RATE
        out.append(math.sin(phase) * _env(t, 0.001, 0.22))
    return out


def rim(n):
    noise = _noise(37)
    out, phase = [], 0.0
    for i in range(n):
        t = i / RATE
        phase += 2 * math.pi * 820 / RATE
        out.append((math.sin(phase) * 0.7 + noise() * 0.3) * _env(t, 0.0003, 0.018))
    return _highpass(out, 0.9)


def shaker(n):
    noise = _noise(70)
    return _highpass([noise() * _env(i / RATE, 0.012, 0.05) for i in range(n)], 0.97)


def _sounds():
    return {
        "kick": (kick(int(RATE * 0.6)), 0.95),
        "rim": (rim(int(RATE * 0.15)), 0.5),
        "snare": (snare(int(RATE * 0.5)), 0.8),
        "clap": (clap(int(RATE * 0.5)), 0.75),
        "hat": (metal(int(RATE * 0.15), 0.035, 42), 0.35),
        "tom-low": (tom(int(RATE * 0.6), 150, 95), 0.8),
        "open-hat": (metal(int(RATE * 0.7), 0.25, 46), 0.35),
        "tom-high": (tom(int(RATE * 0.5), 240, 160), 0.75),
        "crash": (metal(int(RATE * 2.0), 0.75, 49, 0.93, 0.25), 0.4),
        "ride": (metal(int(RATE * 1.4), 0.5, 51, 0.9, 0.6), 0.3),
        "shaker": (shaker(int(RATE * 0.2)), 0.3),
    }


def write(path, samples, level):
    peak = max(abs(s) for s in samples) or 1.0
    scale = level / peak * 32767
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-32767, min(32767, s * scale)))) for s in samples))


def make(folder):
    os.makedirs(folder, exist_ok=True)
    for name, (samples, level) in _sounds().items():
        # The last few milliseconds fade to nothing, so no sound ends in a click.
        fade = int(RATE * 0.005)
        for i in range(fade):
            samples[-1 - i] *= i / fade
        write(os.path.join(folder, name + ".wav"), samples, level)


def sound(folder):
    """The drum kit, the way the engine wants a sound."""
    return {"kind": "sampler",
            "samples": [{"path": os.path.join(folder, name + ".wav"), "note": note}
                        for name, (note, _) in KIT.items()]}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    make(sys.argv[1])
