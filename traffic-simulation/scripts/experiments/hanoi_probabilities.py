"""Compare ten adaptive route-probability settings and a fixed-route control."""

import argparse
import csv
import gzip
import hashlib
import json
import math
import statistics
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from scripts.osm.fleet import RouteScoring, run_fleet


@dataclass(frozen=True)
class Variant:
    name: str
    policy: str = "adaptive"
    scoring: RouteScoring | None = None


VARIANTS = (
    Variant("fixed", "original"),
    Variant("logit"),
    Variant("linear_1", scoring=RouteScoring(1)),
    Variant("linear_1_5", scoring=RouteScoring(1.5)),
    Variant("linear_2", scoring=RouteScoring(2)),
    Variant("linear_3", scoring=RouteScoring(3)),
    Variant("linear_4", scoring=RouteScoring(4)),
    Variant("linear_6", scoring=RouteScoring(6)),
    Variant("linear_8", scoring=RouteScoring(8)),
    Variant("sqrt_4", scoring=RouteScoring(4, .5)),
    Variant("square_4", scoring=RouteScoring(4, 2)),
)


def trip_metrics(folder, demand, demand_end, horizon):
    with (folder / "teleports.csv").open(newline="", encoding="utf-8") as f:
        jumped = {row["vehicle"] for row in csv.DictReader(f) if float(row["time_s"]) <= horizon}
    journeys, seen, counts = {}, set(), Counter()
    with gzip.open(folder / "tripinfo.xml.gz", "rb") as f:
        for trip in ET.parse(f).getroot().findall("tripinfo"):
            vehicle = trip.attrib["id"]
            depart, delay, arrival = (float(trip.attrib[k]) for k in ("depart", "departDelay", "arrival"))
            if vehicle in seen or vehicle not in demand:
                raise ValueError(f"Unexpected tripinfo record for {vehicle}")
            seen.add(vehicle)
            if depart >= 0 and not math.isclose(depart - delay, demand[vehicle], abs_tol=.011):
                raise ValueError(f"Planned departure changed for {vehicle}")
            reason = trip.get("vaporized", "")
            if vehicle in jumped or reason == "teleport":
                counts["teleported_trips"] += 1
            elif depart < 0 or depart > horizon:
                counts["not_inserted"] += 1
            elif arrival < 0 or arrival > horizon:
                counts["unfinished_on_road"] += 1
            elif reason in ("", "0", "false"):
                journeys[vehicle] = arrival - depart + delay
                counts["arrived_during_demand"] += arrival < demand_end
            else:
                counts["other_removed"] += 1
    if demand.keys() != seen or not jumped <= seen:
        raise ValueError("SUMO output does not cover the requested vehicle IDs")
    times = sorted(journeys.values())
    return dict(
        requested=len(demand),
        arrived_during_demand=counts["arrived_during_demand"],
        arrived_clean=len(times),
        completion_pct=100 * len(times) / len(demand),
        arrivals_per_hour=3600 * len(times) / horizon,
        mean_journey_s=statistics.fmean(times) if times else "",
        p95_journey_s=times[math.ceil(.95 * len(times)) - 1] if times else "",
        not_inserted=counts["not_inserted"],
        unfinished_on_road=counts["unfinished_on_road"],
        teleported_trips=counts["teleported_trips"],
        other_removed=counts["other_removed"],
    ), journeys


def run_variant(task):
    variant, seed, cfg, net, output, demand, demand_end, horizon = task
    run = run_fleet(cfg, net, False, horizon, variant.policy, seed,
                    output / "raw" / variant.name, scoring=variant.scoring)
    with (run / "summary.csv").open(encoding="utf-8", newline="") as f:
        fleet, = csv.DictReader(f)
    metrics, journeys = trip_metrics(run / variant.policy, demand, demand_end, horizon)
    if int(fleet["requested"]) != metrics["requested"]:
        raise ValueError("Fleet summary and input demand disagree")
    scoring = variant.scoring
    return dict(variant=variant.name, seed=seed, policy=variant.policy,
                score_ratio=scoring.ratio if scoring else "",
                score_exponent=scoring.exponent if scoring else "",
                **metrics,
                **{key: int(fleet[key]) for key in (
                    "with_alternative", "rerouted", "rerouted_en_route", "rejected",
                    "rejected_en_route", "colliding_vehicle_events")},
                end_s=float(fleet["end_s"]), raw_run=run.relative_to(output).as_posix()), journeys


def write_rows(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows({key: round(value, 3) if isinstance(value, float) else value
                          for key, value in row.items()} for row in rows)


def resolve_inputs(cfg, demand_end):
    cfg_xml = ET.parse(cfg)
    net = (cfg.parent / cfg_xml.find("input/net-file").attrib["value"]).resolve()
    routes = (cfg.parent / cfg_xml.find("input/route-files").attrib["value"]).resolve()
    with (gzip.open(routes, "rb") if routes.suffix == ".gz" else routes.open("rb")) as f:
        route_xml = ET.parse(f)
    vehicles = route_xml.findall("vehicle")
    demand = {v.attrib["id"]: float(v.attrib["depart"]) for v in vehicles}
    if not demand or len(demand) != len(vehicles) or not all(0 <= d < demand_end for d in demand.values()):
        raise ValueError("Demand must contain unique explicit vehicles departing inside the demand window")
    if route_xml.findall("flow") or route_xml.findall("trip"):
        raise ValueError("Demand must contain explicit vehicles only")
    return net, routes, demand


def compare(results, seeds):
    by_run = {(row["variant"], row["seed"]): journeys for row, journeys in results}
    for row, journeys in results:
        for baseline in ("fixed", "linear_2"):
            reference = by_run[baseline, row["seed"]]
            matched = sorted(journeys.keys() & reference.keys())
            row[f"paired_n_vs_{baseline}"] = len(matched)
            row[f"paired_delta_s_vs_{baseline}"] = (
                statistics.fmean(journeys[v] - reference[v] for v in matched) if matched else ""
            )
    results_by_variant = {variant.name: [] for variant in VARIANTS}
    for row, _ in results:
        results_by_variant[row["variant"]].append(row)
    columns = ("arrived_during_demand", "arrived_clean", "completion_pct", "arrivals_per_hour",
               "mean_journey_s", "p95_journey_s", "not_inserted", "unfinished_on_road", "teleported_trips",
               "other_removed", "with_alternative", "rerouted", "rerouted_en_route", "rejected",
               "rejected_en_route", "colliding_vehicle_events", "paired_n_vs_fixed", "paired_delta_s_vs_fixed",
               "paired_n_vs_linear_2", "paired_delta_s_vs_linear_2")
    comparison = []
    for name, rows in results_by_variant.items():
        row = dict(variant=name, runs=len(seeds), requested_per_run=rows[0]["requested"],
                   score_ratio=rows[0]["score_ratio"], score_exponent=rows[0]["score_exponent"])
        for key in columns:
            values = [r[key] for r in rows if r[key] != ""]
            row[key] = statistics.fmean(values) if values else ""
        deltas = [r["paired_delta_s_vs_linear_2"] for r in rows if r["paired_delta_s_vs_linear_2"] != ""]
        row["paired_delta_sd_vs_linear_2"] = statistics.stdev(deltas) if len(deltas) > 1 else ""
        comparison.append(row)
    return comparison


def main():
    import sumolib

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cfg", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seeds", nargs="+", type=int, default=[51, 52, 53])
    parser.add_argument("--demand-end", type=int, default=1800)
    parser.add_argument("--horizon", type=int, default=3600)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if not 0 < args.demand_end <= args.horizon or args.jobs < 1 or len(set(args.seeds)) != len(args.seeds):
        parser.error("Require 0 < demand end <= horizon, positive jobs and unique seeds")
    cfg, output = args.cfg.resolve(), args.output_dir.resolve()
    net, routes, demand = resolve_inputs(cfg, args.demand_end)
    version = subprocess.check_output([sumolib.checkBinary("sumo"), "--version"], text=True).splitlines()[0]
    output.mkdir(parents=True, exist_ok=False)
    project = Path(__file__).resolve().parents[2]
    inputs = {key: dict(path=path.relative_to(project).as_posix() if path.is_relative_to(project) else str(path),
                        sha256=hashlib.sha256(path.read_bytes()).hexdigest())
              for key, path in (("configuration", cfg), ("network", net), ("routes", routes))}
    (output / "manifest.json").write_text(
        json.dumps(dict(sumo=version, seeds=args.seeds, horizon_s=args.horizon,
                        demand_end_s=args.demand_end, requested_per_run=len(demand), inputs=inputs,
                        variants=[asdict(variant) for variant in VARIANTS]), indent=2) + "\n",
        encoding="utf-8")
    tasks = [(variant, seed, cfg, net, output, demand, args.demand_end, args.horizon)
             for seed in args.seeds for variant in VARIANTS]
    if args.jobs > 1:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            results = list(pool.map(run_variant, tasks))
    else:
        results = [run_variant(task) for task in tasks]
    comparison = compare(results, args.seeds)
    write_rows(output / "runs.csv", [row for row, _ in results])
    write_rows(output / "comparison.csv", comparison)


if __name__ == "__main__":
    main()
