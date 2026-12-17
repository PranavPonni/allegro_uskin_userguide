"""Choosing the folder the episodes are saved in (Home page, "Save to").

The folder holds  episode0, episode1, ...  - it is what the terminal collectors call a task folder, and its
name is the name of the dataset.  Nothing here trusts the browser: every path is normalised
and checked before it is listed, created or stored.
"""
import os
import re

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]{0,63}$")
EPISODE_RE = re.compile(r"^episode\d+$")
# folders of the operating system: never a place for recordings
SYSTEM_TOP = ("bin", "boot", "dev", "etc", "lib", "lib32", "lib64", "libx32", "lost+found", "proc", "root", "run",
              "sbin", "snap", "srv", "sys", "usr", "var")
VOLATILE_TOP = ("tmp",)      # emptied when the PC restarts
MAX_LIST = 400
MAX_DEPTH = 4          # a dataset may sit up to 3 sub-folders below its data folder (tasks/a/b/name)
NAME_RULE = "A folder name may contain letters, digits and _ . + - only."
PRACTICE_ONLY = "Practice mode saves only inside its own data folder."


def clean(path, base=None):
    """An absolute, normalised path made from what was typed ("~" and, with `base`, relative paths)."""
    p = str(path or "").strip()
    if not p or any(c in p for c in "\0\n\r"):
        raise ValueError("Type a folder.")
    p = os.path.expanduser(p)
    if not os.path.isabs(p):
        if not base:
            raise ValueError("Type the full path of the folder, starting with / or ~.")
        p = os.path.join(base, p)
    p = os.path.normpath(p)
    if len(p) > 1024:
        raise ValueError("That path is too long.")
    return p


def nearest_existing(path):
    """`path` itself or the closest folder above it that exists."""
    p = path
    while p and p != os.sep and not os.path.isdir(p):
        p = os.path.dirname(p)
    return p or os.sep


def is_inside(path, root, allow_equal=False):
    path, root = os.path.realpath(path), os.path.realpath(root)
    if path == root:
        return allow_equal
    return path.startswith(root.rstrip(os.sep) + os.sep)


def target_error(path, inside=None, bundle=None):
    """Why `path` cannot hold the episodes ('' when it can).

    `inside`: folder it must lie in (practice mode).
    `bundle`: (folder of the GUI, its data folder) - inside the GUI folder only the data folder takes recordings.
    """
    if path == os.sep:
        return "Choose a folder, not the whole disk."
    if os.path.realpath(path) == os.path.realpath(os.path.expanduser("~")):
        return "Open a folder inside your home folder, or create one."
    parts = path.strip(os.sep).split(os.sep)
    if parts[0] in SYSTEM_TOP:
        return "That is a folder of the operating system."
    if parts[0] in VOLATILE_TOP:
        return "/%s is emptied when the PC restarts." % parts[0]
    name = parts[-1]
    if EPISODE_RE.match(name):
        return "That is one episode. Choose the folder that holds the episodes."
    if not NAME_RE.match(name):
        return NAME_RULE + " It is the name of the dataset."
    if os.path.lexists(path) and not os.path.isdir(path):
        return "That is a file, not a folder."
    if bundle is not None and is_inside(path, bundle[0], allow_equal=True) and not is_inside(path, bundle[1]):
        if os.path.realpath(path) == os.path.realpath(bundle[1]):
            return "Open a folder, or create one."
        return "Inside the GUI folder, recordings belong in its data folder."
    if inside is None and bundle is not None and is_inside(path, os.path.join(bundle[1], "_simulation"), allow_equal=True):
        return "That folder belongs to practice mode."
    if inside is not None:
        if os.path.realpath(path) == os.path.realpath(inside):
            return "Open a folder, or create one."
        if not is_inside(path, inside):
            return PRACTICE_ONLY
        rel = os.path.relpath(os.path.realpath(path), os.path.realpath(inside)).split(os.sep)
        if len(rel) > MAX_DEPTH or not all(NAME_RE.match(x) for x in rel):
            return "At most %d folders deep, each name with letters, digits and _ . + - only." % MAX_DEPTH
    anc = nearest_existing(path)
    if not os.access(anc, os.W_OK | os.X_OK):
        return "You are not allowed to write there."
    return ""


def _episodes(path):
    n = 0
    try:
        with os.scandir(path) as it:
            for e in it:
                if EPISODE_RE.match(e.name):
                    n += 1
    except OSError:
        return 0
    return n


def listing(path, inside=None, shortcuts=(), bundle=None):
    """What the chooser shows for one folder: its sub-folders, and whether it can be chosen itself."""
    if inside is not None and not is_inside(path, inside, allow_equal=True):
        path = inside
    shown = nearest_existing(path)
    dirs, more = [], False
    try:
        with os.scandir(shown) as it:
            names = sorted((e.name for e in it if not e.name.startswith(".") and e.name != "_simulation"
                            and not EPISODE_RE.match(e.name) and e.is_dir()), key=lambda s: s.lower())
    except OSError:
        names = []
    if len(names) > MAX_LIST:
        names, more = names[:MAX_LIST], True
    for n in names:
        dirs.append({"name": n, "episodes": _episodes(os.path.join(shown, n))})
    parent = os.path.dirname(shown)
    if shown == os.sep or (inside is not None and not is_inside(parent, inside, allow_equal=True)):
        parent = None
    return {
        "path": shown, "parent": parent, "root": inside, "dirs": dirs, "more": more,
        "episodes": _episodes(shown),
        "writable": os.access(shown, os.W_OK | os.X_OK),
        "error": target_error(shown, inside, bundle),
        "shortcuts": [{"label": lab, "path": p} for lab, p in shortcuts
                      if os.path.isdir(p) and (inside is None or is_inside(p, inside, allow_equal=True))],
    }


def make(parent, name, inside=None, bundle=None):
    """Create the folder `name` inside `parent`; returns its path."""
    name = str(name or "").strip()
    if not NAME_RE.match(name) or EPISODE_RE.match(name):
        raise ValueError(NAME_RULE)
    if not os.path.isdir(parent):
        raise ValueError("That folder does not exist.")
    path = os.path.join(parent, name)
    err = target_error(path, inside, bundle)
    if err:
        raise ValueError(err)
    if os.path.isdir(path):
        return path
    try:
        os.mkdir(path)
    except OSError as e:
        raise ValueError("The folder could not be created: %s" % (e.strerror or e))
    return path
