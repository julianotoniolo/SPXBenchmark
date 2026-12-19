"""Run the pinned MIT calculators in an isolated, network-disabled subprocess."""
import hashlib
import json
from pathlib import Path
import socket
import sys


def main():
    vendor = Path(__file__).resolve().parents[1]/"third_party/tradermonty_vcp"
    manifest_path = vendor/"UPSTREAM.json"
    raw = manifest_path.read_bytes()
    if len(sys.argv) != 2 or hashlib.sha256(raw).hexdigest() != sys.argv[1]:
        raise ValueError("Upstream manifest differs from the caller's checked receipt")
    manifest = json.loads(raw)
    for item in manifest["files"]:
        path = (vendor/item["local_path"]).resolve()
        if not path.is_relative_to(vendor):
            raise ValueError("Upstream file escapes vendor root")
        if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError("Changed pinned MIT file: "+item["local_path"])

    def no_network(*args, **kwargs):
        raise RuntimeError("This comparison uses local observations only")

    socket.socket = no_network
    socket.create_connection = no_network
    sys.path.insert(0, str(vendor/"upstream"))
    from calculators.vcp_pattern_calculator import calculate_vcp_pattern
    from calculators.volume_pattern_calculator import calculate_volume_pattern
    from calculators.execution_state import compute_execution_state
    request = json.loads(sys.stdin.read())
    output = []
    for record in request["records"]:
        history = record["history"]  # newest first; exact same window for both components
        pattern = calculate_vcp_pattern(history)
        volume = calculate_volume_pattern(history, pivot_price=pattern.get("pivot_price"),
                                         contractions=pattern.get("contractions"))
        pivot = pattern.get("pivot_price")
        last_low = (pattern.get("contractions") or [{}])[-1].get("low_price")
        price = history[0]["close"]
        ma200 = record["sma200"]
        state = (compute_execution_state((price/pivot-1)*100, price, record["sma50"], ma200,
                    (price/ma200-1)*100 if ma200 else None, last_low,
                    volume.get("breakout_volume_detected", False)) if pivot else
                 {"state": "UNAVAILABLE", "reasons": ["No observed pivot; do not manufacture a pre-breakout classification"]})
        output.append({"key": record["key"], "pattern": pattern, "volume": volume,
                       "execution_state_at_formation_close": state})
    print(json.dumps({"upstream_commit": manifest["commit"], "records": output}, allow_nan=False))


if __name__ == "__main__":
    main()
