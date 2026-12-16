import os

from flask import Flask, request, send_file
import flask_cors
import subprocess
from tools.slack.slack import (
    announcements as slack_announcements,
    ask_slack,
    get_cached_inbox,
    mark_read as slack_mark_read,
    summarize_unread,
)
from pathlib import Path
from tools.clipboard_history import clipboard
try:
    from tools.file_converter.converter import convert_image, convert_media
except ModuleNotFoundError as error:
    if error.name != "pillow_heif":
        raise
    convert_image = convert_media = None
from tempfile import TemporaryDirectory
from werkzeug.utils import secure_filename
from io import BytesIO
from tools.git_undo.git_undo import get_commits, preview_changes, restore_commit
app = Flask(__name__)
flask_cors.CORS(app, origins=["http://localhost:3000", "http://127.0.0.1:3000"])


def _local_slack_request_allowed():
    """Slack data routes are local-only, with an optional shared local key."""
    remote = request.remote_addr
    if remote and remote not in {"127.0.0.1", "::1", "localhost"}:
        return False
    expected_key = os.environ.get("DAYEASER_API_KEY")
    return not expected_key or request.headers.get("X-DayEaser-Key") == expected_key

@app.route('/api/health')
def health():
    return 'OK', 200

@app.route('/api/create-repo', methods=['POST'])
def create_repo():
    try:
        data = request.get_json()
        repo_name = data.get('repo_name')
        repo_desc = data.get('repo_desc')
        visibility = data.get('visibility')
        # lets see how to usegit in python 
        try:
            auth = subprocess.run(['gh', 'auth', 'status'], check=True, capture_output=True, text=True)
            if auth.returncode != 0:
                return {'error': 'GitHub CLI is not authenticated. Please run "gh auth login" in your terminal.'}, 401
        except subprocess.CalledProcessError:
            return {'error': 'GitHub CLI is not authenticated. Please run "gh auth login" in your terminal.'}, 401

            result = subprocess.run([
                'gh', 'repo', 'create', repo_name, '--description', repo_desc, '--public' if visibility == 'public' else '--private'
            ], check=True, capture_output=True, text=True)
            repo_url = result.stdout.strip()
        except subprocess.CalledProcessError as e:
            if 'already exists' in e.stderr:
                return {'error': 'Repository already exists'}, 400
            return {'error': str(e)}, 500

        # repo is created, now clone
        loacation = subprocess.run(['osascript', '-e', 'POSIX path of (choose folder)'], text=True, capture_output=True)
        if loacation.returncode == 0:
            clone_path = loacation.stdout.strip()
            try:
                subprocess.run(['git', 'clone', repo_url], cwd=clone_path, check=True)
            except subprocess.CalledProcessError as e:
                return {'error': str(e)}, 500
        else:
            return {'error': 'Failed to choose folder'}, 500

        return {'message': 'Repository created and cloned successfully', 'repo_url': repo_url, 'clone_path': clone_path}, 200
    except Exception as e:
        return {'error': str(e)}, 500

@app.route('/api/slack/unread')
def slack_unread():
    return get_cached_inbox()


@app.route('/api/slack/refresh', methods=['POST'])
def slack_refresh():
    return get_cached_inbox(force_refresh=True)


@app.route('/api/slack/channels')
def slack_channels():
    snapshot = get_cached_inbox()
    return {'conversations': snapshot['conversations'], 'messages': snapshot['messages'], 'count_status': snapshot['count_status'], 'error': snapshot['error']}


@app.route('/api/slack/announcements')
def slack_announcements_route():
    snapshot = get_cached_inbox()
    return {'messages': slack_announcements(), 'count_status': snapshot['count_status'], 'error': snapshot['error']}


@app.route('/api/slack/summarize-dms', methods=['POST'])
def slack_summarize_dms():
    data = request.get_json(silent=True) or {}
    return summarize_unread(consent=data.get('consent') is True)


@app.route('/api/slack/ask', methods=['POST'])
def slack_ask():
    data = request.get_json(silent=True) or {}
    result = ask_slack(data.get('question'), consent=data.get('consent') is True)
    return result, (400 if result.get('error') in {'consent_required', 'question_required'} else 200)


@app.route('/api/slack/mark-read', methods=['POST'])
def slack_mark_read_route():
    data = request.get_json(silent=True) or {}
    channel_id = data.get('channel_id')
    if not isinstance(channel_id, str) or not channel_id:
        return {'error': 'channel_id is required'}, 400
    return slack_mark_read(channel_id, data.get('ts'))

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

    for name in selected:
        if name in available:
            subprocess.run(
                ["open", "-a", available[name]],
                check=True
            )
            launched.append(name)
    return {'launched': launched}, 200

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

@app.before_request
def project_clipboard():
    if request.path.startswith(("/api/slack", "/api/inbox")) and not _local_slack_request_allowed():
        return {"error": "Forbidden"}, 403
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
    return {"commits": get_commits(data.get("repo_path"))}

@app.route("/api/git/preview", methods=["POST"])
def git_preview():
    if request.headers.get("Origin") != "http://localhost:3000":
        return {"error": "Forbidden"}, 403
    data = request.get_json()
    return {"changes": preview_changes(data["path"], data["commit"])}

@app.route("/api/git/restore", methods=["POST"])
def git_restore():
    if request.headers.get("Origin") != "http://localhost:3000":
        return {"error": "Forbidden"}, 403
    data = request.get_json()
    return {
        "branch": restore_commit(
            data["path"], data["commit"]
        )
    }

@app.route("/api/inbox/review")
def inbox_review():
    return get_cached_inbox()

if __name__ == '__main__':
    app.run(host=os.environ.get('DAYEASER_HOST', '127.0.0.1'), port=int(os.environ.get('DAYEASER_PORT', '5000')))
