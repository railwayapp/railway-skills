#!/bin/bash
# Tests for railway-api.sh. Run: bash railway-api.test.sh
#
# The helper must keep the Railway token out of curl's argv (readable by any
# local user through /proc/<pid>/cmdline) and must pass it with -H @FILE rather
# than --config, which plugin directory checks reject. A stub curl on PATH
# records what the helper hands it, so no request leaves the machine.

scripts_dir=$(cd "$(dirname "$0")" && pwd -P)
helper="$scripts_dir/railway-api.sh"
pass=0
fail=0

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
token="test-token-$$-not-a-secret"

mkdir -p "$work/home/.railway" "$work/bin"
jq -n --arg t "$token" '{user: {token: $t}}' > "$work/home/.railway/config.json"

# The stub writes each argument on its own line, then the contents of every
# -H @FILE it was given (read now, while the pipe is still open), then stdin.
cat > "$work/bin/curl" <<'STUB'
#!/bin/bash
out="$CURL_STUB_OUT"
: > "$out.args"
: > "$out.headerfiles"
prev=""
for arg in "$@"; do
  printf '%s\n' "$arg" >> "$out.args"
  if [[ "$prev" == "-H" && "$arg" == @* ]]; then
    cat "${arg#@}" >> "$out.headerfiles"
  fi
  prev="$arg"
done
cat > "$out.stdin"
echo '{"data":{}}'
STUB
chmod +x "$work/bin/curl"

check() {
  local desc="$1"
  shift
  if "$@"; then
    pass=$((pass + 1))
    printf '  ok       %s\n' "$desc"
  else
    fail=$((fail + 1))
    printf '  FAILED   %s\n' "$desc"
  fi
}

out="$work/curl"
HOME="$work/home" PATH="$work/bin:$PATH" CURL_STUB_OUT="$out" \
  bash "$helper" 'query { me { id } }' '{"a": 1}' > "$work/stdout"

echo "railway-api.sh:"
check 'prints the response'                 grep -qF '{"data":{}}' "$work/stdout"
check 'token is not in argv'                bash -c '! grep -qF "$1" "$2"' _ "$token" "$out.args"
check 'no --config or -K argument'          bash -c '! grep -qxE -- "--config|-K" "$1"' _ "$out.args"
check 'bearer header comes from -H @FILE'   grep -qxF "Authorization: Bearer $token" "$out.headerfiles"
check 'query and variables go on stdin'     bash -c 'jq -e ".query == \"query { me { id } }\" and .variables.a == 1" "$1" >/dev/null' _ "$out.stdin"

echo
echo "$pass passed, $fail failed"
[[ "$fail" -eq 0 ]]
