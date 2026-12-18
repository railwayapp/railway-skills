# Early Access

Early Access (formerly Priority Boarding) controls Railway previews on the signed-in user's personal account. Use hosted MCP with user OAuth or the user's personal CLI login. Skip project discovery, `railway status` and `railway link`. Never use a project token or pass project, workspace, environment or service IDs.

List first. Check membership and copy the requested feature's `flag` exactly. If the feature is missing, report that and point to [Account → Early Access](https://railway.com/account/early-access). Never guess a flag or join on the user's behalf to unlock one feature.

| Intent | Hosted MCP tool and arguments | CLI |
|---|---|---|
| Check access | `list-early-access-features` `{}` | `railway early-access --json` or `railway early-access list --json` |
| Join | `set-early-access-feature` `{"feature":"PRIORITY_BOARDING","enabled":true}` | `railway early-access join --json` |
| Leave | `set-early-access-feature` `{"feature":"PRIORITY_BOARDING","enabled":false}` | `railway early-access leave --json` |
| Enable one preview | `set-early-access-feature` `{"feature":"FLAG","enabled":true}` | `railway early-access enable FLAG --json` |
| Disable one preview | `set-early-access-feature` `{"feature":"FLAG","enabled":false}` | `railway early-access disable FLAG --json` |

Before joining, explain that eligible previews turn on automatically now and as Railway adds them. They may change or break. Join only on explicit request. Magic Config, Tracing and Agent Dashboard require separate opt-in.

Changing one preview leaves membership unchanged. Users can opt in without joining or opt out while staying enrolled. Opt-outs survive leaving and rejoining. Leaving removes inherited access; separate grants and rollouts can keep features enabled. List again after each change and report effective access.

For "enable tracing" or "disable tracing", ask whether the user means account access or tracing for a specific service and environment if the scope is unclear. Wait before changing either. `TRACING` only controls account access. For service configuration and instrumentation use [tracing.md](tracing.md).

For flags evaluated by the user's application, use [feature-flags.md](feature-flags.md) (`list-feature-flags`, `railway flag list`).

## Validated against

- Railway Early Access CLI command specification and hosted MCP schemas in railwayapp/monorepo#7667.
