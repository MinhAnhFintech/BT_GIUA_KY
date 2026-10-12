"""Load versioned YAML and reject inconsistent research assumptions."""

from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_NAMES = ("universe", "scoring", "sector_metrics", "data_requirements", "sources", "backtest")


class MetricRule(BaseModel):
    """An explicit linear normalization rule; missing inputs remain unavailable."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    weight: float = Field(gt=0, le=1)
    lower: float
    upper: float
    direction: Literal["higher", "lower"]
    unit: str | None = None
    # FA documentation and guards (sector_metrics.yaml); all part of config_hash.
    plausible: tuple[float, float] | None = None
    own_history: bool = True
    source: Literal["vci", "computed"] | None = None
    inputs: list[str] = Field(default_factory=list)
    formula: str | None = None
    basis: str | None = None
    # TA: sessions needed before the indicator is defined (scoring.yaml).
    min_sessions: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def ordered_bounds(self) -> MetricRule:
        """Reject inverted or constant normalization ranges."""
        if self.lower >= self.upper:
            raise ValueError("Metric lower must be smaller than upper")
        if self.plausible is not None and self.plausible[0] >= self.plausible[1]:
            raise ValueError("Plausible range must be ordered")
        return self


def sector_rules(sector_metrics: dict[str, Any], sector: str) -> dict[str, MetricRule]:
    """Static indicator set of a sector (same rules for every symbol in it)."""
    name = sector_metrics["sector_sets"][sector]
    return {
        metric: MetricRule.model_validate(rule)
        for metric, rule in sector_metrics["sets"][name]["metrics"].items()
    }


class SelectedStock(BaseModel):
    """Candidate symbol, not evidence of VN30 membership."""

    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9]{2,4}$")
    sector: str


class UniverseConfig(BaseModel):
    """Universe constraints validated before any network request."""

    model_config = ConfigDict(extra="forbid")
    version: str = Field(min_length=1)
    index: Literal["VN30"]
    timezone: str
    # Spec: the user selects 1-30 VN30 stocks (default: all).
    min_symbols: int = Field(ge=1, le=30)
    max_symbols: int = Field(ge=1, le=30)
    historical_membership_policy: Literal["require_dated_snapshot"]
    selected: list[SelectedStock]

    @model_validator(mode="after")
    def valid_selection(self) -> UniverseConfig:
        """Selection size and uniqueness do not imply membership validation."""
        if not self.min_symbols <= len(self.selected) <= self.max_symbols:
            raise ValueError("Selection must satisfy configured min/max_symbols")
        if len({stock.symbol for stock in self.selected}) != len(self.selected):
            raise ValueError("Duplicate selected symbol")
        return self


def validate_weights(weights: dict[str, float], label: str) -> None:
    """Require finite positive weights adding to one, without renormalizing."""
    if not weights or any(not math.isfinite(w) or w <= 0 or w > 1 for w in weights.values()):
        raise ValueError(f"{label}: weights must be finite and in (0, 1]")
    if not math.isclose(sum(weights.values()), 1.0, abs_tol=1e-9):
        raise ValueError(f"{label}: weights must sum to 1")


class Settings(BaseModel):
    """Validated bundle; hash identifies all six configuration files at load time."""

    universe: UniverseConfig
    scoring: dict[str, Any]
    sector_metrics: dict[str, Any]
    data_requirements: dict[str, Any]
    sources: dict[str, Any]
    backtest: dict[str, Any]
    config_hash: str

    @model_validator(mode="after")
    def validate_consistency(self) -> Settings:
        """Protect the original scoring formula and strict missing-data policy."""
        for name in CONFIG_NAMES:
            section = getattr(self, name)
            version = section.version if name == "universe" else section.get("version")
            if not isinstance(version, str) or not version.strip():
                raise ValueError(f"{name}: version required")
        weights = self.scoring["weights"]
        validate_weights(weights, "scoring")
        if weights != {"FA": 0.45, "TA": 0.35, "NEWS": 0.20}:
            raise ValueError("Standard scoring formula must remain 45/35/20")
        if self.scoring["score_range"] != [0, 100]:
            raise ValueError("Score range must be 0–100")
        if self.scoring["missing_policy"] != "exclude_without_reweighting":
            raise ValueError("Missing data must not become zero or redistribute weights")
        for label, metrics in {
            "TA": self.scoring["ta"]["metrics"],
            **{name: spec["metrics"] for name, spec in self.sector_metrics["sets"].items()},
        }.items():
            rules = {name: MetricRule.model_validate(rule) for name, rule in metrics.items()}
            validate_weights({name: rule.weight for name, rule in rules.items()}, label)
        sets = self.sector_metrics["sector_sets"]
        if unknown := set(sets.values()) - set(self.sector_metrics["sets"]):
            raise ValueError(f"Unknown indicator sets: {sorted(unknown)}")
        for stock in self.universe.selected:
            if stock.sector not in sets:
                raise ValueError(f"Missing sector rules: {stock.sector}")
        if margin := self.sector_metrics.get("volatile_margin"):
            if not isinstance(margin.get("enabled"), bool):
                raise ValueError("volatile_margin.enabled must be true or false")
            if not 0 < margin["peak_percentile"] <= 100 or not 0 <= margin["cap_score"] <= 100:
                raise ValueError("volatile_margin peak_percentile/cap_score must be in (0, 100]")
            if set(margin["thresholds"]) != {"cv", "std_pp", "mad_pp"} or any(
                not v > 0 for v in margin["thresholds"].values()
            ):
                raise ValueError("volatile_margin.thresholds: positive cv, std_pp, mad_pp")
            if margin["measure"] == "vote":
                if margin.get("min_votes") not in (1, 2, 3):
                    raise ValueError("volatile_margin.min_votes must be 1, 2 or 3")
            elif margin["measure"] not in margin["thresholds"]:
                raise ValueError("volatile_margin.measure must be vote, cv, std_pp or mad_pp")
        blend = self.sector_metrics["method"]["small_group_blend"]
        if not math.isclose(blend["absolute"] + blend["own_history"], 1.0):
            raise ValueError("small_group_blend must sum to 1")
        requirements = self.data_requirements
        for key in (
            "min_price_sessions",
            "min_quarters",
            "min_news",
            "news_window_days",
            "quarter_publication_lag_days",
            "annual_publication_lag_days",
        ):
            if not isinstance(requirements[key], int) or requirements[key] <= 0:
                raise ValueError(f"{key}: positive integer required")
        for label, mode_weights in self.backtest["modes"].items():
            validate_weights(mode_weights, label)
        if self.backtest["modes"]["S_full"] != weights:
            raise ValueError("S_full must match the original formula")
        if set(self.backtest["modes"]["S_ex_news"]) != {"FA", "TA"}:
            raise ValueError("S_ex_news must contain FA and TA only")
        if self.backtest["default_mode"] not in self.backtest["modes"]:
            raise ValueError("Unknown default backtest mode")
        if not 1 <= self.backtest["top_n"] <= len(self.universe.selected):
            raise ValueError("Invalid top_n")
        for key in ("buy_fee", "sell_fee", "sell_tax", "slippage"):
            value = self.backtest[key]
            if not math.isfinite(value) or not 0 <= value < 1:
                raise ValueError(f"{key}: finite fraction in [0, 1) required")
        if self.backtest["sell_fee"] + self.backtest["sell_tax"] >= 1:
            raise ValueError("Combined sale fee and tax must be less than 1")
        if (
            not math.isfinite(self.backtest["initial_cash_vnd"])
            or self.backtest["initial_cash_vnd"] <= 0
        ):
            raise ValueError("Initial cash must be finite and positive")
        if not isinstance(self.backtest["lot_size"], int) or self.backtest["lot_size"] <= 0:
            raise ValueError("Lot size must be a positive integer")
        if (
            not isinstance(self.backtest["settlement_sessions"], int)
            or self.backtest["settlement_sessions"] < 0
        ):
            raise ValueError("Invalid lot size or settlement period")
        if self.backtest["rebalance"] not in {"monthly", "quarterly"}:
            raise ValueError("Invalid rebalance frequency")
        if self.backtest["execution"] != "next_session_open":
            raise ValueError("Only next-session open execution is supported")
        if (
            not isinstance(self.backtest["annual_sessions"], int)
            or self.backtest["annual_sessions"] <= 0
        ):
            raise ValueError("Annual sessions must be a positive integer")
        risk_free = self.backtest["risk_free_annual"]
        if not math.isfinite(risk_free) or risk_free <= -1:
            raise ValueError("Risk-free annual rate must be finite and greater than -1")
        participation = self.backtest["max_volume_participation"]
        if not math.isfinite(participation) or not 0 < participation <= 1:
            raise ValueError("Invalid volume participation")
        if not 0 < self.backtest["out_of_sample_fraction"] < 1:
            raise ValueError("Out-of-sample fraction must be in (0, 1)")
        # Historical analyses retain their exact version-1 configuration/hash.
        # They are read for charts/news/PDF, never silently upgraded for a replay.
        if self.backtest["version"].startswith("backtest-1."):
            return self
        for key in ("liquidity_window", "walk_forward_min_train_periods", "random_baseline_runs"):
            if not isinstance(self.backtest[key], int) or self.backtest[key] < 1:
                raise ValueError(f"{key}: positive integer required")
        if self.backtest["cap_modes"] != ["on", "off"]:
            raise ValueError("Both margin cap modes must be evaluated")
        if set(self.backtest["ablations"]) != {"FA_TA", "FA_only", "TA_only"}:
            raise ValueError("Backtest ablations must exclude NEWS")
        for label, weights in self.backtest["ablations"].items():
            validate_weights(weights, label)
            if set(weights) - {"FA", "TA"}:
                raise ValueError("Historical NEWS is unavailable")
        if not 3 <= self.backtest["synthetic"]["symbols"] <= 30:
            raise ValueError("Invalid synthetic universe size")
        return self


_PARSED: dict[tuple[str, str], dict[str, Any]] = {}
_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _parse_yaml(path: Path) -> dict[str, Any]:
    """Parsed YAML, cached by the file's exact bytes (an edit is picked up on the next call).

    Pure-Python YAML parsing cost ~87 ms per load_settings(); the dashboard polls endpoints
    that load settings every 1.5–5 s, which slowed /api/rankings under load (stage 8). The
    cache returns a deep copy, so a caller mutating its settings never affects another.
    """
    raw = path.read_bytes()
    key = (str(path), hashlib.sha256(raw).hexdigest())
    if key not in _PARSED:
        document = yaml.load(raw.decode("utf-8-sig"), Loader=_LOADER)  # noqa: S506 - safe loader
        if not isinstance(document, dict):
            raise ValueError(f"{path.name}: expected a YAML mapping")
        _PARSED[key] = document
    return copy.deepcopy(_PARSED[key])


def load_settings(config_dir: Path | None = None) -> Settings:
    """Read YAML safely; stable hash changes whenever an effective parameter changes."""
    folder = config_dir or PROJECT_ROOT / "config"
    documents: dict[str, Any] = {}
    for name in CONFIG_NAMES:
        documents[name] = _parse_yaml(folder / f"{name}.yaml")
    from backend.app.core import mode

    if mode.current() == mode.DEMO:  # SYNTHETIC source and tickers: a distinct config_hash
        from backend.app.data.demo import DEMO_SYMBOLS, SOURCE

        documents["sources"] = {**documents["sources"], "provider_source": SOURCE}
        documents["universe"] = {
            **documents["universe"],
            "selected": [{"symbol": s, "sector": sector} for s, sector in DEMO_SYMBOLS.items()],
        }
    canonical = json.dumps(documents, ensure_ascii=False, sort_keys=True, allow_nan=False)
    config_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return Settings(**documents, config_hash=config_hash)
