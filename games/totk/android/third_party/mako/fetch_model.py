#!/usr/bin/env python3
"""Download the pinned noncommercial MAKO-FG model to an external import folder.

No model is committed or packed automatically. Keep LICENSE with downloaded files.
"""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request

HERE = Path(__file__).resolve().parent


def fetch(destination):
    pin = json.loads((HERE / 'release.json').read_text())
    base = f"https://huggingface.co/{pin['repository']}/resolve/{pin['revision']}/"
    # Check the full payload before writing any destination file.
    verified = {}
    for name, digest in pin['files'].items():
        with urllib.request.urlopen(base + name, timeout=60) as response:
            content = response.read((1 << 20) + 1)
        if len(content) > (1 << 20) or hashlib.sha256(content).hexdigest() != digest:
            raise ValueError(f'MAKO-FG checksum mismatch: {name}')
        verified[Path(name).name] = content
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    for name, content in verified.items():
        path = destination / name
        temporary = destination / (name + '.tmp')
        temporary.write_bytes(content)
        temporary.replace(path)
    print(f'Verified MAKO-FG {pin["version"]}: {destination}')
    print('MAKO FG by Eugenio Segala; CC BY-NC 4.0, non-commercial research and educational use only.')
    print('Experimental Bloodframe motion estimator; not the official MAKO runtime.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    fetch(parser.parse_args().out)
