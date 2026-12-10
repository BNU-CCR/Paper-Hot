#!/usr/bin/env bash
# Print SQL that replaces public.members with the current GitHub org members.
# Needs a gh login with read:org from an org member (membership is private).
# Output contains member ids: write it under .local/, never commit it.
#
#   supabase/members.sh > .local/supabase-members.sql
set -euo pipefail

org="${1:-BNU-CCR}"
values=$(gh api --paginate "orgs/${org}/members?per_page=100" --jq '.[] | "(\(.id), '"'"'\(.login)'"'"')"' | paste -sd, -)
[ -n "$values" ] || { echo "no members returned for ${org}" >&2; exit 1; }

printf 'begin;\ndelete from public.members;\ninsert into public.members (github_id, github_login) values %s;\ncommit;\n' "$values"
