# Security Incident 3DP-F001 — publication credential exposure

**Severity:** high (credential exposure) · **Status:** mitigated on device, **owner rotation required**
**Reported:** R3 push, 2026-12-30 · **Owner:** repository owner (jayprophit)

## What happened

On the first push attempt after the owner stored a `GITHUB_TOKEN` secret for the `gh_push`
extension, the extension ran `git push <url-with-token> …` as a direct remote argument. libgit2
(lg2) rejected the argument and returned an error message **containing the full remote URL with the
token embedded**, which the old extension code echoed into the tool output. The token value is
therefore present once in this session's tool transcript.

## Actions taken immediately (on device)

- Extension rewritten: token is trimmed, used only via `git remote set-url` for the duration of the
  push, remote URL restored afterwards, and **all output (stdout, stderr, exception messages) is
  passed through a redaction function** replacing both the raw and URL-encoded token with
  `[redacted]`.
- Repository scan: no `github_pat_` / `x-access-token` strings in any tracked or untracked file.
- `.git/config` remote URL verified clean (`https://github.com/jayprophit/3D-Blockchain.git`).
- Recovery archive (`~/backups/3D-Blockchain-R2-2284718.tar.gz`) sha256 verified; extracted to a
  temp directory: 138 files, `.git/HEAD` valid, tests present. Archive contains no token.
- No token was ever written to a file by the agent.

## Residual exposure

- The token remains visible in this session transcript (synced across the owner's devices) and
  possibly in app logs. Treat it as compromised.

## Required owner actions

1. Revoke the exposed token at GitHub → Settings → Developer settings → Personal access tokens.
2. Create a replacement with minimal scope (fine-grained: only `jayprophit/3D-Blockchain`,
   Contents: Read and write; short expiry).
3. Replace the `GITHUB_TOKEN` secret for the `gh_push` extension in Settings → Extensions and
   skills → Secrets (do not paste it into any chat).
4. Review repository security log / recent activity for unexpected operations (none observed by the
   agent: only the two fast-forward pushes from this device).
5. Until the secret is replaced, publication is paused; local engineering continues.

## Prevention (implemented / planned)

- Redaction in `gh_push` (implemented).
- Never pass credential-bearing URLs as command arguments; never echo raw exception text (implemented).
- Planned: replace URL-embedded token with an authenticated API path or credential helper where
  supported by the platform's git build (libgit2 on this device has no credential-helper support for
  https push; an API-based contents commit path is the alternative).
- Evidence reports must not contain secret-shaped strings: CI report generation already hashes files
  only; add a secret-shape scan gate to `tools/ci_report.py` (planned WP-4/security).
