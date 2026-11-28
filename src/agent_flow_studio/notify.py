"""A desktop notification (a Windows toast; macOS and Linux when their tool is there).

Fire and forget: the text is never put in a command line as code (Windows: base64 strings
decoded inside a fixed script; macOS: `on run argv`; Linux: plain arguments); nothing waits for
it and a failure is only logged. `AFS_NOTIFY_OFF=1` turns it off (the tests always do).
"""
from __future__ import annotations

import base64
import logging
import os
import shutil
import subprocess
import sys
import threading

log = logging.getLogger(__name__)
APP = "Agent Flow Studio"
# Windows PowerShell's own app id: a toast needs a registered one, and this one always is
PS_APP_ID = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe"
_PS = r"""
$d = { param($b) [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b)) }
$title = [Security.SecurityElement]::Escape((& $d '{title}'))
$text = [Security.SecurityElement]::Escape((& $d '{text}'))
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml("<toast><visual><binding template='ToastGeneric'><text>$title</text><text>$text</text></binding></visual></toast>")
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{app}').Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""


def _b64(s: str) -> str:
    return base64.b64encode(s.encode("utf-8")).decode("ascii")


def command(title: str, text: str, platform: str = sys.platform) -> list[str] | None:
    """The command that shows the notification here, or None (no way to show one)."""
    title, text = title[:120], text[:300]
    if platform == "win32":
        script = _PS.replace("{title}", _b64(title)).replace("{text}", _b64(text)).replace("{app}", PS_APP_ID)
        enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                "-EncodedCommand", enc]
    if platform == "darwin" and shutil.which("osascript"):
        return ["osascript", "-e", "on run argv", "-e",
                "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run",
                title, text]
    if shutil.which("notify-send"):
        return ["notify-send", "--app-name", APP, title, text]
    return None


def desktop(title: str, text: str) -> bool:
    """Shows a desktop notification; False when off, not possible here, or it failed to start."""
    if os.getenv("AFS_NOTIFY_OFF") == "1":
        return False
    cmd = command(title, text)
    if cmd is None:
        return False
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, creationflags=flags)
        threading.Thread(target=p.wait, daemon=True).start()  # reaped: no zombie in the server
        return True
    except OSError:
        log.warning("desktop notification failed", exc_info=True)
        return False
