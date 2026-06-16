# git-skyline 🏙️

A 3D GitHub Skyline for your **local** git repositories. No API keys, no internet required — just point it at a repo and fly.

![git-skyline preview: a 3D city of commit bars rising from a dark grid, coloured by author]

## Features

- **3D interactive skyline** rendered with Three.js — drag to orbit, scroll to zoom
- **Auto-rotate** — one-click slow rotation with pause-on-drag
- **Month labels** — Jan–Dec marked along the base plate, aligned to their correct week column
- **Per-author colour coding** — each contributor gets a distinct neon colour
- **Filter by author** — isolate a single contributor or view all at once
- **Year selector** — all years parsed upfront and switched client-side instantly, no page reload
- **Hover tooltips** — see exact commit counts per author for each day
- **Stats bar** — total commits, active days, longest streak, peak day
- **Zero dependencies** — one Python file, no pip installs needed

## Requirements

- Python 3.7+
- Git installed and in your PATH

## Usage

```bash
# Serve the current directory's repo (opens browser automatically)
python3 git_skyline.py .

# Specify a repo path
python3 git_skyline.py ~/projects/my-app

# Open on a specific year by default (all years still available in the dropdown)
python3 git_skyline.py . --year 2023

# Use a different port
python3 git_skyline.py . --port 9000

# Save to a standalone HTML file (no server needed)
python3 git_skyline.py . --output skyline.html
```

## Controls

| Input | Action |
|-------|--------|
| Click + drag | Rotate the skyline |
| Scroll wheel | Zoom in / out |
| Hover a bar | Show commit details tooltip |
| ▶ Rotate button | Toggle slow auto-rotation |
| Year dropdown | Switch year instantly (client-side) |
| Author dropdown | Filter to a single contributor |
| Legend items | Click to isolate an author |
| "All" button | Reset to all authors |

## How it works

1. Runs `git log --all` once to pull the entire commit history in one shot
2. Builds a 53×7 week/day grid per year (matching GitHub's contribution graph layout)
3. Computes month label positions per year based on which week each month first appears in
4. Embeds all years' data into a single self-contained HTML file
5. Serves it locally (or saves to disk with `--output`) — year switching happens entirely in the browser with no round-trips to the server

The bar height is normalised per year — the tallest bar represents the busiest single day in that year.

## Tips

- Works with **any git repo** — monorepos, personal projects, work repos
- The `--all` flag in git log means **all branches** are counted
- Author identity follows git's `user.name` — if someone committed with multiple names/emails, they'll appear as separate authors
- Use `git config --global user.name "Your Name"` to ensure consistent attribution
- The auto-rotate pauses when you grab the scene and resumes when you release, so you can inspect any angle without turning it off
