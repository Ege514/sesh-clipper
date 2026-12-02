import ctypes
import ctypes.wintypes
import psutil

GAME_SIGNATURES = [
    (["league of legends", "leagueclient"], "LoL"),
    (["cs2.exe", "counter-strike 2"], "CS2"),
    (["rocketleague.exe", "rocket league"], "Rocket League"),
    (["discovery.exe", "the finals"], "THE FINALS"),
    (["sotgame.exe", "sea of thieves"], "Sea of Thieves"),
    (["projectzomboid", "project zomboid"], "Project Zomboid"),
    (["cod.exe", "call of duty", "modern warfare"], "CoD"),
    (["valorant"], "Valorant"),
    (["lethal company"], "Lethal Company"),
    (["apex", "r5apex.exe"], "Apex Legends"),
    (["fortnite"], "Fortnite"),
    (["pubg", "tslgame.exe"], "PUBG"),
    (["overwatch"], "Overwatch 2"),
]

IGNORED_PROCESSES = {
    "explorer.exe",
    "applicationframehost.exe",
    "shellexperiencehost.exe",
    "searchhost.exe",
    "dwm.exe",
    "taskmgr.exe",
    "chrome.exe",
    "firefox.exe",
    "brave.exe",
    "msedge.exe",
    "discord.exe",
    "code.exe",
    "seshclipper.exe",
    "python.exe",
    "pythonw.exe",
}


def get_foreground_process_and_title() -> tuple[str, str]:
    """Read active foreground window title and process executable name cleanly."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "", ""

        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()

        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = ""
        if pid.value:
            try:
                proc_name = psutil.Process(pid.value).name().strip()
            except Exception:
                proc_name = ""
        return proc_name, title
    except Exception:
        return "", ""


def detect_active_game() -> str:
    """Detect currently focused game from active window or running game process."""
    proc_name, title = get_foreground_process_and_title()
    haystack = f"{proc_name} {title}".lower()

    for keywords, game_label in GAME_SIGNATURES:
        if any(k in haystack for k in keywords):
            return game_label

    # Fallback: check running processes for common games if Alt-Tabbed briefly
    try:
        for p in psutil.process_iter(["name"]):
            pname = (p.info.get("name") or "").lower()
            for keywords, game_label in GAME_SIGNATURES:
                if any(k in pname for k in keywords):
                    return game_label
    except Exception:
        pass

    return "Diğer"
