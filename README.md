# Rising

A private, phone-first dashboard that answers one question every morning: **is this worth trying on my machines?**

Rising finds GitHub repos early in their growth, trending Hugging Face models, and new releases from local inference engines. It judges each one against two computers. The two that ship with it are examples, meant to be edited:

| Side | Example computer | What Rising assumes it can run |
| --- | --- | --- |
| **Halo** | The Inference Provider: AMD Strix Halo (Ryzen AI MAX+ 395), 128 GB unified memory, Linux | Models up to about 110 GB, no CUDA |
| **4090** | A laptop: NVIDIA RTX 4090 with 16 GB, 64 GB of RAM, Windows (Linux possible) | About 14.5 GB on the card, or about 60 GB with system memory |

"Inference Provider" is this project's name for the computer that serves your local AI models. A switch in the header changes the recommendations, the engines and the theme. Both themes are dark; there is no light one.

> **Warning: the page has no login.** Anyone who can reach it can read and change everything on it. Keep it on a private network or behind a VPN such as Tailscale. Never forward its port or put it on a public server. Refusing unknown host names, as Rising does, is not a substitute for a login.

## Pages

- **Today**: the strongest new repo, what changed since yesterday, and two runners-up.
- **Discover**: rising repos and trending models, each with a verdict and the reason for it.
- **Engines**: models each engine added in the last 30 days, releases, and unverified newcomers.
- **Stars** (optional): one GitHub user's stars, sorted into 15 categories by your model. You can move any star, and your choice always wins.
- **Saved**: three shelves. *Try* is for things to test, *Watch* records an alert when there is news, *Keep* just remembers. Saved items never expire.
- **Settings**: which of your models does the AI work.

The date in the header opens any of the last 14 days.

## Requirements

- Docker with Compose, on Linux. Rising itself uses only Python's standard library.
- A free GitHub token (below).
- Optional: an OpenAI-compatible model server, and [Hermes Agent](https://hermes-agent.nousresearch.com/docs) for messages.

## Quick start

```sh
git clone https://github.com/joeglenn/rising-dashboard.git && cd rising-dashboard
mkdir -p data && mkdir -m 700 -p secrets
cp rising.env.example secrets/rising.env && chmod 600 secrets/rising.env   # then fill in GITHUB_TOKEN
docker compose up -d --build
```

Open <http://localhost:8620> on the same computer. The first collection starts at once if it is past 6 a.m. in `RISING_TZ`, otherwise at 6. To start one now:

```sh
docker compose exec rising python -m rising.server --collect-now
```

The container runs as user 1000. If your user ID is different (`id -u`), run `sudo chown 1000:1000 data` or change `USER` in the `Dockerfile`.

**Open it from a phone.** Compose publishes the port to the same computer only. Either:

- **Home network:** in `compose.yaml`, put the computer's private address before the port, such as `"192.168.50.10:8620:8620"`, and open that address. Everyone on that network can then change the page.
- **Tailscale:** run `tailscale serve --bg --https=8444 http://127.0.0.1:8620`, and put the computer's full Tailscale name in `RISING_SITE`.

## Settings

These go in `secrets/rising.env`. Run `docker compose up -d` after a change.

| Setting | Default | Meaning |
| --- | --- | --- |
| `GITHUB_TOKEN` | empty | Needed in practice: GitHub refuses some of the requests without one, so repos, several engines and stars fail |
| `GITHUB_LOGIN` | empty | The GitHub user whose stars to show. Empty: the Stars page says it isn't set up, and everything else works |
| `INFERENCE_URL` | empty | Base address of an OpenAI-compatible server, usually ending in `/v1`. Empty: no AI work |
| `INFERENCE_KEY` | empty | That server's key, if it needs one |
| `INFERENCE_MODEL` | empty | Model to use until you pick one on the Settings page. Empty: AI work is skipped until you pick |
| `RISING_SITE` | empty | Names you open the page by, separated by commas, such as `myserver,myserver.local`. `localhost` and private IP addresses always work; other names are refused |
| `RISING_TZ` | `UTC` | Your time zone, such as `Europe/Berlin`. Sets when 6 a.m. is |
| `RISING_TOKEN` | empty | Shared secret for the Hermes jobs. Empty: their part of the API refuses everyone |
| `RISING_DATA` | `/data` | Folder for the database and backups. Leave it alone in Docker |
| `PORT` | `8620` | Port to listen on. Leave it alone in Docker |

### The GitHub token

1. On GitHub open **Settings, Developer settings, Personal access tokens, Fine-grained tokens** and choose **Generate new token**.
2. Under **Repository access** choose the read-only public repositories option. Add no other permissions.
3. Copy the token into `GITHUB_TOKEN`. Rising only ever sends it to `api.github.com`.

### Connect a model server

Any server with OpenAI-style `/models` and `/chat/completions` endpoints will do. Set `INFERENCE_URL`, and `INFERENCE_KEY` if it has one. Inside the container `localhost` means the container, so use the server's network address, such as `http://192.168.50.10:8080/v1`. Then open **Settings** on the page, pick a model for each job and press **Test**.

The model writes missing repo descriptions, sums up release notes, translates to English, sorts stars and suggests replacements for abandoned ones. If it is off or not set up, those wait or use the original text, and everything else still works. It never decides whether something runs on your machine.

Requests include `chat_template_kwargs`, which turns off "thinking" on servers that support it. A strict server may reject the extra field; if **Test** fails for that reason, remove it from `rising/llm.py`.

## Change the two machines

There are exactly two sides, named `halo` and `cuda` in the code. Keep those two names and change what they describe:

1. `rising/machines.py`: name, memory, and Hugging Face's name for the hardware.
2. `rising/rules.py`: `repo_fit` judges READMEs for `halo`, `nvidia_fit` for `cuda`.
3. The wording and numbers on the page, the list of engines, the search words and the prompts.

[AGENTS.md](AGENTS.md) has the full checklist with file names. It is written so that you can hand it to an AI coding agent.

## How it works

```mermaid
flowchart LR
  subgraph Internet
    GH[GitHub] & HF[Hugging Face] & HN[Hacker News] & FW[Framework forum]
  end
  subgraph Server
    R[Rising<br>Python + SQLite]
  end
  subgraph IP[Inference Provider]
    L[Local models]
    H[Hermes jobs, optional]
  end
  Internet --> R
  R <--> L
  H -- inventory, leads --> R
  R -- alerts --> H --> T[Chat app]
  R --> B[Phone or PC]
```

- A repo needs at least 50 new stars in 7 days, under 10,000 in total, and to be under a year old unless Hacker News, the forum or a lead surfaced it.
- Repos that run on the machine come first, then the fastest growing.
- One-day spikes and falling repos are left out, with the reason shown. Repos with bought-looking stars (hundreds of stars, no issues, almost no forks) are never shown.
- "Runs on" comes from fixed rules, not a language model. When the evidence is thin, the verdict is "Unclear". The rules read READMEs, so they can be wrong.
- An engine "runs" a model only if its makers' own list names that model.
- **Better than what you have** compares benchmark scores published on Hugging Face, on tests both models took. It needs a list of your models, which the `rising_report.py` job sends. Most scores are the makers' own claims.
- **Speeds** show your own results first, then engine makers' published tables, naming the card they used.
- **Taste**: two or more saved or hidden repos on a topic move that topic up or down, never past a repo that fits the machine better.
- **Star replacements**: up to 40 archived or long-untouched stars a day are checked against a GitHub search. The model picks from those results or says none fit.

If a source fails, its last good data stays up with a note. The database is backed up after each daily run, and 14 backups are kept.

## Optional Hermes jobs

Without these you lose chat messages, the list of what is installed, your own speeds, and web-search leads. The page works without them.

On the computer that runs Hermes and your models:

1. Copy `hermes/*.py` to `~/.hermes/scripts/`.
2. Put the same value as `RISING_TOKEN` in `~/.config/rising/token`, with mode 600.
3. Set `RISING_URL`, and any others you need, in Hermes' environment.

| Setting | Default | Meaning |
| --- | --- | --- |
| `RISING_URL` | `http://127.0.0.1:8620` | Where these jobs reach Rising. Also the link in messages |
| `RISING_TOKEN_FILE` | `~/.config/rising/token` | File holding the shared secret |
| `RISING_TZ` | `UTC` | Decides when it is Friday |
| `RISING_MODELS_DIR` | `~/models` | One folder per model |
| `RISING_COMFYUI_DIR` | `~/ComfyUI/models` | ComfyUI's models |
| `RISING_LLAMA_SERVER` | `~/llama.cpp/build/bin/llama-server` | Asked for its version |
| `RISING_GUFO_DIR`, `RISING_KYOJIN_DIR` | `~/gufo`, `~/kyojin` | Git checkouts of those engines |
| `RISING_BENCH_DIR` | `~/bench` | Holds `llama-benchy-YYYYMMDD/summary.csv` files, with `model` and `tg_d8192` columns |
| `HERMES_HOME` | `~/.hermes` | Where the leads job's answer is read from |

A missing folder is treated as empty.

| Job | Suggested time | Kind | Uses |
| --- | --- | --- | --- |
| `rising-leads` (keep this name) | 05:15 | Agent | `leads_prompt.md` |
| `rising-report` | 05:45 | Script, no agent | `rising_report.py` |
| `rising-alerts` | 07:00 | Script, no agent, delivered to your chat | `rising_alerts.py` |
| `rising-try` | Every 30 minutes | Agent, woken by a monitor script, delivered to your chat | `rising_tries.py`, `try_prompt.md` |

**Restrict the two agent jobs.** They read text written by strangers, which can contain instructions aimed at an agent. Set each job's `enabled_toolsets` to `["web", "no_mcp"]`: web access only, with no terminal, no files and no MCP servers. Do this before the job first runs.

## Everyday tasks

| Task | Command |
| --- | --- |
| Logs | `docker compose logs rising` |
| Update | `git pull && docker compose up -d --build` |
| Restore a backup | `docker compose stop`, copy `data/backups/rising-DATE.db` over `data/rising.db`, delete `data/rising.db-wal` and `data/rising.db-shm`, `docker compose start` |

## Tests

```sh
python3 -m unittest discover -s tests
```

They need nothing installed and use a fake network. `tests/page_check.py` is a separate, optional check of the page in a real browser. It runs inside Hermes' browser tool and needs a collected database prepared by `tests/page_seed.py`.

## Security

- There is no login. See the warning at the top.
- Requests for an unknown host name, and changes sent from another website, are refused.
- Text from the internet is escaped on the page, and answers from models are checked before use.
- The container runs as a normal user with a read-only filesystem and no extra privileges.
- Rising never requests reddit.com. The Engines page only links to it.

## Licence

Copyright 2026 Joe Glenn. Licensed under the [Apache License 2.0](LICENSE). The fonts in `static/fonts` are under the SIL Open Font License; each has its licence beside it.
