import gzip

from scripts.experiments.hanoi_probabilities import trip_metrics


def test_fixed_horizon_excludes_teleports_and_counts_the_insertion_delay(tmp_path):
    with gzip.open(tmp_path / "tripinfo.xml.gz", "wt") as f:
        f.write('''<tripinfos>
          <tripinfo id="early" depart="12" departDelay="2" arrival="32" vaporized=""/>
          <tripinfo id="at_cutoff" depart="16" departDelay="2" arrival="50" vaporized=""/>
          <tripinfo id="removed" depart="12" departDelay="0" arrival="35" vaporized="collision"/>
          <tripinfo id="jumped" depart="8" departDelay="0" arrival="25" vaporized=""/>
          <tripinfo id="waiting" depart="-1" departDelay="-1" arrival="-1" vaporized=""/>
          <tripinfo id="running" depart="40" departDelay="0" arrival="-1" vaporized=""/>
        </tripinfos>''')
    (tmp_path / "teleports.csv").write_text("time_s,vehicle\n20,jumped\n", encoding="utf-8")
    demand = dict(early=10, at_cutoff=14, removed=12, jumped=8, waiting=15, running=40)

    metrics, journeys = trip_metrics(tmp_path, demand, demand_end=40, horizon=50)

    assert journeys == {"early": 22, "at_cutoff": 36}
    assert metrics["arrived_during_demand"] == 1
    assert metrics["arrived_clean"] == 2
    assert metrics["completion_pct"] == 100 / 3
    assert metrics["arrivals_per_hour"] == 144
    assert metrics["mean_journey_s"] == 29
    assert metrics["p95_journey_s"] == 36
    assert metrics["not_inserted"] == 1
    assert metrics["unfinished_on_road"] == 1
    assert metrics["teleported_trips"] == 1
    assert metrics["other_removed"] == 1
