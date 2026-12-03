from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
from zipfile import is_zipfile

from prepare_urfd import RAW

BASE = "https://fenix.ur.edu.pl/mkepski/ds/data"
SEQUENCES = [f"{event}-{index:02d}" for event, count in [("fall", 30), ("adl", 40)]
             for index in range(1, count + 1)]


def fetch(sequence):
    target = RAW / f"{sequence}-cam0-rgb.zip"
    url = f"{BASE}/{target.name}"
    head = subprocess.run(["curl", "-fsSLI", "--connect-timeout", "8", "--max-time", "15", url],
                          capture_output=True, text=True)
    sizes = re.findall(r"^content-length:\s*(\d+)\s*$", head.stdout, re.I | re.M)
    expected = int(sizes[-1]) if head.returncode == 0 and sizes and int(sizes[-1]) else None
    if target.exists() and is_zipfile(target) and (expected is None or target.stat().st_size == expected):
        return f"{sequence} reused {target.stat().st_size}"
    partial = target.with_suffix(".zip.part")
    if partial.exists() and expected and partial.stat().st_size > expected:
        partial.unlink()
    for attempt in range(2):
        if partial.exists() and is_zipfile(partial) and (expected is None or partial.stat().st_size == expected):
            break
        result = subprocess.run(["curl", "-fsSL", "--retry", "2", "--retry-delay", "2",
                                 "--connect-timeout", "15", "--max-time", "180",
                                 "-C", "-", "-o", str(partial), url],
                                capture_output=True, text=True)
        if result.returncode == 33 and partial.exists():
            partial.unlink()
        if partial.exists() and is_zipfile(partial) and (expected is None or partial.stat().st_size == expected):
            break
    else:
        return f"FAILED {sequence} {result.stderr.strip()}"
    partial.replace(target)
    return f"{sequence} downloaded {target.stat().st_size}"


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = []
        for result in pool.map(fetch, SEQUENCES):
            print(result, flush=True)
            results.append(result)
    if any(result.startswith("FAILED") for result in results):
        raise SystemExit(1)
