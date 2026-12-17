import os

from flask import Flask, request, send_file
import flask_cors
import subprocess
from pathlib import Path
from tools.clipboard_history import clipboard
try:
    from tools.file_converter.converter import convert_image, convert_media
except ModuleNotFoundError as error:
    convert_image = convert_media = None
from tempfile import TemporaryDirectory
from werkzeug.utils import secure_filename
from io import BytesIO
from tools.git_undo.git_undo import get_commits, preview_changes, restore_commit
try:
    from tools.smart_agent.crawler import crawl_page
except ModuleNotFoundError as error:
    if error.name != "playwright":
        raise
    crawl_page = None
app = Flask(__name__)
flask_cors.CORS(app, origins=["http://localhost:3000", "http://127.0.0.1:3000"])


def git_error(error):
    if isinstance(error, subprocess.CalledProcessError):
        detail = (error.stderr or error.stdout or "").strip()
        return f"Git command failed: {detail or error}"
    if isinstance(error, FileNotFoundError):
        return "Repository folder was not found. Check the path and try again."
    return str(error)


@app.route('/api/health')
def health():
    return 'OK', 200

@app.route("/api/create-repo", methods=["POST"])
def create_repo():
    if request.headers.get("Origin") != "http://localhost:3000":
        return {"error": "Forbidden"}, 403

    data = request.get_json()
    repo_name = data.get("repo_name")
    repo_desc = data.get("repo_desc", "")
    visibility = data.get("visibility")

    if not repo_name:
        return {"error": "Repository name required"}, 400

    try:
        subprocess.run(
            ["gh", "auth", "status"],
            check=True, capture_output=True
        )

        location = subprocess.run(
            ["osascript", "-e", "POSIX path of (choose folder)"],
            capture_output=True, text=True, check=True
        )

        clone_path = location.stdout.strip()

        result = subprocess.run([
            "gh", "repo", "create", repo_name,
            "--description", repo_desc,
            "--public" if visibility == "public" else "--private"
        ], check=True, capture_output=True, text=True)

        repo_url = result.stdout.strip()

        try:
            subprocess.run(
                ["git", "clone", repo_url],
                cwd=clone_path, check=True, capture_output=True, text=True
            )
        except subprocess.CalledProcessError as error:
            return {
                "error": "Repository was created, but cloning failed.",
                "repo_created": True,
                "repo_url": repo_url,
                "clone_path": clone_path,
                "clone_error": error.stderr or str(error)
            }, 207

        return {
            "message": "Repository created and cloned successfully",
            "repo_created": True,
            "repo_url": repo_url,
            "clone_path": clone_path
        }

    except Exception as e:
        return {"error": str(e)}, 500

def get_apps():
    result = subprocess.run(
        ["mdfind", "kMDItemContentType == 'com.apple.application-bundle'"],
        capture_output=True,
        text=True
    )

    apps = {}

    for path in result.stdout.splitlines():
        app = Path(path)

        if (app.suffix == ".app" and app.exists()
            and ".app/" not in path
            and not path.startswith("/System/Library")
            and not path.startswith("/Library")
            and not path.startswith("/private")
        ):
            apps[app.stem] = str(app)

    return apps

@app.route('/api/apps')
def list_apps():
    return {'apps': sorted(get_apps())}

@app.route('/api/start-coding', methods=['POST'])
def start_coding():
    data = request.get_json()
    selected = data.get('apps', [])
    available = get_apps()
    launched = []
    failed = []

    for name in selected:
        if name in available:
            try:
                subprocess.run(["open", "-a", available[name]], check=True)
                launched.append(name)
            except (OSError, subprocess.CalledProcessError) as error:
                failed.append({"app": name, "reason": str(error)})
        else:
            failed.append({"app": name, "reason": "Application was not found on this Mac."})
    return {'launched': launched, 'failed': failed}, 200

@app.route("/api/clipboard/history")
def clipboard_history():
    with clipboard.history_lock:
        items = clipboard.history.copy()
    return {
        "history": items
    }

@app.route("/api/clipboard/start", methods=["POST"])
def clipboard_start():
    clipboard.start_monitoring()
    return {"success": True}

@app.route("/api/clipboard/stop", methods=["POST"])
def clipboard_stop():
    clipboard.stop_monitoring()
    return {"success": True}

@app.route("/api/clipboard/copy", methods=["POST"])
def clipboard_copy():
    data = request.get_json()
    if not isinstance(data, dict) or not isinstance(data.get("text"), str):
        return {"error": "text must be a string"}, 400
    try:
        clipboard.copy_text(data["text"])
    except (OSError, subprocess.CalledProcessError):
        return {"error": "Unable to write to the clipboard"}, 500
    return {"success": True}

@app.route("/api/clipboard/clear", methods=["POST"])
def clipboard_clear():
    clipboard.clear_history()
    return {"success": True}

@app.route("/api/clipboard/status")
def clipboard_status():
    return {"recording": clipboard.is_monitoring()}

@app.before_request
def project_clipboard():
    if request.path.startswith("/api/clipboard"):
        if request.headers.get("Origin") != "http://localhost:3000":
            return {"error": "Forbidden"}, 403

@app.route("/api/convert", methods=["POST"])
def convert_file():
    if request.headers.get("Origin") != "http://localhost:3000":
        return {"error": "Forbidden"}, 403
    file = request.files.get("file")
    target = request.form.get("format")

    if not file or not file.filename or not target:
        return {"error": "Missing file or format"}, 400
    if convert_image is None:
        return {"error": "File conversion dependencies are not installed"}, 503

    try:
        with TemporaryDirectory() as folder:
            name = secure_filename(file.filename)
            if not name:
                return {"error": "Invalid file name"}, 400
            path = Path(folder) / name
            file.save(path)

            if target in ["png", "jpg", "webp", "bmp"]:
                result = convert_image(str(path), target)
            elif target in ["mp3", "wav", "m4a", "mp4", "mov", "webm"]:
                result = convert_media(str(path), target)
            else:
                return {"error": "Unsupported format"}, 400 
            output = BytesIO(Path(result).read_bytes())

            return send_file(
                output,
                as_attachment=True,
                download_name=Path(result).name
            )
    except Exception as e:
        return {"error": str(e)}, 500

@app.route("/api/git/commits", methods=["POST"])
def git_commits():
    if request.headers.get("Origin") != "http://localhost:3000":
        return {"error": "Forbidden"}, 403
    data = request.get_json()
    try:
        return {"commits": get_commits(data.get("repo_path"))}
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        return {"error": git_error(error)}, 400

@app.route("/api/git/preview", methods=["POST"])
def git_preview():
    if request.headers.get("Origin") != "http://localhost:3000":
        return {"error": "Forbidden"}, 403
    data = request.get_json()
    try:
        return {"changes": preview_changes(data["path"], data["commit"])}
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        return {"error": git_error(error)}, 400

@app.route("/api/git/restore", methods=["POST"])
def git_restore():
    if request.headers.get("Origin") != "http://localhost:3000":
        return {"error": "Forbidden"}, 403
    data = request.get_json()
    try:
        branch = restore_commit(data["path"], data["commit"])
        return {"branch": branch, "message": f"Created and switched to {branch}."}
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        return {"error": git_error(error)}, 400

@app.route("/api/crawl", methods=["POST"])
def crawl_web():
    if request.headers.get("Origin") != "http://localhost:3000":
        return {"error": "Forbidden"}, 403
    
    data = request.get_json(silent=True) or {}
    url = data.get("url", "")
    question = data.get("question", "").strip()
    if not url.startswith(("https://", "http://")):
        return {"error": "Enter a valid http:// or https:// webpage URL."}, 400
    if not question:
        return {"error": "Enter a question about the webpage."}, 400
    if crawl_page is None:
        return {"error": "Playwright is missing. Run: pip install playwright && playwright install chromium"}, 503
    try:
        return {"answer": crawl_page(url, question)}
    except RuntimeError as error:
        return {"error": str(error)}, 503
    except Exception as error:
        return {"error": f"Could not analyze this webpage: {error}"}, 500

if __name__ == '__main__':
    app.run(host=os.environ.get('DAYEASER_HOST', '127.0.0.1'), port=int(os.environ.get('DAYEASER_PORT', '5000')))
