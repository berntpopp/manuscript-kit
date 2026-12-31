# Journal Presets (`mskit presets`)

Every preset in `manuscript_kit.presets` encodes live 2025–2026 venue constraints, Quarto profiles, word-count rules, reporting checklists, and publisher-specific AI disclosure headings.

## Preset Matrix

| Preset | Publisher | Abstract | Main Text | Display Items | Profiles Generated | Special Rules |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| `nature-methods` | Springer Nature | `<=150w` | `3,000–5,000w` *(excl. Methods)* | `<=6` | `preprint` | `wordcount-sections: [introduction, results, discussion]`; `docs/LEAKAGE_LOG.md` |
| `ajhg-oup` | OUP / ASHG | `<=250w` *(zero abbrev)* | No cap (`<=4,000w` Report) | `<=8` | `article`, `report`, `preprint` | `forbid_supplementary_word = true` (use *Supplemental*); Teaser text; `alt-text.lua` |
| `kidney-international` | Elsevier / ISN | `<=250w` *(structured)* | `<=4,000w` | `<=6` | `ki`, `kir`, `preprint` | KI Reports transfer rules: title `<=10w`, highest degrees on title page, phone/fax, STROBE |
| `bioinformatics-appnote` | OUP | `<=150w` *(structured)* | `<=2,000w` | `<=1` | `preprint` | Max 4 journal pages; OSI license + `>=2`-year login-free URL guarantee |
| `fsig-forensic` | Elsevier | `<=250w` | `<=6,000w` | `<=6` | `anonymous`, `preprint` | British English; double-anonymised `anonymous: true`; separate `highlights.qmd`; `LEAKAGE_LOG.md` |
| `clinical-cohort` | General Biomedical | `<=250w` *(structured)* | `<=3,500w` | `<=5` | `preprint` | Default PII guard (`PAT_*`, `SUBJ_*`); STROBE + GAIDeT + GAMER |

## Usage

```bash
mskit init ../my-paper --preset ajhg-oup --title "Phenotype-Driven Exome Prioritization" --zotero-id 1234567
```

Render a specific venue profile cleanly:

```bash
./render.sh --profile=preprint --pdf-only
./render.sh --profile=anonymous --pdf-only    # fsig-forensic
./render.sh --profile=report --docx-only      # ajhg-oup
./render.sh --profile=kir --docx-only         # kidney-international
```
