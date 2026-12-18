"""Experimental VCP geometry and end-of-day entry observations, never execution."""

from dataclasses import asdict, dataclass
from datetime import date
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean

from .screen import _history, load_screen_inputs, screen_universe


@dataclass(frozen=True)
class VcpProfile:
    profile_id: str
    lookback_sessions: int
    pivot_radius: int
    min_contractions: int
    max_contractions: int
    max_depth_ratio: float
    max_final_depth: float
    max_low_age: int
    dryup_sessions: int
    volume_baseline_sessions: int
    max_dryup_ratio: float
    breakout_volume_ratio: float
    max_breakout_extension: float

    def __post_init__(self):
        if not isinstance(self.profile_id, str) or not self.profile_id.strip():
            raise ValueError("A VCP profile_id is required")
        for key in ("lookback_sessions", "pivot_radius", "min_contractions", "max_contractions",
                    "max_low_age", "dryup_sessions", "volume_baseline_sessions"):
            if type(getattr(self, key)) is not int or getattr(self, key) < 1:
                raise ValueError(f"{key} must be a positive integer")
        if not 2 <= self.min_contractions <= self.max_contractions <= 6:
            raise ValueError("Declare between two and six contractions")
        if self.lookback_sessions < 2 * self.pivot_radius + 3 or self.max_low_age < self.pivot_radius:
            raise ValueError("VCP windows cannot confirm the requested pivots")
        for key in ("max_depth_ratio", "max_final_depth", "max_dryup_ratio", "max_breakout_extension"):
            value = getattr(self, key)
            if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value < 1:
                raise ValueError(f"{key} must be finite and in (0, 1)")
        value = self.breakout_volume_ratio
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 1:
            raise ValueError("breakout_volume_ratio must be finite and greater than one")

    @property
    def required_pre_sessions(self):
        return max(self.lookback_sessions, self.volume_baseline_sessions + self.dryup_sessions)


def _and(values):
    values = list(values)
    if any(v is False for v in values):
        return False
    return None if any(v is None for v in values) else True


def _pivots(bars, radius):
    """Strict local extremes become known only after `radius` subsequent sessions."""
    points, ambiguous = [], []
    for i in range(radius, len(bars) - radius):
        bar = bars[i]
        neighbors = bars[i - radius:i] + bars[i + 1:i + radius + 1]
        peak = all(bar.high > other.high for other in neighbors)
        trough = all(bar.low < other.low for other in neighbors)
        if peak and trough:
            ambiguous.append(bar.session.isoformat())
            continue
        if not peak and not trough:
            continue
        kind = "peak" if peak else "trough"
        point = {"kind": kind, "session": bar.session.isoformat(),
                 "confirmed_at": bars[i + radius].session.isoformat(),
                 "price": bar.high if peak else bar.low, "index": i}
        if points and points[-1]["kind"] == kind:
            better = point["price"] > points[-1]["price"] if peak else point["price"] < points[-1]["price"]
            if better:
                points[-1] = point
        else:
            points.append(point)
    return points, ambiguous


def _contractions(points):
    result = []
    for peak, trough in zip(points, points[1:]):
        if peak["kind"] == "peak" and trough["kind"] == "trough":
            result.append({"peak_session": peak["session"], "peak_confirmed_at": peak["confirmed_at"],
                           "low_session": trough["session"], "confirmed_at": trough["confirmed_at"],
                           "peak": peak["price"], "low": trough["price"],
                           "depth": (peak["price"] - trough["price"]) / peak["price"],
                           "duration_sessions": trough["index"] - peak["index"]})
    return result


def _shrinking(pairs, profile):
    return (len(pairs) >= profile.min_contractions
            and all(0 < p["depth"] < 1 for p in pairs)
            and all(right["depth"] <= left["depth"] * profile.max_depth_ratio
                    for left, right in zip(pairs, pairs[1:])))


def analyze_vcp(bars, *, sessions, as_of, profile):
    """Freeze a setup at t-1, then inspect bar t after its closing volume is known."""
    if type(as_of) is not date or not isinstance(profile, VcpProfile):
        raise ValueError("An explicit date and VcpProfile are required")
    sessions = list(sessions)
    if any(type(d) is not date for d in sessions):
        raise ValueError("Calendar must contain dates")
    days = [d for d in sessions if d <= as_of]
    if len(days) < 2 or days != sorted(set(days)) or days[-1] != as_of:
        raise ValueError("Calendar must be ordered, unique, and contain the evaluation session")
    by_date = _history(bars, set(days), as_of)
    previous = days[:-1]
    required = previous[-profile.required_pre_sessions:] + [as_of]
    missing = [d.isoformat() for d in required if d not in by_date]
    report = {"schema_version": 1, "report_kind": "experimental_vcp_entry_observation",
              "as_of": as_of.isoformat(), "setup_as_of": previous[-1].isoformat(),
              "profile": asdict(profile), "methodology_status": "draft_not_approved_for_backtesting",
              "status": "PASS", "issues": [], "setup": None, "trigger": None,
              "entry_pattern_match": None, "buy_signals_generated": False,
              "strategy_evaluation_performed": False,
              "timing": "Setup known at t-1 close; trigger observed at t close; no execution at t assumed"}
    if len(previous) < profile.required_pre_sessions or missing:
        report.update(status="INCOMPLETE", missing_required_sessions=missing)
        report["issues"].append("Insufficient complete pre-session history or evaluation bar")
        return report

    pre = [by_date[d] for d in previous]
    window = pre[-profile.lookback_sessions:]
    points, ambiguous = _pivots(window, profile.pivot_radius)
    pairs = _contractions(points)
    selected = pairs[-profile.max_contractions:]
    # Longest shrinking suffix ending at the most recent confirmed trough.
    # The breakout bar and its result never select a historical pattern.
    for size in range(min(len(pairs), profile.max_contractions), profile.min_contractions - 1, -1):
        candidate = pairs[-size:]
        if _shrinking(candidate, profile):
            selected = candidate
            break
    last = selected[-1] if selected else None
    pivot = last["peak"] if last else None
    final_low = last["low"] if last else None
    after_low = [b for b in pre if last and b.session.isoformat() > last["low_session"]]
    age = len(after_low) if last else None
    relevant_ambiguity = [d for d in ambiguous if selected and selected[0]["peak_session"] <= d <= previous[-1].isoformat()]
    dry = pre[-profile.dryup_sessions:]
    dry_baseline = pre[-profile.volume_baseline_sessions - profile.dryup_sessions:-profile.dryup_sessions]
    trigger_baseline = pre[-profile.volume_baseline_sessions:]

    def average_volume(items):
        return fmean(b.volume for b in items) if items and all(b.volume > 0 for b in items) else None

    dry_mean = average_volume(dry)
    normal_mean = average_volume(dry_baseline)
    trigger_mean = average_volume(trigger_baseline)
    dry_ratio = dry_mean / normal_mean if dry_mean is not None and normal_mean is not None else None
    current = by_date[as_of]
    volume_ratio = current.volume / trigger_mean if current.volume > 0 and trigger_mean is not None else None
    if any(v is None for v in (dry_ratio, volume_ratio)):
        report["issues"].append("Zero or unavailable volume cannot prove dry-up or expansion")
    if relevant_ambiguity:
        report["issues"].append("An outside bar has ambiguous peak/trough chronology in the setup")
    if report["issues"]:
        report["status"] = "INCOMPLETE"

    setup_criteria = [
        {"code": "contraction_count", "passed": profile.min_contractions <= len(selected) <= profile.max_contractions},
        {"code": "progressively_shallower", "passed": _shrinking(selected, profile)},
        {"code": "final_contraction_tight", "passed": last["depth"] <= profile.max_final_depth if last else None},
        {"code": "final_low_recent", "passed": age <= profile.max_low_age if age is not None else None},
        {"code": "pivot_not_previously_crossed", "passed": all(b.high <= pivot for b in after_low) if last else None},
        {"code": "final_low_not_undercut", "passed": all(b.low >= final_low for b in after_low) if last else None},
        {"code": "unambiguous_pivots", "passed": None if relevant_ambiguity else True},
        {"code": "dryup_inside_final_contraction", "passed": dry[0].session.isoformat() >= last["peak_session"] if last else None},
        {"code": "volume_dryup", "passed": dry_ratio <= profile.max_dryup_ratio if dry_ratio is not None else None},
    ]
    setup_match = _and(c["passed"] for c in setup_criteria)
    geometry_match = _and(c["passed"] for c in setup_criteria[:7])
    extension = current.close / pivot - 1 if pivot is not None else None
    trigger_criteria = [
        {"code": "close_crosses_frozen_pivot", "passed": pre[-1].close <= pivot < current.close if last else None},
        {"code": "volume_expansion", "passed": volume_ratio >= profile.breakout_volume_ratio if volume_ratio is not None else None},
        {"code": "extension_within_limit", "passed": 0 < extension <= profile.max_breakout_extension if extension is not None else None},
        {"code": "bar_above_final_low", "passed": current.low >= final_low if last else None},
    ]
    trigger_match = _and(c["passed"] for c in trigger_criteria)
    report["setup"] = {"as_of": previous[-1].isoformat(), "price_geometry_match": geometry_match,
                       "matched": setup_match, "pivot": pivot, "final_low": final_low,
                       "final_low_age_sessions": age, "confirmed_pivots": points,
                       "all_contractions": pairs, "selected_contractions": selected,
                       "ambiguous_pivot_sessions": relevant_ambiguity,
                       "dryup_average_volume": dry_mean, "dryup_baseline_volume": normal_mean,
                       "dryup_ratio": dry_ratio, "criteria": setup_criteria}
    report["trigger"] = {"as_of": as_of.isoformat(), "matched": trigger_match,
                         "close": current.close, "volume": current.volume,
                         "prior_average_volume": trigger_mean, "volume_ratio": volume_ratio,
                         "extension": extension, "criteria": trigger_criteria}
    report["entry_pattern_match"] = _and([setup_match, trigger_match])
    return report


def scan_universe_setups(histories, *, sessions, as_of, universe, trend_profile, profile):
    """Shared in-memory M04/M05 implementation; compute no fills or portfolio."""
    if not isinstance(profile, VcpProfile):
        raise ValueError("An explicit VcpProfile is required")
    trend = screen_universe(histories, sessions=sessions, as_of=as_of, universe=universe, profile=trend_profile)
    results = []
    for selection in trend["results"]:
        pattern = analyze_vcp(histories[selection["symbol"]], sessions=sessions, as_of=as_of, profile=profile)
        match = _and([selection["technical_match"], pattern["entry_pattern_match"]])
        results.append({"symbol": selection["symbol"], "security_id": selection["security_id"],
                        "technical_match": selection["technical_match"], "vcp": pattern,
                        "entry_candidate": match,
                        "decision": "REVIEW_FOR_NEXT_SESSION" if match else ("INCOMPLETE" if match is None else "REJECTED")})
    return {"schema_version": 1, "report_kind": "experimental_trend_and_vcp_screen",
            "status": "INCOMPLETE" if trend["status"] != "PASS" or any(r["vcp"]["status"] != "PASS" for r in results) else "PASS",
            "as_of": as_of.isoformat(), "methodology_status": "draft_not_approved_for_backtesting",
            "inputs": {}, "trend_screen": trend, "vcp_profile": asdict(profile),
            "entry_candidates": [r["symbol"] for r in results if r["entry_candidate"] is True],
            "results": results, "buy_signals_generated": False, "strategy_evaluation_performed": False,
            "execution_assumed": False,
            "limitations": ["Geometric candidates require independent human chart validation",
                            "M04 uses an experimental return percentile, not the IBD Rating",
                            "Today's final volume cannot justify an earlier same-day entry",
                            "No fundamentals, market regime, exits, sizing, fills or portfolio simulation",
                            "Profiles remain proposals; no dataset or benchmark is economically certified"]}


def scan_setup_files(prices_path, *, calendar_path, universe_path, profile_path, vcp_profile_path, as_of):
    """Combine M04 and M05 at t close, with frozen file fingerprints."""
    histories, sessions, universe, trend_profile, inputs = load_screen_inputs(
        prices_path, calendar_path=calendar_path, universe_path=universe_path,
        profile_path=profile_path, as_of=as_of)
    raw = Path(vcp_profile_path).read_bytes()
    config = json.loads(raw)
    if (not isinstance(config, dict) or type(config.get("schema_version")) is not int
            or config["schema_version"] != 1 or config.get("methodology_status") != "draft"):
        raise ValueError("VCP profile must declare schema_version 1 and methodology_status draft")
    parameters = config.get("parameters")
    if not isinstance(parameters, dict) or set(parameters) != set(VcpProfile.__dataclass_fields__):
        raise ValueError("Declare exactly the VcpProfile parameters")
    report = scan_universe_setups(histories, sessions=sessions, as_of=as_of, universe=universe,
                                  trend_profile=trend_profile, profile=VcpProfile(**parameters))
    inputs["vcp_profile"] = {"filename": Path(vcp_profile_path).name, "sha256": hashlib.sha256(raw).hexdigest()}
    report["inputs"] = inputs
    return report
