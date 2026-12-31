# Calibrated Prose CI & Pre-2023 Human Voice Baseline

## Empirical Calibration (16 Pre-2023 First/Last-Author Full Texts, 72,540 Words)

Every threshold in `manuscript_kit.prose` and the bundled `BerntBioinfo` Vale ruleset is empirically calibrated against **16 pre-ChatGPT (`2015–2022`) first- and last-author published biomedical papers** (`72,540` clean IMRaD words / `2,909` sentences; 8 first-author = `32,210w`, 8 last-author = `40,330w`, plus 41 co-author controls = `164,695w`):

| Metric | Pre-2023 All 16 First/Last | Pre-2023 8 First-Author | Default RLHF LLM | `mskit prose` Gate |
| :--- | :---: | :---: | :---: | :--- |
| **Sentence Length** | Mean `24.9w` · Med `23.0w` · `p95 = 49w` | Mean `25.4w` · `p95 = 49w` | `20.5–23.5w` | Warn `>50w`, Error `>55w` *(never cap at 35w!)* |
| **Burstiness (`CV`)** | **`0.522`** (paper `0.504`, para `0.430`) | **`0.501`** | `0.15–0.25` | **Error** if body section `CV < 0.30` *(exempt Abstracts `<15` sents)* |
| **Adjacent Jump `\|Δ_adj\|`** | **`12.3w`** | `12.5w` | `2.0–5.5w` | Warn if `< 6.0w` |
| **Short Anchors (`<=14w`)** | **`20.1%`** (`14.0% <=12w`) | `18.0%` | `< 2%` | Warn if `< 8%` in body sections (`>=8` sents) |
| **Subject–Verb Distance** | **Med `5w` / Mean `6.3w` (`3.8% >16w`)** | Med `5w` | `> 16–22w` | Warn if `> 16w` before finite verb with interrupting comma |
| **Em Dashes (`—`, `---`)** | `4` (`0` in 7 sole first/last) | `3` (one 2015 paper) | `8–25 / 1k sents` | **Vale Error (`max: 0`)** |
| **Promotional `-ing` Tails** | **`0.03%`** (1/2,909) | **`0.00%`** (0) | `15%–35%` | **Error** on `highlighting`, `underscoring`, `showcasing`, `enabling`, etc. |
| **Functional `-ing` Tails** | **`3.54%`** (`including`, `confirming`) | `3.87%` | — | Allowed; warn only if `> 12%` |
| **32 Core AI Blacklist** | `6` (`0.83/10kw`, last-author only) | **`0 / 32,210w`** | `40–140 / 10kw` | **Vale Error (`max: 0`)**; allow clinical genetics `novel variant` |
| **Nominalizations** | **`3.46 / 100w`** | `3.41 / 100w` | `6.0–8.5 / 100w` | Warn if `> 5.5 / 100w` or `the X-tion of Y-tion` chains |
| **Semicolons (`;`)** | `94.2 / 1k sents` | `61.6 / 1k sents` | Varies | Opt-in modern preference (`no_semicolons = true` in `manuscript-kit.toml`) |

## Running Prose CI

```bash
mskit prose lint                      # Structural & cognitive checks (zero external deps)
mskit prose vale                      # Lexical & RLHF pattern checks via Vale 3.32+
```
