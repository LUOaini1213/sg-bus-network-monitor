# Third-party notices

Third-party data, documents and models used or referenced by this repository
are not covered by this licence and remain under their original terms; see the
README and any data-source notes.

## Government open data

Contains information from LTA DataMall (Bus Routes accessed on 22 April 2026 and
26 September 2026; Bus Services, Bus Stops, Passenger Volume by Bus Stops and by
Origin Destination Bus Stops, Traffic Speed Bands, Traffic Incidents, Bus
Arrival, and the map layers Kerb Line, Lane Marking and Bus Stop Location accessed on the dates given in the README's "Data sources"), made
available under the terms of the Singapore Open Data Licence version 1.0:
<https://datamall.lta.gov.sg/content/datamall/en/SingaporeOpenDataLicence.html>.

- `data/reference/busroutes_20260422.csv.gz` is a copy of the Bus Routes dataset
  with fewer columns. The files under `outputs/` are derived from the datasets
  above.
- `docs/plans/` holds parts of the layers Kerb Line and Lane Marking around bus
  stops, cut, turned and simplified. `docs/stops_index.json` and `docs/cards/`
  are derived from the stop tables. The page shows the credit under each drawing.
- Datasets taken from data.gov.sg, such as the URA Master Plan 2019 boundaries
  and land use, are under the same licence:
  <https://data.gov.sg/open-data-licence>.
- The agencies do not endorse this project, and the data comes without warranty.

## OpenStreetMap

Stop positions, the walking network and the stop tables (`outputs/stop_*.csv`:
lanes, speed limits, signals, turns), the road lines in `docs/plans/`, the roads
in `docs/basemap.json` and the cards in `docs/cards/` contain data from OpenStreetMap,
© OpenStreetMap contributors, under the Open Database License 1.0:
<https://www.openstreetmap.org/copyright>.

## Other sources of `data/reference/`

- `lta_stop_design_rules.csv` restates numbers from two published documents of the
  Land Transport Authority, with the page of each: Civil Design Criteria
  E/GD/09/106/A3 (December 2025) and Infrastructure Design Criteria Volume C
  E/GD/09/130/VOLC/A1 (November 2022). The documents remain LTA's; use them, not
  this file, for design work.
- `stops_with_b_signal_second_hand.csv` and `bus_hub_stops_second_hand.csv` hold
  only stop codes and short stop names from <https://landtransportguru.net>, read
  on 25 December 2026. They are second-hand and incomplete, and serve as a check.
