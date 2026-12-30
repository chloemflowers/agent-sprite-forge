---
name: publish2norgamer
description: Publishes a finished browser game to NorGamer by helping the user host its HTML at a public HTTPS URL and submitting the link, title, description, author and tags. Use only when the user asks to publish or submit a game to NorGamer.
---

# Publish a game to NorGamer

[NorGamer](https://norgamer.com/?utm_source=github&utm_medium=readme&utm_campaign=agent-sprite-forge) is a gallery of AI-made browser games. NorGamer lists a link to the game; the game stays on the user's host. It does **not** accept uploaded HTML files or local paths. Submitting needs no NorGamer account and no API key.

Replace `<skill-dir>` with the folder containing this SKILL.md. The bundled script uses only the Python 3.10+ standard library and works when this skill is installed on its own. Use `python3` or `py` where that is the Python command.

## 1. Check the finished game

- Use the final, complete HTML game the user chose. Open it and confirm it starts and plays. Make sure all scripts, styles, images and audio are embedded or copied alongside it with relative paths.
- Check that the published files contain no API keys, tokens, private data or local file paths. Keep any required asset credits with the game.
- Submit only a game the user made or has permission to share.
- Get the user's agreement before creating a public repository, deploying a game or submitting it. Show them the host and the final submission details first. Stop at any login step and let the user sign in.

## 2. Host it at a public HTTPS URL

Skip this step if the game already has a public play URL.

Create a new, separate staging folder and copy only the game into it as `index.html` (plus any assets the game needs). Do not publish the Agent Sprite Forge checkout or the user's whole working folder. On Windows, use File Explorer or PowerShell to create and copy these files.

### GitHub Pages

Requires [GitHub CLI](https://cli.github.com/) signed in with `gh auth login`. Run these inside the new staging folder, which contains only the game:

```bash
git init -b main
git add .
git commit -m "Publish game"
gh repo create my-game --public --source=. --remote=origin --push
gh api --method POST repos/{owner}/{repo}/pages -f 'source[branch]=main' -f 'source[path]=/'
gh api repos/{owner}/{repo}/pages --jq .html_url
```

The play URL is usually `https://<github-user>.github.io/my-game/`. GitHub may take a few minutes to publish the first build. If the API cannot create the Pages site, use the repository's **Settings > Pages**, choose **Deploy from a branch**, and select `main` and `/(root)`. GitHub rejects files of 100 MiB or more.

### Cloudflare Pages

Requires Node.js. From a folder that contains the staging folder:

```bash
npx wrangler login
npx wrangler pages project create my-game --production-branch main
npx wrangler pages deploy ./my-game-pages --project-name my-game --branch main
```

Replace `./my-game-pages` with the staging folder. Use the stable production URL printed by Wrangler or Cloudflare, usually `https://my-game.pages.dev/`, rather than a preview deployment URL. Cloudflare Pages accepts files up to 25 MiB each.

### Other options

- **itch.io:** put `index.html` at the root of a ZIP file, create a project of kind **HTML**, upload the ZIP, mark it as playable in the browser, and set the project visibility to **Public**. Submit the public `https://<user>.itch.io/<game>` page.
- **Vercel:** run `npx vercel --prod` inside the staging folder and sign in if asked. Use the public production URL and make sure deployment protection does not require visitors to log in.

Open the live URL without signing in and confirm the game plays. A GitHub repository or file-view URL, a download link, `file://` and `localhost` are not play links.

## 3. Prepare and submit

Ask the user for their public author name or handle and whether to credit Agent Sprite Forge. Do not use a private email address as the author.

| Field | Script option | API / MCP field | Limit |
|---|---|---|---|
| Play URL | `--url` | `play_url` | Required, live public HTTPS URL |
| Title | `--title` | `name` | Required, 2-80 characters |
| Description | `--description` | `description` | Required, one sentence, 10-300 characters |
| Author | `--author` | `author` | Optional, up to 80 characters |
| Tags | `--tags` | `tags` | Optional, up to 5, each up to 32 characters |
| Agent Sprite Forge credit | `--made-with-asf` | add `Made with Agent Sprite Forge` to `tags` | Optional, counts as one of the 5 tags |

Other optional script options: `--author-url`, `--source-url`, `--ai-tool` (the AI coding tool, such as Claude or Codex), `--cover-url` and `--video-url`. `--file` checks a local HTML file; it never uploads it.

Check for an existing submission, then preview:

```bash
python "<skill-dir>/scripts/publish_to_norgamer.py" --check-url "https://my-user.github.io/my-game/"
python "<skill-dir>/scripts/publish_to_norgamer.py" --url "https://my-user.github.io/my-game/" --title "Moon Fox" --description "Guide a little fox through a moonlit forest to collect every star." --author "@my-user" --tags "platformer,pixel art" --made-with-asf --file "/path/to/game.html" --dry-run
```

`--dry-run` validates the input offline and sends nothing. After the user approves the exact details, run the same submission command without `--dry-run`. Add `--json` for machine-readable output.

The script sends one JSON request to `POST https://norgamer.com/api/submit`. A successful submission returns a submission id and a status link. The game is **queued**, not immediately listed: NorGamer captures a video and screenshots, translates the entry and then lists it. Report it as queued and give the user the status link.

```bash
python "<skill-dir>/scripts/publish_to_norgamer.py" --status "ng_sub_0123456789abcdef"
```

When the status becomes `listed`, the result includes `listed_url`, the game's page on NorGamer.

### Errors and limits

- **Duplicate (HTTP 409):** return the existing status or game link. Do not resubmit the game under another name or URL.
- **Unreachable (HTTP 422):** wait for hosting to finish or fix the public URL, then try again.
- **Rate limit (HTTP 429):** at most 5 submissions per hour per IP address. Try again later.
- **Timeout or network failure:** run `--check-url` before submitting again, because the first request may have succeeded.
- Manual submission is also available at [NorGamer Submit](https://norgamer.com/submit?utm_source=github&utm_medium=readme&utm_campaign=agent-sprite-forge). For removal, the user can email contact@norgamer.com.

## Optional: use NorGamer through MCP

The script does not need MCP. If the user wants to connect it, ask before changing their agent configuration.

Claude Code:

```bash
claude mcp add --transport http norgamer https://norgamer.com/mcp
```

Codex:

```bash
codex mcp add norgamer --url https://norgamer.com/mcp
```

Or add this to `~/.codex/config.toml`:

```toml
[mcp_servers.norgamer]
url = "https://norgamer.com/mcp"
```

Restart the agent session if the tools do not appear. The public server offers `search_games`, `check_submission` and `submit_game`. Use the field names above with `submit_game`, and do not submit through both MCP and the script.
