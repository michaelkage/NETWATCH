import ipaddress
import platform
import re
import shutil
import subprocess

_HOSTNAME = re.compile(
    r"(?=.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)"
    r"(?:\.(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?))*\.?$"
)


def _validated_target(target: str) -> str:
    value = target.strip()
    if not value or any(char.isspace() for char in value):
        raise ValueError("Enter a valid IP address or hostname.")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        if not _HOSTNAME.fullmatch(value):
            raise ValueError("Enter a valid IP address or hostname.")
    return value


def open_native_ping(target: str) -> None:
    """Open the OS terminal with its native continuous ping command."""
    host = _validated_target(target)
    system = platform.system()

    if system == "Windows":
        subprocess.Popen(
            ["cmd.exe", "/k", "ping", "-t", host],
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
        return

    if system == "Darwin":
        script = f'tell application "Terminal" to do script "ping {host}"'
        subprocess.Popen(["osascript", "-e", script])
        return

    terminal = shutil.which("x-terminal-emulator")
    if terminal:
        subprocess.Popen([terminal, "-e", "ping", host])
        return

    for name, arguments in (
        ("gnome-terminal", ["--", "ping", host]),
        ("konsole", ["-e", "ping", host]),
        ("xterm", ["-e", "ping", host]),
    ):
        executable = shutil.which(name)
        if executable:
            subprocess.Popen([executable, *arguments])
            return

    raise RuntimeError("No supported terminal emulator was found.")
