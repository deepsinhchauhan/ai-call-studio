"""Observed timings only. Never substitutes mock timings for model benchmarks."""
import math
from statistics import mean, median


def distribution(values):
    ordered = sorted(values)
    if not ordered:
        return {'samples': 0}
    return {'samples': len(ordered), 'min': ordered[0], 'mean': mean(ordered),
            'median': median(ordered), 'p95': ordered[math.ceil(.95*len(ordered))-1],
            'p99': ordered[math.ceil(.99*len(ordered))-1], 'max': ordered[-1]}
