#!/usr/bin/env bash
# Block credentials from ever reaching the GitHub remote.
#
# This repo is maintained from a working tree that sits next to other projects
# which keep live API keys in their own `.env` files (TorBox, GitHub, …). Those
# keys must stay on disk and out of git. Two layers are enforced here:
#
#   1. Path guard   — staged files that look like secret stores are rejected.
#   2. Content scan — staged additions are grep'd for credential formats.
#
# Placeholders in README.md and tests/ (e.g. `tb-your-key`) are intentionally
# short/fake and do not match the length floors below.
#
# Usage: scripts/check_no_secrets.sh [--all]   (default: staged files only)
set -euo pipefail

if [ "${1:-}" = "--all" ]; then
  mapfile -t files < <(git ls-files)
  label="tracked files"
else
  mapfile -t files < <(git diff --cached --name-only --diff-filter=ACM)
  label="staged changes"
fi

if [ ${#files[@]} -eq 0 ]; then
  echo "check_no_secrets: nothing to check"
  exit 0
fi

status=0

# --- 1. path guard ---------------------------------------------------------
path_re='(^|/)(\.env(\..*)?|.*\.env|.*\.key|.*\.pem|.*\.p12|.*\.token|id_rsa|id_ed25519|\.netrc|\.git-credentials|credentials\.json|secrets\.ya?ml)$'
for f in "${files[@]}"; do
  if [[ "$f" =~ $path_re ]]; then
    echo "check_no_secrets: REFUSING secret-shaped path: $f" >&2
    status=1
  fi
done

# --- 2. content scan -------------------------------------------------------
# (pattern, description). Length floors keep doc placeholders out.
patterns=(
  'gh[pousr]_[A-Za-z0-9]{30,}'                 'GitHub token'
  'github_pat_[A-Za-z0-9_]{50,}'               'GitHub fine-grained PAT'
  'glpat-[A-Za-z0-9_-]{20,}'                   'GitLab token'
  'xox[baprs]-[A-Za-z0-9-]{20,}'               'Slack token'
  'sk-ant-[A-Za-z0-9_-]{20,}'                  'Anthropic key'
  'sk-[A-Za-z0-9]{32,}'                        'OpenAI-style key'
  'AKIA[0-9A-Z]{16}'                           'AWS access key id'
  'AIza[0-9A-Za-z_-]{35}'                      'Google API key'
  '-----BEGIN [A-Z ]*PRIVATE KEY-----'         'private key block'
  'tb_[A-Za-z0-9]{32,}'                        'TorBox API key'
)

for f in "${files[@]}"; do
  [ -f "$f" ] || continue
  for ((i = 0; i < ${#patterns[@]}; i += 2)); do
    pat="${patterns[i]}"
    desc="${patterns[i + 1]}"
    if hits=$(grep -nEI -- "$pat" "$f" 2>/dev/null); then
      echo "check_no_secrets: possible $desc in $f:" >&2
      echo "$hits" | sed 's/^/    /' | cut -c1-160 >&2
      status=1
    fi
  done
done

if [ $status -ne 0 ]; then
  echo "" >&2
  echo "check_no_secrets: blocked ($label). Keep keys outside the repo:" >&2
  echo "  ~/.config/torbox-cli/config.env   (chmod 600, outside git)" >&2
  echo "Bypass only for false positives: git commit --no-verify" >&2
  exit 1
fi

echo "check_no_secrets: clean ($label)"
