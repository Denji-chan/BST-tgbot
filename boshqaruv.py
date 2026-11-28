"""BEST SHOP TREND bot: o'rnatish, Billz'ni tekshirish va ishga tushirish.

Faqat standart Python kutubxonasidan foydalanadi, shuning uchun hech narsa o'rnatmasdan ishlaydi.

Ishga tushirish (loyiha papkasida, cmd yoki PowerShell'da):
    python boshqaruv.py            # menyu
    python boshqaruv.py ornatish   # 1. paketlar va .env
    python boshqaruv.py tekshirish # 2. Billz'ni faqat o'qib tekshirish
    python boshqaruv.py ishga      # 3. botni ishga tushirish
"""

from __future__ import annotations

import getpass
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
ENV_FILE = ROOT / ".env"
ENV_TEMPLATE = ROOT / ".env.dist"
IS_WINDOWS = os.name == "nt"

REQUIRED_KEYS = (
    ("BOT_TOKEN", "Bot tokeni (@BotFather bergan uzun kod)", False),
    ("DEVELOPER_ID", "Telegram ID raqamingiz (@userinfobot ko'rsatadi)", False),
    ("BILLZ_SECRET_TOKEN", "Billz integratsiya kaliti (yozganda ekranda ko'rinmaydi)", True),
)


def venv_python() -> Path:
    if IS_WINDOWS:
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def child_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run(*args: str | Path) -> int:
    return subprocess.call([str(a) for a in args], cwd=ROOT, env=child_env())


def check_python() -> bool:
    major, minor = sys.version_info[:2]
    print(f"Python versiyasi: {major}.{minor}")
    if (major, minor) < (3, 11):
        print("Python 3.11 yoki undan yangisi kerak (3.12 tavsiya etiladi): https://www.python.org/downloads/")
        return False
    return True


def read_env_values(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def set_env_value(path: Path, key: str, value: str) -> None:
    """Kalitning qiymatini almashtiradi, bo'lmasa oxiriga qo'shadi. Boshqa qatorlarga tegmaydi."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    for index, line in enumerate(lines):
        if line.strip().startswith(f"{key}="):
            lines[index] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def ask(prompt: str, secret: bool) -> str:
    while True:
        value = (getpass.getpass(f"{prompt}: ") if secret else input(f"{prompt}: ")).strip()
        if value:
            return value
        print("Bo'sh bo'lmasin, qaytadan yozing.")


def fill_env() -> None:
    if not ENV_FILE.exists():
        shutil.copyfile(ENV_TEMPLATE, ENV_FILE)
        print(".env fayli yaratildi.")
    current = read_env_values(ENV_FILE)
    for key, prompt, secret in REQUIRED_KEYS:
        if current.get(key):
            answer = input(f"{key} allaqachon yozilgan. O'zgartirasizmi? (ha/yo'q) [yo'q]: ").strip().lower()
            if answer not in ("ha", "h", "yes", "y"):
                continue
        value = ask(prompt, secret)
        if key == "DEVELOPER_ID" and not value.isdigit():
            print("Telegram ID faqat raqamlardan iborat bo'ladi. Keyinroq .env faylida tuzatib qo'ying.")
        set_env_value(ENV_FILE, key, value)
    print(".env saqlandi.")


def install() -> int:
    print("=== 1. O'rnatish ===")
    if not check_python():
        return 1
    if not venv_python().exists():
        print("Virtual muhit yaratilmoqda (.venv)...")
        venv.EnvBuilder(with_pip=True).create(VENV_DIR)
    print("Paketlar o'rnatilmoqda, 1-3 daqiqa kuting...")
    run(venv_python(), "-m", "pip", "install", "--upgrade", "pip")
    if run(venv_python(), "-m", "pip", "install", "-r", ROOT / "requirements.txt") != 0:
        print("Paketlar o'rnatilmadi. Internetni tekshiring va qayta urinib ko'ring.")
        return 1
    fill_env()
    print("O'rnatish tugadi. Keyingi qadam: python boshqaruv.py tekshirish")
    return 0


def ensure_installed() -> bool:
    if not venv_python().exists():
        print("Avval o'rnating: python boshqaruv.py ornatish")
        return False
    if not ENV_FILE.exists():
        print(".env fayli yo'q. Avval: python boshqaruv.py ornatish")
        return False
    return True


def check_billz() -> int:
    print("=== 2. Billz'ni tekshirish (faqat o'qiladi, hech narsa yozilmaydi) ===")
    if not ensure_installed():
        return 1
    phone = input("Billz'dagi biror mijoz telefoni (masalan 901234567) yoki Enter: ").strip()
    args: list[str | Path] = [venv_python(), "-m", "scripts.billz_check"]
    if phone:
        args += ["--phone", phone]
    code = run(*args)
    print("Natija billz_check_natija.txt faylida. Shu faylni dasturchiga yuboring.")
    return code


def start_bot() -> int:
    print("=== 3. Botni ishga tushirish ===")
    if not ensure_installed():
        return 1
    # Baza jadvallarini app.py o'zi yaratadi/yangilaydi
    print("Bot ishga tushdi. To'xtatish uchun Ctrl+C bosing yoki oynani yoping.")
    try:
        return run(venv_python(), "app.py")
    except KeyboardInterrupt:
        print("Bot to'xtatildi.")
        return 0


COMMANDS = {"ornatish": install, "tekshirish": check_billz, "ishga": start_bot}


def menu() -> int:
    print("BEST SHOP TREND bot")
    print("  1 - O'rnatish (bir marta)")
    print("  2 - Billz'ni tekshirish")
    print("  3 - Botni ishga tushirish")
    choice = input("Tanlang (1/2/3): ").strip()
    action = {"1": install, "2": check_billz, "3": start_bot}.get(choice)
    if action is None:
        print("Noto'g'ri tanlov.")
        return 1
    return action()


def main() -> int:
    os.chdir(ROOT)
    if len(sys.argv) > 1:
        action = COMMANDS.get(sys.argv[1])
        if action is None:
            print(__doc__)
            return 1
        return action()
    code = menu()
    if IS_WINDOWS:
        input("\nOynani yopish uchun Enter bosing...")
    return code


if __name__ == "__main__":
    sys.exit(main())
