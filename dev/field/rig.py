#!/usr/bin/python3
"""Multiplayer field rig for MTS Dimension Warp: a real server and real clients.

One headless server (RCON on localhost) plus any number of named graphical
clients, each on its own private Xvfb display with its own write-data folder.
Mods are staged with dev/harness-lib.sh: a snapshot of this working tree, and
MTS exported from its committed master (FIELD_MTS=worktree stages MTS with its
uncommitted changes instead). Nothing touches the desktop, ~/.factorio or a
real sound device: clients run with --disable-audio, or with SDL's disk driver
when their sound is recorded. Everything a session writes is under
.run/field/<session>/.

The scenario scripts import this (scenarios.py, fixes.py; run them with
dev/run-field.sh). For a look by hand there is a CLI:

  rig.py up NAME [--dlc] [--seed N] [--save FILE] [--rev GITREV]
  rig.py join NAME PLAYER [--audio] [--size WxH] [--gpu]
  rig.py leave NAME PLAYER
  rig.py lua NAME [--mod mdw|mts] 'lua code'       (rcon.print to return text)
  rig.py cmd NAME '/command ...'
  rig.py click|key|type|shot NAME PLAYER args...
  rig.py rec NAME PLAYER start OUT.mkv | stop
  rig.py state NAME [team]
  rig.py down NAME
"""
import json
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(ROOT))
MTS_REPO = os.environ.get("MTS_REPO") or f"{HOME}/src/mods/multi-team-support"
ENGINE = json.load(open(os.path.join(REPO, "info.json")))["factorio_version"]
FACTORIO = os.environ.get("FACTORIO") or f"{HOME}/factorio-{ENGINE}/bin/x64/factorio"
RUNS = os.path.join(REPO, ".run", "field")
VGL = f"{HOME}/factorio-dev/virtualgl/pkg"
MODS = {"mdw": "mts-dimension-warp", "mts": "multi-team-support"}
PW = "rig"


def sh(script, **kw):
    return subprocess.run(["bash", "-c", script], text=True, capture_output=True, **kw)


def free_port(kind=socket.SOCK_STREAM):
    s = socket.socket(socket.AF_INET, kind)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, TypeError):
        return False


def stop_pid(pid, wait=30):
    if not alive(pid):
        return
    os.kill(pid, signal.SIGTERM)
    end = time.time() + wait
    while time.time() < end and alive(pid):
        try:
            os.waitpid(pid, os.WNOHANG)
        except OSError:
            pass
        time.sleep(0.2)
    if alive(pid):
        os.kill(pid, signal.SIGKILL)


class Rcon:
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=60)
        self.n = 10
        self._send(1, 3, PW)
        i, _, _ = self._read()
        if i == -1:
            raise RuntimeError("rcon auth failed")

    def _send(self, i, t, body):
        b = body.encode() + b"\x00\x00"
        self.s.sendall(struct.pack("<iii", len(b) + 8, i, t) + b)

    def _read(self):
        def rn(n):
            d = b""
            while len(d) < n:
                c = self.s.recv(n - len(d))
                if not c:
                    raise EOFError
                d += c
            return d
        (ln,) = struct.unpack("<i", rn(4))
        d = rn(ln)
        i, t = struct.unpack("<ii", d[:8])
        return i, t, d[8:-2].decode(errors="replace")

    def cmd(self, text):
        self.n += 1
        self._send(self.n, 2, text)
        _, _, body = self._read()
        return body.rstrip("\n")


class Session:
    def __init__(self, name):
        self.name = name
        self.run = os.path.join(RUNS, name)
        self.meta_path = os.path.join(self.run, "session.json")
        self.meta = json.load(open(self.meta_path)) if os.path.exists(self.meta_path) else {"clients": {}}
        self._rcon = None

    def save_meta(self):
        json.dump(self.meta, open(self.meta_path, "w"), indent=1)

    # ---- staging and the server ------------------------------------------------
    def stage(self, dlc=False, rev=None, extra=()):
        os.makedirs(self.run, exist_ok=True)
        mset = "space-age" if dlc else "base"
        r = sh(f'. "{REPO}/dev/harness-lib.sh"; harness_stage "{self.run}" {mset} {" ".join(extra)}')
        if r.returncode:
            raise RuntimeError("staging failed: " + r.stdout + r.stderr)
        mods = os.path.join(self.run, "mods")
        d = os.path.join(mods, MODS["mdw"])
        skip = shutil.ignore_patterns(".git", ".run", ".claude", "dev", "docs", "tools", "reference", "*.code-workspace")
        if rev:
            if os.path.islink(d):
                os.remove(d)
            else:
                shutil.rmtree(d)
            os.makedirs(d)
            subprocess.run(f'git -C "{REPO}" archive {rev} | tar -x -C "{d}"', shell=True, check=True)
        elif os.path.islink(d):
            # The harness links the working tree. A run takes minutes and clients join late:
            # snapshot it, so editing the repo meanwhile cannot change a running session's mod.
            os.remove(d)
            shutil.copytree(REPO, d, ignore=skip)
        mts = os.environ.get("FIELD_MTS", "master")
        if mts == "worktree":       # MTS with its uncommitted changes, instead of committed master
            m = os.path.join(mods, MODS["mts"])
            shutil.rmtree(m)
            shutil.copytree(MTS_REPO, m, ignore=skip)
        self.meta.update(dlc=dlc, rev=rev or "working tree", mts=mts)
        self.save_meta()

    def _config(self, d, graphics=False, extra=""):
        os.makedirs(os.path.join(d, "userdata"), exist_ok=True)
        text = f"[path]\nread-data=__PATH__executable__/../../data\nwrite-data={d}/userdata\n"
        if graphics:
            text += ("[graphics]\nfull-screen=false\ngraphics-quality=medium\nvideo-memory-usage=low\n"
                     "texture-compression-level=low-quality\n")
        open(os.path.join(d, "config.ini"), "w").write(text + extra)
        return os.path.join(d, "config.ini")

    def create(self, seed=1, map_settings=None):
        cfg = self._config(os.path.join(self.run, "server"))
        save = os.path.join(self.run, "world.zip")
        args = [FACTORIO, "--config", cfg, "--create", save, "--mod-directory", os.path.join(self.run, "mods"),
                "--map-gen-seed", str(seed)]
        if map_settings:
            args += ["--map-settings", map_settings]
        r = subprocess.run(args, capture_output=True, text=True)
        open(os.path.join(self.run, "create.log"), "w").write(r.stdout + r.stderr)
        if r.returncode:
            raise RuntimeError("create failed:\n" + (r.stdout + r.stderr)[-1500:])
        return save

    def server_start(self, save=None, timeout=180, auto_pause=False):
        save = save or os.path.join(self.run, "world.zip")
        cfg = self._config(os.path.join(self.run, "server"))
        settings = os.path.join(self.run, "server-settings.json")
        json.dump({"name": "mdw-rig", "description": "", "visibility": {"public": False, "lan": False},
                   "require_user_verification": False, "auto_pause": auto_pause, "only_admins_can_pause_the_game": True,
                   "autosave_interval": 0, "max_players": 0, "non_blocking_saving": False}, open(settings, "w"))
        rport = free_port()
        log = os.path.join(self.run, "server.log")
        skip = sum(1 for _ in open(log)) if os.path.exists(log) else 0
        fifo = os.path.join(self.run, "server.in")
        if os.path.exists(fifo):
            os.remove(fifo)
        os.mkfifo(fifo)
        # A holder keeps the fifo open so the server never reads EOF on stdin.
        holder = subprocess.Popen(["sleep", "infinity"], stdout=open(fifo, "r+b" if False else "wb", buffering=0)
                                  if False else subprocess.DEVNULL, start_new_session=True)
        fd = os.open(fifo, os.O_RDWR)
        proc = subprocess.Popen([FACTORIO, "--config", cfg, "--mod-directory", os.path.join(self.run, "mods"),
                                 "--start-server", save, "--port", "0", "--server-settings", settings,
                                 "--rcon-port", str(rport), "--rcon-password", PW],
                                stdin=fd, stdout=open(log, "a"), stderr=subprocess.STDOUT, start_new_session=True)
        holder.kill()
        self.meta.update(server_pid=proc.pid, rcon=rport, save=save, fifo_fd_owner=proc.pid)
        port, end = None, time.time() + timeout
        while time.time() < end:
            text = "".join(open(log, errors="replace").readlines()[skip:])
            m = re.findall(r"Hosting game at IP ADDR:\(\{[^}]*:(\d+)\}\)", text)
            if m:
                port = int(m[-1])
            if port and "to(InGame)" in text:
                break
            if proc.poll() is not None:
                raise RuntimeError("server died:\n" + text[-2000:])
            time.sleep(0.5)
        else:
            raise RuntimeError("server never reached InGame")
        self.meta["port"] = port
        self.save_meta()
        time.sleep(1.0)
        # The first Lua command of a save asks to confirm (achievements): get it out of the way.
        self.cmd("/sc local warmup = 1")
        self.cmd("/sc local warmup = 1")
        return port

    def server_stop(self):
        pid = self.meta.get("server_pid")
        if pid:
            self._rcon = None
            stop_pid(pid, 90)
            self.meta["server_pid"] = None
            self.save_meta()

    def rcon(self):
        if self._rcon is None:
            self._rcon = Rcon(self.meta["rcon"])
        return self._rcon

    def cmd(self, text):
        try:
            return self.rcon().cmd(text)
        except (OSError, EOFError):
            self._rcon = None
            return self.rcon().cmd(text)

    def lua(self, code, mod=None):
        """Runs Lua on the server (replicated to every peer). rcon.print(...) returns text."""
        code = " ".join(l.strip() for l in code.strip().splitlines())
        prefix = f"__{MODS[mod]}__ " if mod else ""
        return self.cmd(f"/sc {prefix}{code}")

    def js(self, code, mod=None):
        """Lua that returns a value; comes back as parsed JSON."""
        out = self.lua(f"rcon.print(helpers.table_to_json({{v = (function() {code} end)()}}))", mod)
        try:
            return json.loads(out).get("v")
        except json.JSONDecodeError:
            raise RuntimeError("lua did not return JSON: " + out[:800])

    def log_lines(self, pattern, since=0):
        lines = open(os.path.join(self.run, "server.log"), errors="replace").readlines()[since:]
        return [l.rstrip() for l in lines if re.search(pattern, l)]

    def log_len(self):
        return sum(1 for _ in open(os.path.join(self.run, "server.log"), errors="replace"))

    # ---- team state ------------------------------------------------------------
    def state(self, team="team-1"):
        return self.js(f"""
            local t = storage.teams and storage.teams["{team}"]
            if not t then return {{missing = true}} end
            local w = t.warp
            local cur = w.current or {{}}
            return {{number = w.number, status = w.status, docked = w.docked, resume_chosen = w.resume_chosen,
                pending = w.pending_destination, surface = cur.name, planet = cur.planet,
                held = w.held and w.held.world and w.held.world.name or false, world_time = w.time,
                surface_valid = cur.surface and cur.surface.valid or false,
                timer = t.timer, victory = t.victory, pollution = t.pollution, votes = t.votes.count,
                min_vote = t.votes.min_vote, size = t.platform.warp.size,
                paused = remote.call("mts-v1", "is_team_paused", "{team}"),
                online = remote.call("mts-v1", "is_team_online", "{team}"), tick = game.tick, speed = game.speed}}
        """, "mdw")

    def wait(self, pred, timeout=60, every=0.5, what="condition"):
        end = time.time() + timeout
        while time.time() < end:
            v = pred()
            if v:
                return v
            time.sleep(every)
        raise TimeoutError(f"timed out after {timeout}s waiting for {what}")

    # ---- clients ---------------------------------------------------------------
    def client(self, player):
        return Client(self, player)

    def down(self):
        for p in list(self.meta["clients"]):
            self.client(p).stop(display=True)
        self.server_stop()


class Client:
    def __init__(self, sess, player):
        self.s, self.player = sess, player
        self.dir = os.path.join(sess.run, "client-" + player)
        self.m = sess.meta["clients"].setdefault(player, {})

    def _env(self):
        env = dict(os.environ, DISPLAY=self.m["display"], SDL_VIDEO_DRIVER="x11", SDL_VIDEODRIVER="x11")
        env.pop("WAYLAND_DISPLAY", None)
        return env

    def display_start(self, size="1280x720"):
        if self.m.get("xvfb_pid") and alive(self.m["xvfb_pid"]):
            return
        os.makedirs(self.dir, exist_ok=True)
        r = sh(f'. "{REPO}/dev/vdisplay.sh"; vdisplay_start "{self.dir}" {size} && cat "{self.dir}/display" "{self.dir}/xvfb.pid"')
        if r.returncode:
            raise RuntimeError("display: " + r.stderr)
        disp, pid = r.stdout.split()
        if not re.fullmatch(r":(9\d|1[01]\d)", disp):
            raise RuntimeError(f"refusing {disp}: not a private display")
        self.m.update(display=disp, xvfb_pid=int(pid), size=size)
        self.s.save_meta()
        subprocess.run(["xset", "-r"], env=self._env())

    def start(self, size="1280x720", audio=False, gpu=False, ui_scale=1, timeout=240, locale=None):
        avail = int(subprocess.run("free -m | awk '/^Mem:/ {print $7}'", shell=True, capture_output=True, text=True).stdout)
        if avail < 12000:
            raise RuntimeError(f"only {avail} MB of memory available; not starting another client")
        self.display_start(size)
        extra = f"[interface]\nui-scale-mode=manual-pixels\ncustom-ui-scale={ui_scale}\nshow-tips-and-tricks-notifications=false\n"
        extra += "[sound]\nmusic-volume=0\n" if audio else ""
        extra += f"[general]\nlocale={locale}\n" if locale else ""
        cfg = self.s._config(self.dir, graphics=True, extra=extra)
        json.dump({"service-username": self.player, "service-token": ""},
                  open(os.path.join(self.dir, "userdata", "player-data.json"), "w"))
        n = self.m.get("launches", 0) + 1
        log = os.path.join(self.dir, f"client-{n}.log")
        env = self._env()
        args = [FACTORIO, "--config", cfg, "--mod-directory", os.path.join(self.s.run, "mods"),
                "--mp-connect", f"127.0.0.1:{self.s.meta['port']}", "--window-size", size]
        raw = None
        if audio:
            raw = os.path.join(self.dir, f"audio-{n}.raw")
            env.update(SDL_AUDIO_DRIVER="disk", SDL_AUDIO_DISK_OUTPUT_FILE=raw)
        else:
            args.append("--disable-audio")
        if gpu:
            libs = [os.path.join(VGL, "usr/lib", x) for x in ("libdlfaker.so", "libvglfaker.so")]
            env.update(VGL_DISPLAY="egl", LD_PRELOAD=":".join(libs))
        joins = len(self.s.log_lines(rf"\[JOIN\] {re.escape(self.player)} joined"))
        proc = subprocess.Popen(args, env=env, stdout=open(log, "w"), stderr=subprocess.STDOUT, start_new_session=True)
        self.m.update(pid=proc.pid, launches=n, log=log, audio=raw, window=None)
        self.s.save_meta()
        end = time.time() + timeout
        while time.time() < end:
            if len(self.s.log_lines(rf"\[JOIN\] {re.escape(self.player)} joined")) > joins:
                break
            if proc.poll() is not None:
                raise RuntimeError("client exited before joining:\n" + open(log, errors="replace").read()[-1500:])
            time.sleep(0.5)
        else:
            raise RuntimeError(f"{self.player} never joined")
        time.sleep(4)
        self.alt_on()
        return self

    def alt_on(self):
        """ALT mode (the icons on machines that show what they make) for everything this window shows from here on.
        Set by script, never by pressing ALT: the key toggles, and a press could as well switch it off. Returns the
        setting as the game holds it; a picture taken for people is still looked at once per window to be sure."""
        return self.s.lua(f'local v = game.get_player("{self.player}").game_view_settings v.show_entity_info = true rcon.print(tostring(v.show_entity_info))') == "true"

    def stop(self, display=False):
        pid = self.m.get("pid")
        if pid and alive(pid):
            self.rec_stop()
            stop_pid(pid, 25)
        self.m["pid"] = None
        if display and self.m.get("xvfb_pid"):
            stop_pid(self.m["xvfb_pid"], 5)
            self.m["xvfb_pid"] = None
        self.s.save_meta()

    # ---- input on the private display -------------------------------------------
    def _x(self, *args, check=False):
        return subprocess.run(["xdotool", *map(str, args)], env=self._env(), capture_output=True, text=True, check=check)

    def window(self):
        if self.m.get("window"):
            return self.m["window"]
        w = None
        for wid in self._x("search", "--pid", self.m["pid"]).stdout.split():
            if self._x("getwindowname", wid).stdout.startswith("Factorio"):
                w = wid
        if not w:
            raise RuntimeError("client window not found")
        self.m["window"] = w
        self.s.save_meta()
        return w

    def focus(self):
        w = self.window()
        self._x("windowraise", w)
        self._x("windowfocus", "--sync", w)
        time.sleep(0.2)

    def move(self, x, y):
        self._x("mousemove", "--window", self.window(), x, y)

    def click(self, x, y, button=1):
        self.focus()
        self.move(x, y)
        time.sleep(0.2)
        self._x("mousedown", button)
        time.sleep(0.15)
        self._x("mouseup", button)

    def key(self, *keys):
        self.focus()
        for k in keys:
            self._x("key", "--window", self.window(), k)
            time.sleep(0.2)

    def keydown(self, k):
        self.focus()
        self._x("keydown", "--window", self.window(), k)

    def keyup(self, k):
        self._x("keyup", "--window", self.window(), k)

    def type(self, text):
        self.focus()
        subprocess.run(["xclip", "-selection", "clipboard", "-i"], input=text, text=True, env=self._env(),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._x("key", "--window", self.window(), "ctrl+v")

    def chat(self, text):
        """Types a line into the console (a /command or chat) as this player."""
        self.key("grave")
        time.sleep(0.6)
        self._x("type", "--window", self.window(), "--delay", "25", text)
        time.sleep(0.6)
        self.key("Return")

    def shot(self, out):
        self.focus()
        subprocess.run(["import", "-window", self.window(), out], env=self._env(), check=True)
        return out

    # ---- recording -------------------------------------------------------------
    def rec_start(self, out, fps=30):
        """x11grab of the private display; the sound is the disk-driver file, cut by wall time afterwards."""
        size = self.m["size"]
        raw = self.m.get("audio")
        t0 = time.time()
        a0 = os.path.getsize(raw) if raw and os.path.exists(raw) else 0
        proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "x11grab", "-draw_mouse", "1", "-framerate", str(fps),
                                 "-video_size", size, "-i", self.m["display"], "-c:v", "libx264", "-preset", "ultrafast",
                                 "-crf", "14", "-pix_fmt", "yuv420p", out],
                                env=self._env(), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                stderr=open(out + ".log", "w"), start_new_session=True)
        self.m["rec"] = {"pid": proc.pid, "out": out, "t0": t0, "a0": a0, "raw": raw}
        self.s.save_meta()
        return proc

    def rec_stop(self):
        rec = self.m.get("rec")
        if not rec:
            return None
        if alive(rec["pid"]):
            os.kill(rec["pid"], signal.SIGINT)
            end = time.time() + 20
            while time.time() < end and alive(rec["pid"]):
                try:
                    os.waitpid(rec["pid"], os.WNOHANG)
                except OSError:
                    pass
                time.sleep(0.2)
        rec["t1"] = time.time()
        rec["a1"] = os.path.getsize(rec["raw"]) if rec.get("raw") and os.path.exists(rec["raw"]) else 0
        json.dump(rec, open(rec["out"] + ".json", "w"), indent=1)
        self.m["rec"] = None
        self.s.save_meta()
        return rec


def take_sound(rec_json, out_wav, rate=44100, channels=2):
    """The game sound that belongs to a recording: the disk driver's samples between
    the recording's start and stop, stretched to the picture's length (the disk
    driver's clock runs a few percent fast)."""
    rec = json.load(open(rec_json)) if isinstance(rec_json, str) else rec_json
    if not rec.get("raw"):
        return None
    bps = rate * channels * 4
    vid = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", rec["out"]],
                               capture_output=True, text=True).stdout.strip())
    wall = rec["t1"] - rec["t0"]
    ratio = ((rec["a1"] - rec["a0"]) / bps) / wall          # audio seconds per wall second
    n = int(vid * ratio * bps) // (channels * 4) * (channels * 4)
    start = max(0, rec["a1"] - n) // (channels * 4) * (channels * 4)
    with open(rec["raw"], "rb") as f:
        f.seek(start)
        data = f.read(n)
    tmp = out_wav + ".f32"
    open(tmp, "wb").write(data)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(rate), "-ac", str(channels), "-i", tmp,
                    "-af", f"atempo={ratio:.5f}", "-ar", "48000", "-t", f"{vid:.3f}", out_wav], check=True)
    os.remove(tmp)
    return {"wav": out_wav, "clock_ratio": round(ratio, 4), "seconds": vid}


def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return
    cmd, name, rest = a[0], a[1], a[2:]
    s = Session(name)
    if cmd == "up":
        s.stage(dlc="--dlc" in rest, rev=rest[rest.index("--rev") + 1] if "--rev" in rest else None)
        save = rest[rest.index("--save") + 1] if "--save" in rest else s.create(int(rest[rest.index("--seed") + 1]) if "--seed" in rest else 1)
        print("port", s.server_start(save), "rcon", s.meta["rcon"])
    elif cmd == "join":
        c = s.client(rest[0])
        c.start(size=rest[rest.index("--size") + 1] if "--size" in rest else "1280x720", audio="--audio" in rest, gpu="--gpu" in rest)
        print("joined", rest[0], c.m["display"])
    elif cmd == "leave":
        s.client(rest[0]).stop()
    elif cmd == "lua":
        mod = None
        if rest[0] == "--mod":
            mod, rest = rest[1], rest[2:]
        print(s.lua(rest[0], mod))
    elif cmd == "cmd":
        print(s.cmd(rest[0]))
    elif cmd == "state":
        print(json.dumps(s.state(rest[0] if rest else "team-1"), indent=1))
    elif cmd in ("click", "key", "type", "shot", "chat", "move"):
        c = s.client(rest[0])
        getattr(c, cmd)(*rest[1:])
    elif cmd == "rec":
        c = s.client(rest[0])
        if rest[1] == "start":
            c.rec_start(rest[2])
        else:
            print(json.dumps(c.rec_stop()))
    elif cmd == "down":
        s.down()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
