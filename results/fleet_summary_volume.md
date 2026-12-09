10 generated days per fill level (fill = order volume / fleet volume), demo company config, objective "volume". Means over days; money in INR at the config's rates.



| fill | method | volume shipped | orders shipped | km | INR per m³ shipped | km per m³ | packings | s/day | violations |

|---|---|---|---|---|---|---|---|---|---|

| 0.75 | greedy | 52.4% | 59.0% | 171 | 134 | 4.39 | 5 | 4 | 0 |

| 0.75 | greedy+retry | 84.8% | 82.5% | 248 | 119 | 3.93 | 38 | 74 | 0 |

| 0.75 | contract-net | 86.9% | 74.2% | 250 | 122 | 3.88 | 127 | 122 | 0 |

| 0.90 | greedy | 58.7% | 58.9% | 219 | 118 | 4.19 | 6 | 5 | 0 |

| 0.90 | greedy+retry | 73.0% | 73.9% | 262 | 121 | 4.04 | 45 | 126 | 0 |

| 0.90 | contract-net | 75.1% | 60.4% | 241 | 114 | 3.62 | 186 | 260 | 0 |

