"""Replay archived MPIS diagnostics and probe the Spec compiler. No solver or LLM calls."""
import argparse
import csv
import importlib.util
import json
import math
import tempfile
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def probe(root):
    module = importlib.util.spec_from_file_location("mpis_harness", root / "tools/mpis_harness.py")
    harness = importlib.util.module_from_spec(module)
    module.loader.exec_module(harness)
    example = root / "examples/specs/heat-force-steady-v1.json"
    # Change one field at a time. The schema and the Python entry point are separate layers.
    changes = [
        ("baseline", (), None),
        ("unknown_temperature_unit", ("units", "temperature"), "INVALID"),
        ("wrong_order", ("physics", "fields"), ["force", "heat"]),
        ("missing_reference", ("materials", 0, "reference_temperature"), None),
        ("unsupported_correction_flag", ("geometry", "field_mapping", "thermal_work_correction"), False),
        ("different_method", ("geometry", "field_mapping", "method"), "p1"),
        ("different_reference", ("materials", 0, "reference_temperature"), 25.0),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        for name, path, value in changes:
            spec = read(example)
            spec["geometry"]["field_mapping"] = {"method": "adaptive", "stencil_size": 24}
            if path:
                parent = spec
                for key in path[:-1]:
                    parent = parent[key]
                if value is None:
                    del parent[path[-1]]
                else:
                    parent[path[-1]] = value
            try:
                config = harness.compile_spec(spec, Path(tmp) / name, example.parent)
            except harness.SpecValidationError as exc:
                if not path:
                    raise
                print(name, "rejected:", exc)
                continue
            del config["automation"]["output_dir"]
            if not path:
                baseline = config
            print(name, "compiled", "identical_to_baseline=" + str(config == baseline))


def inspect_transfer(root):
    for group in ("near_equal", "spacecraft"):
        table = root / ".tmp/public-field-mapping-study/results" / group / "method_summary.csv"
        with table.open(encoding="utf-8-sig", newline="") as src:
            rows = list(csv.DictReader(src))
        for method in ("p1", "adaptive", "local_rbf"):
            row, = [r for r in rows if r["method"] == method and r["omitted_indicator"] == "none"
                    and float(r["adaptive_tolerance"]) == 0.05]
            rms = float(row["volume_weighted_rms_K"])
            ms = 1000 * float(row["first_use_seconds_median"])
            print(group, method, f"{rms:.5f} K {ms:.1f} ms")


def replay(root):
    folder = root / ".tmp/public-field-mapping-study/space_compute_module"
    report = read(folder / "response_finer_heat.json")
    ref = read(folder / "further_refined_heat/summary.json")
    if (report["reference"] != "further_refined_heat" or not ref["convergence"]["converged"]
            or ref["source_mesh"]["vertices"] != 44209 or ref["target_mesh"]["vertices"] != 24897):
        raise ValueError("Unexpected heat reference")
    print("run  converged  uncovered  integral_deviation  displacement_%  stress_%  load_%")
    errors = []
    for idx in range(12, 18):
        name, = [k for k in report["results"] if k.startswith(f"{idx}_mapped_")]
        case = folder / name
        status, summary = read(case / "status.json"), read(case / "summary.json")
        row = report["results"][name]
        mapping = summary["mapping"]
        if (status["run_id"] != name or summary["coupling_order"] != ["Heat", "Force"]
                or summary["target_mesh"]["vertices"] != 24897
                or not math.isclose(mapping["material_temperature_integral_relative_deviation"],
                                    row["material_weighted_integral_relative_deviation"])):
            raise ValueError(f"Inconsistent archived data for {name}")
        ok = (status["phase"] == "CONVERGED" and status["exit_code"] == 0
              and summary["convergence"]["converged"]
              and all((case / f).is_file() for f in ("input.json", "solver.log", "result.txt")))
        u, s, f = [100 * row[key] for key in ("displacement_relative_l2",
                   "stress_nonclamp_relative_l2", "load_free_dofs_relative_l2")]
        settings = read(case / "input.json")["fieldMapping"]
        print(idx, ok, mapping["uncovered_node_count"],
              f"{row['material_weighted_integral_relative_deviation']:.5g} {u:.4f} {s:.4f} {f:.4f}",
              settings["method"], "correction=", settings["thermal_work_correction"])
        errors.append(max(u, s) if ok else math.inf)
    # Exploratory thresholds only. Neither engineering requirements nor measurements of AI quality.
    for percent in (3, 3.5, 4, 5):
        print(f"both relative differences <= {percent}%: {sum(e <= percent for e in errors)}/{len(errors)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("harness_root", type=Path)
    args = parser.parse_args()
    probe(args.harness_root.resolve())
    inspect_transfer(args.harness_root.resolve())
    replay(args.harness_root.resolve())
