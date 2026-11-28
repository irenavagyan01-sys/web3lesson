# Verification of the modified source

Passed locally:

- 14 regression tests covering random mixes, saved state, provider selection,
  approvals, proxy validation and SOCKS5 negotiation.
- 2 integration tests in real headless Chromium, using local test servers.
- All three built-in selftests, Python compilation and `git diff --check`.

The browser tests exercise planning without research or Ollama, Claude/Gemini
selection, preview, approval, the report and approval invalidation after a
network change. The UI fits 320, 390, 768 and 1280 pixel viewports without
horizontal overflow, and emits no JavaScript errors during this flow.

The routing test serves a page through a local SOCKS5 test server and observes
the destination hostname in its CONNECT request. After stopping the proxy,
a request to a reachable local HTTP server fails without reaching that server.
This checks browser routing and lack of direct fallback; it does not establish
anything about the live Nym network.

These checks exposed and fixed two issues: a long status label overflowing on
small screens, and a DNS resolver rule that also blocked the numeric address of
the local proxy. The rule now excludes the configured proxy's address.

Live NymVPN connectivity still needs an installed client and valid account.
Sending questions to live Claude/Gemini accounts and platform-specific desktop
packages are not covered by these local checks. See the README for the test
commands; GitHub Actions includes both regression and browser jobs.
