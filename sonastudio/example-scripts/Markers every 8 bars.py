"""Puts a marker at the start of every eighth bar: Bar 1, Bar 9, Bar 17..."""

# A Sona Studio script. Sona Studio calls run() with the song as "studio"
# (the guide's section "Scripts" lists everything it has). One Undo takes
# the whole script back.


def run(studio):
    last_bar = 1
    for track in studio.tracks:
        for clip in track.clips:
            last_bar = max(last_bar, studio.bar_of(clip.end - 0.001))

    added = 0
    for bar in range(1, last_bar + 1, 8):
        studio.add_marker(f"Bar {bar}", studio.beat_of_bar(bar))
        added += 1

    studio.say(f"{added} marker{'s' if added != 1 else ''}, every 8 bars to bar {last_bar}.")
