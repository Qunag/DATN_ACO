# Bologna same origin destination simulation

The user approved Bologna first, a shared B6 routing engine, selectable vehicle count for one origin and destination, and road incidents with road parameters.

Keep Flask, Flutter, flutter_map and the existing B6 fleet algorithm. Add an isolated `/api/bologna` API and make its Flutter screen the app home. Keep legacy endpoints available. Reuse the current checkout on `feature/BE`; no commit or publication is requested.

The network is `bologna/acosta/acosta_buslanes.net.xml`. Use its projection to return GPS polylines. Only offer passenger roads and legal turns. A generated demand file contains exactly N uniquely identified cars and a deterministic scheduled departure time per car. N is 1..5000, departure window 0..3600 simulation seconds, seed 0..2147483647. Zero window requests simultaneous departures while retaining SUMO's safe insertion queue. No background fleet is added to this custom scenario.

Run SUMO in one background worker per backend process. A single owner controls TraCI; HTTP handlers only read snapshots or enqueue commands. Support start, pause, resume and stop, with simulated-time pacing. Reject a second running session. Keep snapshots after completion and store demand, decisions, reroutes, incidents and TripInfo under `output/bologna/app`.

Routing decisions use unmodified B6 candidate search, probabilities and 60-second en-route review. Add optional observation hooks to fleet.run_policy, leaving batch callers unaffected. Display initial assignment counts separately from current/final routes and en-route events. Repeated reads never change assignments.

Incidents target one eligible directed road, all its lanes, with positive duration and speed factor strictly between 0 and 1. Preserve the four B6 severity presets. Reject overlapping intervals on the same road. Apply and restore speeds in the worker; cancellation restores active lanes. Allow incidents planned before start and interactive incidents in a single-policy run. Compare runs execute original then adaptive with exactly the same demand and fixed incident schedule; disallow schedule changes during comparison.

API: GET network, POST routes, GET state, POST start, POST control, POST incidents, POST incidents/<id>/clear, under /api/bologna. Invalid inputs return JSON 400, active-session conflicts 409, missing runtime/network 503. Return true counts for requested, waiting insertion, active, arrived, teleports and rejected routes. Final summaries include scheduled-start-to-arrival time and only mark complete when every requested vehicle finishes. Stopped runs remain incomplete.

Flutter: render Bologna roads, tap to select origin/destination/inspect an incident road, preview route alternatives, set count/window/seed/policy/simulation speed, plan incidents, run and control the session, and follow a selected simulated vehicle. Show route colors and counts, measured road properties and traffic, incident state, recent per-vehicle decisions, final metrics and paired results. Poll at a bounded interval without overlapping requests; show errors and distinguish simulated traffic from real GPS.

Out of scope: GPS/voice navigation outside Bologna, lane closures, background traffic, new infrastructure or routing dependencies, and claiming B6's measured gain for the new demand.
