"""Small TraCI session owner for the checked-in Hà Nội–HUCE SUMO scenario."""
import os
import gzip
import copy
import shutil
import sys
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCENARIO = ROOT / "scenarios" / "hanoi-huce"


def _huce_osm_way_ids():
    with gzip.open(SCENARIO / "hanoi.osm.xml.gz", "rb") as stream:
        root = ET.parse(stream).getroot()
    return [way.attrib["id"] for way in root.findall("way")
            if any(tag.attrib.get("k") == "highway" for tag in way.findall("tag"))]


class HuceSimulation:
    def __init__(self):
        self.cv = threading.Condition()
        self.thread = None
        self.stop_requested = False
        self.paused = False
        self.incidents = []
        self.snapshot = {"state": "idle", "time_s": 0, "vehicles": [], "vehicle_count": 0}

    def get_state(self):
        with self.cv:
            return dict(self.snapshot, vehicles=list(self.snapshot["vehicles"]))

    def start(self, data):
        seed = data.get("seed", 51)
        duration = data.get("duration", 3600)
        count = data.get("count", 1500)
        departure_window_s = data.get("departure_window_s", 1800)
        speed = data.get("speed", 20)
        incidents = data.get("incidents", [])
        if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
            raise ValueError("seed phải là số nguyên không âm.")
        if isinstance(duration, bool) or not isinstance(duration, int) or not 1 <= duration <= 3600:
            raise ValueError("duration phải từ 1 đến 3600 giây.")
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 1500:
            raise ValueError("Số xe phải từ 1 đến 1500.")
        if isinstance(departure_window_s, bool) or not isinstance(departure_window_s, (int, float)) or not 0 <= departure_window_s <= duration:
            raise ValueError("Thời gian phát xe phải từ 0 đến thời lượng mô phỏng.")
        if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not 1 <= speed <= 100:
            raise ValueError("Tốc độ mô phỏng phải từ 1 đến 100.")
        if not isinstance(incidents, list):
            raise ValueError("Danh sách tai nạn không hợp lệ.")
        clean_incidents = []
        for incident in incidents:
            if not isinstance(incident, dict):
                raise ValueError("Thông tin tai nạn không hợp lệ.")
            factor = incident.get("speed_factor", .2)
            start_s = incident.get("start_s", 0)
            duration_s = incident.get("duration_s", 120)
            if incident.get("edge_id") is None or not 0 < factor <= 1 or start_s < 0 or duration_s <= 0:
                raise ValueError("Thông số tai nạn không hợp lệ.")
            clean_incidents.append({"id": incident.get("id", uuid.uuid4().hex),
                                    "edge_id": str(incident["edge_id"]), "speed_factor": float(factor),
                                    "start_s": float(start_s), "duration_s": float(duration_s),
                                    "state": "scheduled", "cancelled": False})
        with self.cv:
            if self.thread and self.thread.is_alive():
                raise RuntimeError("Mô phỏng Hà Nội đang chạy.")
            if not (SCENARIO / "hanoi.sumocfg").is_file():
                raise RuntimeError("Không tìm thấy kịch bản scenarios/hanoi-huce/hanoi.sumocfg.")
            self.stop_requested = False
            self.paused = False
            self.incidents = clean_incidents
            self.snapshot = {"state": "starting", "time_s": 0, "vehicles": [], "vehicle_count": 0,
                             "seed": seed, "requested": count, "incidents": self.incidents}
            settings = {"seed": seed, "duration": duration, "count": count,
                        "departure_window_s": float(departure_window_s), "speed": float(speed),
                        "incidents": self.incidents}
            self.thread = threading.Thread(target=self._run, args=(settings,), daemon=True)
            self.thread.start()
            return self.get_state()

    def control(self, action):
        if action not in ("pause", "resume", "stop"):
            raise ValueError("action phải là pause, resume hoặc stop.")
        with self.cv:
            if not self.thread or not self.thread.is_alive():
                raise RuntimeError("Không có phiên mô phỏng đang chạy.")
            if action == "stop":
                self.stop_requested = True
            else:
                self.paused = action == "pause"
            self.cv.notify_all()
            return self.get_state()

    def add_incident(self, data):
        with self.cv:
            if self.snapshot.get("state") not in ("running", "paused"):
                raise RuntimeError("Bắt đầu mô phỏng trước khi thêm tai nạn.")
            plan = {"id": uuid.uuid4().hex, "edge_id": str(data.get("edge_id", "")),
                    "speed_factor": float(data.get("speed_factor", .2)),
                    "start_s": float(self.snapshot.get("time_s", 0)),
                    "duration_s": float(data.get("duration_s", 120)), "state": "scheduled", "cancelled": False}
            if not plan["edge_id"] or not 0 < plan["speed_factor"] <= 1 or plan["duration_s"] <= 0:
                raise ValueError("Thông số tai nạn không hợp lệ.")
            self.incidents.append(plan)
            self.snapshot["incidents"] = self.incidents
            return dict(plan)

    def clear_incident(self, incident_id):
        with self.cv:
            plan = next((item for item in self.incidents if item["id"] == incident_id), None)
            if plan is None:
                raise ValueError("Không tìm thấy tai nạn.")
            plan["cancelled"] = True
            plan["state"] = "cancelled"
            return {"id": incident_id, "cancelled": True}

    def _run(self, settings):
        conn = None
        try:
            home = os.environ.get("SUMO_HOME")
            binary = shutil.which("sumo")
            if not home and binary:
                home = str(Path(binary).resolve().parents[1])
            if home and str(Path(home) / "tools") not in sys.path:
                sys.path.append(str(Path(home) / "tools"))
            import sumolib
            import traci

            cfg = SCENARIO / "hanoi.sumocfg"
            net_file = SCENARIO / "hanoi.net.xml.gz"
            net = sumolib.net.readNet(str(net_file))
            source_routes = SCENARIO / "hanoi.rou.xml.gz"
            output_dir = ROOT / "output" / "hanoi-huce" / "app" / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
            output_dir.mkdir(parents=True, exist_ok=True)
            with gzip.open(source_routes, "rb") as stream:
                route_root = ET.parse(stream).getroot()
            vehicles = route_root.findall("vehicle")[:settings["count"]]
            demand = ET.Element("routes")
            for vtype in route_root.findall("vType"):
                demand.append(copy.deepcopy(vtype))
            for index, vehicle in enumerate(vehicles):
                vehicle = copy.deepcopy(vehicle)
                vehicle.set("depart", str(round(index * settings["departure_window_s"] / max(1, settings["count"] - 1), 2)))
                demand.append(vehicle)
            demand_file = output_dir / "demand.rou.xml"
            ET.ElementTree(demand).write(demand_file, encoding="utf-8", xml_declaration=True)
            cmd = [sumolib.checkBinary("sumo"), "-n", str(net_file), "-r", str(demand_file),
                   "--seed", str(settings["seed"]), "--end", str(settings["duration"]),
                   "--tripinfo-output", str(output_dir / "tripinfo.xml"),
                   "--time-to-teleport", "-1", "--no-step-log", "true"]
            label = f"huce-{os.getpid()}-{time.time_ns()}"
            traci.start(cmd, label=label, doSwitch=False)
            conn = traci.getConnection(label)
            sumo_edge_ids = [edge.getID() for edge in net.getEdges() if not edge.getID().startswith(":")]
            way_edges = {}
            for way_id in _huce_osm_way_ids():
                way_edges[way_id] = [edge_id for edge_id in sumo_edge_ids
                                     if edge_id.lstrip("-").split("#", 1)[0] == way_id]
            for plan in self.incidents:
                if not way_edges.get(plan["edge_id"]):
                    plan["state"] = "unavailable"
            active_incidents = {}
            with self.cv:
                self.snapshot["state"] = "running"
            last_publish = 0.0
            while conn.simulation.getMinExpectedNumber() > 0 and conn.simulation.getTime() < settings["duration"]:
                with self.cv:
                    while self.paused and not self.stop_requested:
                        self.snapshot["state"] = "paused"
                        self.cv.wait(0.2)
                    if self.stop_requested:
                        break
                conn.simulationStep()
                time.sleep(max(0.0, 1.0 / settings["speed"] - 0.01))
                now = time.monotonic()
                sim_time = conn.simulation.getTime()
                for plan in self.incidents:
                    is_active = (plan["state"] != "unavailable" and not plan.get("cancelled") and
                                  plan["start_s"] <= sim_time < plan["start_s"] + plan["duration_s"])
                    if is_active and plan["id"] not in active_incidents:
                        lanes = [f"{edge_id}_{lane}" for edge_id in way_edges.get(plan["edge_id"], [])
                                 for lane in range(conn.edge.getLaneNumber(edge_id))]
                        speeds = {lane: conn.lane.getMaxSpeed(lane) for lane in lanes}
                        for lane, limit in speeds.items():
                            conn.lane.setMaxSpeed(lane, limit * plan["speed_factor"])
                        active_incidents[plan["id"]] = speeds
                        plan["state"] = "active"
                    elif not is_active and plan["id"] in active_incidents:
                        for lane, limit in active_incidents.pop(plan["id"]).items():
                            conn.lane.setMaxSpeed(lane, limit)
                        if not plan.get("cancelled"):
                            plan["state"] = "finished"
                if now - last_publish >= 0.25:
                    vehicles = []
                    # Keep map payloads responsive; the counter below still reports the full fleet.
                    for vehicle_id in conn.vehicle.getIDList()[:350]:
                        try:
                            x, y = conn.vehicle.getPosition(vehicle_id)
                            lon, lat = net.convertXY2LonLat(x, y)
                            vehicles.append({"id": vehicle_id, "lat": lat, "lon": lon,
                                             "edge_id": conn.vehicle.getRoadID(vehicle_id),
                                             "speed_kmh": round(conn.vehicle.getSpeed(vehicle_id) * 3.6, 1)})
                        except Exception:
                            continue
                    with self.cv:
                        self.snapshot.update(state="running", time_s=round(sim_time, 1),
                                             vehicle_count=conn.vehicle.getIDCount(), vehicles=vehicles,
                                             departed=conn.simulation.getDepartedNumber(),
                                             arrived=conn.simulation.getArrivedNumber(), incidents=self.incidents)
                    last_publish = now
            with self.cv:
                self.snapshot.update(state="stopped" if self.stop_requested else "finished",
                                     time_s=round(conn.simulation.getTime(), 1) if conn else 0,
                                     departed=conn.simulation.getDepartedNumber() if conn else 0,
                                     arrived=conn.simulation.getArrivedNumber() if conn else 0,
                                     incidents=self.incidents)
        except Exception as error:
            with self.cv:
                self.snapshot.update(state="error", error=str(error))
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
