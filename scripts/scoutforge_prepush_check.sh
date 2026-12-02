#!/bin/sh
# Pre-push safety scan for the ScoutForge branch: secrets, personal data, resumes, big or database files. Exit 1 on any finding.
BASE=${1:-649b559}
bad=0
files=$(git diff --name-only "$BASE"..HEAD)
echo "$files" | grep -iE '\.(pdf|docx?|db|sqlite|env|pem|key|p12)$|resume|(^|/)cv[._-]' && { echo "BLOCKED: sensitive/binary file names"; bad=1; }
for f in $files; do [ -f "$f" ] && [ "$(wc -c < "$f")" -gt 300000 ] && { echo "BLOCKED: large file $f"; bad=1; }; done
git diff "$BASE"..HEAD -- . ':!scripts/scoutforge_prepush_check.sh' | grep '^+' | grep -nE 'ghp_[A-Za-z0-9]{20}|github_pat_|sk-[A-Za-z0-9]{20}|AKIA[0-9A-Z]{16}|BEGIN (RSA|OPENSSH|PRIVATE)|Authorization: (Basic|Bearer) [A-Za-z0-9]{12}' && { echo "BLOCKED: secret pattern"; bad=1; }
# Personal identifiers: supply patterns via env, never commit them (e.g. PREPUSH_PERSONAL='name1|phone1').
[ -n "$PREPUSH_PERSONAL" ] && git diff "$BASE"..HEAD | grep '^+' | grep -iE "$PREPUSH_PERSONAL" && { echo "BLOCKED: personal identifiers"; bad=1; }
[ $bad = 0 ] && echo "prepush check: clean"
exit $bad
