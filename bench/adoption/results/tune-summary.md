# Adoption eval: tune set

## Scope: all

Repos with at least 10 buggy functions: click, fd, zod.

| Predictor | Mean AUC | Mean recall, top 10% of functions | Mean recall, 20% of LOC |
| --- | --- | --- | --- |
| crap | 0.646 | 0.225 | 0.145 |
| complexity | 0.646 | 0.224 | 0.136 |
| uncovered | 0.520 | 0.085 | 0.174 |
| loc | 0.719 | 0.283 | 0.088 |
| random | 0.479 | 0.083 | 0.191 |

CRAP minus LOC, per repo (95% bootstrap interval):

- click: auc -0.026 [-0.076, +0.022]; recall_top10 +0.037 [-0.070, +0.095]; recall_effort20 +0.093 [-0.020, +0.178]
- fd: auc -0.029 [-0.120, +0.066]; recall_top10 +0.000 [-0.105, +0.116]; recall_effort20 +0.116 [+0.019, +0.206]
- zod: auc -0.164 [-0.197, -0.128]; recall_top10 -0.211 [-0.269, -0.163]; recall_effort20 -0.039 [-0.068, +0.013]

## Scope: measured

Repos with at least 10 buggy functions: click, fd, zod.

| Predictor | Mean AUC | Mean recall, top 10% of functions | Mean recall, 20% of LOC |
| --- | --- | --- | --- |
| crap | 0.673 | 0.238 | 0.151 |
| complexity | 0.658 | 0.214 | 0.147 |
| uncovered | 0.554 | 0.093 | 0.183 |
| loc | 0.724 | 0.289 | 0.089 |
| random | 0.528 | 0.111 | 0.263 |

CRAP minus LOC, per repo (95% bootstrap interval):

- click: auc -0.018 [-0.069, +0.032]; recall_top10 +0.038 [-0.072, +0.098]; recall_effort20 +0.096 [-0.019, +0.188]
- fd: auc -0.028 [-0.122, +0.060]; recall_top10 +0.024 [-0.100, +0.122]; recall_effort20 +0.098 [+0.023, +0.211]
- zod: auc -0.107 [-0.139, -0.077]; recall_top10 -0.216 [-0.268, -0.167]; recall_effort20 -0.009 [-0.046, +0.029]

Dropped (coverage could not be generated): jsoup.
