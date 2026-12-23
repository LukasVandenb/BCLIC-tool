# B•CLIC-tool v5

Levenscycluskost van gebouwautomatisering in kantoren, op basis van 72.576 EnergyPlus-simulaties (7 typologieën, 3 klimaten). Vervangt de tool in `BCLIC\Tool`; die map is niet gewijzigd.

## Starten
Open de map in VS Code en run `bclic_app.py`. Nodig: `pip install numpy matplotlib pillow openpyxl customtkinter` (en `pandas` voor het databankscript).

## Exe maken
1. Eenmalig in de terminal: `python -m pip install pyinstaller`
2. Run `bclic_build_exe.py` op een Windows-pc. Het resultaat is `dist\BCLIC.exe`. De map `build` mag weg.

De exe bevat een kopie van de code en van `data`. Maak hem opnieuw na elke aanpassing. De simulatiedata zijn er door een handige gebruiker weer uit te halen.

## Nieuw in v5
- Energiedata uit `phd-thesis_summary-all-simulations_v1.xlsx` (herziene regelmodules, december 2026): 72.576 runs, geen enkele afgekeurd.
- Disclaimer op het hoofdscherm, bij de componenten en in de export: prijzen en levensduren zijn schattingen.

## Nieuw in v4
- Nieuw scherm: één conclusie, drie cijfers en één grafiek. De knop "Details" toont kosten, alle combinaties, componenten en energie. De knop "Assumptions" bevat huidige regeling, gebruik van het gebouw, prijzen en uitgangspunt.
- Extra pakket nodig: `customtkinter`.
- De berekening en de data zijn dezelfde als in v3.

## Nieuw in v3
- Componententabel: huidige en gewenste toestand naast elkaar, subtotalen per functie, totaal per m², levensduur, aantal vervangingen en bron. Klik op een rij voor de bron. Oranje = minstens één aanname.
- Nieuwe componenten: zonekleppen met aandrijving, fancoilregelaar, frequentieregelaar, kanaaldruksensor, zonweringsdoek, zonweringsactor en inbedrijfstelling.
- Zonwering hangt af van de raamoppervlakte (WWR): gevels uit `Sh-C_v2.idf`, hoogstens 15 m² per screen (aanname). Motoren tellen per screen.
- Temp-C krijgt ook bekabeling. Busvoeding en centraal BMS hebben nu een levensduur.
- Nieuw invoerveld voor jaarlijks onderhoud (% van de geïnstalleerde componenten, standaard 0%).
- De resultaten verschillen van v2, omdat er kosten bijkomen.

## Nieuw in v2
- Tekst in een keuzelijst blijft zichtbaar na een keuze.
- "Starting point" vervangt het vinkje "Existing building"; het vinkje voor gedeelde sensoren heeft een duidelijkere naam. De berekening is niet gewijzigd.
- Script om een exe te maken.

## Bestanden
| Bestand | Inhoud |
|---|---|
| `bclic_app.py` | venster, figuren, export |
| `bclic_model.py` | berekening, ook los te gebruiken vanuit een script |
| `bclic_build_database.py` | maakt `data/energy.npz` uit de simulatieresultaten |
| `bclic_build_exe.py` | maakt een exe |
| `data/typologies.csv` | per typologie: verdiepingen, oppervlakte, aantal zones, armaturen, kabellengtes, screens (per verdieping) |
| `data/packages.csv` | componenten per functie en klasse |
| `data/components.csv` | eenheidsprijs, levensduur en bron per component |

## Nieuwe simulatieresultaten inladen
1. Zet in `bclic_build_database.py` bovenaan het pad bij `SOURCES` (samenvattingswerkboek, of de csv van `PostProcessConsumption.py`) en pas `NOTE` aan. Die tekst staat onderaan in de tool.
2. Run het script. Het weigert dubbele of ontbrekende combinaties, nulresultaten en runs die voor het jaareinde stopten (Li-D-verlichting wijkt dan meer dan 0,5% af).

Meerdere bestanden mag: een later bestand vervangt dezelfde runs uit een eerder bestand. Meng geen resultaten met de oude en de nieuwe definitie van klasse D.

**Disclaimer.** Eenheidsprijzen en levensduren van de componenten zijn schattingen (oude B-CLIC-data, catalogus- en webprijzen, aannames). De tool geeft een indicatie voor het vroege ontwerp, geen offerte.

## Rekenwijze
- Energie: demand per m² x oppervlakte x aantal verdiepingen. De simulaties gelden voor één verdieping, de componenten voor het hele gebouw.
- Verwarming en koeling zijn vraag, geen verbruik. Prijs per kWh vraag = energieprijs / rendement.
- Vervangingen: 2.000 Monte Carlo-runs, normale verdeling afgekapt op 1 jaar, nieuwe trekking na elke vervanging. Alle stuks van één type falen samen: het gemiddelde verandert daar niet door, de P5-P95-band is wel breder dan bij onafhankelijke uitval.
- "Existing building" (standaard): het huidige systeem kost niets, enkel bijkomende componenten worden gekocht. "New building": beide systemen worden nieuw gekocht, zoals in de oude tool.
- Geen restwaarde op het einde van de studieperiode. Bestaande componenten starten als nieuw.

## Fouten in de oude tool die hier opgelost zijn
1. `TL FIXTURES` en `DIMMABLE FIXTURES` in de kostenlijst stonden als enkelvoud in `Components.xml`: armaturen werden in de geautomatiseerde scenario's nooit vervangen, in het referentiescenario wel.
2. De levensduur werd eenmaal getrokken, naar beneden afgerond en herhaald. Een TL-armatuur (56,3 ± 33,7 jaar) werd zo gemiddeld 1,26 keer vervangen in 20 jaar, nu 0,10 keer.
3. `Te-Setback-Occ` in de keuzelijst heette `Te-Occ-Setback` in de kostenlijst: aanwezigheidsgestuurde verwarming kostte EUR 0.
4. Begon de huidige toestand met een component zonder levensduur (bv. automatische verlichting), dan waren alle vervangingskosten 0 in beide scenario's.
5. Een component die in twee functies voorkomt, telde voor de vervanging maar één keer mee.
6. De cumulatieve grafiek telde verdisconteerde energie en niet-verdisconteerde vervangingen op.
7. De keuze van de warmte- en koudeopwekker had geen effect. Vervangen door rendementen.

## Keuzes die je moet nakijken
- Typologie 5, 6 en 7 hadden geen kostendata. Zones komen uit de IDF (T5: lijst met 30 zones), ramen ook bij T6 en T7. Armaturen en kabels zijn geschaald per m² (T5 zoals T2-T4, T6 en T7 zoals T1). De ramen van T5 zijn geschat.
- Nieuwe prijzen zijn brutoprijzen of webprijzen voor één product, geen offertes. De screenprijs (EUR 260/m²) is het midden van Belgische consumentenprijzen; de btw-status is niet vermeld.
- Ventilatie B en A: twee frequentieregelaars en twee druksensoren per verdieping, overal 4 kW. Dat veronderstelt één luchtgroep per verdieping.
- Temp-C, B en A: twee zonekleppen per zone (vierpijps-fancoil).
- Inbedrijfstelling: één dag per geautomatiseerde functie, zodat vier functies de vier dagen van I1 (hoofdstuk 5) geven. Voor grote gebouwen is dat te weinig.
- Levensduren zonder bron: frequentieregelaar (15 jaar) en screen (20 jaar). Spreiding van nieuwe componenten: 30%, zoals bij de B-CLIC-motoren, behalve bij de druksensor.
- CO2-sensor: 15 jaar zoals de andere sensoren. De tabel van de University of Illinois geeft maar 5 jaar.
- Sh-D heeft in de simulaties geen zonwering, dus Sh-C en Sh-A dragen de volledige kost van de screens.
- Nieuwe samenstellingen: Ve-B = Ve-C + aanwezigheidssensor + variabel debiet; Temp-A = Temp-B + buitentemperatuursensor.
- Regelklep bij constant debiet: EUR 100 zoals elders, niet EUR 400.
- Installatiearbeid en onderhoud: standaard 0%, instelbaar.
- Oude eenheidsprijzen (2024) en energieprijzen zijn niet geactualiseerd.
