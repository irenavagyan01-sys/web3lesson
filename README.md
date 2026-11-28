# Interest mix

Explore a changing mix of interests with Google, YouTube, Claude and Gemini.
Each plan draws fresh topics from different categories, sometimes revisits a
previous interest, and has no destination or inverse personality.

This is a modified version of [tonoyandev/web3lesson](https://github.com/tonoyandev/web3lesson).
The existing script names, app data directories and packaging names are kept
for compatibility.

## Start from source

Install Python 3.10+ and [Google Chrome](https://www.google.com/chrome/), then:

```bash
pip3 install -r requirements.txt
python3 app.py
```

You can also double-click `Start.command` on macOS or `Start.bat` on Windows.
The page opens locally. Choose Claude, Gemini, both, or neither; make a plan,
review it, log in manually, preview a day, then run it.

Planning and the progress dashboard work without Ollama or reading your history.
The optional research step uses a local [Ollama](https://ollama.com/download)
model to summarize familiar interests. Enter any familiar interests you want to
include in the plan's optional topics field. Research does not automatically
add topics to the plan.

```bash
python3 anti.py plan --stages 10 --ais claude,gemini
python3 anti.py run --dry-run
python3 anti.py approve
python3 anti.py login
python3 anti.py run
python3 anti.py metrics
```

## How random interests work

- Each mix contains three topics from different categories, selected from 48
  curated topics across 12 categories. Familiar topics can appear occasionally.
- A previous interest has a 65% chance of being carried into the next mix.
  Other topics are sampled independently of your history or personality.
- Topic order, search angles, video angles and question wording are shuffled.
  Every new plan gets a fresh random seed; `--seed 42` reproduces a plan.
- The default is one mix per day. `--days-per-stage 3` repeats each mix for three
  days with saved wording variations. Retries keep the same actions.
- There is no persona axis, opposite, endpoint, or monotonic drift score. The
  dashboard shows unique topics, category diversity, repeats and action success.

The catalog and templates are finite. Randomness does not prove that a service
cannot infer your interests, and this tool does not verify changes to a
provider's memory, recommendations or account profile.

## NymVPN

Install [NymVPN](https://nym.com/download) and set up your account in its own app.
The project never asks for recovery phrases, handles wallet payments or buys a
subscription.

In the local app's **Network · NymVPN** card:

1. Select **Nym SOCKS5**, enter the local proxy URL, and click **Save network**.
2. Click **Enable Nym proxy** if `nym-vpnc` is installed, or enable Nym's SOCKS5
   interface manually. **Check proxy** checks the local SOCKS5 handshake.
3. Approve the plan after setting the route. Login and runs use that same route.

The equivalent commands are:

```bash
python3 anti.py network --mode nym --proxy socks5://127.0.0.1:1080
python3 anti.py network --enable
python3 anti.py network --check
python3 anti.py approve
```

The enable button invokes Nym's documented CLI command:

```bash
nym-vpnc socks5 enable --socks5-address 127.0.0.1:1080 --exit-random
```

See [Nym's official SOCKS5 setup](https://nym.com/blog/nym-private-agent-access).
Use the normal Nym SOCKS5 endpoint; its Geo Exclusion proxy can deliberately
route some destinations outside the VPN.

Nym mode sets a fixed Chrome SOCKS5 proxy, disables QUIC and non-proxied WebRTC
UDP, and disables local hostname resolution for browser destinations. It checks
the proxy before opening Chrome and before each action, and never retries via a
direct route. A broken proxy prevents page requests from proceeding through it.
This is browser routing, not an OS firewall kill switch. The local handshake
cannot prove that the listener belongs to Nym or verify its upstream exit IP;
check the connection in NymVPN. Live Nym routing needs your installed Nym client
and valid account and is not exercised by the automated tests.

**Direct / system VPN** uses the computer's existing route. Select it explicitly
with `python3 anti.py network --mode direct` if you prefer a system-wide tunnel.
Changing the route, proxy address, AI choices or actions invalidates approval.
Changing pacing preserves it.

## Existing installations

Old destination-based plans must be replaced with `python3 anti.py plan`.
Their JSON files are archived as `state/roadmap-<id>.json`; logs remain available.
Old approvals are not reused. The removed AI provider's saved settings and
prompt fields are ignored and cannot select a browser channel. Only Claude and
Gemini can be selected for AI activity or manual login.

Packaged binaries on the original project's releases contain the original code.
Run this source version or build fresh binaries from it. The release workflow
still builds the existing macOS and Windows package names with PyInstaller.

## Controls and local data

Use your own accounts. Automated website use can trigger account restrictions.
Login pages and verification checks stop the run for manual handling. The
separate Chrome profile is `~/.anti/profile/`; account activity remains tied to
your login even when a VPN is used.

| Path | Contents |
| --- | --- |
| `state/roadmap.json` | topics, actions, random seed, pace and approval |
| `state/settings.json` | chosen AIs and network mode |
| `state/log.jsonl` | action results, used to resume interrupted runs |
| `state/variants.json` | saved wording for additional days |
| `out/transition.html` | diversity and execution dashboard |
| `out/summary.json`, `out/persona.json`, `out/report.html` | optional local research |

Source runs keep these next to the code. Packaged apps keep them in the existing
`anti-persona` user data folder. Set `ANTI_HOME` to choose another location.
Generated data and browser sessions are excluded from git. The local UI listens
on `127.0.0.1` with a fresh access token and a command whitelist.

`anti.py schedule --at 20:00` configures a local daily run on macOS or Windows;
on Linux it prints a cron line. `anti.py schedule --remove` removes the macOS or
Windows schedule. Scheduling is optional.

## Verify

```bash
python3 persona.py --selftest
python3 anti.py selftest
python3 app.py --selftest
python3 -m unittest discover -s tests -v
```

For real Chromium checks of the local UI and SOCKS5 routing:

```bash
python3 -m playwright install chromium
INTEREST_BROWSER_TEST=1 python3 -m unittest discover -s tests -p test_browser_integration.py -v
```

On PowerShell, first set `$env:INTEREST_BROWSER_TEST="1"`, then run the Python
test command. `INTEREST_TEST_BROWSER` can point to an existing Chromium binary.
GitHub Actions runs both the unit suite and browser checks. Browser checks use
local test servers and never sign in to or send questions to AI services.

The regression suite covers random topic variety, deterministic retries,
legacy-provider exclusion, approval invalidation, local SOCKS5 negotiation,
proxy validation, browser startup failure and offline reports. It does not send
questions to live AI accounts.
