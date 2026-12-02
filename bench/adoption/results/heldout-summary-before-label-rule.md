# Adoption eval: heldout set

## Scope: all

Repos with at least 10 buggy functions: axios, rich, ripgrep.

| Predictor | Mean AUC | Mean recall, top 10% of functions | Mean recall, 20% of LOC |
| --- | --- | --- | --- |
| crap | 0.654 | 0.250 | 0.122 |
| complexity | 0.688 | 0.248 | 0.168 |
| uncovered | 0.448 | 0.039 | 0.047 |
| loc | 0.751 | 0.301 | 0.166 |
| random | 0.501 | 0.114 | 0.179 |

CRAP minus LOC, per repo (95% bootstrap interval):

- rich: auc -0.127 [-0.283, +0.013]; recall_top10 -0.071 [-0.278, +0.071]; recall_effort20 +0.071 [-0.077, +0.250]
- ripgrep: auc -0.069 [-0.156, +0.003]; recall_top10 -0.083 [-0.273, +0.000]; recall_effort20 -0.250 [-0.571, +0.000]
- axios: auc -0.097 [-0.160, -0.032]; recall_top10 +0.000 [+0.000, +0.005]; recall_effort20 +0.045 [+0.009, +0.082]

## Scope: measured

Repos with at least 10 buggy functions: axios, rich, ripgrep.

| Predictor | Mean AUC | Mean recall, top 10% of functions | Mean recall, 20% of LOC |
| --- | --- | --- | --- |
| crap | 0.646 | 0.252 | 0.127 |
| complexity | 0.682 | 0.252 | 0.200 |
| uncovered | 0.462 | 0.034 | 0.067 |
| loc | 0.741 | 0.279 | 0.169 |
| random | 0.482 | 0.163 | 0.256 |

CRAP minus LOC, per repo (95% bootstrap interval):

- rich: auc -0.106 [-0.252, +0.037]; recall_top10 +0.000 [-0.231, +0.143]; recall_effort20 +0.071 [-0.071, +0.250]
- ripgrep: auc -0.068 [-0.157, +0.004]; recall_top10 -0.083 [-0.300, +0.000]; recall_effort20 -0.250 [-0.571, +0.000]
- axios: auc -0.110 [-0.187, -0.037]; recall_top10 +0.000 [+0.000, +0.012]; recall_effort20 +0.053 [+0.019, +0.108]

Dropped (coverage could not be generated): chi, gson.
