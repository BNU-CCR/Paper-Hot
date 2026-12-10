#!/usr/bin/env bash
# Write .local/supabase-members.sql: SQL that replaces public.members with the
# current GitHub org members. Paste that file into the Supabase SQL editor.
# Needs a gh login with read:org from an org member (membership is private).
# The file contains member ids: it stays under .local/, never commit it.
#
#   supabase/members.sh [org]
set -euo pipefail

org="${1:-BNU-CCR}"
out="$(cd "$(dirname "$0")/.." && pwd)/.local/supabase-members.sql"

values=$(gh api --paginate "orgs/${org}/members?per_page=100" --jq '.[] | "(\(.id), '"'"'\(.login)'"'"')"' | paste -sd, -)
[ -n "$values" ] || { echo "no members returned for ${org}" >&2; exit 1; }

# Write to a temp file first so a failed run never clobbers the previous list.
mkdir -p "$(dirname "$out")"
printf 'begin;\ndelete from public.members;\ninsert into public.members (github_id, github_login) values %s;\ncommit;\n' "$values" > "$out.tmp"
mv "$out.tmp" "$out"
echo "wrote $(grep -o '),(' "$out" | wc -l | awk '{print $1 + 1}') members to $out" >&2
