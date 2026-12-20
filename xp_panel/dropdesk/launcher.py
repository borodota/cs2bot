"""Start Steam with a Deathmatch menu preference. No login or queue commands."""

import subprocess
from pathlib import Path


def launch_deathmatch():
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
        path = Path(winreg.QueryValueEx(key, "SteamExe")[0])
    if not path.is_absolute() or path.name.lower() != "steam.exe" or not path.is_file():
        raise OSError("Откройте Steam и войдите в свой аккаунт")
    subprocess.Popen(
        [str(path), "-applaunch", "730", "+ui_playsettings_mode_official_v20", "deathmatch"],
        cwd=path.parent,
    )
