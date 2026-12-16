# Day-easer

Less friction in your life.

## Slack Intelligence setup

Install the Slack dependencies:

```bash
python -m pip install flask flask-cors slack-sdk openai
```

Run `python app.py` from the project root and open `tools/slack/index.html`
(serve the project with a local static server if the browser blocks `file://`).

Set tokens in the environment, never in source files:

```bash
export SLACK_USER_TOKEN=xoxp-...
export OPENAI_API_KEY=...
```

The persistent cache is `data/slack_cache.sqlite3`; use `SLACK_CACHE_DB` to
move it. `DAYEASER_API_KEY` optionally protects local Slack routes with the
`X-DayEaser-Key` header.

The Slack user token needs conversation read/history scopes for the user's
DMs and channels. Ask AI needs `search:read`; Mark read needs
`conversations:write`.

Optional live updates use Socket Mode. Enable it in the Slack app, create an
app token with `connections:write`, then set `SLACK_SOCKET_MODE_ENABLED=true`
and `SLACK_APP_TOKEN=xapp-...`. Subscribe to `message.channels`,
`message.groups`, `message.im`, and `message.mpim`. Read-marker events are not
available in every Slack configuration, so the UI reports partial or
unavailable counts instead of showing a false zero.
