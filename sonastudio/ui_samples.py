"""Getting sampled instruments, for the window (samples.py has the work).

The job belongs to the main window, so it goes on when the Sounds window
is closed, and after Sona Studio was closed it goes on the next time. Only
one collection is got at a time. Progress is said every 5 percent; the
main window's status line shows it more often (as for the loop library).
"""

from gi.repository import GLib

from . import samples


def start_if_unfinished(win):
    """At the start: goes on with a collection that was being got."""
    cid = samples.Job.unfinished()
    if cid and not samples.has(cid):
        coll = samples.collection(cid)
        start(win, make_job(win, cid), f"Going on with getting {coll['name']}, from where it stopped.")


def getting(win):
    """The collection being got now, or None."""
    job = getattr(win, "samples_job", None)
    return job.cid if job is not None and job.running() else None


def get_or_stop(win, cid):
    """Enter on a collection's line in the Sounds window: asks, then gets
    it; on the one being got, asks whether to stop."""
    job = getattr(win, "samples_job", None)
    coll = samples.collection(cid)
    if coll is None:
        return
    if job is not None and job.running():
        if job.cid == cid:
            if win.ask_choice(f"Stop getting {coll['name']}? What was downloaded is kept, and it goes on from "
                              "there next time.", [("Go on", False), ("Stop", True)]) is True:
                job.stop()
            return
        other = samples.collection(job.cid)
        win.say(f"{other['name']} are being got now. One collection at a time: choose this one when that is done.")
        return
    if samples.has(cid):
        win.say(f"{coll['name']} are already here.")
        return
    job = make_job(win, cid)
    problem = job.check_space()
    if problem:
        win.say(problem)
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
                + "You can go on making music meanwhile; if Sona Studio is closed, it goes on from there next time.")
    if win.ask_choice(question, [("Cancel", False), ("Get it", True)]) is True:
        start(win, job)


def make_job(win, cid):
    def say(words):
        GLib.idle_add(lambda: win.say(words) and False)

    def status(words):
        GLib.idle_add(lambda: win.set_job_status(words) and False)

    def done(ok):
        GLib.idle_add(lambda: on_done(win, ok) and False)
    return samples.Job(cid, say, status, done)


def start(win, job, words=None):
    win.samples_job = job
    win.say(words or f"Getting {job.coll['name']}. Progress is said every 5 percent.")
    win.set_job_status(f"Getting {job.coll['name']}.")
    job.start()
    changed(win)


def on_done(win, ok):
    win.set_job_status("")
    job = win.samples_job
    if job is not None and not job.running():
        win.samples_job = None
    if ok:
        win.sync()          # a song that waited for these instruments hears them now
    changed(win)


def changed(win):
    """The Sounds window, if it is open, shows what there is now."""
    if getattr(win, "kind", None) == ("instruments", None):
        win.instruments.show()      # Instruments in Loop kinds (ui_instruments.py)
    dialog = getattr(win, "sounds_dialog", None)
    if dialog is not None and dialog.get_visible():
        dialog.samples_changed()


def stop_for_closing(win):
    job = getattr(win, "samples_job", None)
    if job is not None and job.running():
        job.stop(closing=True)
        job.thread.join(3)

