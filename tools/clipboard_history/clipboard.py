import subprocess
import threading
history = []
last_clipboard = ""

def read_clipboard():
    result = subprocess.run(["pbpaste"], capture_output=True, text=True)
    return result.stdout

def update_history():
    global last_clipboard

    current = read_clipboard()
    if current and current != last_clipboard:
        last_clipboard = current

        if current in history:
            history.remove(current)
        history.insert(0, current)

        del history[10:]
    return history

def copy_text(text):
    subprocess.run(["pbcopy"], input=text, text=True)

def clear_history():
    history.clear()

stop_event = threading.Event()
monitor_thead = None
def monitor_clipboard():
    while not stop_event.is_set():
        update_history()
        stop_event.wait(1)

def start_monitoring():
    global monitor_thead
    if monitor_thead and monitor_thead.is_alive():
        return
    stop_event.clear()
    monitor_thread = threading.Thread(
        target=monitor_clipboard, daemon=True
    )
    monitor_thread.start()

if __name__ == "__main__":
    print(read_clipboard())