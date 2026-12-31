"""Select an executable browser without disabling its sandbox."""
import os
from pathlib import Path
import shutil
import sys


def discover():
    for cmd in ("google-chrome", "google-chrome-stable", "chrome", "chromium", "chromium-browser"):
        found = shutil.which(cmd)
        if found:
            return Path(found)
    for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.getenv(root):
            path = Path(os.environ[root])/"Google/Chrome/Application/chrome.exe"
            if path.is_file():
                return path
    for app in ("Google Chrome", "Chromium"):
        path = Path("/Applications")/(app+".app")/"Contents/MacOS"/app
        if path.is_file():
            return path
    return None


if __name__ == "__main__":
    browser = Path(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] else discover()
    if browser and browser.is_file() and os.access(browser, os.X_OK):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf8") as env:
            print("SVG_TEST_BROWSER=" + str(browser), file=env)
        print("Browser:", browser)
    elif len(sys.argv) > 1:
        raise SystemExit("Chrome required for browser tests")
    else:
        print("Hosted browser missing, request setup-chrome")
