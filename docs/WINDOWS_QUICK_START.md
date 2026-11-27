# EHS Inspector Agent v0.5.1 - Windows quick start

1. Extract the entire `EHS_Inspector_Agent_Web_Demo_v0.5.1_Generic.zip` into a folder. Do not run scripts from inside the compressed ZIP.
2. Install Python 3.11 or newer (Python 3.13 recommended). Make sure the Windows `py` launcher is installed.
3. Double-click `start_demo_windows.bat` inside the extracted folder.
4. On first launch, the script creates `.venv` and installs dependencies (internet needed only for this installation). **Do not close the window.**
5. When the service responds, the launcher opens `http://127.0.0.1:8765/` in the default browser. It also prints the URL if browser launch is blocked.
6. To completely stop EHS background processes, double-click stop_demo_windows.bat in the same folder. It stops only EHS-owned Python processes and verifies port 8765 is free. It does NOT close your Edge browser or RDC. No administrator privileges are normally required.

## Private model configuration across updates

This public ZIP contains no API keys, provider credentials, or personal images.
For operator-controlled default models, copy your own authorized .env to the
extracted project directory, or keep it in
%LOCALAPPDATA%\EHSInspectorAgent\private\.env.
run_demo.py reads the project .env first and falls back to the user-local
file. This allows future versioned directories to reuse the operator's private
configuration without packaging it into a distributable ZIP.
New recipients must configure their own authorized API or choose visitor BYOK.
A visible model list alone does not prove a successful model inference request.

## Diagnostics

- If Windows says "The system cannot find the path specified", check that `run_demo.py` and `start_demo_windows.bat` are in the **same extracted folder**.
- If it reports missing Python, install Python 3.11+ with the Windows `py` launcher and run `install_demo_windows.bat` manually.
- If installation fails, check internet/proxy connectivity, then rerun `install_demo_windows.bat`.
- If the browser does not open automatically, paste `http://127.0.0.1:8765/` in Edge. The launcher prints clear messages before and after the server becomes ready.
- If port 8765 is already occupied, an existing EHS v0.5.1 server is detected and the browser is opened; an unrelated process on that port causes a startup error rather than opening the wrong page.
- The demo is localhost-only by default. It does not become remotely accessible merely by starting it.
- The public ZIP has no private `.env`, API Key, personal photographs or original workplace documents.
- Without a configured default AI API, the interface and non-AI demo content still work. Model inference needs an authorized API configuration or the BYOK mode.
- Do not rely on generated safety observations as final legal compliance or risk conclusions.

## Verified on 2026-11-14

On Windows 11, startup opens the v0.5.1 generic web page after the local server responds with HTTP 200. These checks do not validate industrial risk-identification accuracy.
