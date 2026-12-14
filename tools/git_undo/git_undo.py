import subprocess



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

if __name__ == "__main__":
    path = "/Users/srinivasagudi/Desktop/Day-easer"
    print(get_commits(path))
