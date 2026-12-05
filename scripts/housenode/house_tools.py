"""Typed house actions. Dry runs describe work without executing it.

Shield playback is documentation only in Phase 7 part 1. Dry runs may
preview it without confirmation; live calls require confirm="FIRE" and
HOUSE_LIVE=1, and are still refused until a later build enables playback.
"""
from dataclasses import dataclass
from datetime import date, datetime
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Callable, Literal

try:
    import yaml
except ImportError:
    yaml = None


HERE = Path(__file__).resolve().parent
HOUSE_HOME = Path(os.environ.get(
    "HOUSE_HOME", Path.home() / ".local/share/house"))
BOOK_DIR = HOUSE_HOME / "book"
CARD_DIRS = {"site": "sites", "shield": "shield", "desktop": "desktop"}
THINKCENTRE = "server@100.64.0.1"


class ToolError(ValueError):
    """An invalid tool request, explained in plain language."""


@dataclass
class ArgSpec:
    name: str
    type: type
    required: bool = False
    enum: list | None = None
    help: str = ""
    default: str | int | float | bool | None = None


@dataclass
class ToolSpec:
    name: str
    surface: Literal["house", "web", "desktop", "shield"]
    summary: str
    args: list[ArgSpec]
    read_only: bool
    live_only: bool
    handler: Callable[[dict, dict], dict]


def _coerce(arg: ArgSpec, value):
    target = arg.type
    if target is bool:
        if type(value) is bool:
            return value
        if isinstance(value, str):
            choices = {"true": True, "false": False, "1": True, "0": False}
            if value.strip().lower() in choices:
                return choices[value.strip().lower()]
    elif target is str:
        if isinstance(value, str):
            return value
    elif target is int:
        if type(value) is int:
            return value
        if isinstance(value, str) and re.fullmatch(r"[+-]?[0-9]+", value.strip()):
            try:
                return int(value)
            except ValueError:
                pass
    elif target is float:
        if type(value) in (int, float, str):
            try:
                number = float(value)
                if math.isfinite(number):
                    return number
            except (ValueError, OverflowError):
                pass
    else:
        raise ToolError(f"Unsupported type for argument '{arg.name}'.")
    raise ToolError(f"Argument '{arg.name}' must be {target.__name__}.")


def validate_args(spec: ToolSpec, raw: dict) -> dict:
    """Coerce explicit scalar strings; never guess truthiness or truncate numbers."""
    if not isinstance(raw, dict):
        raise ToolError("Arguments must be a JSON object.")
    known = {arg.name for arg in spec.args}
    for name in raw:
        if name not in known:
            raise ToolError(f"Unknown argument '{name}' for {spec.name}.")
    validated = {}
    for arg in spec.args:
        if arg.name not in raw:
            if arg.required:
                raise ToolError(f"Missing required argument '{arg.name}'.")
            if arg.default is None:
                continue
        value = _coerce(arg, raw.get(arg.name, arg.default))
        if arg.enum is not None and value not in arg.enum:
            choices = ", ".join(str(item) for item in arg.enum)
            raise ToolError(f"Argument '{arg.name}' must be one of: {choices}.")
        validated[arg.name] = value
    return validated


def _card_path(kind, name, book_dir=None):
    if kind not in CARD_DIRS:
        raise ToolError("Card kind must be site, shield, or desktop.")
    if (not isinstance(name, str) or not name or name in (".", "..")
            or any(char in name for char in ("/", "\\", "\0"))):
        raise ToolError("Card name must be a single file name without a path.")
    root = Path(book_dir) if book_dir is not None else BOOK_DIR
    directory = root / CARD_DIRS[kind]
    path = directory / f"{name}.yaml"
    if not path.resolve().is_relative_to(directory.resolve()):
        raise ToolError("Card name must stay inside its card directory.")
    return path


def _json_date(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError("Card contains a value that cannot be represented as JSON.")


def load_card(kind: str, name: str, book_dir: str | Path | None = None) -> dict:
    """Read one YAML mapping from the book; names exclude the .yaml suffix."""
    path = _card_path(kind, name, book_dir)
    if yaml is None:
        raise ToolError("PyYAML is missing; install it to read book cards.")
    try:
        card = yaml.safe_load(path.read_text())
        if not isinstance(card, dict):
            raise ToolError(f"Card '{name}' must contain a YAML mapping.")
        # YAML dates become ISO strings, so every handler result is JSON-able.
        return json.loads(json.dumps(card, default=_json_date, allow_nan=False))
    except (OSError, UnicodeError, yaml.YAMLError, TypeError, ValueError) as exc:
        raise ToolError(f"Cannot read card '{name}': {exc}") from exc


def _run(argv, ctx):
    if ctx["dry_run"]:
        return {"would_run": [argv]}
    proc = subprocess.run(argv, capture_output=True, text=True, check=False)
    result = {"ok": proc.returncode == 0, "argv": argv,
              "returncode": proc.returncode, "stdout": proc.stdout,
              "stderr": proc.stderr}
    try:
        verdict = json.loads(proc.stdout)
    except ValueError:
        pass
    else:
        result["verdict"] = verdict
        if isinstance(verdict, dict) and verdict.get("ok") is False:
            result["ok"] = False
    return result


def _house(verb, *args):
    return [sys.executable, str(HERE / "house.py"), verb, *args]


def _doctor(args, ctx):
    return _run(_house("doctor", "--json"), ctx)


def _login(args, ctx):
    argv = _house("login", "--url", args["url"])
    if "account" in args:
        argv += ["--account", args["account"]]
    for key in ("submit", "map_only", "keep_tab"):
        if args.get(key):
            argv.append("--" + key.replace("_", "-"))
    return _run(argv, ctx)


def _note(args, ctx):
    return _run(_house("note", "--", args["host"], args["text"]), ctx)


def _close_tabs(args, ctx):
    return _run(_house("closetabs"), ctx)


def _card_get(args, ctx):
    if ctx["dry_run"]:
        return {"would_run": [{"action": "read_yaml",
                               "path": str(_card_path(args["kind"], args["name"]))}]}
    return {"card": load_card(args["kind"], args["name"])}


def _apps_open(args, ctx):
    return _run([sys.executable, str(Path.home() / "bin/open-trio.py")], ctx)


def _shield_search(args, ctx):
    argv = [sys.executable, str(Path.home() / "shield/multi_search.py"),
            args["kind"], args["id"]]
    if args.get("no_pick"):
        argv.append("--no-pick")
    return _run(argv, ctx)


def _playback_plan(steps, ctx):
    # Deliberately has no executor. Both playback handlers share this property.
    if ctx["dry_run"]:
        return {"would_run": steps}
    return {"ok": False, "refused": True,
            "reason": "Shield playback execution is disabled in Phase 7 part 1.",
            "would_run": steps}


def _shield_fire(args, ctx):
    return _playback_plan([
        ["ssh", THINKCENTRE, f"/srv/shield-cue/fire_first.sh {args['player']}"]
    ], ctx)


def _shield_playlist(args, ctx):
    # The mix source is intentionally unspecified: this build only documents
    # the procedure; a later phase must supply the playlist before enabling it.
    return _playback_plan([
        {"action": "write_mix", "via": ["ssh", THINKCENTRE],
         "path": "/srv/shield-cue/mix.m3u",
         "source": "prepared playlist (must be supplied in a later phase)"},
        ["ssh", THINKCENTRE,
         f"printf 'TOTAL={args['total']}\\n' > /srv/shield-cue/run.conf"],
        ["ssh", THINKCENTRE, "printf '1\\n' > /srv/shield-cue/state"],
        ["ssh", THINKCENTRE, "/srv/shield-cue/fire_first.sh jp"],
        ["ssh", THINKCENTRE, "sudo -n systemctl start shield-cue"],
    ], ctx)


def _shield_verify(args, ctx):
    return _run(["ssh", THINKCENTRE,
                 "timeout 20 /home/server/platform-tools/adb "
                 "-s 192.168.1.10:5555 shell dumpsys media_session"], ctx)


REGISTRY = {spec.name: spec for spec in [
    ToolSpec("house_doctor", "house", "Check whether the house stack is ready.",
             [], True, False, _doctor),
    ToolSpec("site_login", "web", "Map or fill a saved login; submit only on request.", [
        ArgSpec("url", str, True, help="Full sign-in URL."),
        ArgSpec("account", str, help="Saved account to fill."),
        ArgSpec("submit", bool, help="Submit after a verified fill."),
        ArgSpec("map_only", bool, help="List saved logins without picking one."),
        ArgSpec("keep_tab", bool, help="Leave the tool tab open."),
    ], False, False, _login),
    ToolSpec("site_note", "web", "Append a dated note to a site card.", [
        ArgSpec("host", str, True, help="Host on the site card."),
        ArgSpec("text", str, True, help="Note in plain words."),
    ], False, False, _note),
    ToolSpec("close_tabs", "web", "Close tabs kept by the login tools.",
             [], False, False, _close_tabs),
    ToolSpec("card_get", "house", "Read a book card.", [
        ArgSpec("kind", str, True, list(CARD_DIRS), "Card kind."),
        ArgSpec("name", str, True, help="Card file name without .yaml."),
    ], True, False, _card_get),
    ToolSpec("apps_open", "desktop", "Open James's Apps in unified Chrome.",
             [], False, False, _apps_open),
    ToolSpec("shield_search", "shield", "Search on the PC; never contact the Shield.", [
        ArgSpec("kind", str, True, ["movie", "series"], "Media kind."),
        ArgSpec("id", str, True, help="IMDb ID, or series ID:S:E."),
        ArgSpec("no_pick", bool, help="List results without saving a pick."),
    ], True, False, _shield_search),
    ToolSpec("shield_fire", "shield", "Document firing item 1; execution disabled.", [
        ArgSpec("player", str, enum=["jp", "vlc"], help="Player.", default="jp"),
        ArgSpec("confirm", str, help="Live requests require exactly FIRE."),
    ], False, True, _shield_fire),
    ToolSpec("shield_playlist", "shield", "Document playlist setup; execution disabled.", [
        ArgSpec("total", int, True, help="Number of playlist items."),
        ArgSpec("confirm", str, help="Live requests require exactly FIRE."),
    ], False, True, _shield_playlist),
    ToolSpec("shield_verify", "shield", "Read one media session through ThinkCentre ADB.",
             [], True, False, _shield_verify),
]}


def list_tools() -> list[dict]:
    """Public registry metadata, without Python types or handler objects."""
    return [{"name": spec.name, "surface": spec.surface,
             "summary": spec.summary, "read_only": spec.read_only,
             "live_only": spec.live_only,
             "args": [{"name": arg.name, "type": arg.type.__name__,
                       "required": arg.required, "enum": arg.enum,
                       "help": arg.help, "default": arg.default}
                      for arg in spec.args]}
            for spec in REGISTRY.values()]


def dispatch(name: str, raw_args: dict, dry_run: bool = False) -> dict:
    """Validate and run one action, returning one machine-readable verdict."""
    if name not in REGISTRY:
        raise ToolError(f"Unknown tool '{name}'.")
    spec = REGISTRY[name]
    verdict = {"tool": name, "ok": False, "dry_run": dry_run}
    try:
        args = validate_args(spec, raw_args)
        if spec.live_only and not dry_run:
            if args.get("confirm") != "FIRE" or os.environ.get("HOUSE_LIVE") != "1":
                return {**verdict, "refused": True,
                        "reason": 'Live playback requires confirm="FIRE" and HOUSE_LIVE=1.'}
        result = spec.handler(args, {"dry_run": dry_run})
        verdict.update(ok=result.get("ok", True), result=result)
        if result.get("refused"):
            verdict.update(refused=True, reason=result["reason"])
    except (ToolError, OSError, subprocess.SubprocessError) as exc:
        verdict["error"] = str(exc)
    return verdict
