"""Offline page operations for Phase 4 of the house control stack.

A capture is a plain dict: url, final_url, redirects, title, captured_at,
frames [{url, name, cross_origin}], ax_tree [{role, name, value}],
forms [{action, inputs: [{name, type, label, autocomplete}]}], text_sample,
network [{url, status, mime, kind}], markers {has_canvas, flutter,
signout_text, account_name}, and screenshot_taken. Missing keys are empty.

Never carry a password value: forms retain only field descriptions and
the interactive outline omits all values. gate_decide is the one decision
point for commit clicks. probe_possible false is a first-class card value,
not an error. Nothing here opens a browser, performs I/O, or imports YAML.
"""
import json
import re
import string
import unicodedata
from urllib.parse import urlsplit


FAMILY_NOTES = {
    "two-step": [
        "Password comes on a second page; the first submit does not complete login.",
    ],
    "code-only": [
        "No saved password exists; a code arrives by text or email; never guess.",
    ],
    "okta": ["Hosted Okta widget; the form may live in a frame."],
    "single-form": ["Single-form login is the general driver's home ground."],
    "gigya": ["Hosted Gigya screenset; fields may be inside iframes."],
    "google-sso": [
        "Sign-in is a Google account chooser (SSO); no saved password pair "
        "exists for this site. The driver picks the named account row in "
        "Google's chooser; it never types a Google password.",
    ],
    "unknown": ["No family knowledge yet; recon notes are all there is."],
}

COMMIT_PHRASES = ["pay", "place order", "buy", "send", "confirm transfer",
                  "delete"]

_INTERACTIVE_ROLES = {
    "button", "link", "textbox", "checkbox", "radio", "combobox", "listbox",
    "menuitem", "tab", "switch", "searchbox",
}
_SIGN_OUT = re.compile(r"\b(?:sign|log)[\s-]*out\b", re.I)
_GENERIC_PROBE_MARKERS = frozenset({
    "continue", "next", "back", "cancel", "submit", "ok", "done", "skip",
    "menu", "home", "search", "close", "help", "support", "sign in", "log in",
    "login", "sign up", "join", "subscribe", "follow", "get started",
    "learn more", "see more", "download", "app", "post", "create account",
})


def _strong_probe_markers(signals):
    """Keep only account identities and evidence of a sign-out control."""
    markers = []
    account_name = signals.get("account_name")
    if isinstance(account_name, str):
        normalized = " ".join(account_name.split())
        if len(normalized) >= 2 and normalized.casefold() not in _GENERIC_PROBE_MARKERS:
            markers.append(account_name)
    if signals.get("sign_out_control"):
        markers.append("Sign Out")
    return markers


_CHALLENGE = re.compile(
    r"verify you are human|checking your browser|just a moment|are you a robot",
    re.I)
_LOGIN_REQUIRED = re.compile(
    r"\b(?:sign[\s-]*in|log[\s-]*in)\s+(?:is\s+)?required\s+to\s+continue\b"
    r"|\b(?:must|please)\s+(?:sign[\s-]*in|log[\s-]*in)\s+to\s+continue\b"
    r"|\b(?:sign[\s-]*in|log[\s-]*in)\s+to\s+continue\b", re.I)
_USER_HINT = re.compile(r"user|email|e-mail|account|login", re.I)
_PHONE_HINT = re.compile(r"phone|mobile|tel", re.I)
_GOOGLE_CONTROL_PREFIXES = (
    "sign in with google", "continue with google", "log in with google",
    "login with google", "sign up with google",
)
_CODE_CONTROL = re.compile(r"\b(?:send\s+code|text\s+me|email\s+me\s+a\s+code)\b",
                           re.I)


def _inputs(form):
    return form.get("inputs") or []


def _is_password(field):
    return (field.get("type") or "").lower() == "password"


def _is_username(field):
    kind = (field.get("type") or "text").lower()
    hint = " ".join(field.get(key) or "" for key in ("name", "label"))
    autocomplete = (field.get("autocomplete") or "").lower().split()
    return kind == "email" or (kind == "text" and (
        bool(_USER_HINT.search(hint)) or "username" in autocomplete
        or "email" in autocomplete))


def _is_contact(field):
    kind = (field.get("type") or "text").lower()
    hint = " ".join(field.get(key) or "" for key in ("name", "label"))
    autocomplete = (field.get("autocomplete") or "").lower().split()
    return kind in ("email", "tel") or (kind == "text" and (
        bool(re.search(r"email|e-mail", hint, re.I))
        or bool(_PHONE_HINT.search(hint))
        or any(token == "email" or token.startswith("tel")
               for token in autocomplete)))


def _controls(capture):
    return [node for node in (capture.get("ax_tree") or [])
            if (node.get("role") or "").lower() in _INTERACTIVE_ROLES]


def _google_sso(capture):
    """Return (found, via): a named Google control wins over a Google frame.

    Body text alone never counts; only an interactive control or a frame URL.
    """
    for node in _controls(capture):
        name = normalize_name(node.get("name") or "")
        if (name.startswith(_GOOGLE_CONTROL_PREFIXES)
                or (name == "google" and
                    (node.get("role") or "").lower() == "button")):
            return True, "control"
    for frame in capture.get("frames") or []:
        url = (frame.get("url") or "").lower()
        if ("accounts.google.com/gsi" in url
                or "accounts.google.com/v3/signin" in url
                or ("accounts.google.com" in url and "client_id" in url)):
            return True, "frame"
    return False, None


def detect_family(capture):
    """Recognize hosted providers first so their field shapes do not mask them."""
    forms = capture.get("forms") or []
    fields = [field for form in forms for field in _inputs(form)]
    hosts = [urlsplit(capture.get(key) or "").hostname or ""
             for key in ("url", "final_url")]
    mentions = " ".join([capture.get("title") or "",
                         capture.get("text_sample") or "",
                         json.dumps(capture.get("markers") or {})]).lower()
    if any("okta.com" in host for host in hosts) or "okta" in mentions:
        return "okta"
    urls = [entry.get("url") or ""
            for key in ("network", "frames")
            for entry in (capture.get(key) or [])]
    if any("gigya" in url.lower() for url in urls):
        return "gigya"
    if _google_sso(capture)[0]:
        return "google-sso"

    names = [node.get("name") or "" for node in _controls(capture)]
    if not any(_is_password(field) for field in fields):
        if any(_is_contact(field) for field in fields) and any(
                _CODE_CONTROL.search(name) for name in names):
            return "code-only"
    if any(any(_is_username(field) for field in _inputs(form))
           and not any(_is_password(field) for field in _inputs(form))
           for form in forms) and any(
               normalize_name(name) in ("next", "continue") for name in names):
        return "two-step"
    combined = [form for form in forms
                if any(_is_username(field) and _USER_HINT.search(
                    " ".join(field.get(key) or "" for key in ("name", "label")))
                    for field in _inputs(form))
                and any(_is_password(field) for field in _inputs(form))]
    return "single-form" if len(combined) == 1 else "unknown"


def build_recon_map(capture):
    """Reduce a capture to field descriptions and evidence, never field values.

    probe_possible requires sign-out or non-generic account evidence;
    live grading refines whether that evidence is a reliable session probe.
    The card format treats that no-probe result as a first-class value.
    """
    requested = capture.get("url") or ""
    final_url = capture.get("final_url") or requested
    markers = capture.get("markers") or {}
    forms = [{"action": form.get("action") or "", "inputs": [
        {key: field.get(key) or ""
         for key in ("name", "type", "label", "autocomplete")}
        for field in _inputs(form)]}
        for form in (capture.get("forms") or [])]
    frames = [{"url": frame.get("url") or "",
               "name": frame.get("name") or "",
               "cross_origin": bool(frame.get("cross_origin"))}
              for frame in (capture.get("frames") or [])]
    controls = _controls(capture)
    interactive = []
    seen = set()
    for node in controls:
        role = (node.get("role") or "").lower()
        name = node.get("name") or ""
        if (role, name) not in seen:
            seen.add((role, name))
            interactive.append({"role": role, "name": name})
        if len(interactive) == 80:
            break
    sign_out = any(_SIGN_OUT.search(node.get("name") or "")
                   for node in controls)
    fields = [field for form in forms for field in _inputs(form)]
    password = any(_is_password(field) for field in fields)
    title = capture.get("title") or ""
    text = capture.get("text_sample") or ""
    requested_path = urlsplit(requested).path.lower()
    final_path = urlsplit(final_url).path.lower()
    login_path = r"login|signin|sign-in"
    login_bounce = (requested_path != final_path
                    and bool(re.search(login_path, final_path))
                    and not re.search(login_path, requested_path))
    data_calls = [{"url": entry.get("url") or "",
                   "status": entry.get("status"),
                   "mime": entry.get("mime") or ""}
                  for entry in (capture.get("network") or [])
                  if (entry.get("kind") or "").lower() in ("fetch", "xhr")
                  or "json" in (entry.get("mime") or "").lower()][:40]
    return {
        "host": urlsplit(final_url).hostname or "",
        "final_url": final_url,
        "redirects": list(capture.get("redirects") or []),
        "title": title,
        "frames": frames,
        "forms": forms,
        "interactive": interactive,
        "signin_signals": {
            "sign_out_control": sign_out,
            "account_name": markers.get("account_name"),
            "password_field_present": password,
            "google_sso": _google_sso(capture)[0],
        },
        "wall_signals": {
            "challenge": bool(_CHALLENGE.search(title + " " + text)),
            "captcha_frame": any(
                token in frame["url"].lower() for frame in frames
                for token in ("recaptcha", "hcaptcha", "challenges.cloudflare.com")),
            "login_wall": bool((password and login_bounce)
                               or _LOGIN_REQUIRED.search(text)),
        },
        "app_kind": "canvas" if markers.get("flutter") or (
            markers.get("has_canvas") and len(capture.get("ax_tree") or []) < 10)
            else "dom",
        "family": detect_family(capture),
        "data_calls": data_calls,
        "probe_possible": bool(_strong_probe_markers({
            "sign_out_control": sign_out,
            "account_name": markers.get("account_name"),
        })),
    }


def _is_punctuation(char):
    return char in string.punctuation or unicodedata.category(char).startswith("P")


def normalize_name(name):
    """Ignore case and decorative punctuation so labels cannot hide a commit."""
    name = " ".join((name or "").lower().split())
    start, end = 0, len(name)
    while start < end and (_is_punctuation(name[start]) or name[start].isspace()):
        start += 1
    while end > start and (_is_punctuation(name[end - 1]) or name[end - 1].isspace()):
        end -= 1
    return name[start:end]


def is_commit_control(role, name):
    """Use the name alone; a different accessibility role cannot bypass the gate."""
    name = normalize_name(name)
    for phrase in COMMIT_PHRASES:
        if name == phrase:
            return True
        if name.startswith(phrase):
            boundary = name[len(phrase)]
            if boundary.isspace() or boundary.isdigit() or _is_punctuation(boundary):
                return True
    return False


def gate_decide(role, name, page_url, ticket=None, amount_cents=None):
    """Make the sole commit-click decision and retain its journal context."""
    commit = is_commit_control(role, name)
    allow = not commit
    reason = "not a commit control"
    if commit:
        import tickets
        check = tickets.gate_check(ticket, page_url, amount_cents)
        allow = check["allow"]
        reason = check["reason"]
    return {"allow": allow, "reason": reason, "role": role, "name": name,
            "page": page_url, "commit": commit,
            "ticket": ticket if commit else None}


def verify_bill_read(first, second, last_known=None):
    """Trust matching reads, returning the reload's fields even when flagged.

    Due dates are retained but are not part of the specified agreement test.
    A large historical change is a flag, independent of two-read verification.
    """
    first, second = first or {}, second or {}
    amount = second.get("amount")
    flags = []
    if first.get("amount") != amount:
        flags.append("amount changed between reads")
    if first.get("account_ending") != second.get("account_ending"):
        flags.append("account ending changed between reads")
    if first.get("amount") is None or amount is None:
        flags.append("amount missing")
    verified = not flags
    previous = (last_known or {}).get("amount")
    if previous is not None and amount is not None:
        difference = abs(amount - previous)
        if difference > 0.25 * abs(previous) and difference > 25:
            flags.append("big change from last known amount: flagged, not trusted")
    return {"verified": verified, "flags": flags, "amount": amount,
            "due": second.get("due"), "account_ending": second.get("account_ending")}


def _yaml_string(value):
    """Quote ambiguous scalars with JSON escapes, which YAML also understands."""
    value = str(value)
    reserved = {"true", "false", "yes", "no", "on", "off", "null", "none"}
    if (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_./@ -]*", value)
            and value == value.strip() and value.lower() not in reserved):
        return value
    return json.dumps(value, ensure_ascii=True)


def _yaml_list(lines, key, values, indent=0):
    prefix = " " * indent
    if values:
        lines.append(prefix + key + ":")
        lines.extend(prefix + "  - " + _yaml_string(value) for value in values)
    else:
        lines.append(prefix + key + ": []")


def draft_card_yaml(host, recon_map, note_lines=None):
    """Emit the fixed book schema without making YAML a runtime dependency.

    Extra recon lesson lines join quirks; the card's dated notes start empty.
    A caller may supply captured_at (ISO timestamp) or recon_at in the map.
    """
    family = recon_map.get("family") or "unknown"
    final_url = recon_map.get("final_url") or ""
    lines = ["site: " + _yaml_string(host),
             "name: " + _yaml_string(recon_map.get("title") or host),
             "entry_url: " + _yaml_string(final_url),
             "family: " + _yaml_string(family)]
    if family == "google-sso":
        lines.append('account_user: ""')
    quirks = list(FAMILY_NOTES.get(family, [])[:1])
    quirks.extend(note_lines or [])
    quirks.append("Draft card from recon; unverified.")
    _yaml_list(lines, "quirks", quirks)
    lines.append("notes: []")
    _yaml_list(lines, "data_calls", [entry.get("url") or ""
                                   for entry in (recon_map.get("data_calls") or [])])
    captured = recon_map.get("recon_at") or recon_map.get("captured_at")
    if captured:
        date = str(captured).split("T", 1)[0].split(" ", 1)[0]
        lines.append("recon_at: " + _yaml_string(date))
    markers = _strong_probe_markers(recon_map.get("signin_signals") or {})
    if recon_map.get("probe_possible") and markers:
        lines.extend(["signed_in:",
                      "  url_contains: " + _yaml_string(urlsplit(final_url).path)])
        _yaml_list(lines, "markers", markers, indent=2)
    else:
        lines.append("signed_in: null  # no probe possible (recon)")
    return "\n".join(lines) + "\n"


def distill_recipe(host, actions):
    """Keep only targets, never fill values; replay must consult gate_decide.

    Commit targets carry ticket-required even though Phase 4 accepts no ticket.
    """
    steps = []
    for action in actions or []:
        role, name = action.get("role") or "", action.get("name") or ""
        step = {"verb": action.get("verb") or "",
                "target": {"role": role, "name": name,
                           "label": action.get("label")}}
        if is_commit_control(role, name):
            step["gate"] = "ticket-required"
        steps.append(step)
    return {"site": host, "draft": True, "steps": steps}


def journal_counts(events):
    """Count explicit event flags so grading does not infer tool use from text."""
    return {"tool_calls": sum(1 for event in events if event.get("tool_call") is True),
            "screenshots": sum(1 for event in events if event.get("screenshot") is True)}
