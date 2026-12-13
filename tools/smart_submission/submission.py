import requests
from urllib.parse import urlparse

def get_project(url):
    parsed = urlparse(url)
    parts = parsed.path.strip('/').split('/')

    if parsed.hostname != "github.com" or len(parts) < 2:
        raise ValueError("Invalid GitHub URL")

    owner, repo = parts[0], parts[1]
    api = f"https://api.github.com/repos/{owner}/{repo}"

    response = requests.get(api, timeout=15)
    response.raise_for_status()
    return response.json()

if __name__ == "__main__":
    url = input("GitHub URL: ")
    project = get_project(url)

    print("Name:", project["name"])
    print("Description:", project["description"])
    print("GitHub:", project["html_url"])
    print("Tryout:", project["homepage"])
    print("Language:", project["language"])