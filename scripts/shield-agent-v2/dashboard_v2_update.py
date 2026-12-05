"""Render the v2-only dashboard watcher control from the installed originals.

Usage: dashboard_v2_update.py SOURCE_DIR STAGING_DIR. Does not install files.
"""
from pathlib import Path
import sys

WATCHER = '''V2_RUNNER = "/srv/archive/shield-agent/release-v2/shield_agent.py"
V2_ACTIVE = {"preparing", "loaded", "holding-metadata", "watching-final",
             "buffering", "buffered-playing", "stopping"}


def watcher_v2(action):
    try:
        p = subprocess.run(["/usr/sbin/runuser", "-u", "server", "--",
                            V2_RUNNER, action], capture_output=True,
                           text=True, timeout=45)
        d = json.loads(p.stdout)
        if p.returncode or not isinstance(d, dict) or not isinstance(d.get("phase"), str):
            raise ValueError
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"active": None, "item": None, "total": None, "phase": "error"}
    return {"active": d["phase"] in V2_ACTIVE, "item": d.get("loaded"),
            "total": d.get("total"), "phase": d["phase"]}


def watcher_status():
    return watcher_v2("status")


def watcher_stop():
    return watcher_v2("stop")


def watcher_toggle():
    # Old cached dashboard pages can still stop, but cannot start the old unit.
    return watcher_stop()


'''


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Unexpected dashboard layout')
    return text.replace(old, new)


def render(src, dest):
    original = (src / 'server.py').read_text()
    a, b = original.index('def watcher_status()'), original.index('def latest_signin_url()')
    server = original[:a] + WATCHER + original[b:]
    start = server.index('  GET  /watcher/status')
    end = server.index('\n\n', start)
    server = server[:start] + '''  GET  /watcher/status -> v2 watcher progress
  POST /watcher/stop   -> cancel the v2 watcher
  POST /watcher/toggle -> compatibility alias for stop''' + server[end:]
    compile(server, 'server.py', 'exec')
    html = (src / 'index.html').read_text()
    line = next(line for line in html.splitlines() if 'id="watcherToggle"' in line)
    html = replace_once(html, line, '    <button class="btn" id="watcherToggle" type="button" disabled>Stop Watcher</button>')
    html = replace_once(html, "sw.classList.add('on'); sw.setAttribute('aria-checked','true'); sw.disabled = false;", "sw.disabled = d.phase === 'stopping'; if (sw.disabled) st.textContent = 'Stopping...';")
    html = replace_once(html, '} else if (d) {', '} else if (d && d.active === false) {')
    html = replace_once(html, "sw.classList.remove('on'); sw.setAttribute('aria-checked','false'); sw.disabled = false;", 'sw.disabled = true;')
    html = replace_once(html, "fetch('/watcher/toggle'", "fetch('/watcher/stop'")
    html = replace_once(html, '  load();\n})();', '  load();\n  setInterval(load, 5000);\n})();')
    (dest / 'server.py').write_text(server)
    (dest / 'index.html').write_text(html)


if __name__ == '__main__':
    render(Path(sys.argv[1]), Path(sys.argv[2]))
