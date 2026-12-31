import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:provider/provider.dart';

import '../services/api_service.dart';

class BolognaScreen extends StatefulWidget {
  const BolognaScreen({super.key, this.hanoiHuce = false});

  final bool hanoiHuce;

  @override
  State<BolognaScreen> createState() => _BolognaScreenState();
}

class _BolognaScreenState extends State<BolognaScreen> {
  static const _bolognaCenter = LatLng(44.498, 11.337);
  static const _hanoiCenter = LatLng(21.003304, 105.843209);
  final _mapController = MapController();
  final _count = TextEditingController(text: '100');
  final _window = TextEditingController(text: '300');
  final _seed = TextEditingController(text: '51');
  final _speed = TextEditingController(text: '20');
  final _incidentStart = TextEditingController(text: '900');
  final _incidentDuration = TextEditingController(text: '1200');

  List<Map<String, dynamic>> _roads = [];
  List<Map<String, dynamic>> _previewRoutes = [];
  final List<Map<String, dynamic>> _plannedIncidents = [];
  Map<String, dynamic> _snapshot = {'state': 'idle', 'metrics': {}};
  String _origin = '57[1]';
  String _destination = '136';
  String? _selectedRoad;
  String? _selectedVehicle;
  String _pick = 'inspect';
  String _policy = 'adaptive';
  String _severity = 'Nặng';
  bool _loadingNetwork = true;
  bool _panelVisible = true;
  bool _busy = false;
  bool _refreshing = false;
  int _previewRequest = 0;
  String? _error;
  Timer? _pollTimer;

  static Map<String, dynamic> _map(dynamic value) =>
      Map<String, dynamic>.from(value as Map);

  String get _state => _snapshot['state']?.toString() ?? 'idle';
  Map<String, dynamic> get _metrics =>
      _snapshot['metrics'] is Map ? _map(_snapshot['metrics']) : {};
  bool get _running =>
      _state == 'starting' || _state == 'running' || _state == 'paused';
  LatLng get _mapCenter => widget.hanoiHuce ? _hanoiCenter : _bolognaCenter;

  @override
  void initState() {
    super.initState();
    if (widget.hanoiHuce) _policy = 'original';
    _loadNetwork();
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    _count.dispose();
    _window.dispose();
    _seed.dispose();
    _speed.dispose();
    _incidentStart.dispose();
    _incidentDuration.dispose();
    super.dispose();
  }

  Future<void> _loadNetwork() async {
    try {
      final api = context.read<ApiService>();
      final data = widget.hanoiHuce
          ? await api.fetchHanoiHuceNetwork()
          : await api.fetchBolognaNetwork();
      if (!mounted) return;
      setState(() {
        _roads = (data['roads'] as List).map(_map).map((road) {
          if (!widget.hanoiHuce) return road;
          final points = road['points'] as List;
          var length = 0.0;
          for (var i = 1; i < points.length; i++) {
            final a = points[i - 1] as List;
            final b = points[i] as List;
            final dy = ((b[0] as num) - (a[0] as num)) * 110540;
            final dx = ((b[1] as num) - (a[1] as num)) * 111320 *
                math.cos(((a[0] as num) + (b[0] as num)) * math.pi / 360);
            length += math.sqrt(dx * dx + dy * dy);
          }
          final kind = road['highway']?.toString() ?? 'residential';
          return {
            ...road,
            'edge_id': road['id'].toString(),
            'name': (road['name']?.toString().isNotEmpty ?? false)
                ? road['name']
                : kind,
            'length_m': length.roundToDouble(),
            'lanes': road['lanes'] ?? 1,
            'base_speed_limit_kmh': switch (kind) {
              'motorway' => 80.0,
              'trunk' || 'primary' => 60.0,
              'secondary' => 50.0,
              'tertiary' => 40.0,
              _ => 30.0,
            },
            'incident_allowed': true,
          };
        }).toList();
        _origin = data['default_origin']?.toString() ?? _origin;
        _destination = data['default_destination']?.toString() ?? _destination;
        _loadingNetwork = false;
      });
      await _refreshState();
      if (!mounted) return;
      if (_running) {
        _startPolling();
      } else {
        _preview();
      }
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _error = _message(error);
        _loadingNetwork = false;
      });
    }
  }

  Future<void> _configureBackend() async {
    final api = context.read<ApiService>();
    final controller = TextEditingController(text: api.baseUrl);
    final saved = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Máy chủ backend'),
        content: TextField(
          controller: controller,
          keyboardType: TextInputType.url,
          decoration: const InputDecoration(
            labelText: 'Backend URL',
            hintText: 'http://192.168.1.15:8050',
            border: OutlineInputBorder(),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Hủy'),
          ),
          FilledButton(
            onPressed: () {
              api.setBaseUrl(controller.text);
              Navigator.pop(dialogContext, true);
            },
            child: const Text('Lưu'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (!mounted || saved != true) return;
    setState(() => _loadingNetwork = true);
    await _loadNetwork();
  }

  String _message(Object error) =>
      error.toString().replaceFirst(RegExp(r'^Exception: '), '');

  Future<void> _preview() async {
    final request = ++_previewRequest;
    if (_origin == _destination || _origin.isEmpty || _destination.isEmpty) {
      setState(() {
        _previewRoutes = [];
        _busy = false;
      });
      return;
    }
    setState(() => _busy = true);
    try {
      final api = context.read<ApiService>();
      final result = widget.hanoiHuce
          ? await api.previewHanoiHuceRoutes(_origin, _destination)
          : await api.previewBolognaRoutes(_origin, _destination);
      if (!mounted || request != _previewRequest) return;
      setState(() {
        _previewRoutes = (result['routes'] as List).map(_map).toList();
        _error = null;
      });
    } catch (error) {
      if (mounted && request == _previewRequest) {
        setState(() => _error = _message(error));
      }
    } finally {
      if (mounted && request == _previewRequest) {
        setState(() => _busy = false);
      }
    }
  }

  void _startPolling() {
    _pollTimer?.cancel();
    _refreshState();
    _pollTimer = Timer.periodic(const Duration(milliseconds: 700), (_) {
      _refreshState();
    });
  }

  Future<void> _refreshState() async {
    if (_refreshing) return;
    _refreshing = true;
    try {
      final api = context.read<ApiService>();
      final rawState = widget.hanoiHuce
          ? await api.fetchHanoiHuceState()
          : await api.fetchBolognaState();
      final state = widget.hanoiHuce ? _normalizeHanoiState(rawState) : rawState;
      if (!mounted) return;
      setState(() {
        _snapshot = state;
        _error = state['error']?.toString();
      });
      if (!_running) _pollTimer?.cancel();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    } finally {
      _refreshing = false;
    }
  }

  Map<String, dynamic> _normalizeHanoiState(Map<String, dynamic> state) {
    final vehicles = (state['vehicles'] as List? ?? const []).map((raw) {
      final vehicle = _map(raw);
      return {
        ...vehicle,
        'vehicle_id': vehicle['id']?.toString() ?? '',
        'points': [vehicle['lat'], vehicle['lon']],
        'edge_id': vehicle['edge_id']?.toString() ?? '',
        'next_edge': vehicle['next_edge'],
        'speed_kmh': vehicle['speed_kmh'] ?? 0,
      };
    }).toList();
    final incidents = (state['incidents'] as List? ?? const []).map((raw) {
      final incident = _map(raw);
      return {
        ...incident,
        'state': incident['state'] ?? 'scheduled',
        'id': incident['id'],
      };
    }).toList();
    return {
      ...state,
      'metrics': {
        'requested': state['requested'] ?? _count.text,
        'departed': state['departed'] ?? 0,
        'active': state['vehicle_count'] ?? 0,
        'arrived': state['arrived'] ?? 0,
        'rerouted': 0,
        'rerouted_en_route': 0,
        'teleported_vehicles': 0,
      },
      'vehicles': vehicles,
      'roads': state['roads'] ?? const [],
      'incidents': incidents,
      'routes': state['routes'] ?? const [],
      'decisions': state['decisions'] ?? const [],
    };
  }

  Future<void> _start() async {
    setState(() => _busy = true);
    try {
      final state = widget.hanoiHuce
          ? _normalizeHanoiState(
              await context.read<ApiService>().startHanoiHuceSimulation(
                count: int.parse(_count.text),
                departureWindowSeconds: double.parse(_window.text),
                seed: int.parse(_seed.text),
                speed: double.parse(_speed.text),
                incidents: List<Map<String, dynamic>>.of(_plannedIncidents),
              ),
            )
          : await context.read<ApiService>().startBolognaSimulation({
        'origin': _origin,
        'destination': _destination,
        'count': int.parse(_count.text),
        'departure_window_s': double.parse(_window.text),
        'seed': int.parse(_seed.text),
        'speed': double.parse(_speed.text),
        'policy': _policy,
        'incidents': List<Map<String, dynamic>>.of(_plannedIncidents),
      });
      if (!mounted) return;
      setState(() {
        _snapshot = state;
        _previewRoutes = [];
        _plannedIncidents.clear();
        _selectedVehicle = null;
        _error = null;
      });
      _startPolling();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _control(String action) async {
    try {
      final api = context.read<ApiService>();
      final rawState = widget.hanoiHuce
          ? await api.controlHanoiHuceSimulation(action)
          : await api.controlBolognaSimulation(action);
      final state = widget.hanoiHuce ? _normalizeHanoiState(rawState) : rawState;
      if (!mounted) return;
      setState(() => _snapshot = state);
      if (action != 'stop') _startPolling();
      if (action == 'stop') _refreshState();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    }
  }

  Future<void> _addIncident() async {
    final roadId = _selectedRoad;
    if (roadId == null) {
      setState(() => _error = 'Chọn một đoạn đường trên bản đồ trước.');
      return;
    }
    try {
      const presets = {'Nhẹ': .7, 'Vừa': .4, 'Nặng': .2, 'Rất nặng': .1};
      final incident = <String, dynamic>{
        'id': 'planned-${DateTime.now().microsecondsSinceEpoch}',
        'edge_id': roadId,
        'speed_factor': presets[_severity],
        'duration_s': double.parse(_incidentDuration.text),
        'state': 'scheduled',
      };
      if (_running) {
        incident.remove('id');
        incident.remove('state');
        if (widget.hanoiHuce) {
          await context.read<ApiService>().addHanoiHuceIncident(incident);
        } else {
          await context.read<ApiService>().addBolognaIncident(incident);
        }
        _startPolling();
      } else {
        incident['start_s'] = double.parse(_incidentStart.text);
        setState(() {
          _plannedIncidents.add(incident);
          _error = null;
        });
        return;
      }
      if (mounted) setState(() => _error = null);
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    }
  }

  Future<void> _clearIncident(String id) async {
    try {
      if (widget.hanoiHuce) {
        await context.read<ApiService>().clearHanoiHuceIncident(id);
      } else {
        await context.read<ApiService>().clearBolognaIncident(id);
      }
      _startPolling();
    } catch (error) {
      if (mounted) setState(() => _error = _message(error));
    }
  }

  Map<String, dynamic>? _road(String? id) {
    for (final road in _roads) {
      if (road['edge_id'] == id) return road;
    }
    return null;
  }

  List<LatLng> _roadPoints(Map<String, dynamic>? road) {
    if (road == null || road['points'] is! List) return [];
    return (road['points'] as List).map((raw) {
      final point = raw as List;
      return LatLng((point[0] as num).toDouble(), (point[1] as num).toDouble());
    }).toList();
  }

  List<LatLng> _routePoints(dynamic rawEdges) {
    final points = <LatLng>[];
    for (final edge in rawEdges as List? ?? const []) {
      final roadPoints = _roadPoints(_road(edge.toString()));
      for (final point in roadPoints) {
        if (points.isEmpty || points.last != point) points.add(point);
      }
    }
    return points;
  }

  LatLng _midpoint(String? id) {
    final points = _roadPoints(_road(id));
    if (points.isEmpty) return _mapCenter;
    return points[points.length ~/ 2];
  }

  double _distanceToSegment(LatLng point, LatLng a, LatLng b) {
    final cosLat = math.cos((a.latitude + b.latitude) * math.pi / 360);
    final ax = a.longitude * 111320 * cosLat;
    final ay = a.latitude * 110540;
    final bx = b.longitude * 111320 * cosLat;
    final by = b.latitude * 110540;
    final px = point.longitude * 111320 * cosLat;
    final py = point.latitude * 110540;
    final dx = bx - ax;
    final dy = by - ay;
    final square = dx * dx + dy * dy;
    final t = square == 0
        ? 0.0
        : (((px - ax) * dx + (py - ay) * dy) / square).clamp(0.0, 1.0);
    return math.sqrt(
      math.pow(px - ax - t * dx, 2) + math.pow(py - ay - t * dy, 2),
    );
  }

  void _pickRoad(LatLng point) {
    Map<String, dynamic>? nearest;
    var distance = double.infinity;
    for (final road in _roads) {
      final points = _roadPoints(road);
      for (var i = 1; i < points.length; i++) {
        final candidate = _distanceToSegment(point, points[i - 1], points[i]);
        if (candidate < distance) {
          distance = candidate;
          nearest = road;
        }
      }
    }
    if (nearest == null || distance > 70) {
      setState(() => _error = widget.hanoiHuce
          ? 'Chạm gần một đoạn đường trong mạng Hà Nội hơn.'
          : 'Chạm gần một đoạn đường trong mạng Bologna hơn.');
      return;
    }
    final id = nearest['edge_id'].toString();
    setState(() {
      _selectedRoad = id;
      if (_pick == 'origin') _origin = id;
      if (_pick == 'destination') _destination = id;
      _pick = 'inspect';
      _error = null;
    });
    if (_origin != _destination && !_running) _preview();
  }

  Color _roadColor(Map<String, dynamic> road, Map<String, dynamic> live) {
    if (live['incident_active'] == true) return const Color(0xFFDC2626);
    final speed = (live['speed_kmh'] as num?)?.toDouble() ?? 0;
    final limit =
        (live['speed_limit_kmh'] as num?)?.toDouble() ??
        (road['base_speed_limit_kmh'] as num?)?.toDouble() ??
        50;
    if ((live['halting'] as num? ?? 0) > 0 ||
        (speed > 0 && speed < limit * .35)) {
      return const Color(0xFFF59E0B);
    }
    return const Color(0xFF62727D);
  }

  @override
  Widget build(BuildContext context) {
    final liveRoads = <String, Map<String, dynamic>>{
      for (final road in (_snapshot['roads'] as List? ?? const []).map(_map))
        road['edge_id'].toString(): road,
    };
    final incidents = [
      ...(_snapshot['incidents'] as List? ?? const []).map(_map),
      if (!_running) ..._plannedIncidents,
    ];
    for (final incident in incidents.where((item) => item['state'] == 'active')) {
      liveRoads[incident['edge_id'].toString()] = const {'incident_active': true};
    }
    final vehicles = (_snapshot['vehicles'] as List? ?? const [])
        .map(_map)
        .toList();
    final decisions = (_snapshot['decisions'] as List? ?? const [])
        .map(_map)
        .toList();
    final routes = (_running || _state == 'finished')
        ? (_snapshot['routes'] as List? ?? const []).map(_map).toList()
        : _previewRoutes;

    return Scaffold(
      body: Stack(
        children: [
          FlutterMap(
            mapController: _mapController,
            options: MapOptions(
              initialCenter: _mapCenter,
              initialZoom: 13.5,
              minZoom: 11,
              maxZoom: 19,
              onTap: (_, point) => _pickRoad(point),
            ),
            children: [
              TileLayer(
                urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                userAgentPackageName: 'com.its.taco.flutter_its_app',
              ),
              const SimpleAttributionWidget(
                source: Text('© OpenStreetMap contributors'),
              ),
              PolylineLayer(
                polylines: [
                  for (final road in _roads)
                    if (_roadPoints(road).length > 1)
                      Polyline(
                        points: _roadPoints(road),
                        strokeWidth: road['edge_id'] == _selectedRoad ? 5 : 2.5,
                        color: _roadColor(
                          road,
                          liveRoads[road['edge_id']] ?? const {},
                        ).withValues(alpha: .7),
                      ),
                ],
              ),
              if (routes.isNotEmpty)
                PolylineLayer(
                  polylines: [
                    for (var i = 0; i < routes.length; i++)
                      if (_routePoints(routes[i]['edges']).length > 1)
                        Polyline(
                          points: _routePoints(routes[i]['edges']),
                          strokeWidth: i == 0 ? 6 : 4,
                          color: [
                            const Color(0xFF167D72),
                            const Color(0xFF536F9A),
                            const Color(0xFFD08A2D),
                          ][i % 3],
                        ),
                  ],
                ),
              PolylineLayer(
                polylines: [
                  for (final road in _roads)
                    if (incidents.any(
                      (i) =>
                          i['edge_id'] == road['edge_id'] &&
                          i['state'] == 'active',
                    ))
                      Polyline(
                        points: _roadPoints(road),
                        strokeWidth: 7,
                        color: const Color(0xFFDC2626),
                      ),
                ],
              ),
              MarkerLayer(
                markers: [
                  Marker(
                    point: _midpoint(_origin),
                    width: 36,
                    height: 36,
                    child: const Icon(
                      Icons.trip_origin,
                      color: Color(0xFF137C70),
                      size: 27,
                    ),
                  ),
                  Marker(
                    point: _midpoint(_destination),
                    width: 38,
                    height: 42,
                    child: const Icon(
                      Icons.location_on,
                      color: Color(0xFFB8443D),
                      size: 36,
                    ),
                  ),
                  // shortcut: render at most 350 car markers, add map clustering when full individual tracking is needed.
                  for (final vehicle in vehicles.take(350))
                    Marker(
                      point: _latLng(vehicle['points']),
                      width: 30,
                      height: 30,
                      child: GestureDetector(
                        onTap: () => setState(
                          () => _selectedVehicle = vehicle['vehicle_id']
                              .toString(),
                        ),
                        child: Icon(
                          Icons.directions_car,
                          color: vehicle['vehicle_id'] == _selectedVehicle
                              ? const Color(0xFF111827)
                              : const Color(0xFF167D72),
                          size: 22,
                        ),
                      ),
                    ),
                ],
              ),
            ],
          ),
          Positioned(
            top: 12,
            left: 12,
            right: 12,
            child: SafeArea(
              bottom: false,
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 14,
                    vertical: 10,
                  ),
                  child: Row(
                    children: [
                      const Icon(Icons.route, color: Color(0xFF167D72)),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              widget.hanoiHuce
                                  ? 'Mô phỏng điều phối Hà Nội – HUCE'
                                  : 'Mô phỏng điều phối Bologna',
                              style: TextStyle(fontWeight: FontWeight.bold),
                            ),
                            Text(
                              'SUMO • lưu lượng mô phỏng',
                              style: TextStyle(fontSize: 12),
                            ),
                          ],
                        ),
                      ),
                      IconButton(
                        tooltip: 'Cấu hình backend',
                        onPressed: _configureBackend,
                        icon: const Icon(Icons.settings),
                      ),
                      Chip(label: Text(_stateLabel(_state))),
                    ],
                  ),
                ),
              ),
            ),
          ),
          if (_panelVisible)
            Align(
              alignment: Alignment.bottomCenter,
              child: SafeArea(
                top: false,
                child: Container(
                  margin: const EdgeInsets.fromLTRB(10, 4, 10, 8),
                  constraints: BoxConstraints(
                    maxHeight: MediaQuery.sizeOf(context).height * .59,
                  ),
                  child: Card(
                    elevation: 8,
                    clipBehavior: Clip.antiAlias,
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Padding(
                          padding: const EdgeInsets.only(left: 14, top: 4),
                          child: Row(
                            children: [
                              const Icon(Icons.tune, size: 19),
                              const SizedBox(width: 8),
                              const Expanded(
                                child: Text(
                                  'Bảng điều chỉnh',
                                  style: TextStyle(fontWeight: FontWeight.w600),
                                ),
                              ),
                              IconButton(
                                tooltip: 'Ẩn bảng điều chỉnh',
                                onPressed: () =>
                                    setState(() => _panelVisible = false),
                                icon: const Icon(Icons.keyboard_arrow_down),
                              ),
                            ],
                          ),
                        ),
                        Flexible(
                          child: SingleChildScrollView(
                            padding: const EdgeInsets.all(14),
                            child: _buildPanel(
                              routes,
                              incidents,
                              vehicles,
                              liveRoads,
                              decisions,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            )
          else
            Positioned(
              right: 16,
              bottom: 16,
              child: SafeArea(
                child: FloatingActionButton.small(
                  tooltip: 'Hiện bảng điều chỉnh',
                  onPressed: () => setState(() => _panelVisible = true),
                  child: const Icon(Icons.tune),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _buildPanel(
    List<Map<String, dynamic>> routes,
    List<Map<String, dynamic>> incidents,
    List<Map<String, dynamic>> vehicles,
    Map<String, Map<String, dynamic>> liveRoads,
    List<Map<String, dynamic>> decisions,
  ) {
    final metrics = _metrics;
    final selectedRoad = _road(_selectedRoad);
    final selectedLive = liveRoads[_selectedRoad] ?? const <String, dynamic>{};
    final selectedCar = vehicles
        .where((v) => v['vehicle_id'] == _selectedVehicle)
        .firstOrNull;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                _loadingNetwork
                    ? (widget.hanoiHuce
                          ? 'Đang tải mạng Hà Nội – HUCE…'
                          : 'Đang tải mạng Bologna…')
                    : '${_roads.length} đoạn đường',
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
            ),
            if (_loadingNetwork || _busy)
              const SizedBox.square(
                dimension: 18,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
          ],
        ),
        const SizedBox(height: 10),
        const Text(
          'Chọn hai đoạn đường theo chiều lưu thông',
          style: TextStyle(fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: 6),
        Wrap(
          spacing: 6,
          children: [
            _pickButton('A  $_origin', 'origin'),
            _pickButton('B  $_destination', 'destination'),
            _pickButton('Tai nạn  ${_selectedRoad ?? "chọn đoạn"}', 'incident'),
          ],
        ),
        if (_pick != 'inspect')
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(
              'Chạm lên đoạn đường để chọn ${_pick == 'origin'
                  ? 'điểm A'
                  : _pick == 'destination'
                  ? 'điểm B'
                  : 'vị trí tai nạn'}.',
              style: const TextStyle(fontSize: 12, color: Color(0xFF53616A)),
            ),
          ),
        const SizedBox(height: 10),
        Row(
          children: [
            _numberField(_count, 'Số xe'),
            const SizedBox(width: 8),
            _numberField(_window, 'Thời gian phát xe (giây)'),
          ],
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            _numberField(_seed, 'Seed'),
            const SizedBox(width: 8),
            _numberField(_speed, 'Tốc độ mô phỏng ×'),
          ],
        ),
        const SizedBox(height: 8),
        DropdownButtonFormField<String>(
          initialValue: _policy,
          decoration: const InputDecoration(
            labelText: 'Chính sách',
            isDense: true,
            border: OutlineInputBorder(),
          ),
          items: [
            if (!widget.hanoiHuce)
              DropdownMenuItem(value: 'adaptive', child: Text('Adaptive B6')),
            DropdownMenuItem(
              value: 'original',
              child: Text(widget.hanoiHuce ? 'Tuyến gốc HUCE' : 'Giữ tuyến gốc'),
            ),
            if (!widget.hanoiHuce)
              DropdownMenuItem(
                value: 'compare',
                child: Text('So sánh hai chính sách'),
              ),
          ],
          onChanged: _running
              ? null
              : (value) => setState(() => _policy = value ?? 'adaptive'),
        ),
        const SizedBox(height: 8),
        if (!_running)
          Row(
            children: [
              OutlinedButton.icon(
                onPressed: _busy || _loadingNetwork ? null : _preview,
                icon: const Icon(Icons.alt_route),
                label: const Text('Xem tuyến'),
              ),
              const SizedBox(width: 8),
              FilledButton.icon(
                onPressed: _busy || _loadingNetwork ? null : _start,
                icon: const Icon(Icons.play_arrow),
                label: Text(
                  _policy == 'compare' ? 'Chạy đối chứng' : 'Chạy nhiều xe',
                ),
              ),
            ],
          )
        else
          Wrap(
            spacing: 8,
            children: [
              if (_state == 'running')
                OutlinedButton.icon(
                  onPressed: () => _control('pause'),
                  icon: const Icon(Icons.pause),
                  label: const Text('Tạm dừng'),
                ),
              if (_state == 'paused')
                FilledButton.icon(
                  onPressed: () => _control('resume'),
                  icon: const Icon(Icons.play_arrow),
                  label: const Text('Tiếp tục'),
                ),
              OutlinedButton.icon(
                onPressed: () => _control('stop'),
                icon: const Icon(Icons.stop),
                label: const Text('Dừng'),
              ),
            ],
          ),
        if (routes.isNotEmpty) ...[
          const SizedBox(height: 9),
          Text(
            _running
                ? 'Phân bố gán tuyến • xe đã phát'
                : 'Các tuyến đề xuất • ước tính thông thoáng',
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          for (var i = 0; i < routes.length; i++) _routeRow(routes[i], i),
        ],
        if (_running ||
            _state == 'finished' ||
            _state == 'stopped' ||
            _state == 'incomplete') ...[
          const Divider(height: 18),
          Wrap(
            spacing: 14,
            runSpacing: 4,
            children: [
              _metric(
                'Đã phát',
                '${metrics['departed'] ?? 0}/${metrics['requested'] ?? _count.text}',
              ),
              _metric('Đang chạy', '${metrics['active'] ?? 0}'),
              _metric('Chờ vào mạng', '${metrics['waiting_insertion'] ?? 0}'),
              _metric('Đã tới đích', '${metrics['arrived'] ?? 0}'),
              _metric(
                'Đổi tuyến',
                '${metrics['rerouted'] ?? 0} + ${metrics['rerouted_en_route'] ?? 0} giữa chuyến',
              ),
              _metric('Teleport', '${metrics['teleported_vehicles'] ?? 0} xe'),
              _metric(
                'Thời gian TB',
                '${_formatNumber(metrics['mean_s'])} giây',
              ),
              _metric('P95', '${_formatNumber(metrics['p95_s'])} giây'),
            ],
          ),
        ],
        const Divider(height: 18),
        Row(
          children: [
            const Expanded(
              child: Text(
                'Tai nạn theo đoạn đường',
                style: TextStyle(fontWeight: FontWeight.w600),
              ),
            ),
            if (selectedRoad != null)
              Text(
                '${selectedRoad['length_m']} m • ${selectedRoad['lanes']} làn',
                style: const TextStyle(fontSize: 12),
              ),
          ],
        ),
        if (selectedRoad != null)
          Text(
            '${selectedRoad['name']}  •  ${selectedRoad['base_speed_limit_kmh']} km/h • ${selectedRoad['edge_id']}',
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 12),
          ),
        if (selectedRoad != null && selectedLive.isNotEmpty)
          Text(
            'Hiện tại: ${selectedLive['speed_kmh']} km/h • ${selectedLive['vehicles']} xe • ${selectedLive['halting']} xe dừng',
            style: const TextStyle(fontSize: 12),
          ),
        const SizedBox(height: 6),
        Row(
          children: [
            Expanded(
              child: DropdownButtonFormField<String>(
                initialValue: _severity,
                decoration: const InputDecoration(
                  labelText: 'Mức độ',
                  isDense: true,
                  border: OutlineInputBorder(),
                ),
                items: const ['Nhẹ', 'Vừa', 'Nặng', 'Rất nặng']
                    .map(
                      (level) =>
                          DropdownMenuItem(value: level, child: Text(level)),
                    )
                    .toList(),
                onChanged: (value) => setState(() {
                  _severity = value ?? 'Nặng';
                  _incidentDuration.text = {
                    'Nhẹ': '300',
                    'Vừa': '600',
                    'Nặng': '1200',
                    'Rất nặng': '1800',
                  }[_severity]!;
                }),
              ),
            ),
            const SizedBox(width: 8),
            _numberField(_incidentDuration, 'Thời gian (giây)'),
            if (!_running) ...[
              const SizedBox(width: 8),
              _numberField(_incidentStart, 'Bắt đầu ở giây'),
            ],
          ],
        ),
        const SizedBox(height: 6),
        OutlinedButton.icon(
          onPressed: _selectedRoad == null || (_policy == 'compare' && _running)
              ? null
              : _addIncident,
          icon: const Icon(Icons.warning_amber),
          label: Text(
            _running
                ? 'Tạo tai nạn trên đoạn đã chọn'
                : 'Lưu tai nạn cho lần chạy',
          ),
        ),
        if (incidents.isNotEmpty) ...[
          const SizedBox(height: 4),
          for (final incident in incidents)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: Icon(
                Icons.warning,
                color: incident['state'] == 'active'
                    ? Colors.red
                    : Colors.orange,
              ),
              title: Text('${incident['edge_id']} • ${incident['state']}'),
              subtitle: Text(
                '${(100 * (incident['speed_factor'] as num)).round()}% tốc độ • ${incident['duration_s']} giây • từ giây ${incident['start_s'] ?? _snapshot['time_s'] ?? 0}',
              ),
              trailing:
                  _running &&
                      incident['state'] != 'cancelled' &&
                      incident['id'] != null
                  ? IconButton(
                      onPressed: () =>
                          _clearIncident(incident['id'].toString()),
                      icon: const Icon(Icons.clear),
                    )
                  : !_running &&
                        incident['id']?.toString().startsWith('planned-') ==
                            true
                  ? IconButton(
                      onPressed: () => setState(
                        () => _plannedIncidents.removeWhere(
                          (p) => p['id'] == incident['id'],
                        ),
                      ),
                      icon: const Icon(Icons.clear),
                    )
                  : null,
            ),
        ],
        if (_snapshot['comparison'] is List &&
            (_snapshot['comparison'] as List).length > 1) ...[
          const Divider(height: 18),
          const Text(
            'Kết quả đối chứng cùng demand',
            style: TextStyle(fontWeight: FontWeight.w600),
          ),
          for (final result in (_snapshot['comparison'] as List).map(_map))
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text(
                '${result['policy']}: ${result['arrived']}/${result['requested']} tới đích • TB ${_formatNumber(result['mean_s'])} giây • đổi tuyến ${result['rerouted']}',
                style: const TextStyle(fontSize: 12),
              ),
            ),
        ],
        if (decisions.isNotEmpty) ...[
          const Divider(height: 18),
          const Text(
            'Quyết định tuyến gần nhất',
            style: TextStyle(fontWeight: FontWeight.w600),
          ),
          for (final decision in decisions.reversed.take(5))
            Text(
              '${decision['vehicle_id']} • ${decision['phase']} • ${decision['action']} • giây ${decision['time_s']}',
              style: const TextStyle(fontSize: 12),
            ),
        ],
        if (selectedCar != null)
          ListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.directions_car, color: Color(0xFF167D72)),
            title: Text(selectedCar['vehicle_id'].toString()),
            subtitle: Text(
              '${selectedCar['edge_id']} → ${selectedCar['next_edge'] ?? 'đích'} • ${selectedCar['speed_kmh']} km/h • ${_formatNumber(selectedCar['estimated_remaining_s'])} giây còn lại',
            ),
            trailing: Text(
              selectedCar['last_decision']?['action']?.toString() ?? '',
            ),
          ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(
              _error!,
              style: const TextStyle(color: Color(0xFFB42318)),
            ),
          ),
      ],
    );
  }

  Widget _pickButton(String label, String mode) => ChoiceChip(
    label: Text(label),
    selected: _pick == mode,
    onSelected: (_) => setState(() => _pick = mode),
  );

  Widget _numberField(TextEditingController controller, String label) =>
      Expanded(
        child: TextField(
          controller: controller,
          enabled: !_running,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: InputDecoration(
            labelText: label,
            isDense: true,
            border: const OutlineInputBorder(),
          ),
        ),
      );

  Widget _routeRow(Map<String, dynamic> route, int index) {
    final pct = ((route['probability'] as num?)?.toDouble() ?? 0) * 100;
    return Padding(
      padding: const EdgeInsets.only(top: 4),
      child: Row(
        children: [
          Container(
            width: 9,
            height: 9,
            decoration: BoxDecoration(
              color: [
                const Color(0xFF167D72),
                const Color(0xFF536F9A),
                const Color(0xFFD08A2D),
              ][index % 3],
              shape: BoxShape.circle,
            ),
          ),
          const SizedBox(width: 7),
          Expanded(
            child: Text(
              '${_formatNumber(route['length_m'])} m • ${_formatNumber(route['estimated_s'])} giây',
              style: const TextStyle(fontSize: 12),
            ),
          ),
          if (_running)
            Text(
              '${route['initial_count'] ?? 0} gán đầu → ${route['current_count'] ?? 0} gán hiện',
              style: const TextStyle(fontSize: 12),
            )
          else
            Text(
              '${pct.toStringAsFixed(1)}% gán dự kiến',
              style: const TextStyle(fontSize: 12),
            ),
        ],
      ),
    );
  }

  Widget _metric(String label, String value) => RichText(
    text: TextSpan(
      style: const TextStyle(color: Color(0xFF37474F), fontSize: 12),
      children: [
        TextSpan(
          text: '$label: ',
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
        TextSpan(text: value),
      ],
    ),
  );

  static LatLng _latLng(dynamic raw) {
    final point = raw as List;
    return LatLng((point[0] as num).toDouble(), (point[1] as num).toDouble());
  }

  static String _formatNumber(dynamic value) {
    if (value == null) return '—';
    if (value is num && !value.isFinite) return '—';
    return value is num
        ? value.toStringAsFixed(value >= 100 ? 0 : 1)
        : value.toString();
  }

  static String _stateLabel(String state) => switch (state) {
    'idle' => 'Sẵn sàng',
    'starting' => 'Đang khởi động',
    'running' => 'Đang chạy',
    'paused' => 'Tạm dừng',
    'finished' => 'Hoàn tất',
    'incomplete' => 'Chưa hoàn tất',
    'stopped' => 'Đã dừng',
    'error' => 'Lỗi',
    _ => state,
  };
}
