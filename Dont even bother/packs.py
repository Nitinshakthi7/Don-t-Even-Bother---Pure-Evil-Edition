# I am adding comments for me to easily understand the codes
# packs.py - levels made by players: level packs (packs/*.json), share codes, and the clipboard.
#
# Everything here reads files and text that strangers wrote, so nothing is trusted:
#   - files and codes have size caps, decompression is capped, JSON is never eval'd,
#   - every level goes through levels.from_dict (types and ranges) and world.validate_level,
#   - a "proof" (a recorded run, see ghosts.py) only earns VERIFIED if it really wins when replayed.
#
# Where your own things go: from source, next to the game. In the .exe, SAVE_DIR (BASE_PATH is deleted
# on exit; the shipped packs still load from it). In a browser, my_levels.json is a localStorage key and
# codes travel through the browser's clipboard and prompt, never a file.
#
# Pack file:   {"format": 1, "name": ..., "author": ..., "levels": [level, ...], "proofs": [code or null, ...]}
# Level code:  "DEB1L:" + base64(zlib(json {"level": level, "proof": code or null}))
# Run code:    "DEB1R:" + base64(zlib(json {"level": number, "mode": ..., "spawn": [x, y] or null, "code": ...}))
#              plus "tools": [...] when the run was played with some
# A level is shaped like levels.to_dict (see docs/level-format.md).

import base64
import glob
import json
import os
import zlib
from dataclasses import dataclass

import pygame

import campaign
import ghosts
import settings
import utils
from levels import from_dict, to_dict, MAX_ROWS, MAX_WIDTH
from settings import BASE_PATH, SAVE_DIR, THEMES, TILE, PHYSICS_HZ, TOOLS, WEB_LINES
from world import validate_level

FORMAT = 1
PACK_DIR = os.path.join(BASE_PATH, "packs")              # the shipped packs
MY_DIR = os.path.join(SAVE_DIR, "packs")                 # yours: the same folder when run from source
MY_LEVELS = "my_levels.json"               # where the editor saves
MY_KEY = "dont_even_bother_my_levels_v1"   # ...and in a browser, the localStorage key that stands in for it
SHARE_FILE = os.path.join(SAVE_DIR, "share_code.txt")    # when there's no clipboard
MAX_PACK_BYTES = 1 << 20                   # 1 MB per pack file
MAX_CODE_BYTES = 64 * 1024                 # a code unpacks to at most this much JSON
MAX_CODE_CHARS = 128 * 1024                # ...and is at most this long before unpacking
MAX_PACK_LEVELS = 30
MAX_PACKS = 50
# ponytail: proofs are replayed when packs load, ~0.5 s per minute of play; cap the length, cache if it drags
MAX_PROOF_STEPS = 2 * 60 * PHYSICS_HZ
CUSTOM = 1000                              # a pasted or edited level's number; pack levels count up from 1001
MUSIC = ("game", "abyss", "gauntlet", "climb", "menu")   # the tracks audio.py builds
LEVEL_PREFIX, RUN_PREFIX = "DEB1L:", "DEB1R:"


@dataclass
class Pack:
    name: str
    author: str
    file: str
    levels: list            # LevelDefs, numbered from 1001 across every loaded pack
    proofs: list            # run code or None, one per level
    verified: list          # does that proof really win? one per level


# ------------------------------------------------------------------ levels and proofs
def parse_level(data, number):
    """A playable LevelDef from untrusted data, or ValueError saying what's wrong with it."""
    defn = from_dict(data, number)
    if defn.theme not in THEMES:
        raise ValueError(f"unknown theme {defn.theme!r}")
    if defn.music not in MUSIC:
        raise ValueError(f"unknown music {defn.music!r}")
    problems = validate_level(defn)
    if problems:
        raise ValueError(problems[0].split(": ", 1)[-1])
    return defn


def proven(defn, proof):
    """Does this recorded run beat the level, from the start, on Normal? (False for no proof or junk.)"""
    if proof is None:
        return False
    try:
        if len(ghosts.decode(proof)) > MAX_PROOF_STEPS:
            return False
        return ghosts.verify(defn, "normal", proof)[0] == "won"
    except ValueError:
        return False


def _text(data, key, limit, empty=False):
    value = data.get(key, "")
    if type(value) is not str or len(value) > limit or not value.isprintable() or (not empty and not value):
        raise ValueError(f"{key} must be printable text, up to {limit} characters")
    return value


def parse_pack(data, first_number, file="", check_proofs=True):
    """A Pack from a pack file's parsed JSON. Raises ValueError (with the level it choked on).
    check_proofs=False skips replaying the proofs (every level then counts as unproven)."""
    if type(data) is not dict or data.get("format") != FORMAT:
        raise ValueError(f"not a format {FORMAT} level pack")
    levels = data.get("levels")
    if type(levels) is not list or not 1 <= len(levels) <= MAX_PACK_LEVELS:
        raise ValueError(f"needs 1 to {MAX_PACK_LEVELS} levels")
    proofs = data.get("proofs", [None] * len(levels))
    if type(proofs) is not list or len(proofs) != len(levels) or \
            any(p is not None and (type(p) is not str or len(p) > MAX_CODE_CHARS) for p in proofs):
        raise ValueError("proofs must be one run code (or null) per level")
    defs = []
    for i, level in enumerate(levels):
        try:
            defs.append(parse_level(level, first_number + i))
        except ValueError as err:
            raise ValueError(f"level {i + 1}: {err}") from err
    return Pack(_text(data, "name", 40), _text(data, "author", 40, empty=True), file, defs, proofs,
                [check_proofs and proven(d, p) for d, p in zip(defs, proofs)])


_loaded = {}       # (file, size, modified, first number) -> Pack: each version of a file is checked once


def _my_folder(folder):
    """Where this packs folder's my_levels.json is written: the shipped one can't be written to in the .exe."""
    return MY_DIR if folder == PACK_DIR else folder


def load_packs(folder=PACK_DIR):
    """Every pack in the folder (plus your own, wherever those live) that loads, and (file name, why)
    for every one that doesn't."""
    packs, skipped = [], []
    number = CUSTOM + 1
    found = {os.path.basename(path): path for where in (folder, _my_folder(folder))
             for path in glob.glob(os.path.join(where, "*.json"))}
    store, stored = utils.browser_store(), None
    if store is not None:
        try:
            stored = store.getItem(MY_KEY)
        except Exception:
            pass
        if stored:
            found[MY_LEVELS] = None                          # None: it's in the browser, not a file
    for file, path in sorted(found.items())[:MAX_PACKS]:
        # a file name is shown on screen: keep it printable (a Windows name can hold half a character)
        name = "".join(ch if ch.isprintable() else "?" for ch in file)[:40]
        try:
            if path is None:
                key, size = (MY_KEY, stored, number), len(stored)
            else:
                stat = os.stat(path)
                key, size = (path, stat.st_size, stat.st_mtime_ns, number), stat.st_size
            if size > MAX_PACK_BYTES:
                raise ValueError(f"bigger than {MAX_PACK_BYTES >> 20} MB")
            pack = _loaded.get(key)
            if pack is None:
                if path is None:
                    data = json.loads(stored)
                else:
                    with open(path, encoding="utf-8") as f:
                        data = json.load(f)
                pack = _loaded[key] = parse_pack(data, number, name)
        except (OSError, UnicodeDecodeError, RecursionError, ValueError) as err:
            unreadable = isinstance(err, (json.JSONDecodeError, UnicodeDecodeError, RecursionError))
            skipped.append((name, "it isn't readable JSON" if unreadable else
                            str(err) if isinstance(err, ValueError) else "can't open it"))
            continue
        packs.append(pack)
        number += len(pack.levels)
    return packs, skipped


def _level_data(defn):
    data = to_dict(defn)
    del data["number"]                   # a pack numbers its own levels
    return data


def _store_call(call, *args):
    """A localStorage call, with the browser's refusal (full, private mode) as the OSError callers expect."""
    try:
        return call(*args)
    except Exception as err:
        raise OSError(str(err)) from err


def save_level(defn, proof, folder=PACK_DIR, author=""):
    """Add a proven level to my_levels.json (in a browser: localStorage). Raises ValueError (full, or
    the file is broken) or OSError."""
    store = utils.browser_store()
    path = os.path.join(_my_folder(folder), MY_LEVELS)
    author = "".join(ch for ch in author if ch.isprintable())[:40]      # it has to load back
    data = {"format": FORMAT, "name": "My Levels", "author": author, "levels": [], "proofs": []}
    old = None
    try:
        if store is not None:
            old = _store_call(store.getItem, MY_KEY) or None
        elif os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                old = f.read()
        if old is not None:
            kept = json.loads(old)
            parse_pack(kept, CUSTOM + 1, check_proofs=False)   # never append to (and so overwrite) a broken file
            data = kept
    except (OSError, UnicodeDecodeError, RecursionError, ValueError) as err:
        if store is None or old is None:
            raise ValueError(f"{MY_LEVELS} is broken, fix or move it first") from err
        _store_call(store.setItem, MY_KEY + "_backup", old)   # nobody can fix localStorage by hand:
                                                              # keep a copy, start over
    if len(data["levels"]) >= MAX_PACK_LEVELS:
        raise ValueError(f"{MY_LEVELS} is full ({MAX_PACK_LEVELS} levels)")
    data["levels"].append(_level_data(defn))
    data.setdefault("proofs", [None] * (len(data["levels"]) - 1)).append(proof)
    if store is not None:
        _store_call(store.setItem, MY_KEY, json.dumps(data, indent=1))
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


# ------------------------------------------------------------------ share codes
def _pack_code(prefix, data):
    raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
    return prefix + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode("ascii")


def _unpack_code(prefix, text):
    if type(text) is not str or len(text) > MAX_CODE_CHARS:
        raise ValueError("that's not a code")
    text = "".join(text.split())                     # line breaks from a chat window don't matter
    if not text.startswith(prefix):
        raise ValueError("that's not a code")
    try:
        packed = base64.b64decode(text[len(prefix):].encode("ascii"), altchars=b"-_", validate=True)
        stream = zlib.decompressobj()
        raw = stream.decompress(packed, MAX_CODE_BYTES + 1)     # capped: a tiny code can't eat memory
        if not stream.eof or len(raw) > MAX_CODE_BYTES:
            raise ValueError("that code is cut short or too big")
        return json.loads(raw.decode("utf-8"))
    except (UnicodeError, zlib.error, RecursionError, ValueError) as err:
        raise ValueError(str(err) if str(err).startswith("that code") else "that code is damaged") from err


def level_code(defn, proof=None):
    return _pack_code(LEVEL_PREFIX, {"level": _level_data(defn), "proof": proof})


def read_level_code(text):
    """(LevelDef numbered CUSTOM, proof or None) from a level code. Raises ValueError.
    The proof isn't replayed here: call proven() if it matters."""
    data = _unpack_code(LEVEL_PREFIX, text)
    if type(data) is not dict or set(data) - {"level", "proof"}:
        raise ValueError("that code is damaged")
    proof = data.get("proof")
    if proof is not None and type(proof) is not str:
        raise ValueError("that code's proof is damaged")
    return parse_level(data.get("level"), CUSTOM), proof


def run_code(number, mode, spawn, code, tools=()):
    data = {"level": number, "mode": mode, "spawn": spawn, "code": code}
    if tools:
        data["tools"] = sorted(tools)
    return _pack_code(RUN_PREFIX, data)


def read_run_code(text):
    """A run code as a clip the sandbox can replay: {"level", "mode", "spawn", "code"}, plus "tools"
    if it used any. Raises ValueError.
    Runs are for the game's own levels (campaign and practice); a custom level travels as a level code."""
    data = _unpack_code(RUN_PREFIX, text)
    if type(data) is not dict or set(data) - {"tools"} != {"level", "mode", "spawn", "code"}:
        raise ValueError("that code is damaged")
    if "tools" in data and not (type(data["tools"]) is list and all(t in TOOLS for t in data["tools"])
                                and len(set(data["tools"])) == len(data["tools"])):
        raise ValueError("that code is damaged")
    number, spawn = data["level"], data["spawn"]
    if type(number) is not int or campaign.find(number) is None:
        raise ValueError("that run is for a level this game doesn't have")
    if data["mode"] not in ("normal", "brutal"):
        raise ValueError("that code is damaged")
    if spawn is not None and not (type(spawn) is list and len(spawn) == 2 and
                                  all(type(v) in (int, float) and 0 <= v <= max(MAX_ROWS, MAX_WIDTH) * TILE
                                      for v in spawn)):
        raise ValueError("that code is damaged")
    ghosts.decode(data["code"])                       # ValueError for a broken run
    return data


# ------------------------------------------------------------------ the clipboard
def _scrap():
    if not pygame.scrap.get_init():
        pygame.scrap.init()


def _web_copy(text):
    # The browser cannot tell whether a player copied a value out of a prompt.
    import platform
    try:
        result = platform.window.prompt(WEB_LINES["copy_prompt"], text)
    except Exception:
        return None
    return "manual" if result is not None else None


def _web_paste():
    """Ask for the code. A prompt, not clipboard.readText: that one is async and wants permission."""
    import platform
    try:
        raw = platform.window.prompt(WEB_LINES["paste_prompt"], "")
    except Exception:
        return None
    text = "" if raw is None else str(raw)[:MAX_CODE_CHARS + 1].strip()
    return None if text in ("", "null", "None", "undefined") else text      # cancelled


def copy(text, path=SHARE_FILE):
    """Put a code on the clipboard, or in share_code.txt when there isn't one.
    Returns "clipboard", "file", or None when both failed. A browser never gets a file."""
    if settings.WEB:
        return _web_copy(text)
    try:
        _scrap()
        pygame.scrap.put(pygame.SCRAP_TEXT, text.encode("utf-8"))
        return "clipboard"
    except (pygame.error, NotImplementedError, AttributeError):
        pass
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)      # the .exe's SAVE_DIR may be new
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return "file"
    except OSError:
        return None


def paste(path=SHARE_FILE):
    """What's on the clipboard, or (with no clipboard, or an empty one) in share_code.txt, or None.
    Junk comes back too: reading it is what says it's junk."""
    return paste_with_source(path)[0]


def paste_with_source(path=SHARE_FILE):
    """Return the full supported payload and the place it came from."""
    if settings.WEB:
        text = _web_paste()
        return (text, "Browser entry") if text else (None, None)
    texts = []
    try:
        _scrap()
        raw = pygame.scrap.get(pygame.SCRAP_TEXT)
        if raw:
            texts.append((raw[:MAX_CODE_CHARS + 1].decode("utf-8", "ignore").replace("\x00", ""), "Clipboard"))
    except (pygame.error, NotImplementedError, AttributeError):
        pass
    try:
        with open(path, encoding="utf-8") as f:
            texts.append((f.read(MAX_CODE_CHARS + 1), path))
    except (OSError, UnicodeDecodeError):
        pass
    return next(((text.strip(), source) for text, source in texts if text.strip()), (None, None))
