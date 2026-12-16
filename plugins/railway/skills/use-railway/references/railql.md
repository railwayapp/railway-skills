# RailQL

Query an environment's metrics, runtime and build logs, HTTP requests, DNS queries, network flows, spans and traces with one language. RailQL is read through the Railway MCP server: `railql-schema` lists what an environment has, `railql-validate` checks a query, and `railql-query` runs it. Two more tools put queries on the Observability dashboard.

## When to use it

**Check the tool list.** If the Railway MCP server lists `railql-query`, use RailQL for every read of logs, build logs, HTTP, DNS, flows, metrics, spans and traces. If it doesn't, the account can't use RailQL yet: follow [operate.md](operate.md) and [tracing.md](tracing.md) as written. Decide by the tool list, not by anything the user says about feature flags, because some agents are given RailQL without one.

Accounts that have RailQL are not served `get-logs`, `get-service-metrics`, `http-requests`, `http-error-rate`, `http-response-time`, `list-traces` or `get-trace`. A call to one of them, from a cached tool list or an older instruction, is refused with "RailQL replaces …" and the query to run instead. Run that query with `railql-query`; don't retry the old tool.

The `railway` CLI has no RailQL. `railway logs`, `railway metrics` and `railway trace` keep their own filter syntax (see [operate.md](operate.md)); don't pass RailQL to them.

**Access.** `railql-query` needs the Member role in the project for every query, because a query can read log lines and those can carry secrets. `railql-schema` and `railql-validate` need Viewer. A permission error is not an empty result: report it and check the user's project access instead of rewriting the query.

## The tools

Every tool takes `projectId` and an optional `environmentId`. Without `environmentId` the tools use `production`, or the project's oldest environment if there is none, so pass it whenever the user is looking at another environment.

| Tool | Use for |
|---|---|
| `railql-schema` | What an environment's queries can read: each metric with its kind, unit and labels, and each event source with its labels, numeric fields, count unit, what `@path` reads and `retentionDays`. Call it once per environment before writing queries; the set differs between environments. |
| `railql-validate` | Check a query without running it: whether it compiles, what it returns (an event stream of a source, a series with its kind, unit and labels, or a number), its canonical form, and every error or warning with its position and, where there is one, `fix.query`, a rewrite of the whole query. Unknown service names are reported. |
| `railql-query` | Run a query and return its event stream, series or number. |
| `get-observability-dashboard` | Read the environment's Observability dashboard and its `revision`. See [Dashboard panels](#dashboard-panels). |
| `update-observability-dashboard` | Write the whole dashboard back with RailQL blocks added, moved, changed or removed. |

`railql-query` parameters:

| Parameter | Applies to | Meaning |
|---|---|---|
| `query` | all | The RailQL expression |
| `startDate`, `endDate` | all | ISO 8601 with a timezone. The range defaults to the hour before now. A start older than the source keeps is moved up with `W_RANGE_CLAMPED` |
| `stepSeconds` | series | The step between points. Defaults to about 300 points over the range. `0` is one step spanning the range: one value per series, which is what you want to rank services or answer "how many in total" |
| `limit` | event streams | Events per page, default 100, at most 500 |
| `cursor`, `direction` | event streams | Pass a previous result's `olderCursor` (with `direction: older`, the default) to page back, or its `newerCursor` (with `direction: newer`) to read what came after it. Keep the same `query` and the same `startDate` as that call, and leave `endDate` out to follow new events |
| `columns` | event streams | The columns to return. The default is every column except the JSON ones. Name `attributes` (the fields of a JSON log line, on `logs` and `build_logs`), or `span_attributes`, `resource_attributes` and `events` (on `spans`) to get them |

`railql-query` calls this result `rows`: `resultType` is `rows`, the event-stream parameters are described as "Rows only", and its dashboard visualization is `rows`. It is the same thing as an event stream.

## Workflow

1. Resolve `projectId` and `environmentId` from the URL the user gave, or from `railway status --json`.
2. Call `railql-schema` for that environment. Use its names; don't guess labels.
3. Write the query. When it's new or unusual, call `railql-validate` first. If it returns diagnostics with a `fix`, apply `fix.query` and validate again rather than editing by hand.
4. Call `railql-query` with `startDate` and `endDate` around the time the user cares about. A narrow range is faster and keeps an incident from being averaged away.
5. Read the result: an event stream is newest first; a series comes with its `kind`, `unit` and labels, and ids come with display names.

## How a query reads

```railql
http{service=api http_status>=500} rollup count by path over 5min | rate
```

A query starts with a **source** and a **filter** in braces. An event source on its own returns an **event stream**: the matching events, newest first. A **rollup** turns events into **series**, one value per step, optionally grouped `by` labels and computed `over` a window. **Stages** after `|` transform series from left to right. A metric is always series. A plain number (`8 GiB`) is a number.

The query never mentions time. The range comes from `startDate`/`endDate` and the step from `stepSeconds`, so the same text works on an hour or a month, and the same query works in the explorer, a dashboard panel and a tool call.

Every series has a **kind**, and the checker uses it to refuse the aggregations that produce plausible but wrong charts:

| Kind | Examples | Add across replicas | Add across time | Default rollup |
|---|---|---|---|---|
| Counter | `railway.cpu.time`, `railway.network.tx`, `rollup count` | yes | yes | `sum` |
| UpDownCounter | `railway.memory.usage`, `railway.volume.usage`, any `rate` | yes | no | `avg` |
| Gauge | `railway.cpu.limit`, `railway.memory.limit`, ratios, percentiles | no | no | `last` |
| Histogram | `rollup histogram(F)`, OpenTelemetry histograms | merge | merge | `merge` |

So: `sum` a Counter or UpDownCounter but take `max` of a Gauge; `rate` only a Counter; keep durations as Histograms until the end and extract a percentile last.

## Sources

| Source | Holds | Count unit |
|---|---|---|
| `metric <name>` | A metric, e.g. `metric railway.memory.usage` | |
| `logs` | Runtime logs of every replica | `{logs}` |
| `build_logs` | Build logs of every deployment | `{logs}` |
| `http` | HTTP requests served through Railway's edge | `{requests}` |
| `dns` | DNS queries made by replicas | `{queries}` |
| `flows` | Network flows observed on replicas | `{flows}` |
| `spans` | Spans services export with [tracing](tracing.md) | `{spans}` |
| `traces` | One event per trace, built from its spans | `{traces}` |

Built-in metrics are below. An environment can have more; `railql-schema` lists every metric it has with its kind, unit and labels.

| Metric | Kind | Unit |
|---|---|---|
| `railway.cpu.time` | Counter | s (its `rate` is cores in use) |
| `railway.cpu.limit` | Gauge | cores |
| `railway.memory.usage` | UpDownCounter | bytes |
| `railway.memory.limit` | Gauge | bytes |
| `railway.memory.byte_seconds` | Counter | byte-seconds, as billed |
| `railway.network.tx`, `railway.network.rx` | Counter | bytes, public network |
| `railway.network.private.tx`, `railway.network.private.rx` | Counter | bytes, private network |
| `railway.volume.usage`, `railway.volume.backup` | UpDownCounter | bytes |
| `railway.volume.size` | Gauge | bytes |
| `railway.dropped_logs`, `railway.dropped_spans` | Counter | log lines and spans Railway dropped; see [Dropped data](#dropped-data) |

Take each event source's labels and fields from `railql-schema` rather than from memory. A few that come up constantly: `service`, `deployment`, `replica` on most sources; `level` (`debug`, `info`, `warn`, `error`) on `logs`; `method`, `path`, `http_status`, `http_status_class`, `request_id` and the field `total_duration` (ms) on `http`; `name`, `kind`, `status`, `trace_id`, `span_id` and the field `duration` (ms) on `spans`.

**`traces`** has one event per trace. Its filter is a `spans` filter: a trace is included when any of its spans matches, so `traces{service=api status=error}` is every trace with a failed span in `api`. Its own names, `trace_id`, `root_service`, `root_name`, `root_component`, `root_host`, `root_path`, `status`, `duration`, `span_count` and `error_count`, are what its events carry and what `by` and rollup functions take. They can't be used in its filter: `traces{root_service=api}` is `E_UNKNOWN_LABEL`, so filter with `service=api` instead.

**Retention.** Metrics are kept 90 days. `logs`, `build_logs`, `http`, `spans` and `traces` follow the workspace plan's log retention, and `dns` and `flows` the same up to 7 days; `retentionDays` in `railql-schema` has the numbers. A query over several sources uses the shortest. A range that starts too early is shortened with `W_RANGE_CLAMPED`; one that ends before the oldest data fails with `E_RANGE_BEFORE_RETENTION`.

## Filters

A filter is a list of terms, each a name, an operator and a value: `{service=api http_status>=500}`. Terms side by side must all hold (`AND` is optional). `OR` takes either. A leading `-` negates a term or a parenthesised group. Mixing `AND` and `OR` at one level needs parentheses, because RailQL refuses to guess the precedence:

```railql
logs{level=error (service=api OR service=worker) -"health check"}
```

| Operator | Meaning |
|---|---|
| `=`, `!=` | Equal or not, with `*` as a wildcard: `service=api-*`, `host=*.example.com` |
| `=~`, `!~` | The same, ignoring case |
| `:` | Contains the text, `*` included literally: `path:/api/` |
| `:~` | Contains the text, ignoring case: `name:~checkout` |
| `>`, `>=`, `<`, `<=` | Compare numbers, which may carry a unit: `total_duration>2s`, `tx_bytes>1MiB` |
| `=*`, `!=*` | The value is present, or absent |

There is no `!:`: write `-path:/health`. Use `=~` when the case of a value may differ. Quote a value with spaces or punctuation: `service="Frontend Redis"`. `service` takes a name or an id.

**Message search.** On `logs` and `build_logs`, a quoted string on its own searches the message, ignoring case: `logs{service=api "connection refused"}`. Always add a term such as `service=api`; a search on its own reads every line in the range. Other sources have no message; for span names use `name:~"checkout"`.

**Your own data.** `@path` reads data your app wrote: the keys of a JSON log line, or a span's attributes (falling back to its resource attributes). Use `.` for nesting and `[n]` for array elements:

```railql
logs{service=api @user.plan=pro @duration_ms>500}
spans{service=api kind=server @http.route="/users/:id"}
```

`level` is the level Railway normalized; `@level` is the raw `level` key of a JSON line. `http`, `dns` and `flows` have no custom data.

**Scope terms on `http`.** `service`, `deployment` and `replica` on `http` choose which replicas to read, so they must be top-level terms, not inside an `OR` or a negated group (`E_FILTER_NESTED_SCOPE`).

**Coming from the Logs search box or the old tools.** Their `@field:value` syntax is not RailQL, and the same text can mean something else. In RailQL `:` is a substring match, so `@level:error` is accepted but searches the raw `level` key for the text `error`; the normalized level is `level=error`.

| Log search, `get-logs`, `list-traces` | RailQL |
|---|---|
| `@level:error` | `level=error` |
| `@user_id:42` | `@user_id=42` |
| `timeout` | `"timeout"` |
| `-@service:worker` | `service!=worker` |
| `@httpStatus:>=500` | `http_status>=500` |
| `@totalDuration:500..2000` | `total_duration>=500 total_duration<=2000` |
| `@status:error` (traces) | `status=error` |
| `@duration:>1000` (traces) | `duration>1s` |

## Rollups

**Event rollups** turn an event stream into series. Each needs a function; `by` is optional and groups the result:

| Function | Value per step | Kind |
|---|---|---|
| `count` | Number of events, in the source's count unit | Counter |
| `sum(F)` | Sum of a field | Counter |
| `avg(F)`, `min(F)`, `max(F)`, `first(F)`, `last(F)` | That statistic of a field | Gauge |
| `count_distinct(F)` | Distinct values of a field or label | Gauge |
| `histogram(F)` | The distribution of a field | Histogram |

```railql
http{service=api} rollup count by http_status_class | rate
spans{service=api kind=server} rollup histogram(duration) by name | p99
logs{level=error @error.code=*} rollup count by @error.code | rate
```

`F` can be `@path`, read as a number (events where it isn't one are skipped); in `by` and `count_distinct` it's read as text and the label keeps its `@`. A rollup groups `by` only. To drop labels later, use a stage: `rollup count by service, replica | sum without replica` (`without` on a rollup is `E_WITHOUT_ON_ROLLUP`).

**Series rollups** combine a metric's samples within each step. The default follows the kind, so write one only to change it, e.g. `rollup max` to see a peak that the average hides:

```railql
metric railway.memory.usage{service=api} rollup max
```

**Windows.** `over D` on the rollup computes each point over the trailing window instead of the step, so the line looks the same at any zoom. A `rate` after a window divides by the window. Durations are `ms`, `s`, `min`, `h` or `d` with no space: `over 5min`, `rate per 1h`. Minutes are `min`; `5m` is an error (`m` is the metre). `over` goes on the rollup, never after a stage, and `count_distinct` takes no window.

```railql
metric railway.cpu.time{service=api} rollup sum over 5min | sum | rate
spans{service=api kind=server} rollup histogram(duration) over 5min | p99
```

## Stages and arithmetic

| Stage | Does |
|---|---|
| `sum`, `avg`, `min`, `max` `[by L,…]` or `[without L,…]` | Combine series that share the listed labels; no grouping means one series. Only the listed labels survive, so `sum by replica, service` if you still need `service` |
| `merge [by …]` | Combine Histograms |
| `p50` … `p99`, `quantile(q)`, `count`, `avg` | Extract a number from a Histogram |
| `count_series [by …]` | How many series have data, e.g. running replicas |
| `rate`, `rate per D` | A Counter per second, or per `D` |
| `cumsum` | A Counter's running total from the start of the range |
| `to UNIT` | Convert the unit: `to GiB`, `to %`, `to min` |
| `+ - * /` a number | Arithmetic that keeps the unit; use `to` for conversions |

Arithmetic between queries needs each operand in parentheses. Series pair up by their shared labels: one side's labels must be a subset of the other's (`service` with `service`, or `service, replica` with `service`, or anything with a single unlabeled series). Labels that don't nest, such as `service` against `deployment`, are `E_LABELS_INCOMPATIBLE`. Units are checked; division gives a Gauge.

```railql
((metric railway.memory.usage{service=api}) / (metric railway.memory.limit{service=api})) | to %
((http{service=api http_status>=500} rollup count) / (http{service=api} rollup count)) | to %
```

The memory query divides each replica's usage by its own limit; summing usage across replicas first and dividing by one replica's limit would overstate it.

## Replace the old tools

| Old tool | RailQL |
|---|---|
| `get-logs` deploy logs of a service | `logs{service=api}`; add `deployment=<id>` for one deployment |
| `get-logs` build logs | `build_logs{deployment=<id>}` |
| `get-logs` http / network-flow / dns | `http{service=api}`, `flows{service=api}`, `dns{service=api}` |
| `get-service-metrics` CPU | `metric railway.cpu.time{service=api} \| sum \| rate` (cores) |
| `get-service-metrics` memory | `metric railway.memory.usage{service=api} \| sum` |
| `get-service-metrics` limits | `metric railway.cpu.limit{service=api} \| max`, `metric railway.memory.limit{service=api} \| max` |
| `get-service-metrics` network | `metric railway.network.tx{service=api} \| sum \| rate` (and `.rx`) |
| `get-service-metrics` disk | `metric railway.volume.usage{service=api} \| sum` |
| `http-requests` | `http{service=api} rollup count by http_status_class` |
| `http-error-rate` | `((http{service=api http_status>=500} rollup count) / (http{service=api} rollup count)) \| to %` |
| `http-response-time` | `http{service=api} rollup histogram(total_duration) \| p95` |
| `list-traces` | `traces{service=api}`, e.g. `traces{service=api status=error}` |
| `get-trace` | `spans{trace_id=<trace-id>}` |

`get-trace` returned a tree; `spans{trace_id=…}` returns the spans as an event stream with `span_id` and `parent_span_id`, so build the tree from those. Add `columns` with `span_attributes` (and `events` for exceptions) when you need the detail. A trace older than an hour needs a `startDate`/`endDate` around it. The refusal from `list-traces` suggests `spans{… kind=server}`; that works too, but `traces{…}` gives one event per trace with its duration and error count.

## Investigate

**An error spike.** Locate it, split it, then read the events:

```railql
http{service=api http_status>=500} rollup count | rate
http{service=api http_status>=500} rollup count by path | rate
http{service=api http_status>=500 path=/checkout}
logs{service=api level=error}
traces{service=api status=error}
```

Narrow `startDate`/`endDate` to the spike before reading the event streams, and take the `trace_id` from a failing trace to `spans{trace_id=<trace-id>}`.

**A slow endpoint.** Find which, then look at one slow request:

```railql
http{service=api} rollup histogram(total_duration) by path | p99
spans{service=api kind=server} rollup histogram(duration) by name | p99
traces{service=api} rollup histogram(duration) | p99
spans{service=api kind=server duration>2s}
```

The last one lists slow server spans with their `trace_id`; read that trace's spans to see which child took the time.

**Memory and OOM kills.** The default average hides short peaks on long ranges, so ask for the maximum, and compare deployments during a rollout:

```railql
metric railway.memory.usage{service=api} rollup max
metric railway.memory.usage{service=api} | sum by deployment
```

**One request.** The `request_id` from a response or an HTTP log line finds it directly: `http{service=api request_id=<request-id>}`.

**Following logs.** Run `logs{service=api}` without `endDate`, then call again with the result's `newerCursor`, `direction: newer` and the same `startDate` to read only what arrived since. This is polling, not the explorer's live updates: those are a separate subscription capped at five event streams per user (GraphQL error `RAILQL_TAIL_LIMIT`), and cursor calls don't count against it. If a user says the explorer stopped following with a limit message, they need to close another explorer tab; see [Follow new events](https://docs.railway.com/observability/railql/explorer-and-dashboards#follow-new-events).

**Totals and rankings.** Use `stepSeconds: 0` for one value per series over the whole range, e.g. `metric railway.network.tx | sum by service` for egress per service this range, or `logs{level=error} rollup count by service` for the noisiest service.

**Missing logs or spans.** Before blaming the app, check whether Railway dropped them: `metric railway.dropped_logs{service=api} | sum by reason`, and the same with `railway.dropped_spans`. See [Dropped data](#dropped-data).

## Dropped data

Railway counts the log lines and spans it drops at ingest, per environment, so a gap has an explanation:

- `railway.dropped_logs`: runtime log lines a service wrote that Railway dropped.
- `railway.dropped_spans`: spans a service exported that Railway dropped or rejected.

Both are Counters with exact counts. Each point carries `service`, `deployment` and `replica` like the other built-in metrics, plus `reason`. Log lines dropped by the per-deployment rate limit have no `replica`. The counts are written once a minute, so the last minute of a range can read low, and they are kept 90 days like other metrics.

| `reason` | On | Means | Do |
|---|---|---|---|
| `rate_limited` | both | The replica sent more than its limit allows; for spans that's 1,000 per 10 seconds, and the SDK gets a partial success | Spans: disable noisy instrumentations or sample in the SDK ([Sampling](tracing.md#sampling)). Logs: log less, e.g. no debug output in production and a summary instead of a line per item in a loop |
| `too_old` | spans | The span ended more than 10 minutes before it reached Railway | Look for an exporter that holds spans back: a long batch delay, or retries after an outage |
| `blocked` | spans | Railway has turned off span ingest for the project | Contact Railway support; nothing in the app changes it |

Group `by reason` rather than filtering on a value you haven't seen, since the set of reasons can grow.

```railql
metric railway.dropped_logs | sum by service, reason
metric railway.dropped_spans{service=api} | sum by reason | rate per 1min
```

Run the first with `stepSeconds: 0` for a total per service over the range. No data means nothing countable was dropped.

**`W_DATA_DROPPED`.** A query over logs or spans that Railway dropped some of in the range comes back with this warning: its counts, rates and percentiles read low. Say so when reporting the numbers, and query `railway.dropped_logs` or `railway.dropped_spans` for how much and why.

**What isn't counted.** The counters only see data that reached Railway and belongs to an environment, so a zero doesn't prove nothing was lost:

- **Data without an environment.** An export without Railway's project and environment attributes can't be attributed, so its drops are counted nowhere the user can see.
- **Drops before Railway.** Spans an SDK's queue discards before export, or exports that never reach Railway. The SDK's own logs show those.
- **Sampling.** Spans an SDK sampler leaves out, requests the edge doesn't trace and requests with a cleared `traceparent` flag were never recorded, so they aren't drops.
- **Truncation.** Values Railway shortens, such as long attributes or log lines, are kept, so they aren't counted.
- **Railway's own failures.** Data lost inside Railway after it arrived, or turned away while Railway has ingest switched off during an incident, isn't a limit the service hit; check [status.railway.com](https://status.railway.com).

## Dashboard panels

A RailQL query can be a block on the environment's Observability dashboard. The tools edit the whole dashboard at once, so:

1. Call `get-observability-dashboard`. It returns every block (id, name, position and size, and for RailQL blocks the query and visualization) and the dashboard's `revision`.
2. Validate each new or changed query with `railql-validate`. Its result type decides which visualizations fit: `line`, `stackedLine`, `bar`, `stackedBar`, `number` for series; `heatmap`, `histogram` for a Histogram; `rows` for an event stream; `waterfall` for `spans{trace_id=…}`.
3. Call `update-observability-dashboard` with that `revision` and every block that should remain: existing blocks by `id` with their `x`, `y`, `w`, `h` and only the fields to change, new blocks with `name`, `query`, optional `visualization` and `description`, and a position. **A block left out is deleted with its monitors**, and the tool asks the user to approve it in their MCP client; if they don't, or the client can't show the prompt, nothing changes and the user has to delete the block from the dashboard themselves. Nothing changes either unless all of it is valid: the error lists each bad block with the checker's message and rewrite. If someone edited the dashboard after you read it, the call is refused; read it again and reapply your change.
4. Place blocks on the 12-column grid. A block is 3 to 12 columns wide and 2 to 12 rows tall, and blocks may not overlap. Typical sizes: a number 3×2, a graph 6×3, an event stream or trace waterfall 12×4.

Names must be unique on the dashboard. Older block types (service metrics, logs, HTTP and the like) can be moved, resized, renamed or removed, but not changed. Monitors (`create-monitor`) attach to those older metric blocks, not to RailQL blocks. In the dashboard, **Add block → RailQL query** does the same by hand.

## Errors

Each diagnostic has a `code`, a message, the position in the query and often `fix.query`. Act by group:

- **Rewrite the query.** The checker codes: `E_SUM_OF_GAUGE` (use `max`), `E_RATE_ON_NON_COUNTER` and `E_CUMSUM_ON_NON_COUNTER`, `E_ROLLUP_ON_COUNTER` / `E_ROLLUP_ON_LEVEL` / `E_ROLLUP_ON_HISTOGRAM`, `E_STAGE_TYPE`, `E_EXTRACT_GROUPED`, `E_MERGE_ON_SCALAR`, `E_WITHOUT_ON_ROLLUP`, `E_WINDOW_ON_STAGE`, `E_REGROUP_NOT_SUBSET` (an earlier stage dropped the label), `E_LABELS_INCOMPATIBLE`, `E_UNIT_MISMATCH` / `E_UNIT_NOT_CONVERTIBLE`, `E_PAREN_PIPELINE`, `E_ROWS_IN_ARITH`, `E_HIST_IN_ARITH`, `E_FIELD_REQUIRED`, and the name and syntax errors `E_SYNTAX`, `E_FILTER_SYNTAX`, `E_FILTER_AMBIGUOUS`, `E_FILTER_OPERATOR`, `E_FILTER_NESTED_SCOPE`, `E_FREETEXT_IN_FILTER`, `E_UNKNOWN_SOURCE`, `E_UNKNOWN_METRIC`, `E_UNKNOWN_LABEL`, `E_UNKNOWN_FIELD`, `E_LABEL_NOT_ON_METRIC`, `E_UNKNOWN_VALUE` (the message lists the allowed values), `E_UNKNOWN_UNIT`. Apply `fix.query` when there is one, then validate again. An `E_UNKNOWN_LABEL` fix that adds `@` is right only when the name really is a key of your own data.
- **Make it smaller.** `E_SERIES_LIMIT` (a source would return too many series; the message names the labels responsible, so group by fewer of them or filter further), `E_TOO_MANY_SOURCES`, `E_QUERY_TOO_LONG`, `E_QUERY_TOO_LARGE` and `E_QUERY_TIMEOUT` (narrow the filter or the range).
- **Change the range.** `E_RANGE_BEFORE_RETENTION` (the range ends before the oldest data) and `W_RANGE_CLAMPED` (the result covers less than asked; say so when reporting).
- **Wait and retry.** `E_OVERLOADED`, `E_RATE_LIMITED` and "Observability queries are busy right now": try again shortly, once or twice, without changing the query.

Warnings don't stop a query but usually mean it's wrong or slow: `W_AGGREGATE_OF_EXTRACTION` (an average of percentiles; `| merge | p99` instead), `W_LITERAL_WILDCARD` (a `*` in a `:` value; use `=` for a wildcard), `W_SCALAR_LOOKS_LIKE_CONVERSION` (use `to`), `W_EXPENSIVE_FILTER` (`@*`), `W_WINDOW_CLAMPED`, `W_MIXED_ADDITIVITY`, and `W_DATA_DROPPED` (Railway dropped some of the data in the range; see [Dropped data](#dropped-data)).

Limits such as series per source, sources per query and query length are defaults that can change; the error says which one was hit, and [Errors and limits](https://docs.railway.com/observability/railql/errors-and-limits#limits) has the current values.

## Validated against

- Docs: [RailQL](https://docs.railway.com/observability/railql), [How RailQL works](https://docs.railway.com/observability/railql/how-it-works), [Language reference](https://docs.railway.com/observability/railql/language-reference), [Data sources](https://docs.railway.com/observability/railql/data-sources), [Cookbook](https://docs.railway.com/observability/railql/cookbook), [Explorer and dashboards](https://docs.railway.com/observability/railql/explorer-and-dashboards), [Errors and limits](https://docs.railway.com/observability/railql/errors-and-limits)
- Railway MCP (`https://mcp.railway.com`) tool descriptions and schemas: `railql-query`, `railql-schema`, `railql-validate`, `get-observability-dashboard`, `update-observability-dashboard`, and the refusals of the tools RailQL replaces
- Every query in this file checked with `railql-validate` against a production environment; event-stream paging, `columns` and `stepSeconds: 0` checked with `railql-query`. The `railway.dropped_logs` and `railway.dropped_spans` queries and `W_DATA_DROPPED` were written from the ingest changes that record the counts (their reasons and limits included), before the metrics were live, so validate them before relying on the exact output
