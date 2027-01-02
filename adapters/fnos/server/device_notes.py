"""Display-only metadata for current grants. No authentication or helper writes."""
import json
import os
import re
import stat
import tempfile
import unicodedata
from pathlib import Path

MAX_ENTRIES = 4096
MAX_BYTES = 1024 * 1024
KEY = re.compile(r'[0-9a-f]{64}\Z')


def valid_note(value):
    return (isinstance(value, str) and len(value) <= 64
            and not any(unicodedata.category(c).startswith('C') for c in value)
            and len(value.encode('utf-8')) <= 256)


def directory():
    # fnOS provides per-package persistent storage, not the installed code
    # directory. Never accept a path in an HTTP request.
    raw = os.environ.get('TRIM_PKGVAR', '')
    path = Path(raw)
    if not raw or not path.is_absolute():
        raise ValueError('package data unavailable')
    path = path.resolve(strict=True)
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError('unsafe package data directory')
    return path


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate note')
        result[key] = value
    return result


def load(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > MAX_BYTES):
            raise ValueError('unsafe note file')
        raw = stream.read(MAX_BYTES + 1)
    data = json.loads(raw, object_pairs_hook=unique)
    if (len(raw) > MAX_BYTES or not isinstance(data, dict) or len(data) > MAX_ENTRIES
            or any(not KEY.fullmatch(k) or not valid_note(v) or not v for k, v in data.items())):
        raise ValueError('invalid note data')
    return data


def store(path, notes):
    raw = json.dumps(notes, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(notes) > MAX_ENTRIES or len(raw) > MAX_BYTES:
        raise ValueError('note capacity exceeded')
    fd, name = tempfile.mkstemp(prefix='.device-notes-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        Path(name).unlink(missing_ok=True)


def update(key, value):
    if not KEY.fullmatch(key) or not valid_note(value):
        raise ValueError('invalid note')
    path = directory() / 'device-notes.json'
    notes = load(path)
    if value.strip():
        notes[key] = value.strip()
    else:
        notes.pop(key, None)
    store(path, notes)


def enrich(result):
    """Strip the private stable key in all cases, including a storage error."""
    try:
        notes = load(directory() / 'device-notes.json')
    except (OSError, ValueError, TypeError, RecursionError):
        notes = None
    for state in ('pending', 'authorized'):
        for row in result[state]:
            key = row.pop('noteKey', None)
            row['browserType'] = row.get('browserType', 'unknown')
            if state == 'authorized':
                row['note'] = notes.get(key, '') if notes is not None and key else None
                row['noteEditable'] = (notes is not None and key is not None
                                       and result.get('mode') == 'live'
                                       and result['capabilities']['revoke'] is True)
    result['notesAvailable'] = notes is not None
    return result
