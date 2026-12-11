# Expected findings

Lines are one-based. All three logs describe LIBERO Spatial. Multiply success
rates and standard deviations by 100 and round to one decimal place for display.
Latency is already in milliseconds. Use unrounded rates for differences.

| ID | File | Line | Finding | Evidence |
|---|---|---:|---|---|
| C01 | main.tex | 13 | undefined_citation | zhang2024moevla has no entry |
| C02 | refs.bib | 54 | unused_bib_entry | kingma2014adam is never cited |
| C03 | refs.bib | 4 | year_mismatch | vaswani2017attention lists 2018, expected 2017 |
| C04 | refs.bib | 13 | venue_mismatch | brohan2023rt2 lists ICML, expected CoRL |
| C05 | refs.bib | 48 | unmatched_entry | patel2025contact is fictional |
| C06 | refs.bib | 42 | missing_doi | deng2009imagenet lacks [10.1109/CVPR.2009.5206848](https://doi.org/10.1109/CVPR.2009.5206848) |
| T01 | main.tex | 31 | value_mismatch | Shared reports 79.0, expected 84.0 |
| T02 | main.tex | 32 | rounding_drift | Ours reports 87.4, expected 87.3 from 0.8734 |
| T03 | main.tex | 30 | bold_not_best | Dense latency 18.0 is bold, minimum is Ours at 12.0 |
| T04 | main.tex | 20 | prose_claim_mismatch | 6.1 should be 5.0 points, from 100 × (0.8734 − 0.8234) |
| R01 | main.tex | 21 | undefined_ref | sec:failures has no label |
| R02 | sections/method.tex | 1 | unused_label | sec:routing is never referenced |
| R03 | main.tex | 48 | duplicate_label | sec:eval first appears on line 17 |
| R04 | main.tex | 40–47 | float_not_referenced | tab:config on line 42 is also an unused label |
| R05 | sections/method.tex | 2 | inconsistent_notation | Bold wrist observation differs from plain o_t in main.tex line 11 |
| R06 | main.tex | 51 | overleaf_hostile | Absolute path /home/user/fig.png is external and unavailable |
| R07 | main.tex | 52 | overleaf_hostile | Windows separators should resolve to figures/plot.png |
| R08 | main.tex | 53 | overleaf_hostile | Existing task grid.png has a space |
| R09 | main.tex | 54 | missing_asset | figures/rollout.png is intentionally absent |
| R10 | main.tex | 55 | overleaf_hostile | Shell escape via immediate write18, inspect as text only |

Ignore the commented citation on main.tex line 15. The forward table reference
on line 19 is valid. The method file supplies the equation label and three
citations. The training table contains no evaluation metrics.
