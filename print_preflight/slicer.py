"""Starting the person's own slicer with a file. Plain python3; no FreeCAD, no window."""
# SPDX-License-Identifier: GPL-3.0-or-later
import os, subprocess, sys


def command(program, path, platform=sys.platform):
    return ["open", "-n", "-a", program, path] if platform == "darwin" and program.rstrip("/").endswith(".app") else [program, path]


def environment(env):
    """env without what FreeCAD's AppImage put in it: its own libraries, Python and certificates. A slicer that gets those may not start"""
    own = env.get("APPDIR")
    if not own: return dict(env)
    out = {}
    for k, v in env.items():
        if k in ("APPDIR", "APPIMAGE", "ARGV0", "OWD"): continue
        kept = [p for p in v.split(os.pathsep) if p != own and not p.startswith(own + "/")]
        if len(kept) == len(v.split(os.pathsep)): out[k] = v
        elif any(kept): out[k] = os.pathsep.join(kept)
    return out


def start(program, path):
    """open the file in the slicer, as a program of its own: it stays open when FreeCAD closes. What went wrong, in words, or "" """
    name = os.path.basename(program.rstrip("/")); app = command(program, path)[0] == "open"
    if not os.path.exists(program): return f"{name} isn't there any more ({program}). Choose your slicer again."
    if os.path.isdir(program) and not app: return f"{program} is a folder. Choose the slicer's program file in it."
    if not app and not os.access(program, os.X_OK): return f"{name} may not run as a program yet. Allow that in its file properties, or choose another file."
    try: subprocess.Popen(command(program, path), env=environment(os.environ), cwd=os.path.dirname(path) or None, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e: return f"{name} couldn't be started: {e.strerror or e}. Choose your slicer's program file."
    return ""


def look_in():
    """the folder where the search for a slicer starts"""
    for d in ("/Applications",) if sys.platform == "darwin" else (os.environ.get("ProgramFiles", ""),) if os.name == "nt" else (os.path.expanduser("~/Applications"),):
        if d and os.path.isdir(d): return d
    return os.path.expanduser("~")
