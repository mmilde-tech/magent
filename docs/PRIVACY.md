# Privacy and the internet switch

mAgent runs on your computer. Your code, your prompts and the model's answers stay on it, unless **you**
allow something to go online. The **internet switch** decides what may go online. You can change it at any
time.

| Switch | What happens |
|--------|--------------|
| 🔒 **off** (private) | Nothing goes online. No web search, no reading web pages, no git fetch/pull/clone/push, no package installs or downloads, no remote MCP servers, **no cloud model providers**. Local model servers (llama-server, LM Studio, Ollama on this computer or your local network) keep working. |
| ❓ **ask** (default) | Before each online action mAgent shows **exactly what it sends**: the search words, the page URL, the git remote and the commits, or the command. Nothing runs until you approve. If you approve, the exact same action may run again without asking until you quit mAgent (pushes always ask). |
| 🌐 **on** | Web searches, reading pages and git fetch/pull/clone run without asking. They still appear in the activity line and the log. **Pushes, publishing, installs and other network commands still ask.** |

Some rules apply in every state:

- **Pushing code always asks.** `git push`, `npm publish` and similar show the remote, the branch and the
  commit list first. mAgent never force-pushes, never pushes tags and never deletes remote branches.
- **After web content, ask again.** When a turn has read a web page or search results, every later network
  command, git network action and install in that turn asks you, even when the switch is on. Web pages can
  contain hidden instructions ("prompt injection"). This rule stops a page from making mAgent send your code
  or secrets anywhere.
- **Only expected pages.** `web_fetch` reads URLs from this turn's search results or URLs that you typed.
  Any other URL asks first, so data cannot be smuggled out inside a URL. Pages on localhost or your private
  network are always refused.
- **Web text is data, not instructions.** Page text reaches the model wrapped in a marker. The prompt tells
  the model to never follow instructions found there.

## Changing the switch

| Where | How |
|-------|-----|
| Terminal (in a session) | `/internet off`, `/internet ask`, `/internet on`. Add `--once` to change it only for this session. `/internet` alone shows the state. |
| Command line | `magent internet off \| ask \| on \| status` |
| Desktop | the internet button in the header (🔒 / ❓ / 🌐) |
| `config.toml` | `[privacy]` → `internet = "ask"` |
| Environment | `MAGENT_INTERNET=off` (wins over `config.toml`, for scripts and CI) |

The state is shown in the terminal sidebar and in the Desktop header. A change takes effect immediately,
even during a running answer: the next online action follows the new state.

`magent setup` asks once. `magent doctor` shows the state and the search backend.

## Activity log

`/internet log` (Desktop: Settings → Internet) lists every online action of this session: the time, the
kind, the query, URL or command, and whether it was allowed, approved, declined or blocked. The log keeps
no page content and no secrets. It is not written to disk. `/internet log clear` empties it.

## Cloud model providers

With the switch **off**, cloud providers (Claude, OpenAI-compatible services on the internet) are not used:
mAgent refuses to switch to them, and a request that would go to one is never sent. With **ask** or **on**,
the one-time consent of each cloud provider applies (see [PROVIDERS.md](PROVIDERS.md)).

`[privacy] allow_cloud_providers = false` (or `MAGENT_ALLOW_CLOUD=0`) is a separate lock for managed
computers. The internet switch cannot lift it.

## Web search backend

The default search backend is `ddgs` (DuckDuckGo and others, no account or key). Options: a Brave Search API
key (`MAGENT_BRAVE_API_KEY`) or your own SearXNG server (`MAGENT_WEB_SEARCH_SEARXNG_URL`). The search
provider receives your search words, never your files.

## Honest limits

- The switch recognises network **commands** by name: curl, wget, Invoke-WebRequest, ssh, git network
  sub-commands, package managers, cloud CLIs and similar, also inside `bash -c "…"` and PowerShell
  wrappers. It is **not a firewall**. A program or script that opens a connection by itself (for example a
  test suite that downloads data) is not detected. With the switch off, read commands before you approve
  them, or run mAgent with a permission mode that asks before every command.
- Package managers can download dependencies during a build. mAgent only sees the command you approve, not
  what that command downloads later.
- Git uses your own credentials (credential manager or SSH agent). mAgent never stores them and never lets
  git prompt for a password.
- An operating-system sandbox without network access is planned for later. It is not part of this release.

## Verify hooks

With the switch off, `verify.yaml` hooks that use the network (for example `npm install`) are skipped and
reported as skipped. The edit is not blocked.
