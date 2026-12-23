"""B-CLIC life cycle cost tool for building automation in office buildings. Start this file.

Overview: one conclusion, three figures, one chart. Details and Assumptions hold everything else.
The calculation is in bclic_model.py, the data in data/.
"""
import logging
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
import matplotlib
import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator
from PIL import Image

from bclic_model import END_USES, FUNCTIONS, ROOT, Building, Economy, Model

NAVY, BLUE, OLIVE, RED, INK, MUTED = "#002E65", "#006CA9", "#ADA500", "#B3261E", "#1F2328", "#667080"
PANEL, LINE, HOVER = "#F3F4F6", "#D5D9DF", "#E4E8ED"
BAU, BACS = "Business as usual", "Desired BACS"
DISCLAIMER = ("Component prices and service lives are estimates. The result is an indication for early design, "
              "not a quote.")
FONT = "Segoe UI"
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
matplotlib.rcParams["font.family"] = [FONT, "Inter", "DejaVu Sans"]

BUILDING_OPTIONS = {
    "wwr": ("Window-to-wall ratio", {"20%": "WWR20", "80%": "WWR80"}),
    "envelope": ("Envelope", {"EPB (2006)": "EPB", "Pre-EPB (1970s)": "PRE-EPB", "Passive": "PASSIVE"}),
    "airflow": ("Outdoor air flow", {"Design flow": "LowFlow", "Twice the design flow": "HighFlow"}),
    "occupancy": ("Occupancy", {"Full presence": "HighOcc", "60% telework Mon, Wed, Fri": "LowOcc"}),
    "climate": ("Climate", {"Brussels": "BEL", "Madrid": "ESP", "Stockholm": "SWE"}),
}
CONTROL_OPTIONS = {
    "Temperature": {"D  central thermostat": "D", "C  room thermostat, time schedule": "C",
                    "B  C + occupancy detection": "B", "A  B + adaptive cooling setpoint": "A"},
    "Ventilation": {"D  constant flow": "D", "C  time schedule": "C", "B  occupancy detection": "B",
                    "A  CO2-based": "A"},
    "Shading": {"D  no external shading": "D", "C  fixed irradiance setpoint": "C",
                "A  seasonal irradiance setpoint": "A"},
    "Lighting": {"D  on during office hours": "D", "B  occupancy, off with daylight": "B",
                 "A  occupancy, daylight dimming": "A"},
}
ECONOMY_FIELDS = [    # shown in two columns
    ("years", "Study period (y)"), ("price_electricity", "Electricity (€/kWh)"),
    ("discount", "Discount rate (%)"), ("price_heating", "Heating (€/kWh)"),
    ("energy_escalation", "Energy price (+%/y)"), ("heating_efficiency", "Heating efficiency"),
    ("component_escalation", "Comp. price (+%/y)"), ("price_cooling", "Cooling (€/kWh)"),
    ("labour", "Labour (+% of comp.)"), ("cooling_efficiency", "Cooling efficiency"),
    ("maintenance", "Maintenance (%/y)"),
]



MAIN_OPTIONS = ("wwr", "envelope", "climate")      # the other building options are in Assumptions
DETAILS = ("Costs", "All combinations", "Components", "Energy")


def euro(x):
    return ("-" if x < -0.5 else "") + "€ " + f"{abs(x):,.0f}".replace(",", " ")


def pretty(component):
    """SENSOR CO2 -> Sensor CO2"""
    keep = {"AC", "BMS", "CAV", "CO2", "DALI", "TL", "VAV", "3G", "4G", "5G", "8-FOLD"}
    words = [w if w in keep else w.lower() for w in component.split()]
    return " ".join(words)[0].upper() + " ".join(words)[1:].replace("8-FOLD", "8-fold")


def short_euro(x, _=None):
    a = abs(x)
    if a >= 1e6:
        return f"{x / 1e6:.1f}M"
    return f"{x / 1e3:.0f}k" if a >= 1e3 else f"{x:.0f}"


class App(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color="white")
        self.title("B•CLIC life cycle cost tool")
        self.geometry("1280x760")
        self.minsize(1080, 680)
        try:
            self.iconbitmap(str(ROOT / "images" / "bclic.ico"))
        except tk.TclError:
            pass    # .ico icons only work on Windows
        self.model = Model()
        self.result = self.hover = self._job = None
        self.source = f"Energy data built {self.model.meta['built']}. {self.model.meta['note']}"
        self._variables()
        self._table_style()
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_overview()
        self._build_details()
        self._build_assumptions()
        self.show("overview")
        self.update_result()

    # ---------- small building blocks ----------
    def label(self, parent, text="", size=13, color=INK, weight="normal", **kw):
        return ctk.CTkLabel(parent, text=text, text_color=color, font=(FONT, size, weight), anchor="w", justify="left", **kw)

    def button(self, parent, text, command, primary=False, **kw):
        look = dict(fg_color=NAVY, hover_color="#0A4386", text_color="white") if primary else \
            dict(fg_color="white", hover_color=HOVER, text_color=INK, border_width=1, border_color=LINE)
        return ctk.CTkButton(parent, text=text, command=command, corner_radius=4, height=34, font=(FONT, 13), **look, **kw)

    def menu(self, parent, variable, options, width=170, color="white"):
        return ctk.CTkOptionMenu(parent, variable=variable, values=list(options), width=width, height=30,
                                 corner_radius=4, font=(FONT, 13), dropdown_font=(FONT, 13), fg_color=color,
                                 button_color=color, button_hover_color=HOVER, text_color=INK, anchor="w",
                                 dropdown_fg_color="white", dropdown_hover_color=HOVER, dropdown_text_color=INK,
                                 dynamic_resizing=False, command=lambda _: self.update_result())

    # ---------- inputs ----------
    def _variables(self):
        self.typology_options = {f"{t}  {d['description']}": t for t, d in self.model.typologies.items()}
        first = lambda options: tk.StringVar(self, next(iter(options)))
        self.typology = first(self.typology_options)
        self.building = {k: first(options) for k, (_, options) in BUILDING_OPTIONS.items()}
        self.current = {f: first(CONTROL_OPTIONS[f]) for f in FUNCTIONS}
        self.future = {f: first(CONTROL_OPTIONS[f]) for f in FUNCTIONS}
        self._set(self.future["Temperature"], CONTROL_OPTIONS["Temperature"], "C")
        self.economy = {k: tk.StringVar(self, f"{getattr(Economy, k):g}") for k, _ in ECONOMY_FIELDS}
        for v in self.economy.values():
            v.trace_add("write", lambda *_: self.schedule_update())
        self.existing = tk.BooleanVar(self, Economy.existing_building)
        self.share = tk.BooleanVar(self, Economy.share_occupancy)

    @staticmethod
    def _set(var, options, value):
        var.set(next(k for k, v in options.items() if v == value))

    def _build_sidebar(self):
        side = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0, width=316)
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        side.grid_columnconfigure(0, weight=1)
        box = ctk.CTkFrame(side, fg_color="transparent")
        box.grid(row=0, column=0, sticky="new", padx=22, pady=(22, 0))
        side.grid_rowconfigure(0, weight=1)
        box.grid_columnconfigure(1, weight=1)

        self.label(box, "Building", 15, NAVY, "bold").grid(row=0, column=0, sticky="w")
        ctk.CTkButton(box, text="Floor plans", command=self.show_plans, width=70, height=24, fg_color="transparent",
                      hover_color=HOVER, text_color=BLUE, font=(FONT, 12), corner_radius=4).grid(row=0, column=1, sticky="e")
        self.menu(box, self.typology, self.typology_options, 272).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 2))
        self.area = self.label(box, size=12, color=MUTED)
        self.area.grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 6))
        for i, k in enumerate(MAIN_OPTIONS, start=3):
            name = {"wwr": "Window area", "envelope": "Envelope", "climate": "Climate"}[k]
            self.label(box, name).grid(row=i, column=0, sticky="w", pady=3)
            self.menu(box, self.building[k], BUILDING_OPTIONS[k][1], 160).grid(row=i, column=1, sticky="e", pady=3)

        self.label(box, "New control", 15, NAVY, "bold").grid(row=7, column=0, columnspan=2, sticky="w", pady=(24, 0))
        self.label(box, "D = basic, A = most advanced", 12, MUTED).grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(0, 4))
        self.class_buttons, self.class_text = {}, {}
        for i, f in enumerate(FUNCTIONS):
            row = 9 + 2 * i
            self.label(box, f).grid(row=row, column=0, sticky="w", pady=(8, 0))
            line = ctk.CTkFrame(box, fg_color="transparent")
            line.grid(row=row, column=1, sticky="e", pady=(8, 0))
            for j, c in enumerate("DCBA"):
                if c in CONTROL_OPTIONS[f].values():
                    b = ctk.CTkButton(line, text=c, width=34, height=28, corner_radius=3, border_width=1, font=(FONT, 13),
                                      command=lambda f=f, c=c: self.choose(f, c))
                    b.grid(row=0, column=j, padx=(4, 0))
                    self.class_buttons[f, c] = b
                else:
                    ctk.CTkFrame(line, width=34, height=28, fg_color="transparent").grid(row=0, column=j, padx=(4, 0))
            self.class_text[f] = self.label(box, size=12, color=MUTED, height=18)
            self.class_text[f].grid(row=row + 1, column=0, columnspan=2, sticky="w")

        foot = ctk.CTkFrame(side, fg_color="transparent")
        foot.grid(row=1, column=0, sticky="sew", padx=22, pady=(8, 20))
        self.assume_button = self.button(foot, "Assumptions", self.open_assumptions)
        self.assume_button.pack(fill="x", pady=(0, 16))
        for name, h in (("bclic_logo.png", 28), ("emib.jpg", 23)):
            im = Image.open(ROOT / "images" / name).convert("RGBA")
            # white of the logo becomes transparent, so it sits on the grey panel
            a = np.asarray(im).copy()
            a[..., 3] = np.where((a[..., :3] > 244).all(-1), 0, a[..., 3])
            im = Image.fromarray(a)
            ctk.CTkLabel(foot, text="", image=ctk.CTkImage(im, size=(round(im.width * h / im.height), h))).pack(side="left", padx=(0, 12))

    def choose(self, function, cls):
        self._set(self.future[function], CONTROL_OPTIONS[function], cls)
        self.update_result()

    def paint_classes(self):
        for f in FUNCTIONS:
            text = self.future[f].get()
            chosen = CONTROL_OPTIONS[f][text]
            for c in CONTROL_OPTIONS[f].values():
                on = c == chosen
                self.class_buttons[f, c].configure(fg_color=NAVY if on else "white", text_color="white" if on else INK,
                                                   border_color=NAVY if on else LINE, hover_color=NAVY if on else HOVER)
            name = text[1:].strip()
            name = {"C + occupancy detection": "room thermostat, schedule, occupancy",
                    "B + adaptive cooling setpoint": "as B, with adaptive cooling setpoint"}.get(name, name)
            self.class_text[f].configure(text=name[0].upper() + name[1:])

    def _build_assumptions(self):
        win = self.assume = ctk.CTkToplevel(self, fg_color="white")
        win.withdraw()
        win.title("Assumptions")
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", win.withdraw)
        left, right = (ctk.CTkFrame(win, fg_color="white") for _ in range(2))
        left.grid(row=0, column=0, sticky="n", padx=(26, 22), pady=(20, 10))
        right.grid(row=0, column=1, sticky="n", padx=(22, 26), pady=(20, 10))

        self.label(left, "Use of the building", 15, NAVY, "bold").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        for i, k in enumerate(("airflow", "occupancy"), start=1):
            self.label(left, BUILDING_OPTIONS[k][0]).grid(row=i, column=0, sticky="w", pady=3)
            self.menu(left, self.building[k], BUILDING_OPTIONS[k][1], 230, PANEL).grid(row=i, column=1, padx=(14, 0), pady=3)
        self.label(left, "Current control", 15, NAVY, "bold").grid(row=4, column=0, columnspan=2, sticky="w", pady=(18, 4))
        for i, f in enumerate(FUNCTIONS, start=5):
            self.label(left, f).grid(row=i, column=0, sticky="w", pady=3)
            self.menu(left, self.current[f], CONTROL_OPTIONS[f], 230, PANEL).grid(row=i, column=1, padx=(14, 0), pady=3)
        self.label(left, "Investment", 15, NAVY, "bold").grid(row=10, column=0, columnspan=2, sticky="w", pady=(18, 4))
        radio = dict(font=(FONT, 13), text_color=INK, fg_color=NAVY, hover_color=BLUE, command=self.update_result)
        for i, (value, text) in enumerate(((True, "Existing building: buy only what is added"),
                                           (False, "New building: buy both systems completely")), start=11):
            ctk.CTkRadioButton(left, text=text, variable=self.existing, value=value, radiobutton_width=18,
                               radiobutton_height=18, border_width_checked=5, **radio).grid(row=i, column=0, columnspan=2, sticky="w", pady=4)
        ctk.CTkCheckBox(left, text="Functions share one occupancy sensor per zone", variable=self.share, checkbox_width=18,
                        checkbox_height=18, corner_radius=3, border_width=2, **radio).grid(row=13, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.label(right, "Prices and rates", 15, NAVY, "bold").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        names = {"years": "Study period (years)", "discount": "Discount rate (%)",
                 "energy_escalation": "Energy price increase (% per year)",
                 "component_escalation": "Component price increase (% per year)",
                 "labour": "Installation labour (% of components)", "maintenance": "Maintenance (% of components per year)",
                 "price_electricity": "Electricity (€/kWh)", "price_heating": "Heating energy (€/kWh)",
                 "heating_efficiency": "Heating efficiency", "price_cooling": "Cooling energy (€/kWh)",
                 "cooling_efficiency": "Cooling efficiency"}
        for i, (k, text) in enumerate(names.items(), start=1):
            self.label(right, text).grid(row=i, column=0, sticky="w", pady=3)
            ctk.CTkEntry(right, textvariable=self.economy[k], width=76, height=28, corner_radius=4, border_width=1,
                         border_color=LINE, fg_color="white", text_color=INK, font=(FONT, 13), justify="right").grid(
                row=i, column=1, padx=(18, 0), pady=3)
        foot = ctk.CTkFrame(win, fg_color="white")
        foot.grid(row=1, column=0, columnspan=2, sticky="ew", padx=26, pady=(6, 20))
        self.error = self.label(foot, color=RED)
        self.error.pack(side="left")
        self.button(foot, "Close", win.withdraw, primary=True, width=90).pack(side="right")
        self.button(foot, "Restore defaults", self.restore, width=130).pack(side="right", padx=8)

    def open_assumptions(self):
        self.assume.geometry(f"+{self.winfo_rootx() + 330}+{self.winfo_rooty() + 60}")
        self.assume.deiconify()
        self.assume.lift()
        self.assume.focus()

    def defaults(self):
        """(variable, default text) of everything in the Assumptions window."""
        for k in ("airflow", "occupancy"):
            yield self.building[k], next(iter(BUILDING_OPTIONS[k][1]))
        for f in FUNCTIONS:
            yield self.current[f], next(iter(CONTROL_OPTIONS[f]))
        for k, v in self.economy.items():
            yield v, f"{getattr(Economy, k):g}"
        yield self.existing, Economy.existing_building
        yield self.share, Economy.share_occupancy

    def restore(self):
        for var, value in self.defaults():
            var.set(value)
        self.update_result()

    def read_inputs(self):
        b = Building(self.typology_options[self.typology.get()],
                     **{k: BUILDING_OPTIONS[k][1][v.get()] for k, v in self.building.items()})
        cur, fut = ({f: CONTROL_OPTIONS[f][v.get()] for f, v in s.items()} for s in (self.current, self.future))
        values = {}
        for key, label in ECONOMY_FIELDS:
            try:
                x = float(self.economy[key].get().replace(",", "."))
                if not np.isfinite(x) or (key == "years" and x != int(x)):
                    raise ValueError
            except ValueError:
                raise ValueError(f"{label}: enter a {'whole ' if key == 'years' else ''}number.") from None
            values[key] = int(x) if key == "years" else x
        eco = Economy(**values, existing_building=self.existing.get(), share_occupancy=self.share.get())
        return b, cur, fut, eco

    # ---------- overview ----------
    def _build_overview(self):
        page = self.overview = ctk.CTkFrame(self, fg_color="white", corner_radius=0)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(3, weight=1)
        self.headline = self.label(page, size=27, color=NAVY, weight="bold", wraplength=820)
        self.headline.grid(row=0, column=0, sticky="w", padx=36, pady=(30, 14))
        numbers = ctk.CTkFrame(page, fg_color="white")
        numbers.grid(row=1, column=0, sticky="w", padx=36)
        self.kpi = {}
        for i, k in enumerate(("extra", "saving", "npv")):
            name = self.label(numbers, size=13, color=MUTED, height=20)
            name.grid(row=0, column=i, sticky="w", padx=(0, 54))
            value = self.label(numbers, size=20, color=INK)
            value.grid(row=1, column=i, sticky="w", padx=(0, 54))
            self.kpi[k] = (name, value)
        self.chart_title = self.label(page, size=13, color=INK, weight="bold")
        self.chart_title.grid(row=2, column=0, sticky="w", padx=36, pady=(26, 0))
        self.figure = Figure(figsize=(8, 4), dpi=100, facecolor="white", layout="constrained")
        self.canvas = FigureCanvasTkAgg(self.figure, page)
        self.canvas.get_tk_widget().configure(highlightthickness=0)
        self.canvas.get_tk_widget().grid(row=3, column=0, sticky="nsew", padx=(28, 30))
        self.canvas.mpl_connect("motion_notify_event", self.on_hover)
        foot = ctk.CTkFrame(page, fg_color="white")
        foot.grid(row=4, column=0, sticky="ew", padx=36, pady=(8, 22))
        self.button(foot, "Export", self.export, width=90).pack(side="right")
        self.button(foot, "Details", lambda: self.show("details"), primary=True, width=100).pack(side="right", padx=8)
        self.message = self.label(foot, size=12, color=MUTED, wraplength=600)
        self.message.pack(side="left")

    def show(self, name):
        for page in (self.overview, self.details):
            page.grid_forget()
        (self.overview if name == "overview" else self.details).grid(row=0, column=1, sticky="nsew")

    def schedule_update(self):
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(350, self.update_result)

    def update_result(self):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        self.paint_classes()
        changed = sum(str(v.get()).replace(",", ".") != str(d) for v, d in self.defaults())
        self.assume_button.configure(text=f"Assumptions ({changed} changed)" if changed else "Assumptions")
        try:
            b, cur, fut, eco = self.read_inputs()
            r = self.model.compare(b, cur, fut, eco)
            self.upgrades = self.model.all_upgrades(b, cur, eco)
        except (ValueError, LookupError) as err:
            self.clear(str(err))
            return
        self.error.configure(text="")
        self.result = (b, cur, fut, eco, r)
        t, area = self.model.typologies[b.typology], self.model.gross_area(b.typology)
        floors = f"{t['floors']:.0f} floor" + ("s" if t["floors"] > 1 else "")
        self.area.configure(text=f"{floors}, " + f"{area:,.0f} m²".replace(",", " "))
        if cur == fut:
            text = "Choose a different class to see the effect"
        elif r.payback is None:
            text = f"Does not pay back within {eco.years} years"
        elif r.payback == 0:
            text = "Pays back immediately"
        else:
            text = f"Pays back in {r.payback:.1f} years"
        self.headline.configure(text=text)
        extra = r.future.investment - r.current.investment
        saving = r.current.energy_cost_year1 - r.future.energy_cost_year1
        for key, name, value in (("extra", "Investment" if eco.existing_building else "Extra investment", extra),
                                 ("saving", "Energy cost saving per year", saving),
                                 ("npv", f"{'Net gain' if r.npv >= 0 else 'Net loss'} over {eco.years} years", abs(r.npv))):
            self.kpi[key][0].configure(text=name)
            self.kpi[key][1].configure(text=euro(value))
        missing = [n for n, x in (("installation labour", eco.labour), ("maintenance", eco.maintenance)) if not x]
        notes = [DISCLAIMER] + ([f"Not included: {' and '.join(missing)}."] if missing else [])
        self.message.configure(text="\n".join(notes))
        self.draw_overview(r, eco)
        self.draw_costs(r, eco)
        self.fill_tables(r, area)

    def clear(self, text):
        self.result = self.hover = None
        self.headline.configure(text="No result")
        for _, value in self.kpi.values():
            value.configure(text="-")
        for figure, canvas in ((self.figure, self.canvas), (self.cost_figure, self.cost_canvas)):
            figure.clear()
            canvas.draw_idle()
        for tree in (self.combos, self.parts, self.energy):
            tree.delete(*tree.get_children())
        self.cost_text.configure(text=text)
        self.message.configure(text=text)
        self.error.configure(text=text)

    @staticmethod
    def _axes(ax):
        ax.yaxis.set_major_formatter(FuncFormatter(short_euro))
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color("#B8BDC4")
        ax.grid(axis="y", color="#E9EBEE", lw=0.8)
        ax.set_axisbelow(True)
        ax.yaxis.set_major_locator(MaxNLocator(5))
        ax.tick_params(length=0, labelsize=10, labelcolor=MUTED)

    def draw_overview(self, r, eco):
        self.figure.clear()
        self.chart_title.configure(text="Total cost over time, including investment, energy and replacements (€, discounted)")
        ax = self.figure.subplots()
        years = np.arange(eco.years + 1)
        cur, fut = r.current.cumulative, r.future.cumulative
        ax.plot(years, cur, color=OLIVE, lw=2.4)
        ax.plot(years, fut, color=BLUE, lw=2.4)
        top = max(cur.max(), fut.max())
        # names at the line ends, kept apart when the lines end close together
        gap = max(0.0, 0.07 * top - abs(cur[-1] - fut[-1])) / 2
        sign = 1 if cur[-1] >= fut[-1] else -1
        for y, name, color in ((cur[-1] + sign * gap, "Current control", "#7C7600"), (fut[-1] - sign * gap, "New control", BLUE)):
            ax.annotate(name, (eco.years, y), xytext=(8, 0), textcoords="offset points", va="center", fontsize=11,
                        color=color, annotation_clip=False)
        if r.payback:
            y = np.interp(r.payback, years, fut)
            ax.plot(r.payback, y, "o", ms=9, color=NAVY, mec="white", mew=2, zorder=5)
            ax.annotate(f"{r.payback:.1f} years", (r.payback, y), xytext=(10, -15), textcoords="offset points",
                        fontsize=11, color=INK)
        ax.set_xlim(0, eco.years)
        ax.set_ylim(0, top * 1.06)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=10))
        ax.set_xlabel("Years", fontsize=10, color=MUTED)
        self._axes(ax)
        line = ax.axvline(0, color=MUTED, lw=0.8, visible=False)
        note = ax.text(0.02, 0.96, "", transform=ax.transAxes, va="top", fontsize=10, color=INK, linespacing=1.5,
                       bbox=dict(fc="white", ec="none", alpha=0.9))
        note.set_visible(False)
        self.hover = (ax, line, note, (cur, fut))
        self.canvas.draw_idle()

    def on_hover(self, event):
        if not self.hover:
            return
        ax, line, note, (cur, fut) = self.hover
        inside = event.inaxes is ax
        if inside:
            y = int(np.clip(round(event.xdata), 0, len(cur) - 1))
            line.set_xdata([y, y])
            note.set_text(f"Year {y}\nCurrent control {euro(cur[y])}\nNew control {euro(fut[y])}")
        if inside or line.get_visible():
            line.set_visible(inside)
            note.set_visible(inside)
            self.canvas.draw_idle()

    # ---------- details ----------
    def _table_style(self):
        k = self._get_window_scaling()    # ttk does not scale by itself on high-resolution screens
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("Treeview", rowheight=round(27 * k), background="white", fieldbackground="white", foreground=INK,
                    borderwidth=0, relief="flat", font=(FONT, -round(13 * k)))
        s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.configure("Treeview.Heading", background="white", foreground=MUTED, relief="flat", borderwidth=0,
                    padding=(4, 6), font=(FONT, -round(12 * k)))
        s.map("Treeview.Heading", background=[("active", "white")])
        s.map("Treeview", background=[("selected", "#DCE8F2")], foreground=[("selected", INK)])
        self.scale = k

    def _build_details(self):
        page = self.details = ctk.CTkFrame(self, fg_color="white", corner_radius=0)
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        top = ctk.CTkFrame(page, fg_color="white")
        top.grid(row=0, column=0, sticky="ew", padx=30, pady=(22, 10))
        self.button(top, "Back to overview", lambda: self.show("overview"), width=140).pack(side="right")
        self.nav = {}
        for name in DETAILS:
            b = ctk.CTkButton(top, text=name, width=20, height=34, corner_radius=0, fg_color="white", hover_color="white",
                              font=(FONT, 14), command=lambda n=name: self.show_detail(n))
            b.pack(side="left", padx=(0, 10))
            self.nav[name] = b
        self.detail_pages = {}

        costs = self._detail_page("Costs", "Present value per cost type (€), and the total over time (€) with the P5 to P95 "
                                           "band from uncertain service lives.")
        self.cost_text = self.label(costs, size=13, color=INK, wraplength=820)
        self.cost_text.pack(side="bottom", anchor="w", pady=(8, 4))
        self.cost_figure = Figure(figsize=(8, 4), dpi=100, facecolor="white", layout="constrained")
        self.cost_canvas = FigureCanvasTkAgg(self.cost_figure, costs)
        self.cost_canvas.get_tk_widget().configure(highlightthickness=0)
        self.cost_canvas.get_tk_widget().pack(fill="both", expand=True)

        self.combos = self._table("All combinations", [
            *((f, f, 80) for f in FUNCTIONS), ("npv", "Net gain", 92), ("inv", "Investment", 90),
            ("en", "Energy saving (PV)", 118), ("rep", "Replacement (PV)", 112), ("dem", "Demand", 70)],
            "Every combination at or above the current classes, best first. Double-click a row to use it.")
        self.combos.bind("<Double-1>", self.pick_combo)
        self.parts = self._table("Components", [
            ("unit", "Unit", 42), ("q1", "Current", 54), ("q2", "New", 50), ("b", "Bought", 54), ("u", "Unit cost", 80),
            ("i", "Investment", 84), ("life", "Life (y)", 64), ("rep", "Replaced", 64), ("r1", "PV current", 80),
            ("r2", "PV new", 80), ("d", "Extra cost", 80), ("src", "Basis", 80)],
            "Whole building. Prices and service lives are estimates; orange rows rest on an assumption without a source. "
            "Extra cost = investment plus replacements, compared with the current control. Select a row for its source.",
            grouped=True)
        # the two PV columns are only in the Excel export, the extra cost already contains them
        self.parts["displaycolumns"] = ("unit", "q1", "q2", "b", "u", "i", "life", "rep", "d", "src")
        self.parts.tag_configure("group", background=PANEL, font=(FONT, -round(13 * self.scale), "bold"))
        self.parts.tag_configure("assumption", foreground="#9A5B00")
        self.parts.bind("<<TreeviewSelect>>", self.show_source)
        self.source_text = self.label(self.parts.page, size=12, color=MUTED, wraplength=820)
        self.source_text.pack(side="bottom", anchor="w", before=self.parts.bar)
        self.energy = self._table("Energy", [
            ("e", "End use", 130), ("a", "Current (kWh/y)", 130), ("b", "New (kWh/y)", 130),
            ("a2", "Current (kWh/m²·y)", 140), ("b2", "New (kWh/m²·y)", 130), ("s", "Change", 80)],
            "Heating and cooling are demands. System losses only enter through the efficiencies in Assumptions.")
        self.show_detail("Costs")

    def _detail_page(self, name, note):
        page = ctk.CTkFrame(self.details, fg_color="white")
        self.label(page, note, 12, MUTED, wraplength=820).pack(anchor="w", pady=(0, 8))
        self.detail_pages[name] = page
        return page

    def show_detail(self, name):
        for n, page in self.detail_pages.items():
            page.grid_forget()
            self.nav[n].configure(text_color=NAVY if n == name else MUTED, font=(FONT, 14, "bold" if n == name else "normal"))
        self.detail_pages[name].grid(row=1, column=0, sticky="nsew", padx=36, pady=(0, 18))

    def _table(self, title, columns, note, grouped=False):
        page = self._detail_page(title, note)
        tree = ttk.Treeview(page, columns=[c[0] for c in columns], show="tree headings" if grouped else "headings")
        tree.page, k = page, self.scale
        if grouped:
            tree.heading("#0", text="Component", anchor="w")
            tree.column("#0", width=round(200 * k), minwidth=round(200 * k), stretch=True)
        for key, label, width in columns:
            anchor = "w" if key in ("e", "unit", "src") else "center" if key in FUNCTIONS else "e"
            tree.heading(key, text=label, anchor=anchor)
            tree.column(key, width=round(width * k), anchor=anchor, stretch=not grouped)
        look = dict(fg_color="white", button_color="#C4CAD2", button_hover_color="#9AA3AF")
        bar = tree.bar = ctk.CTkScrollbar(page, command=tree.yview, width=12, **look)
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        if grouped:
            across = ctk.CTkScrollbar(page, orientation="horizontal", command=tree.xview, height=12, **look)
            tree.configure(xscrollcommand=across.set)
            across.pack(side="bottom", fill="x")
        tree.pack(fill="both", expand=True)
        return tree

    def draw_costs(self, r, eco):
        self.cost_figure.clear()
        a, b = self.cost_figure.subplots(1, 2, width_ratios=(1, 1.3))
        for k, (s, color, name) in enumerate(((r.current, OLIVE, "Current control"), (r.future, BLUE, "New control"))):
            v = [s.investment, s.pv_energy, s.pv_replacement + s.pv_maintenance]
            bars = a.bar(np.arange(3) + (k - 0.5) * 0.38, v, 0.35, color=color, label=name)
            a.bar_label(bars, [short_euro(i) for i in v], fontsize=9, color=INK, padding=2)
            years = np.arange(eco.years + 1)
            lo, hi = np.percentile(s.cumulative_runs, [5, 95], axis=0)
            b.fill_between(years, lo, hi, color=color, alpha=0.18, lw=0)
            b.plot(years, s.cumulative, color=color, lw=2)
        a.set_xticks(range(3), ["Investment", "Energy", "Replacement" + (",\nmaintenance" if eco.maintenance else "")])
        a.margins(y=0.2)
        a.legend(loc="upper right", frameon=False, fontsize=10)
        b.set_xlim(0, eco.years)
        b.set_ylim(bottom=0)
        b.xaxis.set_major_locator(MaxNLocator(integer=True))
        b.set_xlabel("Years", fontsize=10, color=MUTED)
        for ax in (a, b):
            self._axes(ax)
        self.cost_canvas.draw_idle()
        word = "gain" if r.npv >= 0 else "loss"
        lines = [f"Net {word} {euro(abs(r.npv))}. With uncertain service lives: between {euro(r.npv_p5)} and {euro(r.npv_p95)} "
                 f"(P5 to P95), {r.probability:.0%} chance of a gain."]
        self.cost_text.configure(text="\n".join(lines + [DISCLAIMER] + r.warnings + [self.source]))

    def component_rows(self, r):
        """One dict per function and component, both scenarios side by side."""
        rows = {}
        for k, scenario in enumerate((r.current, r.future)):
            for f, c, n, bought, cost, rep, pv in scenario.items:
                row = rows.setdefault((f, c), dict(function=f, component=c, cost=cost, rep=rep, q=[0, 0],
                                                   bought=[0, 0], pv=[0, 0]))
                row["q"][k], row["bought"][k], row["pv"][k] = n, bought, pv
        order = {f: i for i, f in enumerate((*FUNCTIONS, "Shared"))}
        for row in rows.values():
            row["inv"] = [n * row["cost"] for n in row["bought"]]
            row["extra"] = row["inv"][1] + row["pv"][1] - row["inv"][0] - row["pv"][0]
        return sorted(rows.values(), key=lambda x: order[x["function"]])

    def basis(self, component):
        """Weakest basis of price and service life, for the last column."""
        c = self.model.components[component]
        if c["cost"] is None:
            return "no price"
        status = {c["price_status"], c["life_status"]}
        return "assumption" if "assumption" in status else "source" if "source" in status else "B-CLIC"

    def show_source(self, _=None):
        name = self.part_names.get((self.parts.selection() or ("",))[0])
        if not name:
            self.source_text.configure(text="")
            return
        c = self.model.components[name]
        self.source_text.configure(text="\n".join(filter(None, (
            f"Price: {c['price_source']}", f"Service life ({c['life_status']}): {c['life_source']}",
            f"Note: {c['note']}" if c["note"] else ""))))

    def fill_parts(self, r, area):
        num = lambda x: f"{x:,.0f}".replace(",", " ")
        rows = self.component_rows(r)
        self.part_names = {}
        total = [0.0] * 4

        def sums(part):
            return [sum(x["inv"][1] for x in part), sum(x["pv"][0] for x in part), sum(x["pv"][1] for x in part),
                    sum(x["extra"] for x in part)]

        def group(name, t):
            return self.parts.insert("", "end", text=name, open=True, tags=("group",), values=[
                "", "", "", "", "", euro(t[0]), "", "", euro(t[1]), euro(t[2]), euro(t[3]), ""])
        cur, fut = self.result[1], self.result[2]
        for f in (*FUNCTIONS, "Shared"):
            part = [x for x in rows if x["function"] == f]
            if not part:
                continue
            t = sums(part)
            total = [a + b for a, b in zip(total, t)]
            parent = group("Shared sensors" if f == "Shared" else f"{f}  {cur[f]} to {fut[f]}", t)
            for x in part:
                c = self.model.components[x["component"]]
                life = f"{c['mean']:.0f} ± {c['std']:.0f}" if c["mean"] else "-"
                basis = self.basis(x["component"])
                iid = self.parts.insert(parent, "end", text=pretty(x["component"]),
                                        tags=("assumption",) if basis in ("assumption", "no price") else (), values=[
                    c["unit"].replace("m2", "m²").replace("piece", "pcs"), num(x["q"][0]), num(x["q"][1]), num(x["bought"][1]),
                    f"€ {x['cost']:.2f}" if x["cost"] < 1000 else euro(x["cost"]), euro(x["inv"][1]), life,
                    f"{x['rep']:.2f}" if c["mean"] else "-", euro(x["pv"][0]), euro(x["pv"][1]), euro(x["extra"]), basis])
                self.part_names[iid] = x["component"]
        group("Total", total)
        group(f"Total per m² ({num(area)} m²)", [0] * 4)
        last = self.parts.get_children()[-1]
        for col, v in zip(("i", "r1", "r2", "d"), total):
            self.parts.set(last, col, f"€ {v / area:.2f}" if v >= 0 else f"-€ {-v / area:.2f}")
        self.show_source()

    def energy_rows(self, r, area):
        rows = [(e, r.current.energy_kwh[e], r.future.energy_kwh[e]) for e in END_USES]
        rows.append(("Total", sum(x[1] for x in rows), sum(x[2] for x in rows)))
        return [(e, a, b, a / area, b / area, (b / a - 1) if a else None) for e, a, b in rows]

    def fill_tables(self, r, area):
        for tree in (self.combos, self.parts, self.energy):
            tree.delete(*tree.get_children())
        for i, u in enumerate(self.upgrades):
            self.combos.insert("", "end", iid=str(i), values=[
                *(u["classes"][f] for f in FUNCTIONS), euro(u["npv"]), euro(u["extra_investment"]),
                euro(u["energy_saving"]), euro(u["extra_replacement"]), f"{-u['demand_saving']:+.0%}"])
        self.fill_parts(r, area)
        for e, a, b, a2, b2, d in self.energy_rows(r, area):
            self.energy.insert("", "end", values=[e, f"{a:,.0f}".replace(",", " "), f"{b:,.0f}".replace(",", " "),
                                                  f"{a2:.1f}", f"{b2:.1f}", "-" if d is None else f"{d:+.0%}"])

    def pick_combo(self, event):
        row = self.combos.identify_row(event.y)
        if row:
            for f, c in self.upgrades[int(row)]["classes"].items():
                self._set(self.future[f], CONTROL_OPTIONS[f], c)
            self.update_result()
            self.show("overview")

    def show_plans(self):
        if getattr(self, "plans", None) and self.plans.winfo_exists():
            self.plans.lift()
            return
        win = self.plans = ctk.CTkToplevel(self, fg_color="white")
        win.title("Floor plans, one floor per typology")
        for i, (t, d) in enumerate(self.model.typologies.items()):
            im = Image.open(ROOT / "images" / f"typology_{t}.png").convert("RGB")
            k = min(260 / im.width, 210 / im.height)
            cell = ctk.CTkFrame(win, fg_color="white")
            cell.grid(row=i // 4, column=i % 4, sticky="n", padx=14, pady=12)
            self.label(cell, f"Typology {t}", 14, NAVY, "bold").pack(anchor="w")
            self.label(cell, f"{d['description']}\n{d['floors']:.0f} × {d['floor_area_m2']:.0f} m²", 12, MUTED,
                       wraplength=260).pack(anchor="w")
            ctk.CTkLabel(cell, text="", image=ctk.CTkImage(im, size=(round(im.width * k), round(im.height * k)))).pack(anchor="w", pady=6)
        win.after(150, win.lift)

    # ---------- export ----------
    def export(self):
        if not self.result:
            messagebox.showinfo("Export", "There is no result to export yet.")
            return
        folder = filedialog.askdirectory(title="Folder for the export")
        if folder:
            try:
                name = self.write_export(Path(folder))
            except OSError as err:
                messagebox.showerror("Export", f"The export failed:\n{err}")
            else:
                messagebox.showinfo("Export", f"Saved {name}.xlsx and {name}.png")

    def write_export(self, folder):
        from openpyxl import Workbook
        from openpyxl.styles import Font
        b, cur, fut, eco, r = self.result
        name = f"bclic_result_{datetime.now():%Y%m%d_%H%M%S}"
        wb = Workbook()
        ws = wb.active
        ws.title = "Summary"
        for k, v in {**b.__dict__, "floor area (m2)": self.model.gross_area(b.typology), **eco.__dict__}.items():
            ws.append([k.replace("_", " "), v])
        for f in FUNCTIONS:
            ws.append([f"{f} control, current to desired", f"{cur[f]} to {fut[f]}"])
        ws.append([])
        ws.append(["EUR, present value", BAU, BACS])
        head = ws.max_row
        for label, key in (("Investment", "investment"), ("Energy", "pv_energy"), ("Replacement", "pv_replacement"), ("Maintenance", "pv_maintenance"),
                           ("Life cycle cost", "lcc")):
            ws.append([label, getattr(r.current, key), getattr(r.future, key)])
        ws.append([])
        for row in (("Net present value", r.npv), ("NPV P5", r.npv_p5), ("NPV P95", r.npv_p95),
                    ("Chance of NPV > 0", r.probability),
                    ("Discounted payback (years)", "not within study period" if r.payback is None else r.payback)):
            ws.append(row)
        ws.append([])
        for text in (DISCLAIMER, self.source, *r.warnings):
            ws.append([text])
        for c in ws[head]:
            c.font = Font(bold=True)

        def sheet(title, header, rows):
            s = wb.create_sheet(title)
            s.append(header)
            for row in rows:
                s.append(list(row))
            for c in s[1]:
                c.font = Font(bold=True)
            s.freeze_panes = "A2"
            return s
        sheet("Cumulative cost", ["Year", BAU, BACS],
              zip(range(eco.years + 1), r.current.cumulative.tolist(), r.future.cumulative.tolist()))
        sheet("All upgrades", [*FUNCTIONS, "NPV", "Extra investment", "PV energy saving", "Extra PV replacement",
                               "Energy demand saving"],
              ([*(u["classes"][f] for f in FUNCTIONS), u["npv"], u["extra_investment"], u["energy_saving"],
                u["extra_replacement"], u["demand_saving"]] for u in self.upgrades))
        comp = self.model.components
        sheet("Components", ["Function", "Component", "Unit", "Current quantity", "Desired quantity", "Bought BAU",
                             "Bought BACS", "Unit cost", "Investment BAU", "Investment BACS", "Life mean (y)",
                             "Life std (y)", "Replacements per unit", "PV replacement BAU", "PV replacement BACS",
                             "Extra cost", "Price basis", "Price source", "Life basis", "Life source", "Note"],
              ([x["function"], x["component"], comp[x["component"]]["unit"], *x["q"], *x["bought"], x["cost"], *x["inv"],
                comp[x["component"]]["mean"], comp[x["component"]]["std"], x["rep"], *x["pv"], x["extra"],
                *(comp[x["component"]][k] for k in ("price_status", "price_source", "life_status", "life_source", "note"))]
               for x in self.component_rows(r)))
        sheet("Energy", ["End use", "BAU kWh/y", "BACS kWh/y", "BAU kWh/m2y", "BACS kWh/m2y", "Change"],
              self.energy_rows(r, self.model.gross_area(b.typology)))
        for s in wb:
            s.column_dimensions["A"].width = 34 if s.title == "Summary" else 18
            for col in "BCDEFGHI":
                s.column_dimensions[col].width = 20
            for row in s.iter_rows():
                for c in row:
                    if isinstance(c.value, float):
                        c.number_format = "0.00" if abs(c.value) < 1000 else "#,##0"
        wb.save(folder / f"{name}.xlsx")
        self.figure.savefig(folder / f"{name}.png", dpi=200)
        return name


if __name__ == "__main__":
    ctk.set_appearance_mode("light")
    App().mainloop()
