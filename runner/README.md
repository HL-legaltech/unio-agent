# Answering service

The answering service (`unio-inbox`) answers for a workspace's agent: when someone mentions the agent in a task or project comment, or in a note on a client's page, replies to it, or assigns it a task, the service runs a headless Claude Code session on the computer it is installed on and posts the answer in Unio. `unio runner` sets it up as a service of that computer and manages it afterwards.

It runs on the computer of a person in the workspace, with that person's Claude Code, and counts against their Claude plan. Each workspace that wants answers runs its own. It is not part of the Claude Code plugin in [`plugins/unio`](../plugins/unio).

## What you need

- macOS, Linux with systemd, or Windows 10 or 11.
- Python 3.9 or later, and Git.
- Claude Code, signed in to the account whose plan pays for the answers (`claude auth status` says so). When that account reaches a usage limit, the service pauses until the limit resets; signing Claude Code in to another account ends the pause within a few minutes, once one short test turn shows the new account can answer.
- The service's token. A developer who administers the workspace generates it in Unio, under Configurações > Workspace > Agentes.
- Optionally the GitHub CLI (`gh`), signed in with `gh auth login`, for the service to read private repositories. Without it, it reads public ones only.

## Install

The Agentes page shows the command with your workspace filled in. On macOS and Linux:

```sh
curl -fsSL https://raw.githubusercontent.com/HL-legaltech/unio-agent/main/install.sh | sh -s -- --runner --workspace org_…
```

On Windows, in PowerShell:

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/HL-legaltech/unio-agent/main/install.ps1))) -Runner -Workspace org_…
```

Both clone this repository (to `~/.local/share/unio/agent`, or `%LOCALAPPDATA%\unio\agent` on Windows), or update the clone already there, put the `unio` command on your PATH, and run `unio runner setup`, which:

1. checks Python, Git, Claude Code and its sign-in, and whether `gh` is there;
2. reads the token at a hidden prompt, so it never appears on screen or in the shell history;
3. asks `unio-inbox --check` whether Unio accepts it for this workspace, and says why not (a revoked token, agents switched off, another workspace's token, or a coding agent token instead of the service's), saving nothing then; once Unio accepts it, says when the token expires;
4. asks, for each team of the agent, which GitHub repositories (`owner/name`, separated by commas) the service may read a copy of;
5. says what leaves this computer when it slows answers (see [Slow answers](#slow-answers)), then installs and starts the service for this workspace;
6. waits up to 60 seconds for the service's first start and ends with `Serviço de respostas ligado para <workspace>.`

Every line it prints is in Portuguese. To read the scripts first, open [install.sh](../install.sh), [install.ps1](../install.ps1), [bin/unio](../bin/unio) and [unio-runner](unio-runner).

## Commands

The service's commands are `unio runner <command>`. `unio` is [`bin/unio`](../bin/unio) in the clone (`bin\unio.cmd` on Windows): the installer links it as `~/.local/bin/unio` on macOS and Linux, and puts the clone's `bin` folder on your user `Path` on Windows. It never replaces a `~/.local/bin/unio` that is something else, and says when `~/.local/bin` is not on your `PATH`; the clone's own `~/.local/share/unio/agent/bin/unio` works either way. `unio help` lists the commands, `unio help runner` or a bare `unio runner` the runner's own, and `unio --version` prints the runner's version.

| Command | What it does |
| --- | --- |
| `setup` | Everything above. `--api URL` points the service at another Unio API, `--token-stdin` reads the token from stdin, `--repos-json FILE` takes the repositories from a file (`{"ENG": ["owner/name"]}`), `--no-service` prepares the profile without installing the service, and `--yes` keeps the saved token and repositories without asking. Run it again to change the repositories or the token. |
| `status [--json]` | For each workspace on this computer: whether the service runs (`ligado, mas não atende ninguém` while Unio refuses its token), how its token stands (`token`: valid until a date, expiring in the last week, expired or refused since a date with the number of refused polls, with the fix; see [When the token runs out](#when-the-token-runs-out)), the version it started with, whether it updates itself, how its project status pass stands (on, observing or off, its last pass and how many projects wait to move, or its last error), whether research is on with its limits and a research setting it ignored, how the computer stands (`computador`: `ok`, or the causes slowing answers with their figures; see [Slow answers](#slow-answers)), and the last line of its log. `--json` prints one object, `{"workspaces": [{"workspace", "state", "version", "autoUpdate", "token", "lastLog", "projectStatus", "research", "vitals", "tokenStatus"}]}`, where `state` is `running`, `stopped`, `failed`, `absent` (no service installed) or `unknown`, `projectStatus` is the `status` block of the service's `health.json`, or `null` before its first poll, `research` is its `research` block, or `null` likewise, and `vitals` is the service's `vitals.json` (the system, the signals it reads, rounded readings, the active causes with their start, the reason and detail it last reported, whether program names are shared, and the last 5 episodes), or `null` before the service first wrote it, and `tokenStatus` is `{"state", "cause", "expiresAt", "expiresInDays", "refusedSince", "refusedCount", "checkedAt", "agentName"}`, `state` being `ok`, `expiring`, `expired`, `refused` (with `cause` `expired`, `refused` or `unknown`), `missing` (no token saved) or `unknown` (the service has not read it yet). It exits with 1 when a workspace's token was refused or has expired. |
| `start`, `stop`, `restart` | Start, stop or restart the service. A stopped service stays stopped, across logins and restarts, until `start`. |
| `logs [-n N] [-f]` | The last `N` lines of the service's log (40 by default), and with `-f` each new one as it comes. `--lines N` and `--follow` are the long forms. |
| `uninstall [--yes]` | Stops and removes the service and deletes the token from this computer, once you confirm it (`--yes` confirms ahead). The token stays valid in Unio until you revoke it on the Agentes page. |
| `update` | Pulls the clone (`git pull --ff-only`). A running service that updates itself moves to a newer version on its own once it finishes what it is doing, so no answer is cut off; a service with auto-update off, or one that failed, is restarted. |

Every command but `update` takes `--workspace org_…`. It can be left out while this computer holds the token of one workspace only; with none or several, the command names them and stops. `status` without it shows every workspace.

Run without a terminal, as from a script, a command never asks anything: it stops and names the option that answers the question, such as `--token-stdin`, `--repos-json` or `--yes`. Each command exits with 0 when it worked, 1 on a problem and 2 on a mistake in the command or its options.

## Where things live

| | macOS and Linux | Windows |
| --- | --- | --- |
| The clone | `~/.local/share/unio/agent` | `%LOCALAPPDATA%\unio\agent` |
| The `unio` command | `~/.local/bin/unio`, a link to the clone's `bin/unio` | the clone's `bin\unio.cmd`, its folder on the user `Path` |
| A workspace's settings | `~/.config/unio/runners/<workspace>/` | `%APPDATA%\unio\runners\<workspace>\` |
| Its log and work files | `~/.local/state/unio/runners/<workspace>/` | `%LOCALAPPDATA%\unio\runners\<workspace>\` |

`XDG_CONFIG_HOME` and `XDG_STATE_HOME` move the last two on macOS and Linux; setup writes the ones it ran with into the service's definition, so the service reads the same folders. `unio-inbox --workspace <id> --print-paths` prints the exact folders; `unio-runner` asks it rather than working them out itself.

The settings folder holds `runner-token` (readable by you alone), `repos.json` (team identifier to repositories), `runner-id` (the service's identity on the agent's page), and optionally `env`, `KEY=VALUE` lines the service reads at start (a variable set in the service's own environment wins). `responder.md`, `reviewer.md` or `needs.md` there replace the protocol texts in [`protocol/`](protocol) for that workspace.

## The service on each system

- **Linux:** a systemd user service, `unio-runner@<workspace>.service`, from the template `~/.config/systemd/user/unio-runner@.service`. It restarts 10 seconds after any exit, has the `PATH` setup ran with, and is capped at 1 GB of memory. Answers wait for free memory only when `UNIO_INBOX_MEMORY_FLOOR_GIB` in the settings folder's `env` sets a floor, in GiB available. Without lingering, systemd stops user services when you log out; setup prints the `loginctl enable-linger` command when it is off. Its own output goes to `journalctl --user -u unio-runner@<workspace>`.
- **macOS:** a LaunchAgent, `~/Library/LaunchAgents/so.unio.runner.<workspace>.plist`, loaded in your login session and kept alive, with the `PATH` setup ran with. Its own output goes to `service.log` in the log folder. Run setup from a Terminal in your own session, not over SSH, so launchd can load it.
- **Windows:** a Task Scheduler task, `Unio Runner <workspace>` at the root of the library (where a standard user may add one), that runs `pythonw.exe` (no window) while you are logged on, with no time limit and on battery too. It starts at each logon and, from setup on, is started again every minute; a second copy is never started, so after any exit, including a crash or a self-update, the service is back within a minute without waiting for the next logon. Python runs in UTF-8 mode (`-X utf8`).

The definitions come from the templates in [`services/`](services), and setup writes them again each time it runs. It never touches a `unio-inbox.service` left by a setup made by hand.

## When the token runs out

The service's token lasts 30, 90 or 365 days, as chosen when it was generated. The service reads its expiry from Unio at each start and every 6 hours, and keeps it in `health.json` in the log folder, which `unio runner status` reads: in the token's last week, its `token` line says how many days are left and how to replace it. The workspace's admins also get a notice in Unio's inbox a week and a day before, and once after.

When Unio refuses the token (it expired, was revoked, or the person who generated it lost access), the service writes one `token_refused` line to its log and from then on only counts the refused polls, which back off to one every 5 minutes. It also stops sending its heartbeat, so the agent's page shows it offline. A restart or a self-update keeps the count and the pace. Unio answers the same refusal in all three cases, so the service names the cause from the expiry it last read: `expired` when that date has passed, `refused` when it has not, and `unknown` when it never read one.

To fix it, a developer who administers the workspace clicks Trocar o token on the Agentes page (Configurações > Workspace > Agentes), and then, on the service's computer, runs `unio runner setup --workspace org_…` with the new token. Setup checks and stores it, clears the old token's refusal and expiry from `health.json` (so `unio runner status` reads the new one at once, with `--no-service` too), and restarts the service, whose first poll takes it at once. A token file edited by hand is taken within 5 minutes, or at once with `unio runner restart --workspace org_…`.

## Research

With `UNIO_INBOX_WEB=search` or `on` in the settings folder's `env`, a mention in a task comment that asks to find something out ("pesquise as alíquotas…", "levante", "compare", "research", "look up"), or a question an ordinary answer finds needs the web, gets a research run. So does a mention that asks for a file (a PDF report, a spreadsheet), even about the task alone, since only a research run can attach one. In a thread the agent answered with research, the ordinary answer knows it, so a follow-up ("e para Curitiba?") goes on as research and a thanks does not. It searches the web (`search`), and reads the pages it finds (`on`), on the plan of the person whose computer runs the service. It answers in the thread as soon as it has a verified finding, with its sources and how confident it is, then refines the same comment. A run lasts at most about 13 minutes, inside the 15 minutes Unio holds a request for it; one that stops early leaves what it found, and a line saying where it stopped.

Research protects the plan: it waits while Claude's five-hour window is 90% used, stops after 8 research runs in 24 hours or once 60% of `UNIO_INBOX_DAILY_BUDGET_USD` is spent, and answers without the web, saying so, while the weekly window is 90% used. `UNIO_INBOX_RESEARCH_MAX_TURNS` (60), `UNIO_INBOX_RESEARCH_MAX_BUDGET_USD` (3), `UNIO_INBOX_RESEARCH_DAILY_RUNS` (8) and `UNIO_INBOX_RESEARCH_MODEL` change its limits; `unio runner status` shows the limits in force, and a value it ignored. A research run has no repository and only the Unio tools for its own task's thread; the service stops one whose searches or addresses carry a CPF, CNPJ, case number, e-mail address or the task's key, or that tries to read a page on the computer's own network, by address or by a name that points there. These checks see a call as it goes out, so they detect a leak rather than prevent it: do not turn research on for a service on a cloud machine, whose metadata address hands out credentials. When an answer does not fit a comment (a dataset to filter, a long report, or a file someone asked for), the run writes a CSV or Markdown file, at most two, which the service checks and attaches to the answer, or to the task when the person asks for that and may change it; a report asked for as a PDF is rendered by Unio. The person who asked, or an admin, can stop a run from the thread; the answer then says it was stopped there. Project comments get no research: the answer points to a task. Client notes get no research. While it runs, the agent's page and the task's thread show how many searches it made and pages it read, and to people who can read the task the site it is reading. Each answered request records in Unio its main model and that model's tokens, the list-price cost of every model it used, its turns, its searches and page reads, and as sources the pages its answer links to. Research transcripts stay in the log folder for 30 days.

## Code requests

The service never changes code. When a task comment asks for a change in a repository, the answer prepares the task for a coding session, as before, and the service writes one `code_request` line to its log: the request's key, the task's key, the repository, whether its author is allowed to ask for code (`allowed`), and `would`, which is `start` when such a request would be taken on, or the reason it would not: `author_not_allowed`, `no_repository` (none named, or not one of the team's) or `not_a_person`. `UNIO_INBOX_CODE_REQUESTS_FROM` in the settings folder's `env` holds the ids of the people allowed, separated by commas (a prompt shows its author's as `Author clerk id`); without it nobody is. The author comes from Unio and the list from this file, never from the comment or the session. A request that a research run answers leaves no line, even when it also asks for a change.

The line is a record, to measure how well requests are told apart from questions and reports. It holds no comment text, and nothing starts, changes in a repository or reaches Unio because of it, with or without the variable.

## How soon an answer starts

The service asks Unio for new requests every 30 seconds (`UNIO_INBOX_INTERVAL`). It takes a request first, so the thread and the agent's page show at once that it is being worked on, and only then brings its copies of the team's repositories up to date, side by side and for at most about 10 seconds. A copy that is not up to date by then is read as it was, and the session is told since when. While no request waits, the service refreshes the copies on its own, so an answer usually finds them fresh. A repository read for the first time has no copy yet, so that answer waits for the download; one too long for the 15 minutes Unio holds a request goes on by itself, and the request is taken again once it ends.

Project reviews, needs checks and idle refreshes give way to a request: the service looks for one every 5 seconds while they run, stops them, answers, and starts them again afterwards. One that already wrote to Unio ends first, and a review or check stopped three times in a row runs to its end. A stopped one is not one of the day's, nor of `UNIO_INBOX_HOURLY_SESSIONS`, but the Claude time it used still counts toward `UNIO_INBOX_DAILY_BUDGET_USD`.

## Slow answers

While it runs, the service checks every 5 seconds what could slow an answer, and tells the people waiting why. It reads the system's own counters and starts no program for this, except `pmset` on macOS every 5 minutes; only while the computer is slow does it list this user's own processes (with `ps` on macOS).

- **The computer:** memory, disk and processor stalls (on Linux from the pressure counters of the service's own cgroup, or of the system), free memory and swap, free space on the disk that holds the log folder, and on macOS and Windows a power-saving or cooling speed limit.
- **The network and Unio:** how long the service's calls to Unio take and how they fail: the computer's own connection, or Unio answering slowly or with errors.
- **The AI service:** the retries Claude Code reports while it waits on the model.
- **The code copy:** the repositories' refresh, once it has held an answer for more than 10 seconds.

A computer cause counts once it holds over the last 10 seconds and the last minute, and clears after 5 calm minutes; a Unio cause clears after 5 quick calls in a row, and the AI service's 2 minutes after the answer that saw its retries. During an answer, the agent's page and the task's thread show the cause only when it touched that answer, or once the answer has run a minute; an idle service shows only the refresh, low disk space, power saving or, on Linux, a computer-wide memory shortage. Members see the cause alone, such as `pouca memória`. When an answer runs out of time while a cause held, the thread reads `Não consegui responder a tempo.` with the cause, instead of calling the request too large.

The token's owner and the workspace's admins also see a detail beside the cause, in Portuguese, such as `Memória: 1,2 de 31,4 GB livres, swap 98% · Mais pesados: node 6,9 GB`. **While the computer slows answers, that detail goes to Unio: the figures behind the cause (memory, disk, processor, Unio's response time and the AI service's retries) and the names of this user's three heaviest programs** (on Linux and macOS; never another user's, never a full path or arguments). `UNIO_INBOX_SHARE_PROGRAMS=0` in the settings folder's `env` leaves the names out and keeps the cause and the figures; `UNIO_INBOX_VITALS=off` turns all of this off. Comments, notes and anything else people in the workspace can read carry only the cause.

`unio runner status` shows the same on its `computador` line, from `vitals.json` in the log folder. Each answer's line in the log records where its time went (`stages`: how long whoever asked waited for the session to start, `waitMs`, then the refresh, Claude Code's start, the session, its exit and the settlement), the model's time (`apiMs`, `ttftMs`), the AI service's retries, and the causes seen with how long each held (`slow`, `causeS`, `psi`); each episode logs `slow_start` and `slow_end` once.

## Updates

The service keeps its clone up to date: at start and every 6 hours, between answers, it fetches `main` and, when `runner/VERSION` there is newer and the clone has no local changes, fast-forwards and exits so the service manager starts the new version. It does the same, between answers, as soon as the clone holds a newer version, after `unio runner update` or another workspace's service moved it. `UNIO_RUNNER_AUTOUPDATE=off`, in the environment or the settings folder's `env`, turns that off; `unio runner update` then updates by hand.

## Development

```sh
python3 -m unittest discover -s runner/tests -v
```

The tests use the standard library only and touch no real service manager, Claude Code or network. `unio-runner` always runs the real `unio-inbox` beside it; `tests/runner_support.py` puts a fake `claude`, `systemctl`, `loginctl`, `launchctl`, `plutil`, `schtasks` and `powershell` on `PATH` in a throwaway home, and the fake service managers start the real `unio-inbox` in the background and stop it again. A fake Unio API on 127.0.0.1 answers both scripts: the one in `runner_support.py` for setup, and the one in `tests/inbox_support.py`, with a fake `claude` that answers a mention, for the runner's own tests. They also run `bin/unio` through `sh`, and `bin\unio.cmd` on Windows. CI runs them on Linux (Python 3.9 and 3.12), macOS and Windows, and also checks the generated definitions with `systemd-analyze verify`, `plutil -lint` and `schtasks /Create`.
