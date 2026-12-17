"""Analytic illustration of query choice. This is neither an MPIS run nor an LLM test.

Free axial expansion, fixed left end, prescribed piecewise-linear temperature rise.
Run with Python 3.10+ using only the standard library.
"""
from itertools import product
from math import isclose


def displacement_um(zone, peak, point):
    # Equal-area triangular profiles on opposite halves of a 0.2 m rod.
    length, alpha = 0.2, 1e-5
    dx = length / 4
    temp = [0.0] * 5
    temp[1 if zone == "left" else 3] = peak
    n = {"mid": 2, "tip": 4}[point]
    integral = sum(dx * (temp[i] + temp[i + 1]) / 2 for i in range(n))
    return 1e6 * alpha * integral


def worst_remaining(values, field):
    groups = {}
    for case, value in values.items():
        groups.setdefault(case[field], []).append(value)
    return max(max(group) - min(group) for group in groups.values())


def main():
    cases = list(product(("left", "right"), (20, 40)))
    print("zone,peak_K,mid_um,tip_um")
    for zone, peak in cases:
        mid = displacement_um(zone, peak, "mid")
        tip = displacement_um(zone, peak, "tip")
        # Independent triangle-area check.
        assert isclose(tip, 0.5 * peak)
        assert isclose(mid, 0.5 * peak if zone == "left" else 0.0)
        print(f"{zone},{peak},{mid:.1f},{tip:.1f}")
    for point, expected in (("mid", (10, 20)), ("tip", (10, 0))):
        values = {case: displacement_um(*case, point) for case in cases}
        zone, peak = (worst_remaining(values, i) for i in (0, 1))
        assert isclose(zone, expected[0]) and isclose(peak, expected[1])
        print(f"{point}: ask zone -> {zone:.1f} um, ask peak -> {peak:.1f} um, "
              f"first query = {'zone' if zone < peak else 'peak'}")


if __name__ == "__main__":
    main()
