import subprocess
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

if __name__ == "__main__":
    print(read_clipboard())