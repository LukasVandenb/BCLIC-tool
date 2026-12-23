# B•CLIC: life cycle cost of building automation in office buildings

B•CLIC estimates whether upgrading the building automation and control system (BACS) of an office building pays back. You choose a building and a control class (D to A) for temperature, ventilation, shading and lighting. The tool returns the investment, the yearly energy cost saving, the net present value and the discounted payback time.

The energy demand comes from 72,576 EnergyPlus simulations: 7 office typologies, 3 climates (Brussels, Madrid, Stockholm), and variations in window area, envelope, outdoor air flow and occupancy. The simulations were made for the PhD research of Lukas Vandenbogaerde at the University of Antwerp (EMIB research group).

> **Disclaimer.** Component prices and service lives are estimates, based on earlier B-CLIC cost data, catalogue and web prices, and assumptions. The result is an indication for the early design stage, not a quote.

## Getting started
You need Python 3.10 or newer.

1. Download this repository (green **Code** button, **Download ZIP**) and unzip it.
2. Open a terminal in the folder and install the packages once:
   ```
   python -m pip install -r requirements.txt
   ```
3. Start the tool:
   ```
   python bclic_app.py
   ```

## Using the tool
- **Left panel:** choose the typology, window area, envelope and climate, and the new control class per function. Class D is the most basic control, class A the most advanced.
- **Overview:** the payback time, three key figures and the total discounted cost over time for the current and the new control.
- **Details:** the costs per type with their uncertainty, all class combinations ranked by net present value, the component list with sources, and the energy demand per end use.
- **Assumptions:** the current control, the use of the building, energy prices, discount rate, labour and maintenance, and whether the building is existing or new.
- **Export:** all results to Excel and the chart to PNG.

## Files
| File | Content |
|---|---|
| `bclic_app.py` | user interface |
| `bclic_model.py` | calculation, can also be used from your own script |
| `bclic_build_database.py` | rebuilds `data/energy.npz` from a simulation summary (not needed to use the tool) |
| `data/energy.npz` | energy demand per m² for every simulated combination |
| `data/typologies.csv` | per typology: floors, floor area, zones, luminaires, cable lengths and screens |
| `data/packages.csv` | components per function and class |
| `data/components.csv` | unit cost, service life and source per component |

Prices, quantities and service lives are plain CSV files (separator `;`). Edit them to use your own data; the tool reads them at start-up.

## Calculation method
- **Energy:** simulated demand per m² × floor area × number of floors. Heating and cooling are demands, not final energy use. The price per kWh of demand is the energy price divided by the efficiency of the heating or cooling system (default 1).
- **Investment:** for an existing building (default), only the components that are added are bought. For a new building, both systems are bought completely.
- **Replacements:** 2,000 Monte Carlo runs with normally distributed service lives (truncated at 1 year), with a new draw after every replacement. The P5 to P95 band shows the effect of uncertain service lives only.
- **Discounting:** all costs are discounted to year 0. There is no residual value at the end of the study period, and components that are already installed start as new.
- **Not included by default:** installation labour and yearly maintenance (both 0%, adjustable under Assumptions).

## Main assumptions
- Typologies 5, 6 and 7 have no detailed bill of quantities. Their zones and windows come from the simulation models; luminaires and cables are scaled per m² from the other typologies.
- New prices are list or web prices for one product, not contractor quotes. The screen price (EUR 260/m²) is the midpoint of Belgian consumer prices.
- Ventilation B and A: two variable speed drives (4 kW) and two duct pressure sensors per floor, assuming one air handling unit per floor.
- Temperature C, B and A: two zone valves per zone (four-pipe fan coil units).
- Commissioning: one day per automated function.
- Shading class D has no external shading in the simulations, so classes C and A carry the full cost of the screens.
- Service lives without a source: variable speed drive (15 years) and external screen (20 years). The CO2 sensor is assumed to last 15 years, like the other sensors.

## Citation
If you use this tool or its data, please cite the software:

> Vandenbogaerde, L. (2026). *B•CLIC: life cycle cost of building automation in office buildings* (Version 1.0.0) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25558622

The B•CLIC project and the first version of the tool are described in:

> Meysman, J., Vandenbogaerde, L., van Roosmale, S., Verbeke, S., & Audenaert, A. (2025). Development of a preliminary life cycle cost assessment tool for Building Automation and Control Systems in office buildings: The B•CLIC project. In *Proceedings of the 6th International Conference on Building Energy and Environment (COBEE 2025)*, Eindhoven, the Netherlands (pp. 1–8). https://hdl.handle.net/10067/2154050151162165141


