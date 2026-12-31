# Agent Co-Writing Playbook (Claude, Codex & Gemini)

Every repository scaffolded with `mskit init` ships with `AGENTS.md` (+ thin `CLAUDE.md` / `GEMINI.md` bridges) and three `.agents/skills/` workflows so agents produce verifiable, human-sounding manuscripts without drifting into RLHF slop or build-log leakage.

## The Four-Stage Decoupled Drafting Loop

Never ask one LLM turn to pick facts, invent structure, and polish style simultaneously:

1. **Stage 1 — Epistemic Ledger (Zero Prose):** Update upstream `manuscript_results.yml` → run `mskit vars generate` → add quantitative & comparative assertions to `blueprint/claims.yaml` → verify `mskit claims check`.
2. **Stage 2 — 5-Minute C-C-C Bullet Skeleton:** Before drafting any section, write 3–6 terse bullets fixing each paragraph's **Mensh & Kording Context–Content–Conclusion** arc and **Gopen & Swan Stress-Position** takeaway.
3. **Stage 3 — Focused Section Drafting (`250–600w` per turn):**
   - Inject every metric via `{{< var ... >}}` (zero hardcoded numbers).
   - Lead sentences with concrete biological/computational subjects (`We`, `The caller`, `Affected probands`), immediate operational verbs (`identified`, `used`, `performed`, `found`, `compared`, `excluded`), and strict **Term Lock** (never cycle synonyms for the same tool or cohort).
   - Close with exact data/figure pointers, never cheerleading participles (`, highlighting its broad utility.`).
4. **Stage 4 — Isolated Editor Pass + Deterministic CI:**
   - Run `mskit check` (`vars`, `claims`, `refs`, `hygiene`, `prose`) and `mskit prose vale`.
   - Confirm zero repeated 8-grams across multi-agent section seams (`seam-8gram`).

## Co-Author Word Review Round-Trip (Zero Comment Loss)

Pandoc's DOCX reader drops comments anchored on unaccepted tracked insertions (`jgm/pandoc#9833`). Always use raw OOXML extraction:

```bash
mskit review extract reviews/2026-12-coauthor-round1.docx --out reviews/round1-extracted.md
```
