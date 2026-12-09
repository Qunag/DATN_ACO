# Bologna App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run selectable same-OD fleets and road incidents through the existing B6 engine and visualize actual SUMO state in Flutter.

**Architecture:** A Flask blueprint owns one background simulation service. Optional fleet observation hooks publish decisions and snapshots without duplicating the routing algorithm. Flutter consumes `/api/bologna` alongside the existing API service.

**Tech Stack:** Python, Flask, SUMO/TraCI, Flutter, flutter_map, provider, http.

**Spec:** `docs/superpowers/specs/2026-11-21-bologna-app-design.md`

## Global Constraints

- Bologna network; passenger cars; one backend worker session; no new dependencies.
- N 1..5000; departure window 0..3600 seconds; seed 0..2147483647.
- Preserve batch B6 behavior, read-only API polling, and safe SUMO insertion.
- Compare only matched demand and fixed incident schedules; stopped runs are incomplete.

## Review Focus

- Concurrent starts and commands after shutdown must not act on a new session.
- Invalid numbers including booleans, NaN and unknown roads must fail before starting a worker.
- A stop while paused must terminate the owner and retain honest incomplete results.
- Multiple incident lifetimes must not restore a speed while another incident owns it.
- Polling must not replace a newer session or count route events as additional vehicles.

### Task 1: Backend simulation and API

**Files:** Create `scripts/osm/bologna.py`, `scripts/bologna_api.py`, `tests/test_bologna.py`; modify `scripts/osm/fleet.py`, `scripts/run_its_backend_server.py`.

**Interfaces:** `BolognaSimulation.topology/preview/start/snapshot/control/add_incident/clear_incident/wait`; `create_bologna_blueprint(runtime=None)`. Optional `run_policy(..., observer=None)` with `decision(...)` and `step(...)` hooks.

- [ ] Write failing validation, topology, exact-demand, matched comparison and pause/incident/stop integration tests.
- [ ] Run `python -B -m pytest tests/test_bologna.py -q` and inspect missing-feature failures.
- [ ] Implement lazy SUMO setup, projected topology, legal previews, generated demand, single-owner runtime and JSON blueprint.
- [ ] Run targeted tests and the full Python suite.

### Task 2: Flutter configuration and live map

**Files:** Create `lib/models/bologna_model.dart`, `lib/views/bologna_screen.dart`, `test/bologna_test.dart`; modify `lib/services/api_service.dart`, `lib/main.dart`.

**Interfaces:** Existing `ApiService.baseUrl`; add bounded JSON methods for Bologna network, routes, state, start, control and incidents. Typed road, route, vehicle and snapshot models.

- [ ] Write failing model/API/widget tests for road parameters, errors and same-OD configuration.
- [ ] Implement the map, form, incident editor, route distribution, vehicle tracking and lifecycle-safe polling.
- [ ] Run Flutter tests and analyze changed files; report pre-existing analyzer issues separately.

### Task 3: Verification and usage

**Files:** Update `traffic-simulation/README.md` and `ACO-app/README.md`.

- [ ] Run a real same-OD matched comparison with a fixed incident and verify raw TripInfo and logs.
- [ ] Run the full Python and Flutter suites and build Flutter web.
- [ ] Request an independent review, fix material findings, and document commands and limitations.

## Progress

- Baseline verification started before edits; existing B6 remains the routing authority.
