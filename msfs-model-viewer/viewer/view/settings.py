"""Local settings. All relative paths start beside the settings file."""
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

HOME = Path(__file__).resolve().parents[1]
FILE = Path(os.environ.get('MSFS_VIEW_CONFIG', HOME / 'viewer.config.json')).resolve()


def path(value):
    if isinstance(value, Path):
        value = str(value)
    if not isinstance(value, str) or not value.strip():
        raise ValueError('give a non-empty folder name')
    return (FILE.parent / value).resolve()


def load():
    try:
        config = json.loads(FILE.read_text(encoding='utf-8-sig'))
        required = json.loads((HOME / 'viewer.config.example.json').read_text(encoding='utf8'))
        for key in required:
            if key not in config:
                raise ValueError(f'add {key} as shown in viewer.config.example.json')
        roots = config['roots']
        if not isinstance(roots, list) or not roots or not config['models']:
            raise ValueError('list at least one model and its allowed root')
        folders = [path(r) for r in roots]
        cache = path(config['cache'])
        if any(f == cache or f in cache.parents or cache in f.parents for f in folders):
            raise ValueError('keep the cache separate from allowed roots')
        for m in config['models']:
            for k in ['dir'] + (['base'] if m.get('base') else []):
                if not any(path(m[k]).is_relative_to(f) for f in folders):
                    raise ValueError('each model folder must be in roots')
            if not m['label'] or not m['model']:
                raise ValueError('give each model a label and model')
        if not 1 <= config['port'] <= 65535:
            raise ValueError('give a port from 1 to 65535')
        url = urlsplit(config['link_address'])
        if config['link_address'] and (url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment):
            raise ValueError('use a private HTTPS link without credentials or leave it empty')
        for k in [*config['states'], *config['parts']]:
            if not re.fullmatch('[a-zA-Z][a-zA-Z0-9_-]*', k):
                raise ValueError('use letters, digits, underscores or hyphens for keys')
        for state in config['states'].values():
            if not 0 <= state['default'] <= 1 or not isinstance(state['variables'], dict):
                raise ValueError('give each state a default between zero and one and a variables object')
        if 'all' in config['parts'] or any(not r['seeds'] or r['margin'] < 0 for r in config['parts'].values()):
            raise ValueError('use named parts with seeds and a nonnegative margin')
        if config['frame'] is not None:
            for key in ('sta_zero_z', 'wl_zero_y'):
                float(config['frame'][key])
        if not isinstance(config['private_nodes'], list) or any(not isinstance(x,str) or not x.strip() for x in config['private_nodes']):
            raise ValueError('private_nodes must be a list of patterns')
        return config
    except FileNotFoundError:
        raise SystemExit('Copy viewer.config.example.json to viewer.config.json and set roots and models.')
    except (OSError, KeyError, TypeError, AttributeError, ValueError) as exc:
        raise SystemExit(f'Check viewer.config.json against the example. {exc}') from None


CONFIG = load()
