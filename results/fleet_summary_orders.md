10 generated days per fill level (fill = order volume / fleet volume), demo company config, objective "orders". Means over days; money in INR at the config's rates.

| fill | method | volume shipped | orders shipped | km | INR per m³ shipped | km per m³ | packings | s/day | violations |
|---|---|---|---|---|---|---|---|---|---|
| 0.75 | greedy | 61.8% | 60.8% | 180 | 125 | 3.95 | 5 | 5 | 0 |
| 0.75 | greedy+retry | 80.5% | 86.3% | 251 | 133 | 4.20 | 31 | 109 | 0 |
| 0.75 | contract-net | 78.9% | 90.2% | 290 | 140 | 4.98 | 132 | 71 | 0 |
| 0.90 | greedy | 51.1% | 55.0% | 207 | 140 | 4.66 | 6 | 4 | 0 |
| 0.90 | greedy+retry | 64.7% | 76.4% | 259 | 143 | 4.53 | 41 | 103 | 0 |
| 0.90 | contract-net | 66.5% | 82.9% | 305 | 144 | 5.18 | 181 | 69 | 0 |
