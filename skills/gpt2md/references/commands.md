# Local commands

Resolve `SKILL_DIR` to this skill's directory. Quote shell arguments; don't interpolate arbitrary URLs into shell substitutions.

## Dependencies

Prefer a compatible existing interpreter with the required packages. Otherwise:

```sh
python3 "$SKILL_DIR/scripts/setup.py"
```

This creates a venv in the user's cache, installs pinned dependencies, and prints its Python path. It never opens a chat or reads account data. Installation uses the network; exported chat content stays local. Reuse that interpreter. If setup fails, report the actual error instead of reinstalling repeatedly.

Scripts use installed Google Chrome/Chromium on macOS when present, otherwise Playwright Chromium. `--browser /absolute/path/to/browser` overrides this. If neither is installed: `<python> -m playwright install chromium`. Recent Playwright browser builds may not support older macOS; prefer the already installed browser there.

## Saved page

```sh
"$PYTHON" "$SKILL_DIR/scripts/export_chat.py" "/path/chat.html" --output "/path/export"
```

`--http` serves resources on loopback if file URLs fail. `--width 1440 --scale 2` controls layout/PNG scale. Add `--visual-selector '.custom-card'` for inspected components. Original HTML/resources are unchanged. Generated filenames are overwritten in the output folder; choose a new destination per chat.

## Live URL (standalone fallback)

```sh
"$PYTHON" "$SKILL_DIR/scripts/export_url.py" "https://chatgpt.com/share/EXAMPLE" --output "/path/export"
```

The helper opens an isolated headless browser with JavaScript enabled. It doesn't inherit cookies from Codex, Safari, Chrome, or Firefox. No export service is used, but normal page resources/scripts can contact their own servers.

An optional dedicated profile supports user-mediated login:

```sh
"$PYTHON" "$SKILL_DIR/scripts/export_url.py" "https://chatgpt.com/c/EXAMPLE" \
  --output "/path/export" --headed --profile "/path/dedicated-export-profile" --login-wait 180
```

Use this after the user chooses login. They enter credentials in the browser; the agent doesn't read them. Never point `--profile` at an existing personal-browser profile. Keep this profile outside delivered folders and skill archives; never include session files in deliverables.

`--max-scrolls` defaults to 80. The helper scans the nearest scrolling ancestor of messages, records fingerprints, and flags DOM virtualization or a reached limit. It doesn't reconstruct missing server history. Export a stable, finished answer; message DOM changes during processing are reported.

## Tests

```sh
"$PYTHON" -m unittest discover -s "$SKILL_DIR/scripts" -p 'test_*.py' -v
```

Tests use synthetic pages and loopback only. They don't prove private-account access.
