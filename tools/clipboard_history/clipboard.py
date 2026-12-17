import subprocess
import threading

MAX_HISTORY = 20
history = []
last_clipboard = ""
history_lock = threading.Lock()

def read_clipboard():
    try:
        result = subprocess.run(["pbpaste"], capture_output=True, text=True, check=True)
        return result.stdout
    except (OSError, subprocess.CalledProcessError):
        return ""

def update_history():
    global last_clipboard

    current = read_clipboard()
    if current and current != last_clipboard:
        last_clipboard = current

        with history_lock:
            if current in history:
                history.remove(current)
            history.insert(0, current)
            del history[MAX_HISTORY:]
            return history.copy()

def copy_text(text):
    subprocess.run(["pbcopy"], input=text, text=True, check=True)

def clear_history():
    global last_clipboard
    with history_lock:
        history.clear()
        last_clipboard = read_clipboard()

stop_event = threading.Event()
monitor_thread = None
def monitor_clipboard():
    while not stop_event.is_set():
        update_history()
        stop_event.wait(1)

def start_monitoring():
    global monitor_thread, last_clipboard
    if monitor_thread and monitor_thread.is_alive():
        return
    # Starting a session records whatever is currently on the clipboard.
    last_clipboard = ""
    stop_event.clear()
    monitor_thread = threading.Thread(
        target=monitor_clipboard, daemon=True
    )
    monitor_thread.start()


def stop_monitoring():
    global monitor_thread
    stop_event.set()

    if monitor_thread and monitor_thread is not threading.current_thread():
        monitor_thread.join()
    monitor_thread = None


def is_monitoring():
    return bool(monitor_thread and monitor_thread.is_alive())


if __name__ == "__main__":
    print(read_clipboard())
