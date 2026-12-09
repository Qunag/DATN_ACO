import csv
import gzip
import math
import time
import xml.etree.ElementTree as ET

import pytest
from flask import Flask

from scripts.bologna_api import create_bologna_blueprint
from scripts.osm.bologna import BolognaSimulation


@pytest.fixture
def runtime(tmp_path):
    service = BolognaSimulation(output_root=tmp_path)
    yield service
    service.control('stop')
    service.wait(15)


@pytest.fixture
def client(runtime):
    app = Flask(__name__)
    app.register_blueprint(create_bologna_blueprint(runtime))
    return app.test_client()


def config(**changes):
    return dict(origin='57[1]', destination='136', count=12, departure_window_s=6,
                seed=51, policy='adaptive', speed=1000, **changes)


def test_topology_and_preview_use_bologna_roads_and_legal_routes(client):
    network = client.get('/api/bologna/network').get_json()
    roads = {r['edge_id']: r for r in network['roads']}
    assert roads['57[1]']['length_m'] > 0
    assert roads['57[1]']['lanes'] >= 1
    lat, lon = roads['57[1]']['points'][0]
    assert 44 < lat < 45 and 11 < lon < 12
    result = client.post('/api/bologna/routes', json={'origin': '57[1]', 'destination': '136'})
    assert result.status_code == 200
    routes = result.get_json()['routes']
    assert routes and all(r['edges'][0] == '57[1]' and r['edges'][-1] == '136' for r in routes)
    assert math.isclose(sum(r['probability'] for r in routes), 1)


@pytest.mark.parametrize('field,value', [('count', 0), ('count', True), ('count', 1.5),
    ('count', 5001), ('departure_window_s', -1), ('departure_window_s', float('nan')),
    ('origin', 'missing'), ('destination', 'missing'), ('policy', 'invalid'),
    ('speed', 0), ('seed', -1)])
def test_invalid_start_does_not_launch_worker(client, field, value):
    body = config()
    body[field] = value
    response = client.post('/api/bologna/start', json=body)
    assert response.status_code == 400
    assert response.get_json()['error']
    assert client.get('/api/bologna/state').get_json()['state'] == 'idle'


def test_compare_finishes_exact_matched_demand_and_logs_real_trips(runtime):
    body = config()
    body.update(policy='compare', incidents=[dict(edge_id='38', start_s=5, duration_s=30, speed_factor=.2)])
    runtime.start(body)
    assert runtime.wait(45), runtime.snapshot()
    state = runtime.snapshot()
    assert state['state'] == 'finished', state
    assert len(state['comparison']) == 2
    for result in state['comparison']:
        assert result['requested'] == result['arrived'] == 12
        assert result['complete']
    root = runtime.run_dir
    trips = []
    for policy in ('original', 'adaptive'):
        with gzip.open(root / policy / 'tripinfo.xml.gz') as stream:
            rows = ET.parse(stream).getroot().findall('tripinfo')
        assert len(rows) == 12
        trips.append({r.get('id'): round(float(r.get('depart')) - float(r.get('departDelay')), 2) for r in rows})
        with (root / policy / 'incidents.csv').open() as stream:
            events = list(csv.DictReader(stream))
        assert {e['event'] for e in events} == {'start', 'restore'}
    assert trips[0] == trips[1]
    assert sum(r['initial_count'] for r in state['routes']) == 12
    assert runtime.snapshot() == state  # Polling cannot change routing decisions.


def test_pause_interactive_incident_restore_and_stop(runtime):
    body = config()
    body.update(count=100, speed=1, departure_window_s=300)
    runtime.start(body)
    deadline = time.monotonic() + 15
    while runtime.snapshot()['state'] == 'starting' and time.monotonic() < deadline:
        time.sleep(.02)
    runtime.control('pause')
    time.sleep(.15)
    before = runtime.snapshot()['time_s']
    time.sleep(.15)
    assert runtime.snapshot()['time_s'] == before
    event = runtime.add_incident(dict(edge_id='38', duration_s=60, speed_factor=.2))
    with pytest.raises(ValueError):
        runtime.add_incident(dict(edge_id='38', duration_s=30, speed_factor=.4))
    # Commands still execute while paused, without advancing simulation time.
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        road = next(r for r in runtime.snapshot()['roads'] if r['edge_id'] == '38')
        if road['incident_active']:
            break
        time.sleep(.02)
    assert road['speed_limit_kmh'] < road['base_speed_limit_kmh']
    runtime.clear_incident(event['id'])
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        road = next(r for r in runtime.snapshot()['roads'] if r['edge_id'] == '38')
        if not road['incident_active']:
            break
        time.sleep(.02)
    assert road['speed_limit_kmh'] == road['base_speed_limit_kmh']
    with pytest.raises(RuntimeError):
        runtime.start(body)
    runtime.control('stop')
    assert runtime.wait(15)
    state = runtime.snapshot()
    assert state['state'] == 'stopped'
    assert not state['metrics']['complete']
