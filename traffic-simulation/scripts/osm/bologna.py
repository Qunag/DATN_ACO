"""One SUMO owner for the interactive Bologna same-OD experiment."""
import copy
import csv
import hashlib
import json
import math
import os
import shutil
import sys
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from pathlib import Path

from scripts.convert_osm_to_web import utm48_to_latlon
from scripts.osm.fleet import FleetPaths, _trip_summary, route_probabilities, run_policy, switch_probability
from scripts.osm.incidents import RoadIncident, _roads

ROOT = Path(__file__).resolve().parents[2]
SCENARIO = ROOT / 'scenarios/sumo-scenarios/bologna/acosta'


def sumo_modules():
    home = os.environ.get('SUMO_HOME')
    binary = shutil.which('sumo')
    if not home and binary:
        home = str(Path(binary).resolve().parents[1])
    if home and str(Path(home) / 'tools') not in sys.path:
        sys.path.append(str(Path(home) / 'tools'))
    try:
        import sumolib
        import traci
        return sumolib, traci
    except ImportError as exc:
        raise RuntimeError('Không tìm thấy SUMO. Hãy cài SUMO và đặt SUMO_HOME.') from exc


def number(data, key, default, low, high, integer=False):
    value = data.get(key, default)
    if (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
            or not low <= value <= high or (integer and int(value) != value)):
        raise ValueError(f'{key} phải là {"số nguyên" if integer else "số hữu hạn"} từ {low} đến {high}.')
    return int(value) if integer else float(value)


class BolognaSimulation:
    def __init__(self, net_file=None, output_root=None):
        self.net_file = Path(net_file or SCENARIO / 'acosta_buslanes.net.xml')
        self.output_root = Path(output_root or ROOT / 'output/bologna/app')
        self.net = None
        self.cv = threading.Condition(threading.RLock())
        self.thread = None
        self.run_dir = None
        self._snapshot = dict(state='idle', time_s=0, roads=[], vehicles=[], routes=[],
                              incidents=[], decisions=[], comparison=[], metrics={})
        self.plans = []
        self.events = {}
        self.stop_requested = self.paused = False

    def _network(self):
        with self.cv:
            if self.net is not None:
                return
            if not self.net_file.is_file():
                raise RuntimeError('Thiếu mạng Bologna. Hãy khởi tạo submodule scenarios/sumo-scenarios.')
            sumolib, _ = sumo_modules()
            self.net = sumolib.net.readNet(str(self.net_file))
            location = ET.parse(self.net_file).getroot().find('location')
            self.offset = tuple(float(v) for v in location.get('netOffset').split(','))
            projection = location.get('projParameter')
            zone = next(int(p.split('=')[1]) for p in projection.split() if p.startswith('+zone='))
            self.meridian = zone * 6 - 183
            self.paths = FleetPaths(self.net, 'passenger', 13.89)
            self.eligible = set(_roads(self.net, None))
            self.road_data = {}
            for eid in self.paths.times:
                edge = self.net.getEdge(eid)
                self.road_data[eid] = dict(edge_id=eid, name=edge.getName() or eid,
                    length_m=round(edge.getLength(), 2), lanes=edge.getLaneNumber(),
                    base_speed_limit_kmh=round(edge.getSpeed() * 3.6, 2),
                    points=[self.gps(x, y) for x, y in edge.getShape()], incident_allowed=eid in self.eligible)

    def gps(self, x, y):
        # Reuse the existing inverse UTM for this northern-hemisphere UTM network.
        return list(utm48_to_latlon(x - self.offset[0], y - self.offset[1], self.meridian))

    def topology(self):
        self._network()
        return dict(network='bologna-acosta', source='sumo', roads=list(self.road_data.values()),
                    default_origin='57[1]', default_destination='136',
                    center=self.gps(900, 650), max_vehicles=5000)

    def _base_route(self, origin, destination):
        self._network()
        if not isinstance(origin, str) or not isinstance(destination, str):
            raise ValueError('Điểm đi và đến phải là mã đoạn đường.')
        if origin not in self.road_data or destination not in self.road_data:
            raise ValueError('Điểm đi và đến phải là đoạn đường cho phép ô tô trong mạng Bologna.')
        if origin == destination:
            raise ValueError('Hãy chọn hai đoạn đường khác nhau.')
        edges, _ = self.net.getShortestPath(self.net.getEdge(origin), self.net.getEdge(destination),
                                            vClass='passenger')
        if not edges:
            raise ValueError('Không có đường đi hợp lệ theo chiều đã chọn.')
        return tuple(e.getID() for e in edges)

    def _route(self, edges):
        edges = tuple(edges)
        weights = self.paths.times
        estimated = weights[edges[0]] + sum(
            weights[b] + self.paths.turn_wait[a, b] for a, b in zip(edges, edges[1:]))
        return dict(route_id=hashlib.sha256(' '.join(edges).encode()).hexdigest()[:12], edges=list(edges),
                    length_m=round(sum(self.paths.lengths[e] for e in edges), 2),
                    estimated_s=round(estimated, 2),
                    initial_count=0, current_count=0)

    def preview(self, origin, destination):
        base = self._base_route(origin, destination)
        weights = {turn: self.paths.times[turn[1]] + self.paths.turn_wait[turn] for turn in self.paths.headway}
        candidates = self.paths.live_candidates(base, weights, set())
        costs = [self.paths.times[r[0]] + sum(weights[t] for t in zip(r, r[1:])) for r in candidates]
        suggested = route_probabilities(costs)
        adoption = switch_probability(costs[0], min(costs[1:])) if len(costs) > 1 else 0
        routes = []
        for i, (route, cost, chance) in enumerate(zip(candidates, costs, suggested)):
            routes.append(dict(self._route(route), estimated_s=round(cost, 2),
                recommendation_probability=chance, probability=chance * adoption + (1 - adoption if i == 0 else 0)))
        return dict(routes=routes, source='free_flow_estimate', origin=origin, destination=destination)

    def _incident(self, data, earliest=0):
        if not isinstance(data, dict):
            raise ValueError('Cấu hình tai nạn phải là một đối tượng JSON.')
        self._network()
        eid = data.get('edge_id')
        if not isinstance(eid, str) or eid not in self.eligible:
            raise ValueError('Tai nạn cần đoạn đường ô tô xuyên suốt dài ít nhất 50 m.')
        factor = number(data, 'speed_factor', .2, .001, .999)
        start = number(data, 'start_s', earliest, earliest, 21600)
        duration = number(data, 'duration_s', 1200, 1, 7200)
        if start + duration > 21600:
            raise ValueError('Tai nạn phải phục hồi trước khi kết thúc mô phỏng ở giây 21.600.')
        return dict(id=uuid.uuid4().hex[:12], edge_id=eid,
                    start_s=start, duration_s=duration,
                    speed_factor=factor, cancelled=False)

    @staticmethod
    def _check_overlap(plan, plans):
        if any(not p['cancelled'] and p['edge_id'] == plan['edge_id']
               and max(p['start_s'], plan['start_s']) < min(p['start_s'] + p['duration_s'],
                    plan['start_s'] + plan['duration_s']) for p in plans):
            raise ValueError('Đoạn đường đã có tai nạn trùng khoảng thời gian này.')

    def start(self, data):
        if not isinstance(data, dict):
            raise ValueError('Yêu cầu phải là một đối tượng JSON.')
        with self.cv:
            if self.thread and self.thread.is_alive():
                raise RuntimeError('Một phiên mô phỏng đang chạy. Hãy dừng phiên đó trước.')
            origin, destination = data.get('origin'), data.get('destination')
            base = self._base_route(origin, destination)
            policy = data.get('policy', 'adaptive')
            if policy not in ('original', 'adaptive', 'compare'):
                raise ValueError('policy phải là original, adaptive hoặc compare.')
            settings = dict(origin=origin, destination=destination, policy=policy,
                count=number(data, 'count', 100, 1, 5000, True),
                departure_window_s=number(data, 'departure_window_s', 300, 0, 3600),
                seed=number(data, 'seed', 51, 0, 2147483647, True),
                speed=number(data, 'speed', 20, .1, 1000))
            incidents = data.get('incidents', [])
            if not isinstance(incidents, list) or len(incidents) > 100:
                raise ValueError('incidents phải là danh sách tối đa 100 sự cố.')
            plans = []
            for row in incidents:
                plan = self._incident(row)
                self._check_overlap(plan, plans)
                plans.append(plan)
            self.settings = settings
            self.initial_plans = plans
            self.stop_requested = self.paused = False
            self.run_dir = self.output_root / (datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:8])
            self._snapshot = dict(state='starting', time_s=0, roads=[], vehicles=[], routes=[],
                incidents=copy.deepcopy(plans), decisions=[], comparison=[], metrics={}, config=settings,
                session_id=self.run_dir.name, source='sumo', policy=policy)
            self.thread = threading.Thread(target=self._run, args=(base,), daemon=True)
            self.thread.start()
            return copy.deepcopy(self._snapshot)

    def snapshot(self):
        with self.cv:
            return copy.deepcopy(self._snapshot)

    def wait(self, timeout=30):
        thread = self.thread
        if thread:
            thread.join(timeout)
            return not thread.is_alive()
        return True

    def control(self, action):
        if action not in ('pause', 'resume', 'stop'):
            raise ValueError('Lệnh phải là pause, resume hoặc stop.')
        with self.cv:
            if not self.thread or not self.thread.is_alive():
                if action == 'stop':
                    return self.snapshot()
                raise RuntimeError('Không có phiên đang chạy.')
            if action == 'stop':
                self.stop_requested = True
            else:
                self.paused = action == 'pause'
            self.cv.notify_all()
            return self.snapshot()

    def add_incident(self, data):
        with self.cv:
            if not self.thread or not self.thread.is_alive() or self._snapshot['state'] == 'starting':
                raise RuntimeError('Hãy chờ phiên mô phỏng sẵn sàng.')
            if self.settings['policy'] == 'compare':
                raise RuntimeError('Đối chứng giữ nguyên lịch tai nạn đã cấu hình trước khi chạy.')
            plan = self._incident(data, self._snapshot['time_s'])
            self._check_overlap(plan, self.plans)
            self.plans.append(plan)
            self.cv.notify_all()
            return copy.deepcopy(plan)

    def clear_incident(self, incident_id):
        with self.cv:
            if not self.thread or not self.thread.is_alive():
                raise RuntimeError('Không có phiên đang chạy.')
            if self.settings['policy'] == 'compare':
                raise RuntimeError('Đối chứng giữ nguyên lịch tai nạn.')
            plan = next((p for p in self.plans if p['id'] == incident_id), None)
            if plan is None:
                raise ValueError('Không tìm thấy tai nạn.')
            plan['cancelled'] = True
            self.cv.notify_all()
            return dict(id=incident_id, cancelled=True)

    def _run(self, base):
        conn = None
        try:
            sumolib, traci = sumo_modules()
            self.run_dir.mkdir(parents=True)
            demand = ET.Element('routes')
            ET.SubElement(demand, 'vType', id='demo-car', vClass='passenger', maxSpeed='13.89', speedFactor='1')
            ET.SubElement(demand, 'route', id='baseline', edges=' '.join(base))
            self.departures = {}
            for i in range(self.settings['count']):
                depart = round(i * self.settings['departure_window_s'] / self.settings['count'], 6)
                vid = f'demo-{i:05d}'
                self.departures[vid] = depart
                ET.SubElement(demand, 'vehicle', id=vid, type='demo-car', route='baseline',
                              depart=str(depart), departLane='best', departSpeed='max')
            demand_file = self.run_dir / 'demand.rou.xml'
            ET.ElementTree(demand).write(demand_file, encoding='utf-8', xml_declaration=True)
            (self.run_dir / 'config.json').write_text(json.dumps(dict(self.settings,
                incidents=self.initial_plans), ensure_ascii=False, indent=2), encoding='utf-8')
            comparisons = []
            policies = ('original', 'adaptive') if self.settings['policy'] == 'compare' else (self.settings['policy'],)
            for policy in policies:
                if self.stop_requested:
                    break
                out = self.run_dir / policy
                out.mkdir()
                self.plans = copy.deepcopy(self.initial_plans)
                self.events, self.registry, self.cars, self.recent = {}, {}, {}, []
                self.last_publish = 0
                self.arrived_ids = set()
                extras = [self.net_file.parent / name for name in ('acosta_tls.add.xml', 'acosta_bus_stops.add.xml')]
                cmd = [sumolib.checkBinary('sumo'), '-n', str(self.net_file), '-r', str(demand_file),
                    '--seed', str(self.settings['seed']), '--max-depart-delay', '-1', '--route-steps', '0',
                    '--tripinfo-output', str(out / 'tripinfo.xml.gz'),
                    '--tripinfo-output.write-unfinished', 'true', '--tripinfo-output.write-undeparted', 'true',
                    '--log', str(out / 'sumo.log'), '--no-step-log', 'true', '--duration-log.disable', 'true']
                if all(p.is_file() for p in extras):
                    cmd.extend(('-a', ','.join(map(str, extras))))
                label = f'bologna-{self.run_dir.name}-{policy}'
                traci.start(cmd, label=label, doSwitch=False)
                conn = traci.getConnection(label)
                self.incident_file = (out / 'interactive-incidents.csv').open('w', encoding='utf-8', newline='')
                self.incident_log = csv.writer(self.incident_file)
                self.incident_log.writerow(('event', 'time_s', 'edge', 'lane', 'before_mps', 'after_mps', 'incident_id'))
                plan_path = out / 'incident-plan.csv'
                with plan_path.open('w', encoding='utf-8', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=('id', 'edge_id', 'start_s', 'duration_s', 'speed_factor'))
                    writer.writeheader()
                    writer.writerows({key: plan[key] for key in writer.fieldnames} for plan in self.plans)
                self.logged_plans = {plan['id'] for plan in self.plans}
                with self.cv:
                    self._snapshot.update(state='paused' if self.paused else 'running', time_s=0,
                        policy=policy, comparison=copy.deepcopy(comparisons))
                try:
                    starts, arrivals, drained, teleported, details = run_policy(conn, self.net, {}, out,
                        policy, self.settings['seed'], 21600, observer=self)
                finally:
                    conn.close()
                    conn = None
                    self.incident_file.close()
                totals, _ = _trip_summary(out / 'tripinfo.xml.gz', starts, arrivals, drained, teleported)
                totals['complete'] = bool(totals['complete'] and totals['requested'] == self.settings['count'])
                result = dict(policy=policy, **totals, **details)
                comparisons.append(result)
                with (self.run_dir / 'summary.csv').open('a', encoding='utf-8', newline='') as f:
                    writer = csv.DictWriter(f, fieldnames=result)
                    if f.tell() == 0:
                        writer.writeheader()
                    writer.writerow(result)
                with self.cv:
                    self._snapshot.update(metrics=dict(self._snapshot['metrics'], **result), comparison=copy.deepcopy(comparisons))
                if not drained:
                    break
            with self.cv:
                complete = len(comparisons) == len(policies) and all(r['complete'] for r in comparisons)
                self._snapshot['state'] = 'stopped' if self.stop_requested else 'finished' if complete else 'incomplete'
        except Exception as exc:
            with self.cv:
                self._snapshot.update(state='error', error=str(exc))
        finally:
            if conn is not None:
                conn.close()

    def decision(self, vehicle, now, current, selected, action, options, phase):
        previous = self.cars.get(vehicle)
        prefix = ()
        if previous and current[0] in previous['edges']:
            prefix = tuple(previous['edges'][:previous['edges'].index(current[0])])
        full = (*prefix, *selected)
        route = self._route(full)
        self.registry.setdefault(route['route_id'], route)
        detail = dict(vehicle_id=vehicle, time_s=now, phase=phase, action=action,
                      route_id=route['route_id'], edges=list(full), options=json.loads(options) if options else [])
        self.cars[vehicle] = dict(detail, initial_route_id=previous['initial_route_id'] if previous else route['route_id'])
        self.recent.append(detail)
        self.recent = self.recent[-200:]

    def _update_incidents(self, conn, now):
        changed = False
        for plan in self.plans:
            if plan['id'] not in self.logged_plans:
                with (self.run_dir / self._snapshot['policy'] / 'incident-plan.csv').open('a', encoding='utf-8', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=('id', 'edge_id', 'start_s', 'duration_s', 'speed_factor'))
                    writer.writerow({key: plan[key] for key in writer.fieldnames})
                self.logged_plans.add(plan['id'])
            event = self.events.get(plan['id'])
            if event is None and not plan['cancelled']:
                event = RoadIncident(self.net, self.settings['seed'], start=plan['start_s'],
                    duration=plan['duration_s'], speed_factor=plan['speed_factor'], edge=plan['edge_id'])
                self.events[plan['id']] = event
            if event is None:
                continue
            if plan['cancelled']:
                event.end = min(event.end, now)
                event.start = min(event.start, event.end)
            rows = event.update(conn, now)
            changed |= bool(rows)
            self.incident_log.writerows((*row, plan['id']) for row in rows)
        if changed:
            self.incident_file.flush()
        return changed

    def step(self, conn, now, counts):
        deadline = time.monotonic() + 1 / self.settings['speed']
        with self.cv:
            self.arrived_ids.update(conn.simulation.getArrivedIDList())
            while True:
                changed = self._update_incidents(conn, now)
                if changed or self.paused or time.monotonic() - self.last_publish >= .25 or conn.simulation.getMinExpectedNumber() == 0:
                    self._publish(conn, now, counts)
                if self.stop_requested:
                    self._publish(conn, now, counts)
                    return False
                if self.paused:
                    self.cv.wait(.1)
                else:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return True
                    self.cv.wait(remaining)

    def _publish(self, conn, now, counts):
        roads, observed = [], {}
        active_edges = {p['edge_id'] for p in self.plans if p['id'] in self.events and self.events[p['id']].active}
        for eid, road in self.road_data.items():
            speed = max(0, conn.edge.getLastStepMeanSpeed(eid))
            observed[eid] = speed
            roads.append(dict(edge_id=eid, speed_kmh=round(speed * 3.6, 2),
                speed_limit_kmh=round(max(conn.lane.getMaxSpeed(l.getID()) for l in self.net.getEdge(eid).getLanes()) * 3.6, 2),
                vehicles=conn.edge.getLastStepVehicleNumber(eid),
                halting=conn.edge.getLastStepHaltingNumber(eid), incident_active=eid in active_edges))
        vehicles = []
        active_ids = conn.vehicle.getIDList()
        marker_stride = max(1, math.ceil(self.settings['count'] / 350))
        # shortcut: publish a stable marker sample of at most 350 cars, add vehicle lookup when full-fleet inspection is needed.
        for vid in active_ids:
            record = self.cars.get(vid)
            if not record:
                continue
            suffix = vid.rsplit('-', 1)[-1]
            if suffix.isdigit() and int(suffix) % marker_stride:
                continue
            x, y = conn.vehicle.getPosition(vid)
            route = conn.vehicle.getRoute(vid)
            index = max(0, conn.vehicle.getRouteIndex(vid))
            tail = [e for e in route[index:] if e in self.road_data]
            position = conn.vehicle.getLanePosition(vid)
            remaining_m = max(0, sum(self.paths.lengths[e] for e in tail) - position)
            remaining_s = sum(self.paths.lengths[e] / max(1, observed[e]) for e in tail)
            next_edge = tail[1] if len(tail) > 1 else None
            direction = None
            if len(tail) > 1:
                outgoing = self.net.getEdge(tail[0]).getAllowedOutgoing('passenger')
                connections = outgoing.get(self.net.getEdge(tail[1]), [])
                direction = connections[0].getDirection() if connections else None
            vehicles.append(dict(vehicle_id=vid, edge_id=conn.vehicle.getRoadID(vid),
                points=self.gps(x, y), speed_kmh=round(conn.vehicle.getSpeed(vid) * 3.6, 2),
                route_id=record['route_id'], initial_route_id=record['initial_route_id'],
                remaining_m=round(remaining_m, 1), estimated_remaining_s=round(remaining_s, 1),
                next_edge=next_edge, turn=direction,
                last_decision={key: record[key] for key in ('time_s', 'phase', 'action', 'route_id')}))
        initial = Counter(c['initial_route_id'] for c in self.cars.values())
        current = Counter(c['route_id'] for c in self.cars.values())
        routes = [dict(r, initial_count=initial[rid], current_count=current[rid]) for rid, r in self.registry.items()]
        due = sum(t <= now for t in self.departures.values())
        metrics = dict(counts, requested=self.settings['count'], active=len(active_ids),
            waiting_insertion=max(0, due - counts['departed']),
            scheduled=self.settings['count'] - due, complete=False)
        incidents = [dict(p, state='cancelled' if p['cancelled'] else
            'active' if p['edge_id'] in active_edges and self.events.get(p['id']) and self.events[p['id']].active else
            'finished' if now >= p['start_s'] + p['duration_s'] else 'scheduled') for p in self.plans]
        self._snapshot.update(state='paused' if self.paused else 'running', time_s=now,
            roads=roads, vehicles=vehicles, routes=routes, incidents=incidents,
            decisions=copy.deepcopy(self.recent), metrics=metrics)
        self.last_publish = time.monotonic()
