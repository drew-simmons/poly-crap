# Adoption eval: heldout set

## Scope: all

Repos with at least 10 buggy functions: axios, rich, ripgrep.

| Predictor | Mean AUC | Mean recall, top 10% of functions | Mean recall, 20% of LOC |
| --- | --- | --- | --- |
| crap | 0.639 | 0.265 | 0.126 |
| complexity | 0.707 | 0.274 | 0.178 |
| uncovered | 0.383 | 0.021 | 0.027 |
| loc | 0.720 | 0.317 | 0.171 |
| random | 0.491 | 0.118 | 0.178 |

CRAP minus LOC, per repo (95% bootstrap interval):

- rich: auc -0.127 [-0.283, +0.013]; recall_top10 -0.071 [-0.278, +0.071]; recall_effort20 +0.071 [-0.077, +0.250]
- ripgrep: auc -0.069 [-0.156, +0.003]; recall_top10 -0.083 [-0.273, +0.000]; recall_effort20 -0.250 [-0.571, +0.000]
- axios: auc -0.049 [-0.117, +0.017]; recall_top10 +0.000 [-0.050, +0.045]; recall_effort20 +0.044 [+0.000, +0.109]

## Scope: measured

Repos with at least 10 buggy functions: axios, rich, ripgrep.

| Predictor | Mean AUC | Mean recall, top 10% of functions | Mean recall, 20% of LOC |
| --- | --- | --- | --- |
| crap | 0.656 | 0.269 | 0.135 |
| complexity | 0.700 | 0.275 | 0.209 |
| uncovered | 0.447 | 0.030 | 0.065 |
| loc | 0.722 | 0.294 | 0.174 |
| random | 0.486 | 0.161 | 0.248 |

CRAP minus LOC, per repo (95% bootstrap interval):

- rich: auc -0.106 [-0.252, +0.037]; recall_top10 +0.000 [-0.231, +0.143]; recall_effort20 +0.071 [-0.071, +0.250]
- ripgrep: auc -0.068 [-0.157, +0.004]; recall_top10 -0.083 [-0.300, +0.000]; recall_effort20 -0.250 [-0.571, +0.000]
- axios: auc -0.022 [-0.095, +0.044]; recall_top10 +0.009 [-0.040, +0.040]; recall_effort20 +0.062 [+0.027, +0.150]

Dropped (coverage could not be generated): chi, gson.
