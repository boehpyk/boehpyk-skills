#!/usr/bin/env bash
# php-memory-audit: sweep a PHP codebase for memory-exhaustion candidates.
#
# Usage: scan.sh [project-root] [--all]
#   project-root  defaults to the current directory
#   --all         run both Doctrine and Eloquent sweeps regardless of detection
#
# Output is a candidate list, not a verdict. Every hit still has to be read:
# grep cannot tell a 20-row lookup from a 200,000-row one.

set -uo pipefail

ROOT="${1:-.}"
[ "${1:-}" = "--all" ] && ROOT="."
FORCE_ALL=false
for a in "$@"; do [ "$a" = "--all" ] && FORCE_ALL=true; done

if [ ! -d "$ROOT" ]; then
  echo "No such directory: $ROOT" >&2
  exit 1
fi

# Prefer ripgrep, fall back to grep.
if command -v rg >/dev/null 2>&1; then
  SEARCH() { rg --no-heading --line-number --color=never -g '*.php' -g '!vendor/**' -g '!node_modules/**' -g '!*/var/cache/**' -g '!*[Tt]ests/**' -g '!*/migrations/**' -g '!*/storage/framework/**' -g '!*/bootstrap/cache/**' -g '!*/public/build/**' "$@" "$ROOT" 2>/dev/null; }
  SEARCH_FILES() { rg --files-with-matches --color=never -g '*.php' -g '!vendor/**' -g '!node_modules/**' -g '!*[Tt]ests/**' -g '!*/migrations/**' -g '!*/storage/framework/**' -g '!*/bootstrap/cache/**' -g '!*/public/build/**' "$@" "$ROOT" 2>/dev/null; }
else
  SEARCH() { grep -rnE --include='*.php' --exclude-dir=vendor --exclude-dir=node_modules --exclude-dir=cache --exclude-dir=tests --exclude-dir=Tests --exclude-dir=migrations --exclude-dir=framework --exclude-dir=build "$@" "$ROOT" 2>/dev/null; }
  SEARCH_FILES() { grep -rlE --include='*.php' --exclude-dir=vendor --exclude-dir=node_modules --exclude-dir=tests --exclude-dir=Tests --exclude-dir=migrations --exclude-dir=framework --exclude-dir=build "$@" "$ROOT" 2>/dev/null; }
fi

export ROOT
export -f SEARCH SEARCH_FILES 2>/dev/null || true

CAP=25
section() {
  printf '\n### %s\n' "$1"
  printf '%s\n' "$2"
  shift 2
  local out
  out=$("$@")
  if [ -z "$out" ]; then
    echo "  (none)"
  else
    printf '%s\n' "$out" | head -n "$CAP" | sed 's/^/  /'
    local n; n=$(printf '%s\n' "$out" | wc -l | tr -d ' ')
    [ "$n" -gt "$CAP" ] && echo "  ... $((n - CAP)) more hits, narrow the path to see them"
  fi
}

STACK="unknown"
COMPOSER_FILES=$(find "$ROOT" -maxdepth 3 -name composer.json -not -path '*/vendor/*' 2>/dev/null)
if [ -n "$COMPOSER_FILES" ]; then
  HAS_DOCTRINE=false; HAS_LARAVEL=false
  while IFS= read -r cj; do
    grep -q 'doctrine/orm\|symfony/framework-bundle\|symfony/orm-pack' "$cj" && HAS_DOCTRINE=true
    grep -q 'laravel/framework\|illuminate/database' "$cj" && HAS_LARAVEL=true
  done <<< "$COMPOSER_FILES"
  $HAS_DOCTRINE && STACK="doctrine"
  $HAS_LARAVEL && { $HAS_DOCTRINE && STACK="both" || STACK="eloquent"; }
fi
# When detection fails, sweep both rather than guessing wrong and missing half the codebase.
[ "$STACK" = "unknown" ] && STACK="both"
$FORCE_ALL && STACK="both"

echo "=============================================="
echo " PHP memory audit sweep"
echo " root:  $ROOT"
echo " stack: $STACK"
echo "=============================================="

echo
echo "## 0. The budget (limits, workers, restart policy)"
echo
echo "### memory_limit / FPM pool"
{ grep -rn "memory_limit\|pm.max_children\|pm.max_requests" \
    --include='*.ini' --include='*.conf' --include='Dockerfile*' --include='*.yaml' --include='*.yml' \
    --exclude-dir=vendor --exclude-dir=node_modules "$ROOT" 2>/dev/null | head -n 15 | sed 's/^/  /'; } || true
echo
echo "### container restart policy / worker memory caps"
{ grep -rn "restart:\|--memory=\|--max-time\|--max-jobs\|healthcheck" \
    --include='docker-compose*.yml' --include='docker-compose*.yaml' --include='*.conf' \
    --exclude-dir=vendor "$ROOT" 2>/dev/null | head -n 15 | sed 's/^/  /'; } || true
echo "  ^ no restart policy and no worker --memory cap in that list means a crash stays down until a human notices."
echo
echo "### memory instrumentation already present?"
{ SEARCH -e 'memory_get_peak_usage|memory_get_usage' | head -n 10 | sed 's/^/  /'; } || true
echo "  ^ nothing here means peak memory is never logged: recommend a subscriber/middleware before anything else."

if [ "$STACK" = "doctrine" ] || [ "$STACK" = "both" ]; then
echo
echo "## 1. Doctrine / Symfony candidates"

section "Unbounded fetches" \
  "findAll() and getResult() with no limit hydrate whole tables into managed objects." \
  SEARCH -e '->findAll\(\)|->getResult\(\)|->findBy\(\[\]\)'

section "Full hydration where scalars would do" \
  "select('e') with no PARTIAL builds every column of every row. Check what the caller uses." \
  SEARCH -e "->select\('[a-z]{1,3}'\)|->select\(\"[a-z]{1,3}\"\)"

section "Loops that never clear the identity map" \
  "Files with a foreach but no clear(), detach() or toIterable(): entities accumulate for the whole run." \
  bash -c "comm -23 <(SEARCH_FILES -e 'foreach' | sort -u) <(SEARCH_FILES -e 'clear\(\)|detach\(|toIterable\(' | sort -u) 2>/dev/null | grep -iE 'command|job|consumer|worker|import|cron|listener|subscriber'" 

section "LIKE fed from user input" \
  "setParameter does NOT escape % and _. An anonymous ?letter=% can match every row." \
  SEARCH -e "like :|LIKE :|like '%|LIKE '%|'like'"

section "flush() inside a Doctrine post-event" \
  "flush() inside postPersist/postUpdate/postRemove re-enters the flush cycle and cascades under load." \
  SEARCH -e 'postPersist|postUpdate|postRemove|postFlush'

section "Work on every single request" \
  "getGlobals(), boot() and kernel subscribers run on every render. Uncached queries here multiply by all traffic." \
  SEARCH -e 'function getGlobals|onKernelRequest|onKernelController'

section "Whole files buffered into strings" \
  "file_get_contents into a variable holds the entire file in memory. Stream instead." \
  SEARCH -e 'file_get_contents\(|->getContent\(\)|base64_encode\(file'

section "Commands with no memory monitoring" \
  "Long-running commands should log peak memory so growth is visible before the crash." \
  bash -c "comm -23 <(SEARCH_FILES -e 'extends Command' | sort -u) <(SEARCH_FILES -e 'memory_get_usage' | sort -u) 2>/dev/null"
fi

if [ "$STACK" = "eloquent" ] || [ "$STACK" = "both" ]; then
echo
echo "## 2. Laravel / Eloquent candidates"

section "Whole-table loads" \
  "::all() and unbounded get() build a Collection of full models. Use chunkById/cursor/lazy or paginate." \
  SEARCH -e '::all\(\)|Model::all|->get\(\)'

section "Loops over a materialized collection" \
  "foreach over get() in a job or command holds every model until the loop ends." \
  bash -c "comm -23 <(SEARCH_FILES -e 'foreach' | sort -u) <(SEARCH_FILES -e 'chunk|chunkById|cursor\(|->lazy\(|paginate\(' | sort -u) 2>/dev/null | grep -iE 'Jobs|Console|Commands|Import|Export'"

section "N+1 candidates: no eager loading" \
  "Files that query and loop but never call with(). Each relation access inside the loop is a query plus pinned memory." \
  bash -c "comm -23 <(SEARCH_FILES -e '->get\(\)|::all\(\)' | sort -u) <(SEARCH_FILES -e '->with\(|::with\(|loadMissing' | sort -u) 2>/dev/null"

section "LIKE fed from user input" \
  "where('col','like', \$request->input(...)) with an unescaped % matches every row." \
  SEARCH -e "'like'|\"like\"|LIKE \?"

section "Whole files buffered into strings" \
  "Storage::put(\$path, file_get_contents(\$src)) OOMs on big files. Use fopen + writeStream." \
  SEARCH -e 'Storage::put\(|file_get_contents\(|->put\(.*file_get_contents'

section "Queue workers without memory bounds" \
  "queue:work should carry --memory and --max-jobs so a worker recycles before it dies." \
  bash -c "grep -rn 'queue:work\|queue:listen\|horizon' --include='*.yml' --include='*.yaml' --include='*.conf' --include='Dockerfile*' --include='*.sh' --exclude-dir=vendor '$ROOT' 2>/dev/null"
fi

cat <<'TAIL'

==============================================
Next step: read every hit above before reporting it. For each one ask
  1. how many rows can this return, and is the table unbounded?
  2. how many of each row's fields does the caller actually use?
  3. who triggers it, how often, and can a stranger influence the row count?
A hit that survives all three is a finding. The rest are noise, and reporting
noise is how audits get ignored.
==============================================
TAIL
