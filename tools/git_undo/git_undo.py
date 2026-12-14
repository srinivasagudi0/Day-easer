import subprocess
from datetime import datetime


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

def preview_changes(repo_path, commit):
    result = subprocess.run(
        ["git", "diff", "--stat", commit, "HEAD"],
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=True
    )
    return result.stdout

def restore_commit(repo_path, commit):
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=True
    )
    if status.stdout.strip():
        raise ValueError("Save or commit your chnages first.")

    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    branch = f"restore-{timestamp}"

    subprocess.run(
        ["git", "checkout", "-c", branch, commit],
        cwd=repo_path,
        check=True
    )
    return branch

if __name__ == "__main__":
    path = "/Users/srinivasagudi/Desktop/Day-easer"
    print(get_commits(path))
