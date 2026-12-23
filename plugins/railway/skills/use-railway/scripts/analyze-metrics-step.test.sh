#!/bin/bash
# Tests for --step metrics in the analyze-*.py scripts. Run:
# bash analyze-metrics-step.test.sh
#
# --metrics-hours must pick the history window when only metrics are collected.
# The scripts run from a temp copy next to a stub railway-api.sh, which records
# the query variables, so no request leaves the machine.

scripts_dir=$(cd "$(dirname "$0")" && pwd -P)
pass=0
fail=0

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

cp "$scripts_dir"/*.py "$work/"
cat > "$work/railway-api.sh" <<'STUB'
#!/bin/bash
printf '%s' "$2" > "$API_STUB_OUT"
echo '{"data":{"metrics":[]}}'
STUB
chmod +x "$work/railway-api.sh"

# Prints the whole hours between the recorded startDate and now.
requested_hours() {
  python3 -c 'import json, sys
from datetime import datetime, timezone
start = datetime.fromisoformat(json.load(open(sys.argv[1]))["startDate"])
print(round((datetime.now(timezone.utc) - start).total_seconds() / 3600))' "$1"
}

check() {
  local desc="$1" engine="$2" want="$3"
  shift 3
  rm -f "$work/variables.json"
  PYTHONDONTWRITEBYTECODE=1 API_STUB_OUT="$work/variables.json" \
    python3 "$work/analyze-$engine.py" --service svc --environment-id env \
    --service-id sid --step metrics "$@" > /dev/null 2>&1
  local got
  got=$(requested_hours "$work/variables.json" 2>/dev/null)
  if [[ "$got" == "$want" ]]; then
    pass=$((pass + 1))
    printf '  ok       %s: %s\n' "$engine" "$desc"
  else
    fail=$((fail + 1))
    printf '  FAILED   %s: %s (want %s hours, got %s)\n' "$engine" "$desc" "$want" "${got:-none}"
  fi
}

echo "analyze-*.py --step metrics:"
for engine in postgres mysql redis mongo; do
  check 'uses --metrics-hours'          "$engine" 1 --metrics-hours 1
  check 'defaults to 168 hours'         "$engine" 168
  check 'caps --metrics-hours at 168'   "$engine" 168 --metrics-hours 500
done

echo
echo "$pass passed, $fail failed"
[[ "$fail" -eq 0 ]]
