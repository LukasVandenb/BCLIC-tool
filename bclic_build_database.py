"""Build data/energy.npz from the simulation results. Run this again whenever the simulations change.

Input: the summary workbook (sheet Summary) or the csv of PostProcessConsumption.py.
Several files are allowed: a later file replaces the same runs of an earlier file.
"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

# ===== SETTINGS =====
SOURCES = [
    r"C:\Claude\Projects\PhD-thesis\phd-thesis_summary-all-simulations_v1.xlsx",
]
NOTE = "Simulations with the revised control modules (December 2026)."
ALLOW_MISSING = False   # True: runs that fail the check stay empty and the tool says so
MAX_LIGHTING_DEVIATION = 0.005   # Li-D has a fixed schedule, so a lower value means the run stopped early
# ====================

from bclic_model import AXES, DATA, END_USES, SHAPE

COLUMNS = {"wwr": "WWR", "envelope": "Envelope", "airflow": "OutdoorAirFlow", "occupancy": "OccSchedule",
           "climate": "Climate", "Lighting": "LightingControl", "Temperature": "TemperatureControl",
           "Shading": "ShadingControl", "Ventilation": "VentilationControl"}
CONTROLS = ("Lighting", "Temperature", "Shading", "Ventilation")
ENERGY = [f"{e}_kWh_per_m2" for e in END_USES]


def read(path):
    if path.suffix.lower() == ".csv":
        df = pd.read_csv(path)
    else:
        df = pd.read_excel(path, sheet_name="Summary")
    index = {"typology": df["Typology"].astype(str).str.extract(r"(\d+)\s*$")[0]}
    for axis, col in COLUMNS.items():
        s = df[col].astype(str).str.strip()
        index[axis] = s.str.split("-").str[-1] if axis in CONTROLS else s
    pos = []
    for axis, levels in AXES.items():
        p = index[axis].map({v: i for i, v in enumerate(levels)})
        if p.isna().any():
            sys.exit(f"{path.name}: unknown level in {axis}: {sorted(index[axis][p.isna()].astype(str).unique())}")
        pos.append(p.to_numpy(int))
    flat = np.ravel_multi_index(pos, SHAPE[:-1])
    if len(np.unique(flat)) != len(flat):
        sys.exit(f"{path.name}: {len(flat) - len(np.unique(flat))} duplicate parameter combinations.")
    return flat, df[ENERGY].to_numpy(float, copy=True), index["typology"].to_numpy(), index["Lighting"].to_numpy()


def invalid(e, typology, lighting):
    """Missing, negative or all-zero results, and runs that stopped before the end of the year."""
    bad = ~np.isfinite(e).all(1) | (e < 0).any(1) | (e.sum(1) <= 0)
    for t in np.unique(typology):
        sel = (typology == t) & (lighting == "D") & ~bad
        if sel.any():
            li = e[:, END_USES.index("Lighting")]
            bad |= sel & (np.abs(li / np.median(li[sel]) - 1) > MAX_LIGHTING_DEVIATION)
    return bad


def main(sources=SOURCES, note=NOTE, out=DATA / "energy.npz"):
    energy = np.full((int(np.prod(SHAPE[:-1])), len(END_USES)), np.nan, dtype="float32")
    origin = {}
    for src in map(Path, sources):
        print(f"Reading {src.name} ...")
        flat, e, typology, lighting = read(src)
        bad = invalid(e, typology, lighting)
        e[bad] = np.nan
        energy[flat] = e
        for t in sorted(set(typology)):
            origin.setdefault(t, []).append(src.name)
            s = typology == t
            print(f"  typology {t}: {s.sum()} runs, {(bad & s).sum()} rejected")
    missing = int(np.isnan(energy).any(1).sum())
    print(f"{len(energy) - missing} of {len(energy)} combinations filled.")
    if missing and not ALLOW_MISSING:
        sys.exit("Database not written. Complete the simulations or set ALLOW_MISSING = True.")
    meta = dict(built=date.today().isoformat(), note=note, sources=origin, missing=missing)
    np.savez_compressed(out, energy=energy.reshape(SHAPE), meta=json.dumps(meta))
    print(f"Saved {out} ({Path(out).stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
