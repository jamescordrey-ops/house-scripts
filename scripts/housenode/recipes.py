"""Stored recipes and checked replay, with all live work left to a runner."""
import os
from pathlib import Path

import yaml


HOUSE_HOME = Path(os.environ.get(
    "HOUSE_HOME", Path.home() / ".local/share/house"))
BOOK_DIR = HOUSE_HOME / "book"
RECIPES_DIR = BOOK_DIR / "recipes"
CHECK_KINDS = (
    "landed_signals", "readback", "two_signal_state", "url_contains", "marker",
)


def validate_recipe(recipe) -> list:
    """Collect problems together so a stored recipe can be repaired in one pass."""
    errors = []
    if not isinstance(recipe, dict):
        return ["recipe must be a mapping"]
    for field in ("host", "name"):
        if not isinstance(recipe.get(field), str) or not recipe[field].strip():
            errors.append(f"{field} must be a non-empty string")
    if recipe.get("status") not in ("draft", "kept"):
        errors.append("status must be draft or kept")
    if not isinstance(recipe.get("patches", []), list):
        errors.append("patches must be a list")
    steps = recipe.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("steps must be a non-empty list")
        return errors
    seen = set()
    for index, step in enumerate(steps, 1):
        label = f"step {index}"
        if not isinstance(step, dict):
            errors.append(f"{label} must be a mapping")
            continue
        step_id = step.get("id")
        if not isinstance(step_id, str) or not step_id.strip():
            errors.append(f"{label} must have a non-empty id")
        else:
            label += f" ({step_id})"
            if step_id in seen:
                errors.append(f"{label}: duplicate step id {step_id!r}")
            seen.add(step_id)
        action = step.get("action")
        if (not isinstance(action, dict)
                or ("verb" in action) == ("login" in action)):
            errors.append(f"{label}: action must have exactly one of verb/login")
        elif "verb" in action:
            if not isinstance(action["verb"], str) or not action["verb"].strip():
                errors.append(f"{label}: action verb must be a non-empty string")
            if not isinstance(action.get("args", {}), dict):
                errors.append(f"{label}: action args must be a mapping")
        elif action["login"] is not True:
            errors.append(f"{label}: action login must be true")
        if not isinstance(step.get("commit", False), bool):
            errors.append(f"{label}: commit must be true or false")
        check = step.get("check")
        if not isinstance(check, dict) or not check:
            prefix = "commit step requires" if step.get("commit") else "missing"
            errors.append(f"{label}: {prefix} check mapping")
        elif check.get("kind") not in CHECK_KINDS:
            errors.append(f"{label}: unknown check kind {check.get('kind')!r}")
    return errors


def load_recipe(path) -> dict:
    """Reject invalid files before any runner can act on their steps."""
    try:
        recipe = yaml.safe_load(Path(path).read_text())
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid recipe {path}: invalid YAML: {exc}") from exc
    errors = validate_recipe(recipe)
    if errors:
        raise ValueError(f"Invalid recipe {path}:\n" + "\n".join(errors))
    recipe.setdefault("patches", [])
    for step in recipe["steps"]:
        step.setdefault("commit", False)
    return recipe


def save_recipe(recipe, path):
    """Keep recipes under the book so the existing book mirror includes them."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as fh:
        yaml.safe_dump(recipe, fh, sort_keys=False)


def replay(recipe, runner, path=None) -> dict:
    """Stop at the first failed check or commit gate; only full success promotes.

    Pass the recipe's file as path to persist promotion. Runner exceptions
    propagate and never promote a draft. No live stack is imported here.
    """
    errors = validate_recipe(recipe)
    if errors:
        raise ValueError("Invalid recipe:\n" + "\n".join(errors))
    report = {
        "host": recipe["host"], "ok": False, "completed_steps": [],
        "stopped_at": None, "agent_needed": None, "reason": None,
        "promoted": False,
    }
    for step in recipe["steps"]:
        if step.get("commit", False):
            report.update(stopped_at=step["id"], agent_needed=step["id"],
                          reason="commit gate: ticket required")
            return report
        result = runner.do_action(step)
        if not runner.do_check(step, result):
            report.update(stopped_at=step["id"], agent_needed=step["id"],
                          reason="check failed")
            return report
        report["completed_steps"].append(step["id"])
    if recipe["status"] == "draft":
        if path is not None:
            save_recipe(dict(recipe, status="kept"), path)
        recipe["status"] = "kept"
        report["promoted"] = True
    report["ok"] = True
    return report


def apply_patch(recipe, step_id, changes: dict, note: str, at: str) -> dict:
    """Record a step repair alongside its reason for the next replay."""
    for step in recipe["steps"]:
        if step["id"] == step_id:
            step.update(changes)
            recipe.setdefault("patches", []).append(
                {"at": at, "step": step_id, "note": note})
            return recipe
    raise KeyError(step_id)
