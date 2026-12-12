"""Adds to the part at the playhead the same notes an octave higher."""

# A Sona Studio script: on the track you are on, the part at the playhead
# gets each of its notes again, twelve semitones higher (a doubling, as
# strings and pianos often play). Notes that would go above the top are
# left out. One Undo takes it back.


def run(studio):
    track = studio.track
    if track is None:
        studio.say("The song is empty.")
        return
    clip = track.clip_at(studio.playhead)
    if clip is None or clip.kind != "part":
        studio.say(f"There is no part at the playhead on {track.name}. "
                   "A loop becomes a part once a note of it is changed in the Notes list, F2.")
        return
    doubled = 0
    for note in list(clip.notes):
        if note.pitch + 12 <= 127:
            clip.add_note(note.pitch + 12, note.beat, note.length, note.velocity)
            doubled += 1
    studio.say(f"{clip.name}: {doubled} notes doubled an octave higher.")
