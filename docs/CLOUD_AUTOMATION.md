# Cloud Manuscript Automation & 1Password-First Credential Wiring

`manuscript-kit` aligns directly with the **1Password-first 4-vault credential architecture** (`Personal`, `Infra-Prod`, `Clinical`, `Agent-Dev`) so manuscripts can stay continuously synchronized *while you code tools* with **zero raw production/clinical secrets in LLM context or repositories**.

---

## 1. Zero-Plaintext `.env.tpl` (Local Workstation & Headless `agents` VM)

Every repository scaffolded by `mskit init` or `mskit analysis init` commits a secret-free **`.env.tpl`**:

```ini
# .env.tpl (safe to commit — zero raw secrets)
ZOTERO_API_KEY=op://Agent-Dev/Zotero-ReadOnly/api_key
NCBI_API_KEY=op://Agent-Dev/NCBI-EUtils/api_key
```

Run local or `agents`-VM commands via 1Password CLI:

```bash
op run --env-file=.env.tpl -- mskit zotero export
op run --env-file=.env.tpl -- mskit zotero sync
```

- On your headless Ubuntu `agents` VM, `OP_SERVICE_ACCOUNT_TOKEN` is scoped **read-only to `Agent-Dev` ONLY** — physically unable to read `Personal`, `Infra-Prod`, or `Clinical`.
- For mutating Zotero operations (`add`, `attach`, `push`), keep the Read-Write Zotero key human-gated or separate from the default read-only sync key.

---

## 2. Three-Stage Cloud Automation Loop (`paper-sync-reusable.yml`)

Never trigger an LLM on every tool commit, and never inject Zotero/GitHub credentials into an LLM sandbox.

| Stage | Job Boundary | Credentials Used | What Runs |
| :--- | :--- | :--- | :--- |
| **Stage A (Deterministic Pre-Fetch, No LLM)** | Protected Environment `manuscript-agent` | `OP_SERVICE_ACCOUNT_TOKEN` (RO `Agent-Dev` only via `1password/load-secrets-action@v2`) | `mskit bundle fetch` → `mskit vars generate --from-bundles` → optional `mskit zotero export` → `mskit claims check`. Emits clean git patch artifact; all tokens die with Job A. |
| **Stage B (Optional Bounded LLM Draft)** | Separate job (zero Zotero/GitHub tokens) | Spend-capped dev API key from `Agent-Dev` (simplest) **OR** optional keyless GCP OIDC WIF → Vertex AI `europe-west3` (if burning Ultra GCP Developer credits) | Fires **only** on claim flip (`BLUE→GREEN` / `GREEN→RED`), `paper-impact` label, or `/paper-sync`. Cannot touch `.github/` or `blueprint/claims.yaml`. |
| **Stage C (Deterministic Verify & PR Push, No LLM)** | Protected Environment `manuscript-agent` | 1-hour single-repo `<owner>-agent-dev` GitHub App (`contents: write`, `pull_requests: write`, **no `workflows: write`**) | Applies patch, enforces protected-path guard, runs `mskit check` (Gate 0–3), updates ONE rolling draft PR `bot/paper-sync`. **Never auto-merges.** |

### Example Caller Workflow (`.github/workflows/paper-sync.yml` in a Manuscript Repo)

```yaml
name: Continuous Paper Sync

on:
  repository_dispatch:
    types: [results-bundle-published]
  workflow_dispatch:
    inputs:
      sync_zotero:
        type: boolean
        default: false

jobs:
  sync:
    uses: berntpopp/manuscript-kit/.github/workflows/paper-sync-reusable.yml@main
    with:
      environment-name: manuscript-agent
      sync-zotero: ${{ inputs.sync_zotero || false }}
    secrets:
      OP_SERVICE_ACCOUNT_TOKEN: ${{ secrets.OP_SERVICE_ACCOUNT_TOKEN }}
      AGENT_APP_ID: ${{ secrets.AGENT_APP_ID }}
      AGENT_APP_PRIVATE_KEY: ${{ secrets.AGENT_APP_PRIVATE_KEY }}
```

### Weekly Literature & Retraction Watch (`lit-watch-reusable.yml`)

```yaml
name: Weekly Literature Watch

on:
  schedule:
    - cron: "0 7 * * 1"
  workflow_dispatch:

jobs:
  watch:
    uses: berntpopp/manuscript-kit/.github/workflows/lit-watch-reusable.yml@main
```
