# GitHub User Activity Fetcher


Simple CLI to fetch and display recent public events for a GitHub user.

Installation

```powershell
python -m pip install -r requirements.txt
```

Usage examples:

```powershell
python app.py octocat
python app.py octocat --limit 5
python app.py octocat --json
python app.py octocat --rich
```

You may set a personal access token in the `GITHUB_TOKEN` environment variable to increase API rate limits.
