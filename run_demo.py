"""EHS Inspector v0.5.1 entry point: local API-first demo with optional browser launch."""
import argparse
import os
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from dotenv import load_dotenv
import uvicorn

ROOT = Path(__file__).resolve().parent

# Keep operator credentials outside versioned release folders. An extracted
# public ZIP never includes API keys, while a private local configuration can
# survive a future update to the demo's versioned source directory.
LOCAL_ENV = ROOT / ".env"
LOCAL_APPDATA = os.environ.get("LOCALAPPDATA", "")
PERSISTENT_ENV = (Path(LOCAL_APPDATA) / "EHSInspectorAgent" / "private" / ".env") if LOCAL_APPDATA else None
if LOCAL_ENV.is_file():
    load_dotenv(LOCAL_ENV, override=False)
elif PERSISTENT_ENV and PERSISTENT_ENV.is_file():
    load_dotenv(PERSISTENT_ENV, override=False)


def _is_ehs_ready(url: str) -> bool:
    """Probe loopback without going through system HTTP proxies."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=1.5) as response:
            if response.status != 200:
                return False
            page = response.read(32000).decode("utf-8", errors="replace")
            return '<meta name="ehs-app-id" content="ehs-inspector-agent">' in page
    except (OSError, ValueError, UnicodeError):
        return False


def _open_browser(url: str) -> None:
    """Use the Windows shell association; Edge is a fallback, not a requirement."""
    try:
        if os.name == "nt":
            os.startfile(url)
        elif not webbrowser.open_new_tab(url):
            raise RuntimeError("No default browser available")
        print(f"[EHS] Browser launch requested: {url}", flush=True)
    except (OSError, RuntimeError) as exc:
        print(f"[EHS] Default browser unavailable ({type(exc).__name__}): {exc}", flush=True)
        if os.name == "nt":
            import subprocess
            edge = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if not edge.is_file():
                edge = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if edge.is_file():
                try:
                    subprocess.Popen([str(edge), url], close_fds=True)
                    print("[EHS] Edge fallback launch requested.", flush=True)
                    return
                except OSError as edge_exc:
                    print(f"[EHS] Edge fallback failed: {edge_exc}", flush=True)
        print(f"[EHS] Open manually: {url}", flush=True)


def _open_when_ready(url: str) -> None:
    for _ in range(120):
        if _is_ehs_ready(url):
            _open_browser(url)
            return
        time.sleep(0.5)
    print(f"[EHS] Server did not become ready. Open manually: {url}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="EHS Inspector API-first demo")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--open-browser",
        action="store_true",
        help="Open the local web page only after the EHS server responds",
    )
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        access = os.getenv("EHS_DEMO_ACCESS_CODE", "").strip()
        if len(access) < 16 or access.startswith("CHANGE_TO_"):
            parser.error("Public/LAN binding requires a real, random EHS_DEMO_ACCESS_CODE of 16+ characters")

    url = f"http://127.0.0.1:{args.port}/"
    if args.open_browser and args.host in ("127.0.0.1", "localhost"):
        if _is_ehs_ready(url):
            print("[EHS] An existing EHS v0.5 service is ready.", flush=True)
            _open_browser(url)
            raise SystemExit(0)
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
        print("[EHS] Starting local server; the browser opens when ready.", flush=True)

    uvicorn.run("demo_server.app:app", host=args.host, port=args.port, reload=False, access_log=False)


if __name__ == "__main__":
    main()
