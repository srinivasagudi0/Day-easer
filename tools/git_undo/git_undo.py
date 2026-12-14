
import subprocess
from pathllib import Path


def get_commits(repo_path):
    result = subprocess.run(
        [
            "git", "log",  "-50",
            "--pretty=format:%h|%s|%ar",
        ],
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=True
    )
    commits = []

    for line in result.stdout.splitlines():
        commit, message, date = line.split("|", 2)

        commits.append({
            "hash": commit,
            "message": message,
            "date": date
        })
    return commits