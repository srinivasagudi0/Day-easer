import subprocess

def read_clipboard():
    result = subprocess.run(["pbpaste"], capture_output=True, text=True)
    return result.stdout

if __name__ == "__main__":
    print(read_clipboard())