#!/usr/bin/env python3
"""Finalize James's approved container-to-native ChatGPT migration.
Host: James's Bazzite PC, as bazzite. Run only after native GUI verification.
Prerequisites: verified official RPM extracted under ~/.local/opt,
~/.local/bin/chatgpt symlink, stopped container saved as the image below.
Preserves profile data and archives old menu entries. No reboot or system layer.
Rollback: restore archived launchers and recreate distrobox from retired image.
Updates: this user-local installation is not managed by rpm-ostree or DNF.
"""
from pathlib import Path
import shutil
import subprocess

home = Path.home()
root = home / '.local/opt/chatgpt-26.1111.21308'
apps = home / '.local/share/applications'
archive = home / '.local/share/chatgpt-migration-2026-11-14'
archive.mkdir(parents=True, exist_ok=True)
assert (root / 'usr/lib/chatgpt/ChatGPT').is_file()
subprocess.run(['podman', 'image', 'exists', 'localhost/chatgpt-deb-retired:2026-11-14'], check=True)
for path in apps.glob('chatgpt-deb*.desktop'):
    target = archive / path.name
    if target.exists():
        raise SystemExit(f'Archive already exists: {target}')
    shutil.move(path, target)
# Preserve the exported desktop ID so James's existing taskbar pin still works.
launcher = apps / 'chatgpt-deb-chatgpt.desktop'
launcher.write_text(f'''[Desktop Entry]
Name=ChatGPT
Comment=ChatGPT by OpenAI, native installation
GenericName=AI assistant
Exec={home}/.local/bin/chatgpt %U
Icon={root}/usr/share/pixmaps/chatgpt.png
Type=Application
StartupNotify=true
StartupWMClass=chatgpt
Categories=Utility;Development;
MimeType=x-scheme-handler/codex;
''')
subprocess.run(['podman', 'rm', '--force', 'chatgpt-deb'], check=True)
subprocess.run(['update-desktop-database', str(apps)], check=True)
subprocess.run(['kbuildsycoca6', '--noincremental'], check=True)
print('Native launcher installed; old container removed; rollback image retained.')
print(f'Archived launchers: {archive}')
