"""Offline direct-pin/constraint consistency gate; not a vulnerability scanner or resolver."""
from pathlib import Path
import re


def pins(path):
    values = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith(('#','-c ')):
            continue
        match = re.fullmatch(r'([A-Za-z0-9_.-]+)(?:\[[A-Za-z0-9_,.-]+\])?==([A-Za-z0-9_.+!-]+)',line)
        if not match:
            raise ValueError('Dependency files must contain exact pins')
        name = re.sub(r'[-_.]+','-',match[1]).lower()
        if name in values:
            raise ValueError('Duplicate dependency pin')
        values[name] = match[2]
    return values


def check(requirements, constraints):
    required, locked = pins(requirements), pins(constraints)
    if not required or any(locked.get(name) != version for name,version in required.items()):
        raise ValueError('Direct dependency pins and constraints disagree')


def main():
    backend = Path(__file__).resolve().parents[1]
    check(backend/'requirements.txt',backend/'constraints.txt')
    print('Dependency pins and constraints agree')


if __name__ == '__main__':
    main()
