"""Private stdio, one reviewed operation per message, no code/paths/keys payloads."""
import json

MAX_BYTES = 4096
OPS = {'bind', 'ready', 'show', 'practice', 'check', 'repeat', 'next', 'stop'}
PHASES = {'unbound', 'restore', 'ready', 'showing', 'demonstrated', 'practice', 'complete', 'stopped'}


def encode(value):
    data = (json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n').encode('utf-8')
    if len(data) > MAX_BYTES:
        raise ValueError('MESSAGE_TOO_LARGE')
    return data


def decode(data):
    if len(data) > MAX_BYTES or not data.endswith(b'\n'):
        raise ValueError('INVALID_FRAME')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('DUPLICATE_FIELD')
            result[key] = value
        return result
    value = json.loads(data.decode('utf-8'), object_pairs_hook=unique,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError('INVALID_JSON')))
    if type(value) is not dict:
        raise ValueError('INVALID_MESSAGE')
    return value


def request(value, previous=0):
    if set(value) != {'v', 'id', 'op', 'confirmed'} or value['v'] != 1 or type(value['v']) is not int:
        raise ValueError('INVALID_REQUEST')
    if type(value['id']) is not int or not previous < value['id'] <= 10000:
        raise ValueError('STALE_REQUEST')
    if type(value['op']) is not str or value['op'] not in OPS or type(value['confirmed']) is not bool:
        raise ValueError('INVALID_OPERATION')
    if value['op'] not in ('ready', 'next') and value['confirmed']:
        raise ValueError('UNEXPECTED_CONFIRMATION')
    return value


def response(value):
    if (set(value) != {'v', 'id', 'ok', 'view'} or type(value['v']) is not int
            or value['v'] != 1 or type(value['id']) is not int or not 1 <= value['id'] <= 10000
            or type(value['ok']) is not bool):
        raise ValueError('INVALID_RESPONSE')
    view = value['view']
    if type(view) is not dict or set(view) != {
        'index', 'total', 'phase', 'mode', 'title', 'explanation', 'restore', 'checked', 'message'
    }:
        raise ValueError('INVALID_VIEW')
    if (type(view['index']) is not int or not 0 <= view['index'] < 5
            or type(view['total']) is not int or view['total'] != 5
            or type(view['phase']) is not str or view['phase'] not in PHASES
            or type(view['mode']) is not str or view['mode'] not in {'demo', 'practice'}
            or view['checked'] is not None and type(view['checked']) is not bool):
        raise ValueError('INVALID_VIEW_STATE')
    if any(type(view[k]) is not str or len(view[k]) > 650 for k in ('title', 'explanation', 'restore', 'message')):
        raise ValueError('INVALID_VIEW_TEXT')
    return value
