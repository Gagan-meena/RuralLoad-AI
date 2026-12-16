"""Experimental: shipment-to-vehicle assignment as a QUBO, solved by simulated annealing.

Variables x[k, v] = 1 if shipment k rides on vehicle v.
Energy = sum of assignment costs
       + A * sum_k (1 - sum_v x[k, v])^2                  (each shipment on exactly one vehicle)
       + B * sum_v max(0, load_v - capacity_v)^2           (capacity, checked as a penalty)
Use only on small instances (about 10 to 15 shipments) and compare with OR-Tools and FCFS
on the same instances. Report results as measured.
"""
import math
import random


def anneal(cost, qty, cap, A=None, B=None, steps=20000, t0=None, seed=0):
    """cost[k][v]: cost of putting shipment k on vehicle v (e.g. detour km x cost per km)."""
    rng = random.Random(seed)
    K, V = len(cost), len(cost[0])
    big = max(max(r) for r in cost)
    A = A or 10 * big
    B = B or 10 * big / max(max(qty), 1) ** 2
    assign = [rng.randrange(V) for _ in range(K)]  # one-hot kept implicitly: A term is always 0

    def energy(a):
        load = [0] * V
        e = 0.0
        for k, v in enumerate(a):
            e += cost[k][v]
            load[v] += qty[k]
        e += B * sum(max(0, load[v] - cap[v]) ** 2 for v in range(V))
        return e

    e = energy(assign)
    best, best_e = assign[:], e
    t0 = t0 or big
    for s in range(steps):
        t = t0 * (1 - s / steps) + 1e-9
        k, v = rng.randrange(K), rng.randrange(V)
        old = assign[k]
        if v == old:
            continue
        assign[k] = v
        e2 = energy(assign)
        if e2 <= e or rng.random() < math.exp((e - e2) / t):
            e = e2
            if e < best_e:
                best, best_e = assign[:], e
        else:
            assign[k] = old
    return best, best_e
