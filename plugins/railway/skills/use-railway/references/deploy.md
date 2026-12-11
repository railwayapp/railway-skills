# Deploy

Ship code, manage releases, and configure builds.

## Deploy code

### Standard deploy

```bash
railway up --detach -m "<release summary>"
```

`--detach` (alias `--no-wait`) returns after upload without waiting for the deployment. An existing-project `up` also returns after upload when stdout is not a TTY and neither `--ci`, `--json`, nor CI environment mode is active. Do not assume omitting `--detach` makes an agent invocation wait. Include `-m` with a release summary for auditability.

### Verify before reporting — `--detach` only means QUEUED

A detached `up` confirms upload, not a successful deployment. Capture the deployment ID from the upload (`--detach --json` includes `deploymentId` for an authenticated deployment). Poll for that deployment's terminal state; do not mistake a concurrent newer deployment for the one just submitted:

```bash
railway deployment list --service <service> --environment <environment> --json    # newest first; check .status
railway deployment list --project <project> --environment <environment> --service <service> --json
```

Poll with the same project, environment, and service scope used for `railway up`. If the deploy used URL-derived IDs or `--project`, do not rely on the directory's linked context.

- `QUEUED` / `INITIALIZING` / `WAITING` / `BUILDING` / `DEPLOYING` → still in progress. Keep polling (every 10-15s); tell the user "build in progress" if you report interim status.
- `NEEDS_APPROVAL` → waiting for manual approval. Report that approval is required; do not keep polling as if the deployment is still building.
- `SUCCESS` → now it's deployed; report it.
- `FAILED` / `CRASHED` → do not report success. Pull scoped logs (`railway logs --service <service> --json --lines 100`) and triage per [operate.md](operate.md).
- `SLEEPING` / `SKIPPED` / `REMOVED` / `REMOVING` / unknown → do not report success. Report the exact state and inspect status/logs to decide the next action.

Observe `SUCCESS` for the submitted deployment before claiming success. Exit 0 can mean upload returned early or watch patterns skipped the build. A timeout, ended stream, or transport error without a deployment verdict leaves the outcome unknown; poll the existing deployment before deciding whether a retry is necessary.

### Watch the build

```bash
railway up --ci -m "<release summary>"
```

`--ci` streams build logs and waits for the deployment verdict; `--json` also enables CI behavior for authenticated deployments. On CLI 5.41+, failed build-log/status WebSocket connections fall back to HTTP status polling in CI mode. A log transport warning alone does not mean the deployment failed; let the verdict arrive or query its ID. Use a bounded process timeout because polling may outlive missing deployments or nonterminal states. `--ci` can exit 0 when no changed files match watch patterns, so report a skipped deployment accurately.

### Targeted deploy

When multiple services exist, target explicitly:

```bash
railway up --service <service> --environment <environment> --detach -m "<summary>"
```

### Deploy to an unlinked project

For CI or cross-project deploys where the directory isn't linked:

```bash
railway up --project <project-id> --environment <environment> --detach -m "<summary>"
```

`--project` requires `--environment`. Railway needs both to resolve context.

### Path deploys

Deploy a subdirectory without changing the shell's working directory:

```bash
railway up ./apps/api --path-as-root --service api --environment production --detach -m "<summary>"
```

Use `--path-as-root` when the path argument should be archived as the root of the deploy instead of preserving the parent directory prefix.

## Websites

Railway Websites host static sites, single-page apps (SPAs), and dynamic frontends directly on Railway's global CDN (28 edge locations), in the same project as your APIs, databases, and workers.

### Static vs. dynamic mode (auto-detected)

On every deploy, Railpack inspects the build output to pick the runtime mode automatically:

- **Static websites** (no start command — e.g. Vite, Astro static, Next.js `output: 'export'`, React Router, Angular, Expo Web, plain HTML, or Hugo via output directory): served directly from Railway CDN with **zero running containers**, **free unmetered static bandwidth and requests** on all plans (including Free), automatic Brotli/gzip compression, immutable content-hashed asset caching, automatic HTTPS (`*.up.railway.app` + 1 custom domain even on Free), built-in DDoS mitigation, and zero-purge atomic deploys with instant rollbacks.
- **Dynamic websites** (builds with a start command — e.g. Next.js SSR, Astro SSR, Nuxt, Remix, SvelteKit, TanStack Start, or a custom server): run on warm containers behind Railway CDN, caching static assets by default, honoring `Cache-Control` headers for HTML/API responses, auto-purging cached HTML on deploy, and billing only on container resource usage.

Detection re-runs on every push: adding server-rendered routes switches the Website from static to dynamic automatically, and removing them switches it back to static on the next deploy.

### Deploy a Website

```bash
railway up --website --detach -m "<release summary>"
railway up --website --service web --detach -m "<release summary>"
```

`railway up --website` (CLI 5.79+) resolves the target service from `--service`, then the linked service, then a service named after the directory, and creates a Website service (`kind: WEBSITE`) automatically when none exists. If the matched service already exists as an ordinary service, the command refuses rather than overwriting it — convert that service to a Website first (in dashboard Settings or via `serviceKindUpdate`; see [setup.md](setup.md#create-or-convert-a-website)) or pass `--service <new-name>`. As with any `railway up --detach`, poll `railway deployment list --json` for `SUCCESS` before reporting success.

For automatic deploys on push and PR preview environments, connect a GitHub repository via **Website** on `railway.com/new` (or **Create → Website** on the project canvas). Existing public Railpack static services can also be converted one-way in their **Deployments** tab (**Switch to Website**) or via GraphQL `serviceKindUpdate`.

### Configure Website settings

Override auto-detection or SPA fallback via Website **Settings** in the dashboard or a JSON config patch (`railway environment edit --json`; applies on the next deploy):

```bash
# Force static mode with a custom output directory and SPA fallback file
railway environment edit --json <<'JSON'
{"services":{"<service-id>":{"website":{"static":"public","fallback":"index.html"}}}}
JSON

# Force server (dynamic) mode behind Railway CDN
railway environment edit --json <<'JSON'
{"services":{"<service-id>":{"website":{"static":false}}}}
JSON
```

- `website.static`: relative output directory (for example, `dist`, `build`, `out`, `public`, `_site`) for static mode, `false` to run a server, or `null`/unset for Railpack auto-detection.
- `website.fallback`: file inside the output directory served when no static file matches a path (for example, `index.html` for SPAs; Railpack auto-detects SPA fallbacks for frameworks like Vite and React Router). Not used in server mode; without it, unmatched paths serve `/404.html` if present or return `404`.

### Drop-in routing and headers (`_redirects`, `_headers`, `vercel.json`)

Both static and dynamic Websites compile routing and header files into the release manifest at build time so rules deploy and roll back atomically with your files (first matching rule wins):

- **`_redirects` and `_headers`**: place in your build's static output directory (for example, inside `public/` so your bundler copies them into `dist/`). `_redirects` uses `from to [status][!]` (defaults to `301`; `200` is an internal rewrite; `!` forces the rule even when a file exists). `_headers` lists path patterns followed by indented `Name: value` lines.
- **`vercel.json`**: place in the repository root. Supports `redirects` (`308` permanent / `307` temporary unless `statusCode` is set), `rewrites` (when no static file matches), `headers`, `cleanUrls`, and `trailingSlash`.

**v1 exclusions (log a build warning):** external `200` proxy rewrites (for example, proxying to another domain), `vercel.json` `has`/`missing` conditions, and `_redirects` query-parameter, country, or role conditions.

### Limits and constraints

- **Static release limits**: 25 MiB max per file, 1 GiB uncompressed per release, and 2,048 compiled routes (256 KiB JSON) across `_redirects`, `_headers`, and `vercel.json`. Pair large media or user uploads with [Storage Buckets](setup.md#buckets).
- **Service constraints**: Websites build from a Git repo or CLI upload (no raw Docker image or Railway template source), cannot attach volumes, cron schedules, or TCP proxies, and do not support Railway Authentication (use Edge Rules or app-level auth). Converting an ordinary service to a Website is one-way in v1. Put APIs, databases, workers, cron jobs, or volumes in separate services in the same project.

## Manage releases

### Redeploy and restart

```bash
railway redeploy --service <service> --yes              # redeploy the latest deployment
railway redeploy --service <service> --from-source --yes # pull latest commit or image
railway restart --service <service> --yes                # restart without rebuilding
```

Redeploy recreates the latest deployment without uploading local code. Use `--from-source` when the service is linked to a repo or image and you need Railway to pull the latest configured source. Restart only restarts the running container. Use restart when the code hasn't changed but the service needs a fresh process.

### Remove latest deployment

```bash
railway down --service <service> --yes
```

This removes the latest successful deployment but doesn't delete the service. To delete a service entirely, use `railway service delete`.

### Delete a service

Use service deletion when the user wants to remove the service itself:

```bash
railway service delete --service <service> --environment <environment> --yes --json
```

Deleting a service is destructive. Confirm the target service and environment before running it.

## Deployment history and logs

```bash
railway deployment list --service <service> --environment <environment> --limit 20 --json
railway deployment list --project <project> --environment <environment> --service <service> --limit 20 --json
railway logs --service <service> --lines 200 --json              # runtime logs
railway logs --service <service> --build --lines 200 --json      # build logs
railway logs --latest --lines 200 --json                         # latest deployment
```

In an interactive terminal, `railway logs` streams indefinitely when no bounding flags are given. Always use `--lines`, `--since`, or `--until` to get a bounded fetch for agent workflows.

## Build configuration

Railway uses Railpack as the default builder. It detects language and framework from repo contents and assembles a build plan automatically.

### Builder selection

Three builder options, set via service config:

- **RAILPACK** auto-detects language and framework, builds from source (default)
- **NIXPACKS** is the legacy builder. Use RAILPACK instead.
- **DOCKERFILE** uses a Dockerfile you provide

```bash
railway environment edit --service-config <service> build.builder RAILPACK
railway environment edit --service-config <service> build.builder DOCKERFILE
railway environment edit --service-config <service> build.dockerfilePath "docker/Dockerfile.prod"
```

### Build and start commands

Override when auto-detection gets it wrong:

```bash
railway environment edit --service-config <service> build.buildCommand "npm run build"
railway environment edit --service-config <service> deploy.startCommand "npm start"
```

Common reasons to override: wrong package manager detected, multiple build targets in a monorepo, framework-specific output paths.

### Railpack environment variables

Control Railpack behavior by setting these as service variables:

| Variable | Purpose |
|---|---|
| `RAILPACK_NODE_VERSION` | Pin Node.js version (e.g., `20`, `22.1.0`) |
| `RAILPACK_PYTHON_VERSION` | Pin Python version (e.g., `3.12`) |
| `RAILPACK_GO_BIN` | Go binary name to build |
| `RAILPACK_STATIC_FILE_ROOT` | Directory for static site output (e.g., `dist`, `build`) |
| `RAILPACK_SPA_OUTPUT_DIR` | SPA output directory with client-side routing support |
| `RAILPACK_PACKAGES` | Additional system packages for the build |
| `RAILPACK_BUILD_APT_PACKAGES` | Apt packages available during build only |
| `RAILPACK_DEPLOY_APT_PACKAGES` | Apt packages available at runtime only |

For full Railpack documentation including language-specific detection, config files, and framework support: https://railpack.com/llms.txt

### Static sites

For static sites and SPAs, prefer deploying as a [Railway Website](#websites) (`railway up --website`), which serves static builds for free directly from Railway CDN with zero running containers. Railpack detects static sites from `Staticfile`, `index.html`, framework output, or `RAILPACK_STATIC_FILE_ROOT`. On a Website, set `website.static` (or `RAILPACK_STATIC_FILE_ROOT`) when the build writes to a non-standard directory such as `public/` or `_site/`.

## Monorepo patterns

### Isolated monorepo

When services don't share code, isolate each with its own root directory:

```bash
railway environment edit --service-config <service> source.rootDirectory "/packages/api"
```

Each service sees only its subdirectory. This approach is clean but breaks if services import from shared packages.

### Shared monorepo

When services depend on shared packages or root-level workspace config, keep the full repo context and scope via build/start commands instead:

```bash
# pnpm workspaces
railway environment edit --service-config <service> build.buildCommand "pnpm --filter api build"
railway environment edit --service-config <service> deploy.startCommand "pnpm --filter api start"

# yarn workspaces
railway environment edit --service-config <service> build.buildCommand "yarn workspace api build"
railway environment edit --service-config <service> deploy.startCommand "yarn workspace api start"

# bun workspaces
railway environment edit --service-config <service> build.buildCommand "bun run --filter api build"
railway environment edit --service-config <service> deploy.startCommand "bun run --filter api start"

# turborepo (works with any package manager)
railway environment edit --service-config <service> build.buildCommand "npx turbo run build --filter=api"
railway environment edit --service-config <service> deploy.startCommand "npx turbo run start --filter=api"
```

Don't set a restrictive `rootDirectory` in this case. The build needs access to the workspace root.

### Watch paths

Prevent unrelated package changes from redeploying every service:

```bash
railway environment edit --service-config <service> build.watchPatterns '["packages/api/**","packages/shared/**"]'
```

### Common monorepo pitfalls

- **Using `rootDirectory` with shared imports**: if service A imports from `packages/shared/`, setting `rootDirectory: "/packages/a"` hides the shared code. Use the shared monorepo pattern instead.
- **Forgetting watch paths**: without watch paths, every push redeploys all services, even when only one package changed.
- **Wrong filter target**: `pnpm --filter api` uses the `name` field in each package's `package.json`, not the directory name. Verify the package name matches.

## Troubleshoot deploys

- **No project/service context**: run `railway link` or pass `--project` with `--environment`
- **Build fails before compile**: check dependency graph, lockfiles, and whether the right builder is selected
- **Build succeeds but app crashes**: verify start command and required runtime variables
- **Wrong files in build**: check root directory and watch patterns
- **`railway down` treated as delete**: `down` only removes the latest deployment. For service deletion, use `railway service delete`
- **Wrong Node/Python version detected**: set `RAILPACK_NODE_VERSION` or `RAILPACK_PYTHON_VERSION` as a service variable to pin the version
- **Missing system package at runtime**: add the package to `RAILPACK_DEPLOY_APT_PACKAGES`

## Validated against

- Docs: [up.md](https://docs.railway.com/cli/up), [websites.md](https://docs.railway.com/websites), [deploying.md](https://docs.railway.com/cli/deploying), [deployment.md](https://docs.railway.com/cli/deployment), [redeploy.md](https://docs.railway.com/cli/redeploy), [service.md](https://docs.railway.com/cli/service), [down.md](https://docs.railway.com/cli/down), [railpack.md](https://docs.railway.com/builds/railpack), [monorepo.md](https://docs.railway.com/deployments/monorepo)
- CLI source: [up.rs](https://github.com/railwayapp/cli/blob/v5.80.5/src/commands/up.rs), [deployment.rs](https://github.com/railwayapp/cli/blob/v5.23.3/src/commands/deployment.rs), [down.rs](https://github.com/railwayapp/cli/blob/v5.23.3/src/commands/down.rs), [redeploy.rs](https://github.com/railwayapp/cli/blob/v5.23.3/src/commands/redeploy.rs), [restart.rs](https://github.com/railwayapp/cli/blob/v5.23.3/src/commands/restart.rs), [service.rs](https://github.com/railwayapp/cli/blob/v5.23.3/src/commands/service.rs)
