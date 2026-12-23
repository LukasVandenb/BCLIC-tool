"""B-CLIC calculation model: energy lookup, investment, replacements and life cycle cost.

No user interface here, so the model can also be used from a script:

    from bclic_model import Model, Building, Economy
    m = Model()
    b = Building(typology=4, envelope="EPB", wwr="WWR20")
    r = m.compare(b, dict(Lighting="D", Temperature="D", Ventilation="D", Shading="D"),
                     dict(Lighting="A", Temperature="D", Ventilation="D", Shading="D"), Economy())
    print(r.npv, r.payback)
"""
import csv
import itertools
import json
import math
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
DATA = ROOT / "data"

# Axes of the energy array, in this order. The last axis holds the end uses.
AXES = {
    "typology": ["1", "2", "3", "4", "5", "6", "7"],
    "wwr": ["WWR20", "WWR80"],
    "envelope": ["PRE-EPB", "EPB", "PASSIVE"],
    "airflow": ["LowFlow", "HighFlow"],
    "occupancy": ["HighOcc", "LowOcc"],
    "climate": ["BEL", "ESP", "SWE"],
    "Lighting": ["D", "B", "A"],
    "Temperature": ["D", "C", "B", "A"],
    "Shading": ["D", "C", "A"],
    "Ventilation": ["D", "C", "B", "A"],
}
END_USES = ["Heating", "Cooling", "Fans", "Pumps", "Lighting"]
FUNCTIONS = ["Temperature", "Ventilation", "Shading", "Lighting"]
SCREEN_DRIVERS = ("screen_area", "screens", "screen_actuators")    # these depend on the window-to-wall ratio
SHAPE = tuple(len(v) for v in AXES.values()) + (len(END_USES),)


@dataclass(frozen=True)
class Building:
    typology: int = 4
    wwr: str = "WWR20"
    envelope: str = "EPB"
    airflow: str = "LowFlow"
    occupancy: str = "HighOcc"
    climate: str = "BEL"


@dataclass(frozen=True)
class Economy:
    """Rates in %, prices in EUR/kWh of the energy carrier. Efficiency 1 = price per kWh of demand."""
    years: int = 20
    discount: float = 5.0
    energy_escalation: float = 2.0
    component_escalation: float = 0.0
    labour: float = 0.0              # labour and engineering, % on top of every component cost
    maintenance: float = 0.0         # yearly maintenance, % of the cost of the installed components
    price_electricity: float = 0.15
    price_heating: float = 0.08
    price_cooling: float = 0.10
    heating_efficiency: float = 1.0
    cooling_efficiency: float = 1.0
    existing_building: bool = True   # True: current system is in place; False: both systems are bought new
    share_occupancy: bool = False    # True: one occupancy sensor per zone serves all functions

    def check(self):
        if not 1 <= self.years <= 60:
            raise ValueError("Study period must be between 1 and 60 years.")
        if self.discount <= -100 or self.energy_escalation <= -100 or self.component_escalation <= -100:
            raise ValueError("Rates must be higher than -100%.")
        if min(self.price_electricity, self.price_heating, self.price_cooling) < 0:
            raise ValueError("Energy prices cannot be negative.")
        if min(self.labour, self.maintenance) < 0:
            raise ValueError("Labour and maintenance cannot be negative.")
        if min(self.heating_efficiency, self.cooling_efficiency) <= 0:
            raise ValueError("Efficiencies must be higher than 0.")


@dataclass
class Scenario:
    classes: dict
    energy_kwh: dict            # per end use, whole building, per year
    investment: float
    energy_cost_year1: float
    pv_energy: float
    pv_replacement: float       # mean of the Monte Carlo runs
    pv_maintenance: float       # yearly maintenance
    cumulative: np.ndarray      # discounted, years 0..N, mean
    cumulative_runs: np.ndarray # same, per Monte Carlo run
    items: list                 # (function, component, quantity, invested quantity, unit cost, replacements per unit, PV replacement)

    @property
    def lcc(self):
        return self.investment + self.pv_energy + self.pv_replacement + self.pv_maintenance


@dataclass
class Comparison:
    current: Scenario
    future: Scenario
    npv: float                  # LCC current - LCC future
    npv_p5: float
    npv_p95: float
    probability: float          # share of Monte Carlo runs with NPV > 0
    payback: object             # discounted, in years; 0 = from the start, None = not within the study period
    warnings: list


def _read_csv(name):
    with open(DATA / name, encoding="utf-8-sig", newline="") as f:
        return [{k: (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(f, delimiter=";")]


def _number(text):
    return float(text.replace(",", ".")) if text else None


class Model:
    def __init__(self, runs=2000, seed=2026):
        self.runs, self.seed = runs, seed
        with np.load(DATA / "energy.npz") as z:
            self.energy = z["energy"]
            self.meta = json.loads(str(z["meta"]))
        if self.energy.shape != SHAPE:
            raise ValueError("energy.npz does not match this version; run bclic_build_database.py again.")

        self.typologies = {}
        for r in _read_csv("typologies.csv"):
            text = ("typology", "quantity_status", "description", "source")
            t = {k: (v if k in text else _number(v)) for k, v in r.items()}
            t["dali_routers"] = math.ceil((t["luminaires"] + 3 * t["lighting_zones"]) / 64)
            self.typologies[int(r["typology"])] = t
        text = ("unit", "price_status", "price_source", "life_status", "life_source", "note")
        self.components = {r["component"]: dict(cost=_number(r["unit_cost_eur"]), mean=_number(r["life_mean_y"]),
                                                std=_number(r["life_std_y"]), **{k: r[k] for k in text})
                           for r in _read_csv("components.csv")}
        self.packages = {}
        for r in _read_csv("packages.csv"):
            if r["component"] not in self.components:
                raise ValueError(f"packages.csv: component '{r['component']}' is missing in components.csv")
            if r["driver"] not in ("building", "floor", *SCREEN_DRIVERS) and r["driver"] not in self.typologies[1]:
                raise ValueError(f"packages.csv: unknown driver '{r['driver']}'")
            self.packages.setdefault((r["function"], r["class"]), []).append(
                (r["component"], r["driver"], _number(r["per_driver"])))
        self._cache = {}

    # ---------- energy ----------
    def energy_per_m2(self, b, classes):
        key = {**b.__dict__, "typology": str(b.typology), **classes}
        e = self.energy[tuple(levels.index(key[axis]) for axis, levels in AXES.items())]
        if np.isnan(e).any():
            raise LookupError(f"No valid simulation for typology {b.typology} with this combination.")
        return e.astype(float)

    def gross_area(self, typology):
        """The simulations cover one floor; the component quantities cover the whole building."""
        t = self.typologies[typology]
        return t["floors"] * t["floor_area_m2"]

    @staticmethod
    def _prices(eco):
        el = eco.price_electricity
        return np.array([eco.price_heating / eco.heating_efficiency,
                         eco.price_cooling / eco.cooling_efficiency, el, el, el])

    @staticmethod
    def _energy_factors(eco):
        y = np.arange(1, eco.years + 1)
        return (1 + eco.energy_escalation / 100) ** (y - 1) / (1 + eco.discount / 100) ** y

    # ---------- components ----------
    def quantities(self, b, function, cls):
        t = self.typologies[b.typology]
        screens = t[f"screens_{b.wwr}"]
        per_floor = {"floor": 1, "screen_area": t[f"screen_area_{b.wwr}_m2"], "screens": screens,
                     "screen_actuators": math.ceil(screens / 8)}
        out = {}
        for comp, driver, factor in self.packages.get((function, cls), []):
            if driver == "building":
                n = factor
            elif driver == "irradiance_sensors_ShC":     # given per building
                n = factor * t[driver]
            else:
                n = factor * t["floors"] * per_floor.get(driver, t.get(driver))
            out[comp] = out.get(comp, 0) + n
        return out

    def bill(self, b, classes, share_occupancy=False):
        """{(function, component): quantity} for the whole building."""
        q = {(f, c): n for f in FUNCTIONS for c, n in self.quantities(b, f, classes[f]).items()}
        if share_occupancy:
            occ = [q.pop((f, "SENSOR OCCUPANCY")) for f in FUNCTIONS if (f, "SENSOR OCCUPANCY") in q]
            if occ:
                q[("Shared", "SENSOR OCCUPANCY")] = max(occ)
        return q

    def installed(self, b, current, future, eco):
        """Quantities that are already in place and can be kept. Configuration is done again for a changed function."""
        if not eco.existing_building:
            return {}
        return {k: n for k, n in self.bill(b, current, eco.share_occupancy).items()
                if self.components[k[1]]["unit"] != "day" or current[k[0]] == future[k[0]]}

    def unit_cost(self, component, eco):
        """EUR per unit, with the labour surcharge (not on lines that are labour themselves)."""
        c = self.components[component]
        return (c["cost"] or 0.0) * (1 if c["unit"] == "day" else 1 + eco.labour / 100)

    def replacements(self, component, years):
        """Number of replacements per installed unit: array [run, year 1..N].

        Service lives follow a normal distribution truncated at 1 year. Every replacement gets a new draw.
        All units of one component type fail together in a run: this does not change the mean, but it makes
        the P5-P95 band wider than with independent failures. Both scenarios use the same draws, so a
        component that is present in both cancels out.
        """
        key = (component, years)
        if key not in self._cache:
            count = np.zeros((self.runs, years))
            c = self.components[component]
            if c["mean"]:
                rng = np.random.default_rng([self.seed, zlib.crc32(component.encode())])
                age = np.zeros(self.runs)
                while True:
                    life = rng.normal(c["mean"], c["std"], self.runs)
                    while (bad := life < 1).any():
                        life[bad] = rng.normal(c["mean"], c["std"], bad.sum())
                    age += life
                    alive = np.flatnonzero(age <= years)
                    if not len(alive):
                        break
                    count[alive, np.ceil(age[alive]).astype(int) - 1] += 1
            self._cache[key] = count
        return self._cache[key]

    @staticmethod
    def _replacement_factors(eco):
        y = np.arange(1, eco.years + 1)
        return ((1 + eco.component_escalation / 100) / (1 + eco.discount / 100)) ** y

    # ---------- life cycle cost ----------
    def _scenario(self, b, classes, existing, eco):
        q = self.bill(b, classes, eco.share_occupancy)
        kwh = self.energy_per_m2(b, classes) * self.gross_area(b.typology)
        year1 = float(kwh @ self._prices(eco))
        energy = year1 * self._energy_factors(eco)
        factors = self._replacement_factors(eco)
        runs = np.zeros((self.runs, eco.years))
        investment, value, items = 0.0, 0.0, []
        for (f, comp), n in q.items():
            cost = self.unit_cost(comp, eco)
            rep = self.replacements(comp, eco.years)
            bought = max(0.0, n - existing.get((f, comp), 0.0))
            pv = rep * (n * cost * factors)
            runs += pv
            investment += bought * cost
            if self.components[comp]["unit"] != "day":
                value += n * cost
            items.append((f, comp, n, bought, cost, float(rep.sum(1).mean()), float(pv.sum(1).mean())))
        upkeep = value * eco.maintenance / 100 * factors
        cum = np.empty((self.runs, eco.years + 1))
        cum[:, 0] = investment
        cum[:, 1:] = investment + np.cumsum(energy + upkeep + runs, axis=1)
        return Scenario(classes=dict(classes), energy_kwh=dict(zip(END_USES, kwh.tolist())), investment=investment,
                        energy_cost_year1=year1, pv_energy=float(energy.sum()),
                        pv_replacement=float(runs.sum(1).mean()), pv_maintenance=float(upkeep.sum()), cumulative=cum.mean(0), cumulative_runs=cum,
                        items=items)

    def compare(self, b, current, future, eco):
        eco.check()
        cur = self._scenario(b, current, self.installed(b, current, current, eco), eco)
        fut = self._scenario(b, future, self.installed(b, current, future, eco), eco)
        gain = cur.cumulative_runs - fut.cumulative_runs
        npv = gain[:, -1]
        p5, p95 = np.percentile(npv, [5, 95])
        return Comparison(cur, fut, float(npv.mean()), float(p5), float(p95), float((npv > 0).mean()),
                          self._payback(gain.mean(0)), self.warnings(b, eco, current, future))

    @staticmethod
    def _payback(gain):
        """First moment after which the discounted gain stays positive (interpolated within the year)."""
        if np.abs(gain).max() < 1e-6 or gain[-1] <= 0:
            return None
        negative = np.flatnonzero(gain < -1e-6)
        if not len(negative):
            return 0.0
        i = negative[-1]
        return float(i + gain[i] / (gain[i] - gain[i + 1]))

    def warnings(self, b, eco, *scenarios):
        out = []
        zero = [n for n, x in (("installation labour", eco.labour), ("yearly maintenance", eco.maintenance)) if not x]
        if zero:
            out.append(f"Not included, because they are set to 0%: {' and '.join(zero)}.")
        t = self.typologies[b.typology]
        if t["quantity_status"] != "B-CLIC":
            out.append(f"Component quantities of typology {b.typology} are estimates, not a bill of quantities.")
        used = {c for s in scenarios for (_, c) in self.bill(b, s)}
        free = sorted(c.lower() for c in used if self.components[c]["cost"] is None)
        if free:
            out.append(f"No unit cost for {', '.join(free)}: counted as EUR 0, so the investment is too low.")
        never = sorted(c.lower() for c in used if self.components[c]["mean"] is None
                       and self.components[c]["unit"] not in ("m", "day"))
        if never:
            out.append(f"No service life for {', '.join(never)}: never replaced in this calculation.")
        return out

    def all_upgrades(self, b, current, eco):
        """All class combinations at or above the current classes, best NPV first (mean values only)."""
        eco.check()
        prices, e_sum = self._prices(eco), self._energy_factors(eco).sum()
        rep = {c: float(self.replacements(c, eco.years).mean(0) @ self._replacement_factors(eco))
               for c in self.components}
        area = self.gross_area(b.typology)
        upkeep = eco.maintenance / 100 * self._replacement_factors(eco).sum()

        def costs(classes):
            inv = maint = 0.0
            installed = self.installed(b, current, classes, eco)
            for k, n in self.bill(b, classes, eco.share_occupancy).items():
                c = self.unit_cost(k[1], eco)
                inv += max(0.0, n - installed.get(k, 0.0)) * c
                maint += n * c * (rep[k[1]] + (upkeep if self.components[k[1]]["unit"] != "day" else 0))
            kwh = self.energy_per_m2(b, classes) * area
            return inv, float(kwh @ prices) * e_sum, maint, float(kwh.sum())

        ref = costs(current)
        rows = []
        for combo in itertools.product(*(AXES[f][AXES[f].index(current[f]):] for f in FUNCTIONS)):
            classes = dict(zip(FUNCTIONS, combo))
            try:
                inv, energy, maint, kwh = costs(classes)
            except LookupError:
                continue
            rows.append(dict(classes=classes, extra_investment=inv - ref[0], energy_saving=ref[1] - energy,
                             extra_replacement=maint - ref[2], npv=sum(ref[:3]) - inv - energy - maint,
                             demand_saving=1 - kwh / ref[3] if ref[3] else 0.0))
        return sorted(rows, key=lambda r: -r["npv"])
