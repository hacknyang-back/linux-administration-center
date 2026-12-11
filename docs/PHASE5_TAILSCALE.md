# Phase 5 — Tailscale access (smartphone / tablet)

Path: phone (Tailscale app) → private tailnet → **Tailscale Serve** (HTTPS, on the manager) → `http://127.0.0.1:8000`
(LAC, unchanged bind) → Ansible/SSH → servers. Tailscale is only the user ↔ manager path; it does not replace LAC's
login, CSRF, Host checks or the terminal re-authentication. **Funnel (public internet) is not used.**

## Setup on the manager (dev-linux-01)

1. Install and log in to Tailscale, join the phone to the same tailnet (done by the user; tailnet name
   `TAILNET.ts.net`, manager `dev-linux-01`, phone `s24`).
2. Serve LAC over HTTPS inside the tailnet only (configured by the user; an equivalent command and the state seen on
   dev-linux-01):
   ```bash
   sudo tailscale serve --bg http://127.0.0.1:8000
   tailscale serve status      # https://dev-linux-01.TAILNET.ts.net (tailnet only) |-- / proxy http://127.0.0.1:8000
   tailscale funnel status     # must also say "tailnet only" — never enable Funnel for LAC
   ```
3. Allow exactly that host name in LAC — `~/.config/lac/config.json` (mode 0600, not in git):
   ```json
   {
     "allowed_hosts": ["dev-linux-01.TAILNET.ts.net"]
   }
   ```
   `127.0.0.1[:8000]` and `localhost[:8000]` are always allowed in code; nothing else is. No wildcard: another name in
   the same tailnet (`x.TAILNET.ts.net`) is still refused with 421.
4. Restart LAC (`./run.sh`; stop the old process with `kill -INT PID`). The bind stays `127.0.0.1:8000`.
5. Open `https://dev-linux-01.TAILNET.ts.net` on the phone and log in with the normal LAC admin account.

### Symptom fixed in this step
`{"detail":"host not allowed"}` (HTTP 421) at the Tailscale URL: Serve forwards the original `Host` header, and LAC's
DNS-rebinding protection only knew `127.0.0.1`/`localhost`. The fix is configuration (step 3), not a code change to the
check. The config file did not exist yet on dev-linux-01.

## What LAC does behind the HTTPS proxy
- **Host allow-list** unchanged (421 for anything not listed).
- **Session cookie**: `HttpOnly`, `SameSite=Strict`, and now `Secure` when the request arrived over HTTPS
  (`X-Forwarded-Proto: https` from Serve). Plain `http://127.0.0.1:8000` still gets a non-Secure cookie so local use
  keeps working. The header is trusted only because LAC listens on 127.0.0.1 — only local processes can send it.
- **CSRF** header on every mutating call (unchanged).
- **Web terminal**: `wss://<host>/ws/terminal`; the Origin must be `https://<allowed host>`, a valid session is
  required, plus the one-time ticket from re-entering the password (unchanged).

## Known limits
- Login throttling keys on `username|client IP`; behind Serve every client is `127.0.0.1`, so failed attempts from the
  phone and from the manager count together (5 failures / 15 min → 5 min lock for that user). Safe direction (stricter),
  but a lock on the phone also locks local logins for 5 minutes.
- The tailnet itself decides who can reach the URL (Tailscale ACLs); LAC still requires its own login.
- Remaining Phase 5 work: mobile usability pass over the main pages (status, services, logs, audit) at phone width.

## Verification (2026-12-09)
- Agent (Playwright over the real Serve HTTPS path): login, Secure cookie, API, CSRF rejection, `wss://` terminal —
  desktop and Galaxy S24 viewport. Details: VERIFICATION.md › "Phase 5 — Tailscale Serve".
- **User, on the physical Galaxy S24:** HTTPS login, Dashboard, Processes and Audit pages worked. Terminal and change
  actions on the device were not reported and are not claimed.

## Tailscale is optional
LAC does not depend on Tailscale: without it (no Serve, no `allowed_hosts` entry) LAC works exactly as before at
`http://127.0.0.1:8000`. Serve is one opt-in way to reach it from a phone; LAC's own login, Host, Origin and CSRF
checks stay the same either way.
