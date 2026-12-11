"""Talking to sona-studio-engine: one JSON object a line, each way.

    engine = Engine()                       # answers on the reader's thread
    engine.send("play", on_done, from_=0)   # answer given to on_done
    answer = engine.call("state")           # waits for the answer

The window gives "on_main", which hands each answer to GTK's main loop.
"""

import json
import os
import subprocess
import threading


class Engine:
    def __init__(self, program=None, on_main=None, on_event=None, env=None, stderr=None,
                 gone_error="The sound engine stopped."):
        # gone_error: the "error" of the answers that never came because
        # the engine stopped (the window gives "", and says what happened
        # once, itself: guard.py).
        self.gone_error = gone_error
        self.on_main = on_main or (lambda f, m: f(m))
        self.on_event = on_event or (lambda m: None)
        self.next_id = 0
        self.waiting = {}
        self.lock = threading.Lock()
        self.ready = threading.Event()
        self.gone = False
        program = program or os.environ.get("SONA_STUDIO_ENGINE") or "sona-studio-engine"
        # Plugins made with Qt (synthv1, instrumentpacks.py) make
        # a Qt application of their own when they are loaded, and stop the
        # engine when Qt finds no display to open it on (as in the checks).
        # Sona Studio never shows a plugin's window, so Qt is told to draw
        # nowhere.
        env = dict(os.environ if env is None else env)
        env.setdefault("QT_QPA_PLATFORM", "offscreen")
        self.proc = subprocess.Popen([program], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=stderr, text=True, bufsize=1, env=env)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("event") == "ready":
                self.ready.set()
            with self.lock:
                done, direct = self.waiting.pop(msg.get("id"), (None, False))
            if done and direct:
                done(msg)
            elif done:
                self.on_main(done, msg)
            elif "event" in msg:
                self.on_main(self.on_event, msg)
        self.gone = True
        # The engine stopped (told to, or by itself): nothing more is
        # written to it, and it is not left behind as a dead process.
        try:
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        self.ready.set()
        with self.lock:
            left, self.waiting = list(self.waiting.values()), {}
        for done, direct in left:
            (done if direct else lambda m, d=done: self.on_main(d, m))(
                {"ok": False, "error": self.gone_error})
        self.on_main(self.on_event, {"event": "gone"})

    def send(self, cmd, done=None, _direct=False, **args):
        with self.lock:
            self.next_id += 1
            args.update(id=self.next_id, cmd=cmd)
            if done:
                self.waiting[self.next_id] = (done, _direct)
        try:
            self.proc.stdin.write(json.dumps(args) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            if done:
                with self.lock:
                    self.waiting.pop(args["id"], None)
                answer = {"ok": False, "error": "The sound engine is not running."}
                done(answer) if _direct else self.on_main(done, answer)

    def call(self, cmd, timeout=120, **args):
        """Sends a command and waits for its answer (not from GTK's main
        loop: the answer must not need it)."""
        got = {}
        event = threading.Event()

        def done(msg):
            got.update(msg)
            event.set()
        self.send(cmd, done, _direct=True, **args)
        if not event.wait(timeout):
            raise TimeoutError(f"the sound engine did not answer {cmd} in {timeout} seconds")
        return got

    def close(self, timeout=10):
        try:
            self.send("quit")
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        return self.proc.returncode
