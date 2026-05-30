import sys
import os
import threading
import time
import requests
import uvicorn

# In PyInstaller windowed mode, stdout/stderr are None, which causes print() to crash
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

# Adjust path so imports work correctly when compiled or run from source
try:
    base_path = sys._MEIPASS
except Exception:
    base_path = os.path.abspath(os.path.dirname(__file__))

backend_path = os.path.join(base_path, "backend")
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)
if base_path not in sys.path:
    sys.path.insert(0, base_path)

# Import the FastAPI app
from backend.main import app

def run_server():
    """Runs the uvicorn server in a background thread."""
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")

def wait_for_server(url="http://127.0.0.1:8000/health", timeout=15):
    """Waits for the FastAPI server to start before launching the window."""
    start_time = time.time()
    while time.time() - start_time < timeout:
        try:
            response = requests.get(url)
            if response.status_code == 200:
                print("FastAPI backend server started successfully.")
                return True
        except requests.exceptions.ConnectionError:
            pass
        time.sleep(0.5)
    return False

if __name__ == "__main__":
    # 1. Start the server thread as a daemon
    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()

    # 2. Wait for server to become healthy
    print("Starting background export server...")
    if not wait_for_server():
        print("Error: Background server failed to start within timeout.")
        sys.exit(1)

    # 3. Create the pywebview window
    import webview
    
    print("Launching Desktop Application UI...")
    try:
        webview.create_window(
            title="Smart Tally: AI-powered CFO Assistant",
            url="http://127.0.0.1:8000/ui/index.html",
            width=1000,
            height=720,
            resizable=True,
            min_size=(800, 600)
        )
        
        # Start the pywebview main loop, explicitly forcing Edge Chromium (WebView2)
        # to prevent fallback to IE11 which would break the modern UI design.
        webview.start(gui='edgechromium')
        print("Desktop Application exited successfully.")
    except Exception as e:
        import ctypes
        error_msg = (
            "A critical UI component is missing.\n\n"
            "This application requires the 'Microsoft Edge WebView2 Runtime' to display the modern interface. "
            "It appears to be missing or unsupported on your current Windows version.\n\n"
            "If you are using Windows 8 or Windows 7, please manually download and install the WebView2 Runtime (Version 109).\n\n"
            f"Error Details: {str(e)}"
        )
        print(error_msg)
        # Show native Windows error dialog (0x10 = MB_ICONERROR)
        ctypes.windll.user32.MessageBoxW(0, error_msg, "Missing WebView2 Runtime", 0x10)
        sys.exit(1)
