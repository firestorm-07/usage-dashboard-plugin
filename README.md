# Usage Dashboard - Claude Code Plugin

A Claude Code plugin that shows your real-time usage stats directly in the terminal. Always-visible session and weekly utilization, token counts, cost tracking, and live activity. No browser needed.

![Claude Code Plugin](https://img.shields.io/badge/Claude_Code-Plugin-blue)
![Python](https://img.shields.io/badge/python-3.10+-green)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

## What It Shows

### Band (always visible above the prompt)

![Usage Band](screenshot.png)

- **Session utilization** (5-hour window) with progress bar and reset timer
- **Weekly utilization** (7-day window) with progress bar and reset timer
- **Model-scoped caps** (e.g. Fable weekly limit), appears automatically when active
- **Live activity badge** showing tokens/min while a session is actively writing

### Color Thresholds

| Usage | Color | Meaning |
|-------|-------|---------|
| 0 - 49% | Green | Normal |
| 50 - 89% | Yellow | Moderate |
| 85%+ | Yellow | "usage high" warning appears |
| 90%+ | Red | High usage |
| 95%+ | Red | "tokens nearly exhausted!" warning |

### Pane (`/usage-dash`)

Full dashboard with:
- Rate limit bars (5h session, 7d weekly, model-scoped)
- Live activity indicator
- Message counts (today + week)
- Token totals (today + week)
- Cost estimates per model (USD, based on Anthropic published rates)
- Per-model breakdown
- Top projects by token usage

## Installation

### Quick install
```bash
git clone https://github.com/firestorm-07/usage-dashboard-plugin.git ~/usage-dashboard-plugin
```

### Load in one session
```bash
claude --plugin-dir ~/usage-dashboard-plugin
```

### Load in every session (persistent)
```bash
echo 'export CLAUDE_CODE_PLUGIN_DIRS="$HOME/usage-dashboard-plugin"' >> ~/.bashrc
source ~/.bashrc
```

For zsh users, replace `~/.bashrc` with `~/.zshrc`.

## Requirements

- **Claude Code** CLI installed and authenticated
- **Python 3.10+** (no pip dependencies, uses only the standard library)

## How It Works

- Reads local `~/.claude/` conversation JSONL files for token counts, message history, and active sessions
- Calls Anthropic's `/api/oauth/usage` endpoint (same lightweight status endpoint the Claude UI uses, **not a model call**, zero token cost)
- API responses are cached locally for 60 seconds at `~/.cache/claude-usage/api-cache.json` to avoid rate limiting
- UI refreshes every 30 seconds and after every turn completes

## Does It Cost Tokens?

**No.** The plugin makes zero model calls. It only reads local files and hits a metadata endpoint. The only thing that costs tokens is your actual Claude Code usage.

## Commands

| Command | Description |
|---------|-------------|
| `/usage-dash` | Open the full usage dashboard pane |

## File Structure

```
usage-dashboard-plugin/
├── .claude-plugin/
│   └── plugin.json          # Plugin manifest
├── hooks/
│   ├── hooks.json           # Module registration
│   ├── register.tsx         # Plugin hooks (band + pane UI)
│   └── collect.py           # Data collector (Python, no dependencies)
└── types/
    └── index.d.ts           # State type contract
```

## Privacy

- No personal data is hardcoded or stored by the plugin
- Reads only your local `~/.claude/` files and your existing OAuth token
- The OAuth token is never logged, cached, or sent anywhere except Anthropic's own endpoint
- Project names shown in the dashboard are local directory names only

## License

MIT

## Credits

Inspired by [claude-usage-widget](https://github.com/bozdemir/claude-usage-widget), a desktop OSD overlay for Claude usage tracking.
