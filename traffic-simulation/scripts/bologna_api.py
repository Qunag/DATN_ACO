"""JSON boundary for the Bologna simulation; SUMO commands stay in its worker."""
from flask import Blueprint, jsonify, request

from scripts.osm.bologna import BolognaSimulation


def create_bologna_blueprint(runtime=None):
    runtime = runtime or BolognaSimulation()
    api = Blueprint('bologna', __name__, url_prefix='/api/bologna')

    @api.errorhandler(ValueError)
    def invalid(exc):
        return jsonify(error=str(exc)), 400

    @api.errorhandler(RuntimeError)
    def unavailable(exc):
        message = str(exc)
        code = 503 if 'SUMO' in message or 'submodule' in message else 409
        return jsonify(error=message), code

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError('Yêu cầu phải là một đối tượng JSON.')
        return data

    @api.get('/network')
    def network():
        return jsonify(runtime.topology())

    @api.post('/routes')
    def routes():
        data = body()
        return jsonify(runtime.preview(data.get('origin'), data.get('destination')))

    @api.get('/state')
    def state():
        return jsonify(runtime.snapshot())

    @api.post('/start')
    def start():
        return jsonify(runtime.start(body())), 202

    @api.post('/control')
    def control():
        return jsonify(runtime.control(body().get('action')))

    @api.post('/incidents')
    def incident():
        return jsonify(runtime.add_incident(body())), 201

    @api.post('/incidents/<incident_id>/clear')
    def clear(incident_id):
        return jsonify(runtime.clear_incident(incident_id))

    return api
