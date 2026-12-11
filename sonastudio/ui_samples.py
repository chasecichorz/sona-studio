"""Getting sampled instruments, for the window (samples.py has the work).

The jobs belong to the main window, so they go on when the Sounds window
is closed, and after Sona Studio was closed they go on the next time.
Several collections can be got at the same time (MAX_AT_ONCE; the others
wait their turn), and "Get everything" asks for every one that is not
here. With one download, its progress is said every 5 percent; with
several, all of them in one sentence now and then ("3 downloads: 40, 12
and 5 percent"), never one voice over another. The main window's status
line shows it more often (as for the loop library).
"""

import os
import time

from gi.repository import GLib

from . import library, samples

MAX_AT_ONCE = 3         # collections downloaded at the same time; the rest wait
SAY_EVERY = float(os.environ.get("SONA_STUDIO_SAY_EVERY") or 20)    # seconds between sentences about several
ALL = "*"               # the line "Get everything"


def jobs(win):
    """{collection: job} of the jobs started (running or not yet ended)."""
    if not hasattr(win, "samples_jobs"):
        win.samples_jobs = {}
    return win.samples_jobs


def queue(win):
    """The collections waiting their turn, in order."""
    if not hasattr(win, "samples_queue"):
        win.samples_queue = []
    return win.samples_queue


def running(win):
    return {cid: j for cid, j in jobs(win).items() if j.running()}


def start_if_unfinished(win):
    """At the start: goes on with the collections that were being got, or
    waiting their turn."""
    waiting = [cid for cid in samples.Job.unfinished() if not samples.has(cid)]
    if not waiting:
        return
    names = [samples.collection(cid)["name"] for cid in waiting]
    for cid in waiting:
        enqueue(win, cid)
    win.say("Going on with getting " + and_list(names) + ", from where it stopped.")
    pump(win)


def getting(win):
    """What the Sounds window shows: {collection: percent} for those being
    got (None before the download has begun), and "waiting" for those
    waiting their turn."""
    out = {cid: j.percent for cid, j in running(win).items()}
    for cid in queue(win):
        out.setdefault(cid, "waiting")
    return out


def and_list(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def get_or_stop(win, cid):
    """Enter on a collection's line in the Sounds window: asks, then gets
    it; on one being got or waiting, asks whether to stop."""
    if cid == ALL:
        get_everything(win)
        return
    coll = samples.collection(cid)
    if coll is None:
        return
    job = running(win).get(cid)
    if job is not None or cid in queue(win):
        what = "Stop getting" if job is not None else "Take off the list"
        if win.ask_choice(f"{what} {coll['name']}? What was downloaded is kept, and it goes on from "
                          "there when it is chosen again.", [("Go on", False), ("Stop", True)]) is True:
            stop_one(win, cid)
        return
    if samples.has(cid):
        win.say(f"{coll['name']} are already here.")
        return
    job = make_job(win, cid)
    problem = job.check_space()
    if problem:
        win.say(problem)
        return
    if samples.is_grooves(coll):
        if win.ask_choice(grooves_question(coll, job), [("Cancel", False), ("Get them", True)]) is True:
            enqueue(win, cid)
            pump(win, said=f"Getting {coll['name']}.")
        return
    licences = sorted({p["license"] for p in coll["packs"]})
    credit = any(lc != "CC0" for lc in licences)
    question = (f"Get {coll['name']}? {coll['about'][0].upper()}{coll['about'][1:]}. "
                f"The download is {samples.size_words(samples.download_bytes(coll))}, from the people who "
                f"recorded them; about {samples.size_words(samples.kept_bytes(coll))} stays. "
                + ("That is big: on a slow internet connection it can take some hours, and it needs about "
                   f"{samples.size_words(job.space_needed()[0])} free while it is got and made ready. "
                   if samples.download_bytes(coll) >= 2e9 else "")
                + ("Some of them ask to be credited when you share a song made with them; Sona Studio writes the "
                   "credits for you when you export. " if credit else
                   "They were given to everyone: use them in any music, shared or sold. ")
                + "You can go on making music meanwhile, and get others at the same time; if Sona Studio is "
                  "closed, it goes on from there next time.")
    if win.ask_choice(question, [("Cancel", False), ("Get it", True)]) is True:
        enqueue(win, cid)
        pump(win, said=f"Getting {coll['name']}.")


def grooves_question(coll, job=None):
    """What is asked before the played grooves are got."""
    pack = coll["packs"][0]
    return (f"Get {coll['name']}? {coll['about'][0].upper()}{coll['about'][1:]}. The download is "
            f"{samples.size_words(samples.download_bytes(coll))}, from {pack['by'].split(':')[0]}; about "
            f"{samples.size_words(samples.kept_bytes(coll))} stays. They are free to use in any music, shared or "
            f"sold, with a credit ({pack['license']}): Sona Studio writes it into the credits file when you export. "
            "You can go on making music meanwhile.")


def everything_words(folder=None, busy=()):
    """(collections not here, what Get everything says before it asks).
    It says the whole size and the room there is, and warns plainly when
    it will not fit; it does not refuse. busy: those being got already."""
    wanted = [c for c in samples.instrument_collections() if not samples.has(c["id"], folder) and c["id"] not in busy]
    if not wanted:
        return wanted, ("Every collection of sampled instruments is here already, or being got." if busy else
                        "Every collection of sampled instruments is here already.")
    download = sum(samples.download_bytes(c) for c in wanted)
    keep = sum(samples.kept_bytes(c) for c in wanted)
    need = sum(samples.Job(c["id"], lambda w: None, folder=folder).space_needed()[0] for c in wanted)
    free = library.free_bytes(folder or samples.samples_dir())
    words = (f"Get everything: {len(wanted)} collection{'s' if len(wanted) != 1 else ''} of sampled instruments "
             f"that are not here yet. The downloads are {samples.size_words(download)} in all; about "
             f"{samples.size_words(keep)} stays. There are {samples.size_words(free)} free on this computer. ")
    if free < need:
        words += (f"That is not enough: it needs about {samples.size_words(need)} free while they are got and made "
                  "ready. Some of them will stop when the disk is full; what was downloaded is kept, and they can go "
                  "on once there is room. ")
    words += (f"{MAX_AT_ONCE} are got at a time, the others wait their turn, and all of them go on after Sona Studio "
              "is closed and opened again.")
    return wanted, words


def get_everything(win):
    wanted, words = everything_words(busy=set(running(win)) | set(queue(win)))
    if not wanted:
        win.say(words)
        return
    if win.ask_choice(words + " Get them all?", [("Cancel", False), ("Get them all", True)]) is not True:
        return
    for c in wanted:
        enqueue(win, c["id"], force=True)
    pump(win, said=f"Getting {len(wanted)} collections, {MAX_AT_ONCE} at a time.")


def enqueue(win, cid, force=False):
    if cid in queue(win) or cid in running(win):
        return
    queue(win).append(cid)
    if force:
        forced(win).add(cid)
    samples.Job(cid, lambda w: None).queued()      # (remembered, should Sona Studio be closed meanwhile)


def forced(win):
    if not hasattr(win, "samples_forced"):
        win.samples_forced = set()
    return win.samples_forced


def pump(win, said=None):
    """Starts waiting collections while fewer than MAX_AT_ONCE are got."""
    started = []
    while queue(win) and len(running(win)) < MAX_AT_ONCE:
        cid = queue(win).pop(0)
        if samples.has(cid):
            continue
        job = make_job(win, cid, force=cid in forced(win))
        jobs(win)[cid] = job
        job.start()
        started.append(job.coll["name"])
    if said:
        win.say(said + (" Progress is said now and then." if len(running(win)) > 1 else
                        " Progress is said every 5 percent."))
    show_status(win)
    changed(win)


def stop_one(win, cid):
    if cid in queue(win):
        queue(win).remove(cid)
        samples.Job(cid, lambda w: None)._stage("stopped")
        win.say(f"{samples.collection(cid)['name']} is taken off the list.")
        changed(win)
        return
    job = running(win).get(cid)
    if job is not None:
        job.stop()


def make_job(win, cid, force=False):
    def say(words):
        GLib.idle_add(lambda: win.say(words) and False)

    def status(_words):
        GLib.idle_add(lambda: show_status(win) and False)

    def percent(_pct):
        GLib.idle_add(lambda: progress_said(win) and False)

    def done(ok):
        GLib.idle_add(lambda: on_done(win, cid, ok) and False)
    return samples.Job(cid, say, status, done, on_percent=percent, force=force)


def progress_words(win):
    """One sentence for every download under way."""
    now = [j for j in running(win).values() if j.percent is not None]
    if not now:
        return None
    if len(now) == 1:
        return f"{now[0].coll['name']}: {now[0].percent} percent downloaded."
    words = f"{len(now)} downloads: " + and_list([str(j.percent) for j in now]) + " percent."
    waiting = len(queue(win))
    return words + (f" {waiting} more waiting." if waiting else "")


def progress_said(win):
    """Called when a download's percent changed: says it, every 5 percent
    with one download, and now and then for several."""
    now = [j for j in running(win).values() if j.percent is not None]
    show_status(win)
    refresh_lines(win)
    if not now:
        return
    last = getattr(win, "samples_said", (0.0, {}))
    if len(running(win)) == 1:
        j = now[0]
        before = last[1].get(j.cid, -1)
        if j.percent // 5 != before // 5:
            win.say(progress_words(win))
            last = (time.monotonic(), dict(last[1], **{j.cid: j.percent}))
    elif time.monotonic() - last[0] >= SAY_EVERY:
        win.say(progress_words(win))
        last = (time.monotonic(), {j.cid: j.percent for j in now})
    win.samples_said = last


def refresh_lines(win, every=3.0):
    """The lines of the collections being got, in the Sounds window, show
    their progress: every few seconds, and not the line that has the focus
    (a screen reader would read it out at every change; it is read anew
    when the focus comes to it)."""
    if time.monotonic() - getattr(win, "samples_refreshed", 0.0) < every:
        return
    win.samples_refreshed = time.monotonic()
    dialog = getattr(win, "sounds_dialog", None)
    if dialog is None or not dialog.get_visible() or dialog.search.get_text().strip():
        return
    kind = dialog.current_kind()
    if not kind or kind.get("action") != "samples":
        return
    from . import sounds
    labels = {ln["collection"]: ln["label"] for ln in sounds.get_lines(samples.installed(), getting(win))}
    focused = dialog.sound_list.get_selected_row() if dialog.inside(dialog.sound_list) else None
    for i in range(len(dialog.shown)):
        row = dialog.sound_list.get_row_at_index(i)
        sound = dialog.shown[i]
        text = labels.get(sound.get("collection"))
        if row is None or row is focused or not text or text == sound["label"]:
            continue
        sound["label"] = text
        dialog.set_row_text(row, text)


def show_status(win):
    now = list(running(win).values())
    if not now:
        win.set_job_status("")
    elif len(now) == 1:
        j = now[0]
        win.set_job_status(f"Getting {j.coll['name']}" + (f": {j.percent} percent." if j.percent is not None else "."))
    else:
        waiting = len(queue(win))
        win.set_job_status(f"Getting {len(now)} collections: "
                           + ", ".join(f"{j.coll['name']} {j.percent if j.percent is not None else 0} percent"
                                       for j in now) + "." + (f" {waiting} waiting." if waiting else ""))


def on_done(win, cid, ok):
    job = jobs(win).get(cid)
    if job is not None and not job.running():
        jobs(win).pop(cid, None)
    forced(win).discard(cid)
    if ok:
        win.sync()          # a song that waited for these instruments hears them now
    pump(win)               # the next one waiting


def changed(win):
    """The Sounds window, if it is open, shows what there is now."""
    if getattr(win, "kind", None) == ("instruments", None):
        win.instruments.show()      # Instruments in the Library (ui_instruments.py)
    if getattr(win, "kind", None) == ("grooves", None):
        win.grooves.downloads_changed()     # Played grooves (ui_grooves.py)
    dialog = getattr(win, "sounds_dialog", None)
    if dialog is not None and dialog.get_visible():
        dialog.samples_changed()


def stop_for_closing(win):
    for job in running(win).values():
        job.stop(closing=True)
    for job in list(running(win).values()):
        job.thread.join(3)
