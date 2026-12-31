# 2025–2026 Reproducible Publishing & Disclosure Standards

`manuscript-kit` aligns scaffolds with current international medical and computational publishing standards:

1. **Generative AI Transparency (ICMJE Jan 2026 Section V + GAIDeT + GAMER):**
   - Every scaffolded repo includes a root `AI_DISCLOSURE.md` structured around **GAIDeT persistent URIs** (`https://w3id.org/gaidet/0000001`–`0000048`, `10.1080/08989621.2025.2544331`) and the **GAMER** checklist (`10.1136/bmjebm-2025-113825`).
   - Venue presets automatically place the disclosure under the exact publisher-mandated heading (Elsevier/Cell Press dedicated pre-References section vs. Springer Nature/OUP Methods or Acknowledgments + Cover Letter).
   - **Zero generative AI pixels** in figures/schematics satisfies Nature, Elsevier, Cell Press, and OUP policies simultaneously.
2. **Citation Integrity & Retraction Screening (`HALLMARK` Best Practices):**
   - `mskit refs audit --online` checks DOI resolution (Crossref + DataCite fallback), title similarity (`>=0.88`), first-author match, **`±1 year` Epub/print slack** (eliminating false positives), and **Crossref Retraction Watch `updated-by` / `relation`** retraction flags.
   - `mskit refs validate-summaries` deterministically verifies that every `quotable_statement` in `data/summaries/*.json` appears verbatim in local extracted PDF full text.
3. **Least-Privilege CI & Supply-Chain Hygiene:**
   - All generated GitHub Actions workflows enforce `permissions: contents: read`, `persist-credentials: false`, `uv sync --locked`, and offline reproducibility.
4. **Optional Archival Packaging:**
   - Keep `project: type: default` + `LuaLaTeX` + `reference.docx` as primary output.
   - Use Quarto's bundled **Typst** (`quarto typst`) for fast local previews or PDF/UA-1 preprints, and attach `CITATION.cff` v1.2.0 / Workflow Run RO-Crate (`ro-crate-metadata.json`) / IEEE 2791 BioCompute Objects to benchmark releases when submitting clinical pipelines.
