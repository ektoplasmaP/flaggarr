#!/usr/bin/env python3
# webhook_listener.py - receives the push from Radarr and Sonarr on import.
#
# The order is the whole point: flags are written first, then Plex is asked to
# reread the file, and only after that are the saved Plex selections corrected.
# Radarr/Sonarr often ask Plex to scan before the flags are in place, so we
# force a fresh read here.
#
# Radarr/Sonarr: Settings -> Connect -> Webhook
#   URL: http://<your-nas>:8899/   Method: POST
#   Trigger: On Import / On Upgrade
#
# Log: /config/log/webhook_listener.log

# Webhook listener for Radarr and Sonarr. HTTP server on port 8899.
#
# Handles the Download and Rename events, which cover On File Import, On File
# Upgrade and a rename. Reads the file path and the original language from the
# payload, checks that the file sits under the media root and exists on disk,
# and then, for an .mkv, runs:
#   1. auto_set_mkv_defaultflags.sh          writes the flags into the file
#   2. a rescan of that one folder in Plex
#   3. auto_set_plex_defaults.py --recent N   after 60 s, N = files in the batch + 5 (at least 5)
#
# An .mp4, .m4v or .mov carries no flags, so those skip step 1 and only reach
# the Plex step, and only when the matching setting allows it.
#
# Answers 200 immediately and works in a background thread, so Radarr never
# times out. The connections come from settings.json via ui.load_env().
#
# Post-processing sits in a queue with one worker thread. When several episodes
# land close together they are collected for 15 seconds and run in one go -
# earlier the later episodes were simply dropped.
#
# NOTE: the container runs the code baked into the image. Editing this file on
# the host changes nothing, because compose mounts /config and the media path
# only: build a new image and pull it.

import json
import os
import re
import subprocess
import threading
import traceback
import queue
import time
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8899
# The program lives in the image (/app); this installation's own files live in
# the mounted volume (/config).
APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.environ.get("FLAGGARR_CONFIG_DIR", "/config")   # same override as ui.py, so it can be booted outside the container
SETDEFAULTS = APP_DIR + "/auto_set_mkv_defaultflags.sh"
PLEXPICK = APP_DIR + "/auto_set_plex_defaults.py"
LOG_DIR = CONFIG_DIR + "/log"
LOGFILE = LOG_DIR + "/webhook_listener.log"
os.makedirs(LOG_DIR, exist_ok=True)   # a freshly mounted /config volume is empty

import ui  # the web page with the switches and run buttons, same port
START_TIME = datetime.now().strftime("%Y-%m-%d %H:%M")

os.environ["PATH"] = "/usr/local/bin:/opt/bin:" + os.environ.get("PATH", "")

plexlas = threading.Lock()
_plex_queue = queue.Queue()
_plexstart = threading.Lock()
_plexstartad = False


def log(row):
    txt = datetime.now().strftime("%Y-%m-%d %H:%M:%S") + " " + row
    print(txt, flush=True)
    try:
        with open(LOGFILE, "a") as f:
            f.write(txt + "\n")
    except OSError:
        pass


def files(data):
    film = data.get("movie") or {}
    serie = data.get("series") or {}
    titel = film or serie
    lang = ((titel.get("originalLanguage") or {}).get("name") or "").strip()
    root = film.get("folderPath") or serie.get("path") or ""
    kandidater = []
    if data.get("movieFile"):
        kandidater.append(data["movieFile"])
    if data.get("episodeFile"):
        kandidater.append(data["episodeFile"])
    kandidater = kandidater + (data.get("episodeFiles") or [])
    ut = []
    for k in kandidater:
        p = k.get("path") or os.path.join(root, k.get("relativePath") or "")
        if p:
            ut.append((p, lang))
    return ut


def plex_rescan_folder(folder):
    url = (os.environ.get("PLEX_URL") or "").rstrip("/")
    token = (os.environ.get("PLEX_TOKEN") or "").strip()
    if not url or not token:
        log("plex-scan: PLEX_URL or PLEX_TOKEN missing")
        return
    try:
        req = urllib.request.Request(
            url + "/library/sections?X-Plex-Token=" + token,
            headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
    except Exception as exc:
        log("plex-scan: could not read sections: %s" % exc)
        return
    for s in ((data.get("MediaContainer") or {}).get("Directory") or []):
        for plats in (s.get("Location") or []):
            root = (plats.get("path") or "").rstrip("/")
            if root and (folder == root or folder.startswith(root + "/")):
                target = (url + "/library/sections/" + str(s.get("key"))
                       + "/refresh?path=" + urllib.parse.quote(folder)
                       + "&X-Plex-Token=" + token)
                try:
                    urllib.request.urlopen(target, timeout=30).read()
                    log("plex-scan: asked Plex to rescan " + folder)
                except Exception as exc:
                    log("plex-scan: ERROR %s" % exc)
                return
    log("plex-scan: no Plex section found for " + folder)


def plex(count=0, files=()):
    """The Plex selection for every account: the most recently added titles after an import
    (count), or exactly the given files after Bazarr fetched a subtitle for them."""
    if not os.path.isfile(PLEXPICK):
        log("not found: " + PLEXPICK)
        return
    inst = ui.read_settings()
    if files:
        # Subtitles only: the title may be weeks old, so it is looked up by its file, not
        # among the recently added, and the audio pick is left as it was.
        if not inst["plex_subs"]:
            log("plex subtitles off in UI, skipping the new subtitle")
            return
        cmd = ["python3", PLEXPICK, "--apply", "--subs-only"] + [a for f in files for a in ("--file", f)]
        tail = " (new subtitle for %d file%s)" % (len(files), "" if len(files) == 1 else "s")
    else:
        # As many as came in with the batch plus the margin, never fewer than the
        # configured minimum. Plex "recentlyAdded" is sorted by when it was added,
        # so the margin covers anything Plex added on its own meanwhile.
        n = max(inst["recent_min"], count + inst["margin"])
        cmd = ["python3", PLEXPICK, "--apply", "--recent", str(n)]
        if not inst["plex_subs"]:
            cmd.append("--audio-only")
        if not inst["plex_audio"]:
            cmd.append("--subs-only")
        tail = " (%d files in the batch, checked %d most recent)" % (count, n)
    changed = lambda out: int((re.search(r"Changed (\d+) titles?", out or "") or [0, 0])[1])   # the script's own summary line
    for uname, uenv in [("", ui.script_env())] + ui.user_runs():   # yours, then once per shared account with its own token
        tag = " (%s)" % uname if uname else ""
        r = subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, **uenv))
        if r.returncode == 0:
            log("plex-pick%s: done, %d selections set%s" % (tag, changed(r.stdout), "" if uname else tail))
        else:
            log("plex-pick%s: ERROR " % tag + (r.stdout + r.stderr).strip())


def _plex_worker():
    # The whole body is inside the try: anything raised out here kills the thread for
    # good, and post_process() keeps its "started" flag, so every later import logs
    # "queued" and nothing ever runs it. Only a container restart would show it.
    while True:
        try:
            folder, count, sub = _plex_queue.get()
            folders, files = [folder], [sub] if sub else []
            time.sleep(ui.read_settings()["batch_sec"])
            try:
                while True:                               # everything that came in meanwhile goes in the same round
                    m, a, f = _plex_queue.get_nowait()
                    count += a
                    if m not in folders:
                        folders.append(m)
                    if f and f not in files:
                        files.append(f)
            except queue.Empty:
                pass
            inst = ui.read_settings()
            if inst["plex_rescan"]:
                for m in folders:
                    plex_rescan_folder(m)
            else:
                log("plex rescan off in UI, skipping")
            time.sleep(inst["after_scan_sec"])
            if not (inst["plex_audio"] or inst["plex_subs"]):
                log("plex selection off in UI, skipping")
                continue
            if count:
                plex(count)
            if files:
                plex(files=files)
        except Exception:
            # the type alone is not enough: a KeyError prints just 'recent_min'
            log("post-processing: error\n" + traceback.format_exc())


def post_process(folder, count=1, sub=""):
    # count = how many files in this folder just got flags. The sum over the
    # batch decides how many "recently added" the Plex step looks at.
    # sub = a video file Bazarr just fetched a subtitle for (count is 0 then).
    global _plexstartad
    with _plexstart:
        if not _plexstartad:
            threading.Thread(target=_plex_worker, daemon=True).start()
            _plexstartad = True
    _plex_queue.put((folder, count, sub))
    log("post-processing: queued %s (%s)" % (folder, "new subtitle" if sub else "%d files" % count))


def handle_subtitle(video):
    """Bazarr fetched a subtitle for this video file. Its post-processing command sends the
    video's path here, so Plex reads the folder again and the new subtitle can be picked."""
    if not ui.read_settings()["listener"]:
        log("subtitle - listener off in UI, ignored")
        return
    real = os.path.realpath(video or "")
    if not video or not any(real.startswith(os.path.realpath(r) + "/") for r in ui.library_roots()):
        log("subtitle: outside the media root, skipping: " + (video or "(no path)"))
        return
    post_process(os.path.dirname(video), 0, video)


def handle_import(data):
    h = data.get("eventType", "?")
    if h not in ("Download", "Rename"):
        log(h + " - ignored")
        return
    inst = ui.read_settings()
    if not inst["listener"]:
        log(h + " - listener off in UI, ignored")
        return
    hits = files(data)
    if not hits:
        log(h + " - no file in the call")
        return
    done_paths = []
    roots = [os.path.realpath(r) for r in ui.library_roots()]
    for p, lang in hits:
        real = os.path.realpath(p)                        # a "/../" in the path cannot walk out of the library
        if not any(real.startswith(r + "/") for r in roots):
            log("outside the media root, skipping: " + p)
        elif not p.lower().endswith(".mkv"):
            andelse = os.path.splitext(p)[1].lower()
            _sel = {".mp4": "mp4_plex_select", ".m4v": "m4v_plex_select", ".mov": "mov_plex_select"}
            if andelse in _sel and inst.get(_sel[andelse], andelse != ".mov"):
                log("%s holds no flags - Plex selection only: %s" % (andelse[1:], p))
                done_paths.append(p)                       # counts towards the batch so the Plex step runs
            else:
                log("not mkv, skipping: " + p)
        elif not os.path.isfile(p):
            log("file not found: " + p)
        elif not lang:
            log("original language unknown: " + p)
        elif not (inst.get("mkv_flags_audio", True) or inst.get("mkv_flags_subs", True)):
            log("mkv flags off in UI, leaving the file: " + p)
            if inst.get("mkv_plex_select", True):
                done_paths.append(p)
        else:
            r = subprocess.run(["sh", SETDEFAULTS, "--original", lang, p],
                               capture_output=True, text=True,
                               env=dict(os.environ, **ui.script_env()))
            if r.returncode == 0:
                log("OK (" + lang + ") " + p + " :: " + r.stdout.strip())
                if inst.get("mkv_plex_select", True):
                    done_paths.append(p)
            else:
                log("ERROR " + p + ": " + (r.stdout + r.stderr).strip())
    if done_paths:
        # One webhook can carry several files, sometimes in several folders (a
        # season pack). Queue each folder separately with its own count.
        per_mapp = {}
        for p in done_paths:
            m = os.path.dirname(p)
            per_mapp[m] = per_mapp.get(m, 0) + 1
        for m, n in per_mapp.items():
            post_process(m, n)


MAX_BODY = 2 * 1024 * 1024   # a Radarr or Sonarr webhook is a few kB, a settings save well under 1 MB


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:                 # read nothing before this: the body would land in memory whoever sent it
            self.send_response(413)
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            return
        body = self.rfile.read(n)
        if ui.handle_post(self, body, log):
            return
        if not ui.webhook_allowed(self.path):
            log("webhook without the right key rejected (%s)" % ui._client(self))
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok\n")
        if self.path.split("?")[0] == "/subtitle":       # Bazarr: curl --data-urlencode "path={{episode}}"
            ui.note_heard("bazarr")
            video = (urllib.parse.parse_qs(body.decode("utf-8", "replace")).get("path") or [""])[0]
            threading.Thread(target=handle_subtitle, args=(video,), daemon=True).start()
            return
        try:
            data = json.loads(body.decode("utf-8"))
        except ValueError:
            log("could not parse the call as JSON")
            return
        if isinstance(data, dict):
            name = str(data.get("instanceName") or "").lower()
            source = ("radarr" if "movie" in data or "radarr" in name else
                      "sonarr" if "series" in data or "sonarr" in name else "")
            if source:
                ui.note_heard(source)                     # their Test button counts too
        threading.Thread(target=handle_import, args=(data,), daemon=True).start()

    def do_GET(self):
        if ui.handle_get(self, LOGFILE, START_TIME):
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"webhook_listener running\n")

    def log_message(self, *a):
        pass


ui.load_env()          # connections from settings.json -> os.environ
ui.start_scheduler(log)    # the weekly check, scheduled here rather than by the host's own task scheduler
log("listening on port " + str(PORT))
ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
