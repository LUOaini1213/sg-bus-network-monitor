# Data dictionary

The database file is `data/processed/sgbus.duckdb`, rebuilt by `python run_all.py`. Row counts are from the build of 2026-09-26.

## Database tables

### `stops` (5,209 rows): DataMall Bus Stops, with an OpenStreetMap cross-check
| Column | Type | Meaning |
|---|---|---|
| BusStopCode | text, 5 digits | LTA stop code, zero-padded (primary key) |
| RoadName, Description | text | LTA road and stop names (abbreviated, e.g. "Upp S'goon Rd") |
| Latitude, Longitude | float, WGS84 | LTA stop position |
| osm_lat, osm_lon | float | Position of the OSM `highway=bus_stop` node whose `ref` equals the stop code; null for 15 stops |
| shelter | text | OSM `shelter` tag, where mapped |

### `bus_services` (802 rows): DataMall Bus Services
| Column | Meaning |
|---|---|
| ServiceNo, Direction | Service and direction (1 or 2); key |
| Operator | SBST, SMRT, TTS or GAS |
| Category | TRUNK (587), FEEDER (113), CITY_LINK (68), EXPRESS (34) |
| OriginCode, DestinationCode | Terminal stop codes |
| AM_Peak_Freq, AM_Offpeak_Freq, PM_Peak_Freq, PM_Offpeak_Freq | Scheduled headway band in minutes, e.g. "09-12"; "-" means no service in that period |
| LoopDesc | Loop point for loop services |

### `bus_routes` (26,842 rows): DataMall Bus Routes
| Column | Meaning |
|---|---|
| ServiceNo, Direction, StopSequence | Key: the n-th stop of a service direction |
| BusStopCode | Stop served |
| Distance | Cumulative km from the first stop |
| WD/SAT/SUN_FirstBus, _LastBus | First and last bus times at this stop (HHMM) |

### `bus_links` (26,043 rows): derived
One row for each pair of consecutive stops on a service route.
| Column | Meaning |
|---|---|
| ServiceNo, Direction, StopSequence | Route row of the link's first stop |
| from_stop, to_stop | Consecutive stop codes |
| link_km | Difference in cumulative distance |

### `corridor_links` (7,845 rows): derived by `src/corridors.py`
One row per directed stop-to-stop link, aggregated over all the services that use it.
| Column | Meaning |
|---|---|
| from_stop, to_stop | Directed link (key) |
| services | Number of distinct services on the link |
| service_list | Service numbers, space-separated |
| link_km | Median link length across those services |
| AM_Peak_bph, AM_Offpeak_bph, PM_Peak_bph, PM_Offpeak_bph | Scheduled weekday buses per hour, averaged over the period and summed over services: 06:30–08:30, 08:30–17:00, 17:00–19:00 and 19:00–24:00. A service counts only between its first and last weekday bus at from_stop: 60 / mid-point headway for that time, plus half a bus for its start and for its end when they fall inside the period (`src/timetable.py`). Corrected on 25 December 2026: before, every service counted for the whole period |
| bus_km_am_peak | AM_Peak_bph × link_km |
| from_* / to_* | Road name, stop name and coordinates of each end |

### `stop_volume` (812,444 rows): DataMall Passenger Volume by Bus Stops, 2026-02, 2026-06, 2026-07 and 2026-08
| Column | Meaning |
|---|---|
| YEAR_MONTH | "YYYY-MM" |
| DAY_TYPE | WEEKDAY or WEEKENDS/HOLIDAY |
| TIME_PER_HOUR | Hour of day (0–23; 14 rows fall outside this range and are excluded from analyses) |
| PT_CODE | Stop code |
| TOTAL_TAP_IN_VOLUME, TOTAL_TAP_OUT_VOLUME | Card taps summed over **all days of that type in the month** (divide by `day_counts()` in `src/demand.py`) |

### `speedband_match` (26,406 rows): derived by `src/priority.py`
Links each LTA speed-band road segment to the bus links it runs along.
| Column | Meaning |
|---|---|
| from_stop, to_stop | Bus link |
| LinkID | Speed-band segment ID (geometry in `data/raw/datamall/speedband_links.csv`) |
| RoadName, RoadCategory | Segment road name; category 1 = expressway |
| seg_m | Segment length in metres (SVY21) |
| link_km | Bus link length, used to check valid speed coverage separately in each snapshot |
| seg_road | Normalised segment road name |
| same_road | True if the segment's road name matches either stop's road |

### `od_202607`, `od_202608` (DataMall Passenger Volume by Origin Destination Bus Stops)
One row per origin stop, destination stop, day type and hour.
| Column | Meaning |
|---|---|
| YEAR_MONTH, DAY_TYPE, hour | As in `stop_volume` |
| o, d | Tap-in and tap-out stop codes (5 characters) |
| trips | Trips summed over all days of the day type in the month |

### `stop_pa`
Each stop's URA MP2019 planning area and SVY21 position (x, y). The four stops in Johor Bahru are labelled "JOHOR BAHRU (cross-border)".

## Stop tables (one row per bus stop)

Three scripts describe every bus stop. They read files that are not in this repository (LTA's kerb and marking layers, the OpenStreetMap extract, the network database), so their tables are built on demand. The column lists below are those of the scripts; a test compares them.

| Script | Writes | One row per | What it answers |
|---|---|---|---|
| `src/stop_layout.py` | `stops_geo.csv` | LTA stop code | which side of which road, bay or in lane, lanes, bus lane, painted boxes, distance to signals and crossings, shelter |
| `src/stop_demand.py` | `stops_traffic.csv`, with `_assumptions.csv`, `_observed.csv` and `_meta.json` | stop code of the bus network | buses and passengers per hour, road speed beside the stop, how often a bus finds the stop full |
| `src/stop_facts.py` | `stops_extra.csv`, with `_links.csv` and `_meta.json` | stop of the layout table | front of the stop, yellow box at the bay exit, room for buses, turns at the next junction with signals, speed limit |

Run them in this order: the third reads the table of the first. Distances along the road are metres from the stop position, positive ahead of the bus. "Peak" means a weekday, 06:30-08:30 or 17:00-19:00.

### `stops_geo.csv`: layout, by `src/stop_layout.py`

| Column | Meaning | Unit |
|---|---|---|
| `stop` | LTA bus stop code | - |
| `stop_name` | name on the pole (LTA) | - |
| `road_name` | road name (LTA DataMall) | - |
| `osm_road` | name of the matched OpenStreetMap road | - |
| `osm_way` | OpenStreetMap way number | - |
| `road_class` | OpenStreetMap road class | - |
| `two_way` | both directions share one carriageway line in OpenStreetMap | - |
| `side` | side of the road on which the stop stands | compass |
| `heading` | direction of travel at the stop | compass |
| `heading_deg` | direction of travel at the stop, clockwise from north | degrees |
| `route_cos` | agreement of that direction with previous stop -> stop -> next stop: 1 same way, -1 opposite | - |
| `position_from` | position used: LTA pole or OSM stop node | - |
| `position_why` | why the OSM node was used | - |
| `osm_gap_m` | distance between LTA's pole and the OSM stop node | m |
| `osm_along_m` | the same along the road, OSM ahead positive | m |
| `osm_same_carriageway` | both positions lead to the same carriageway and direction | - |
| `x` | position used, easting SVY21 | m |
| `y` | position used, northing SVY21 | m |
| `pole_to_kerb_m` | position used to the left kerb, positive behind the kerb | m |
| `status` | ok, or why the kerb could not be read | - |
| `stop_form` | bay, in-lane or unclear: kerb and LTA's paint read together | - |
| `form_basis` | what stop_form rests on | - |
| `kerb_type` | bay, in-lane, unclear or unknown, from the kerb line alone (see set_back) | - |
| `unclear_why` | what the kerb does where kerb_type is unclear | - |
| `set_back_m` | set-back of the kerb held over 12 m at the stop | m |
| `deepest_m` | deepest set-back of the bay | m |
| `straight_m` | length of the straight part of the bay | m |
| `bay_size` | nearest LTA standard: single 18, double 32, triple 46 m | - |
| `taper_in_m` | length of the taper into the bay | m |
| `taper_out_m` | length of the taper out of the bay | m |
| `room_m` | length set back by at least 2.6 m, the widest legal vehicle | m |
| `bay_from_m` | where the bay is 1.5 m deep, before the stop | m |
| `bay_to_m` | where the bay is 1.5 m deep, after the stop | m |
| `opens_from_side_road` | the bay starts at a side road, without a taper | - |
| `reference` | what the set-back was measured against | - |
| `kerb_seen` | share of the kerb found from 60 m before to 50 m after the stop | - |
| `mouth_line` | broken white line A across the mouth of a bay (paint, not used for kerb_type) | - |
| `paint_check` | does the paint agree with kerb_type | - |
| `lanes` | lanes in the direction of travel at the stop, bay not counted | lanes |
| `lanes_from` | source of lanes | - |
| `lanes_marked` | lanes counted from LTA's lane markings | lanes |
| `osm_lanes` | lanes in this direction in OpenStreetMap | lanes |
| `strip_m` | width of those lanes together | m |
| `bus_lane` | bus lane beside the stop: none, normal, full-day, or nearby (within 100 m) | - |
| `bus_lane_line` | its line at the stop: solid or broken | - |
| `bus_lane_starts_m` | where the bus lane starts, if within 100 m | m |
| `bus_lane_ends_m` | where the bus lane ends, if within 100 m | m |
| `osm_bus_lane` | bus lane tagged in OpenStreetMap on the matched way | - |
| `bus_zone` | yellow bus zone outline in the road, code S, at the stop | - |
| `bus_zone_m` | length of that outline | m |
| `bus_zone_from_m` | where it starts | m |
| `bus_zone_to_m` | where it ends | m |
| `bus_zone_kerb_m` | length of a line of code S along the kerb itself, mostly the back of a bay | m |
| `bus_zone_other_code` | the same outline drawn with another yellow line code (G or L) | - |
| `bus_zone_other_m` | its length | m |
| `give_way_box` | yellow box of the give-way-to-buses scheme, code Y | - |
| `give_way_box_from_m` | where that box starts | m |
| `give_way_line` | give-way-to-buses lines, code D1 | - |
| `signal_ahead_m` | to the next traffic signal: its painted stop line, or OSM's signal | m |
| `signal_ahead_at` | junction or crossing only | - |
| `signal_ahead_seen` | source: LTA lines, OSM or both | - |
| `stop_line_ahead_m` | to the next line painted across the bus's lanes | m |
| `junction_ahead_m` | to the next junction with a public road, signalled or not (OSM) | m |
| `signal_behind_m` | back to the last traffic signal: the crossing at the junction exit, or the stop line | m |
| `signal_behind_at` | junction or crossing only | - |
| `signal_behind_seen` | source: LTA lines, OSM or both | - |
| `stop_line_behind_m` | back to the last line painted across the bus's lanes | m |
| `junction_behind_m` | back to the last junction with a public road (OSM) | m |
| `crossing_m` | to the nearest marked pedestrian crossing, negative behind | m |
| `crossing_type` | signals, zebra or marked | - |
| `junction_position` | just before, just after or between signalled junctions: stop line within 75 m | - |
| `shelter` | yes = roof number recorded; no number; unknown = field empty | - |
| `roof_no` | BUS_ROOF_N as published | - |
| `osm_shelter` | shelter tag in OpenStreetMap | - |
| `service_type` | SERVICE_TY as published | - |
| `place` | interchange or terminal (SERVICE_TY BI, BT, BD), or street | - |
| `lta_x` | LTA pole, easting SVY21 | m |
| `lta_y` | LTA pole, northing SVY21 | m |
| `development` | used to build the rules, not in the accuracy check | - |

### `stops_traffic.csv`: buses, passengers, speed and berth use, by `src/stop_demand.py`

| Column | Meaning | Unit |
|---|---|---|
| `stop_code` | LTA bus stop code, 5 characters | text |
| `services` | Services that call at the stop on any day, at any time | count |
| `buses_am_per_h` | Scheduled buses, weekday morning peak (06:30-08:30), each service only while it runs | buses per hour |
| `buses_midday_per_h` | Scheduled buses, weekday 08:31-16:59, each service only while it runs | buses per hour |
| `buses_pm_per_h` | Scheduled buses, weekday evening peak (17:00-19:00), each service only while it runs | buses per hour |
| `buses_am_repo_rule_per_h` | Morning peak by the earlier rule of corridors.py: every service runs through the whole period | buses per hour |
| `buses_midday_repo_rule_per_h` | The same, 08:31-16:59 | buses per hour |
| `buses_pm_repo_rule_per_h` | The same, evening peak | buses per hour |
| `terminal_share` | Share of the morning-peak buses that start or end their trip here | 0 to 1 |
| `services_passing_twice` | Service directions that call here twice on one trip (loops); both calls are counted above | count |
| `boardings_am_per_h` | Weekday tap-ins per hour, 07:00-08:59 | passengers per hour |
| `alightings_am_per_h` | Weekday tap-outs per hour, 07:00-08:59 | passengers per hour |
| `boardings_pm_per_h` | Weekday tap-ins per hour, 17:00-18:59 | passengers per hour |
| `alightings_pm_per_h` | Weekday tap-outs per hour, 17:00-18:59 | passengers per hour |
| `boardings_am_per_bus` | Passengers boarding per scheduled bus, 07:00-08:59 | passengers per bus |
| `alightings_am_per_bus` | Passengers alighting per scheduled bus, 07:00-08:59 | passengers per bus |
| `boardings_pm_per_bus` | Passengers boarding per scheduled bus, 17:00-18:59 | passengers per bus |
| `alightings_pm_per_bus` | Passengers alighting per scheduled bus, 17:00-18:59 | passengers per bus |
| `volume_flag` | August 2026 against the median of February, June and July in the repo's monthly check: surge, drop, none, or not tested (under 300 boardings a day) | text |
| `road_matched_share` | Share of the road within 100 m of the stop that has speed-band segments | 0 to 1 |
| `speed_am_kmh` | General-traffic speed beside the stop, 07:30-09:30: median of the daily medians | km/h |
| `speed_am_q1_kmh` | A quarter of the mornings were slower than this | km/h |
| `speed_am_q3_kmh` | A quarter of the mornings were faster than this | km/h |
| `speed_am_mornings` | Weekday mornings with a valid speed beside the stop | count |
| `speed_night_kmh` | General-traffic speed beside the stop at night, 22:00-05:00: median of all snapshots | km/h |
| `berth_time_am_s` | Estimated time one bus holds a berth, morning: doors, passengers, clearing the berth | seconds |
| `berth_time_pm_s` | The same, evening | seconds |
| `berth_load_am` | Berths in use on average, morning peak: buses per second times berth time | berths |
| `berth_load_pm` | The same, evening peak | berths |
| `full_am_1_berth` | Estimated share of buses that find the stop full, morning peak, room for 1 bus | 0 to 1 |
| `full_am_2_berths` | The same, room for 2 buses | 0 to 1 |
| `full_am_3_berths` | The same, room for 3 buses | 0 to 1 |
| `full_pm_1_berth` | Estimated share of buses that find the stop full, evening peak, room for 1 bus | 0 to 1 |
| `full_pm_2_berths` | The same, room for 2 buses | 0 to 1 |
| `full_pm_3_berths` | The same, room for 3 buses | 0 to 1 |
| `handbook_full_am_1_berth` | Failure rate by the US handbook formula, morning peak, room for 1 bus | 0 to 1 |
| `handbook_full_am_2_berths` | The same, room for 2 buses | 0 to 1 |
| `handbook_full_am_3_berths` | The same, room for 3 buses | 0 to 1 |
| `handbook_full_pm_1_berth` | Failure rate by the US handbook formula, evening peak, room for 1 bus | 0 to 1 |
| `handbook_full_pm_2_berths` | The same, room for 2 buses | 0 to 1 |
| `handbook_full_pm_3_berths` | The same, room for 3 buses | 0 to 1 |
| `lta_bay_size_buses` | Buses the bay should hold by LTA's 2015 design table, for the busier peak | buses |
| `observed_minutes` | Minutes watched on all mornings, 06:30-10:00, live stops only | minutes |
| `observed_2plus` | Share of those minutes in which 2 or more buses reach the stop | 0 to 1 |
| `observed_3plus` | Share of those minutes in which 3 or more buses reach the stop | 0 to 1 |
| `observed_minutes_am` | Minutes watched in the morning peak (06:30-08:30), live stops only | minutes |
| `observed_buses_am_per_h` | Buses inferred to reach the stop per hour in those minutes | buses per hour |
| `observed_2plus_am` | Share of those minutes in which 2 or more buses reach the stop | 0 to 1 |
| `observed_3plus_am` | Share of those minutes in which 3 or more buses reach the stop | 0 to 1 |

### `stops_extra.csv`: more facts per stop, by `src/stop_facts.py`

The turn columns of one peak add up to the buses of that peak in `stops_traffic.csv`.

| Column | Meaning | Unit |
|---|---|---|
| `stop` | LTA bus stop code, 5 characters | text |
| `front_m` | From the stop to the front of the stopping place: the end of the exit taper of a bay, or the front end of the yellow outline of an in-lane stop; 0 where neither is known | m |
| `front_from` | What front_m is: end of the exit taper, end of the line across the bay (bays that only the paint shows), front of the yellow outline, or stop position (neither known) | text |
| `back_m` | From the stop back to the start of the entry taper or the back end of the outline (negative); empty where neither is known | m |
| `exit_taper_m` | Length of the exit taper, from the end of the straight part to front_m (LTA's drawing: 20 m; bays read from the kerb only) | m |
| `signal_gap_m` | From the front of the stopping place to the stop line of the next traffic signal along the road, at a junction or a crossing; negative: the line lies beside the taper; empty: none within 600 m | m |
| `signal_from` | Where that signal comes from: layout table, or lines read again (LTA's lines show one more than 10 m nearer, mostly by solid crossing lines, an older code that the layout table does not read) | text |
| `junction_gap_m` | The same to the stop line of the next junction with signals; signals of a pedestrian crossing alone do not count | m |
| `junction_from` | How that junction was found: bus route (the first one a bus of this stop passes before its next stop) or road ahead (within 600 m along the road; no bus passes it before its next stop) | text |
| `junction_seen` | Source of its signals: LTA lines, OSM or both | text |
| `junction_ways` | Ways out of that junction as the bus sees them: any of left, straight, right | text |
| `exit_box` | Ordinary yellow box (code N) in the lane next to the kerb beside the exit taper: yes, no, unknown (no kerb beside the box, so it may belong to a side road, or the taper is not known); empty for stops that are not bays | text |
| `exit_box_from_m` | Where that box starts, from the stop | m |
| `exit_box_to_m` | Where it ends, from the stop | m |
| `exit_box_width_m` | Its width across the lanes; a lane is about 3 to 3.5 m | m |
| `box_past_exit_m` | From the end of the exit taper to the first yellow box that starts past it, up to 25 m; such boxes mostly keep a side road, a junction or a gap in the median clear | m |
| `room_m` | Length that decides how many buses fit | m |
| `room_from` | Where room_m comes from: bay (its straight part), outline S, outline G or L (yellow outline of an in-lane stop), or unknown | text |
| `spaces` | Buses that fit: 1; 2 from 30 m, 3 from 44 m, 4 from 58 m, 5 from 72 m (LTA's lengths less 2 m of reading error) | buses |
| `turn_left_am_per_h` | Scheduled buses, weekday morning (06:30-08:30) peak, that turn left at the junction with signals that junction_gap_m leads to | buses per hour |
| `turn_left_pm_per_h` | Scheduled buses, weekday evening (17:00-19:00) peak, that turn left at the junction with signals that junction_gap_m leads to | buses per hour |
| `turn_straight_am_per_h` | Scheduled buses, weekday morning (06:30-08:30) peak, that go straight on there | buses per hour |
| `turn_straight_pm_per_h` | Scheduled buses, weekday evening (17:00-19:00) peak, that go straight on there | buses per hour |
| `turn_right_am_per_h` | Scheduled buses, weekday morning (06:30-08:30) peak, that turn right there | buses per hour |
| `turn_right_pm_per_h` | Scheduled buses, weekday evening (17:00-19:00) peak, that turn right there | buses per hour |
| `turn_none_am_per_h` | Scheduled buses, weekday morning (06:30-08:30) peak, that do not pass it: no junction with signals before the next stop, the bus leaves this road first, or the trip ends here | buses per hour |
| `turn_none_pm_per_h` | Scheduled buses, weekday evening (17:00-19:00) peak, that do not pass it: no junction with signals before the next stop, the bus leaves this road first, or the trip ends here | buses per hour |
| `turn_unknown_am_per_h` | Scheduled buses, weekday morning (06:30-08:30) peak, that take a way that could not be derived | buses per hour |
| `turn_unknown_pm_per_h` | Scheduled buses, weekday evening (17:00-19:00) peak, that take a way that could not be derived | buses per hour |
| `right_services` | Services that turn right there, on any day | text |
| `approach_tag` | Turn lanes that OpenStreetMap maps where these services drive up to that junction, from left to right; empty where no bus turns right or none are mapped | text |
| `approach_lanes` | Number of these lanes | lanes |
| `right_lanes` | How many of them turn right | lanes |
| `speed_limit_kmh` | Speed limit tagged in OpenStreetMap on the stop's road; empty where it is not tagged | km/h |
| `joins_before` | Does another one-way road join from behind within 50 m before the stop: yes, no, unknown | text |
| `join_before_m` | How far back it joins | m |

### `stops_extra_links.csv`: one row per drive between two stops, by `src/stop_facts.py`

| Column | Meaning | Unit |
|---|---|---|
| `from_stop` | LTA code of the stop | text |
| `to_stop` | LTA code of the next stop | text |
| `services` | Services on this drive between the two stops | text |
| `buses_am_per_h` | Their scheduled buses, weekday morning peak | buses per hour |
| `buses_pm_per_h` | The same, evening peak | buses per hour |
| `table_m` | Distance by LTA's route table, in steps of 100 m | m |
| `drive_m` | Length of the drive found on the road graph | m |
| `drive` | shortest drive, or drive along the service's own route in OpenStreetMap (mapped route) where the shortest one leaves it | text |
| `on_route` | Share of the shortest drive that lies on the services' own routes in OpenStreetMap (the lowest over the services) | 0 to 1 |
| `turn` | Turn at the first junction with signals: left, straight, right, none (no such junction before the next stop), unknown | text |
| `why` | Why the turn is unknown | text |
| `change_deg` | Change of direction from 30 m before to 30 m after the junction, to the right positive | degrees |
| `signals_m` | From the stop to the stop line of that junction, along the drive | m |
| `signals_seen` | Source of its signals: LTA lines, OSM or both | text |
| `by_link_road` | The bus passes the junction on a link road | text |
| `junction_from_m` | First crossing point of the junction, from the stop | m |
| `junction_to_m` | Last crossing point | m |
| `ways_out` | Ways out of the junction as the bus sees them | text |
| `approach_tag` | Turn lanes that OpenStreetMap maps on the way up to the junction, from left to right | text |
| `approach_lanes` | Number of these lanes | lanes |
| `right_lanes` | How many of them turn right | lanes |

### `stop_paint.csv`: a second look at the drawings, by `src/stop_paint.py`

Committed in `outputs/`, one row per stop that has a scale drawing in `docs/plans/`. It names the boxes and the bus lane paint that the drawing shows, by wider limits than those of the two stop tables. [STOP_SCREEN.md](STOP_SCREEN.md) gives the limits.

| Column | Meaning | Unit |
|---|---|---|
| `stop` | LTA bus stop code, 5 characters | text |
| `exit_paint` | What the drawing shows beside the way out of the bay, from its start to 10 m after its end; empty: nothing, or no bay | text |
| `exit_paint_from_m` | Where the first of it starts, from the end of the way out, positive after it | m |
| `lane_paint` | Does the drawing show bus lane paint beside the stop: yes, no | text |

### `stop_screen.csv`: the stop screen, by `src/stop_screen.py`

Committed in `outputs/`, one row per stop (5,205). Answers are yes, no, cannot tell or left out, and for `too_short` also our estimate only, which is not a flag. [STOP_SCREEN.md](STOP_SCREEN.md) explains the rules.

| Column | Meaning | Unit |
|---|---|---|
| `stop` | LTA bus stop code, 5 characters | text |
| `stop_name` | Name of the stop | text |
| `road_name` | Road | text |
| `lat` | Latitude, WGS84 | degrees |
| `lon` | Longitude, WGS84 | degrees |
| `heading` | Direction in which the bus travels at the stop | compass |
| `stop_kind` | bay, in-lane (the bus stops in the traffic lane) or unclear | text |
| `set_back_m` | How far the kerb is set back at the stop | m |
| `room_m` | Straight part of the bay, or length of the yellow outline | m |
| `fits_buses` | Buses that fit; empty where the length is not known | buses |
| `lanes` | Lanes in the bus's direction, bay not counted | lanes |
| `bus_lane` | Bus lane beside the stop: none, normal, full-day, or nearby (within 100 m) | text |
| `speed_limit_kmh` | Speed limit in OpenStreetMap | km/h |
| `lanes_osm` | The same in OpenStreetMap | lanes |
| `services` | Services that call here | count |
| `buses_am_per_h` | Scheduled buses, weekday 06:30-08:30 | buses per hour |
| `buses_pm_per_h` | Scheduled buses, weekday 17:00-19:00 | buses per hour |
| `buses_per_h` | The busier of the two | buses per hour |
| `left_out` | Why the stop is not judged; empty where it is | text |
| `no_help_out` | Bay with no bus priority box, yellow box or bus lane in LTA's road markings | answer |
| `no_help_out_ignoring_yellow_box` | The same if an ordinary yellow box beside the way out does not count as help | answer |
| `no_help_out_why` | Reason, for yes and cannot tell | text |
| `no_help_out_sure` | How sure a yes is: clear, some doubt, or check the data first. This rates the data, not whether the problem is real | text |
| `no_help_out_rank` | Rank among the flagged stops, by buses per hour | rank |
| `near_signals` | Closer to the next junction with signals than LTA's distance for new stops | answer |
| `near_signals_why` | Reason, for yes and cannot tell | text |
| `near_signals_sure` | How sure a yes is | text |
| `near_signals_rank` | Rank, by buses per hour that turn right, then by buses per hour | rank |
| `gap_to_signals_m` | From the front of the stop to the stop line of that junction; negative: the line lies beside the way out | m |
| `design_distance_m` | LTA's shortest distance for a new stop of this kind; empty where two readings differ and that decides the answer | m |
| `short_by_m` | How much is missing, for flagged stops | m |
| `lane_changes` | Lanes that buses turning right have to change, by the reading that asks for the shorter distance; 0 where every lane at the junction turns right; empty where no bus turns right | lanes |
| `junction_lanes` | Lanes at that junction where the right-turning buses drive up to it, from OpenStreetMap | lanes |
| `junction_right_lanes` | How many of them turn right | lanes |
| `crossing_after_m` | From the front of the stop to the stop line of a pedestrian crossing with signals, where one comes before the next junction with signals; negative: beside the way out | m |
| `right_turning_buses_per_h` | Buses that turn right there, busier peak | buses per hour |
| `too_short` | LTA's size table asks for more room than the bay has: yes. our estimate only: the table does not, but we estimate that many buses find the stop full; this is no flag | answer |
| `too_short_why` | Reason, for yes, our estimate only and cannot tell | text |
| `too_short_sure` | How sure a yes or an estimate is; never better than some doubt | text |
| `too_short_rank` | Rank of the yes stops, by the buses an hour above what the table allows, then by buses per hour | rank |
| `too_short_signs` | strong: LTA's size table and the estimate both say so; size table; estimate | text |
| `asks_for_buses` | Room that LTA's size table asks for, bays only | buses |
| `above_table_per_h` | Buses an hour in the busier peak above what the table allows for the room there is | buses per hour |
| `finds_full_share` | Estimated share of buses that find the stop full, worse peak; from room for 4 buses on it is an upper limit. From 0.5 on, more buses probably fit than the drawing suggests | 0 to 1 |
| `finds_full_per_h` | The same in buses per hour | buses per hour |
| `slow_no_bus_lane` | Slow morning traffic beside the stop and no bus lane | answer |
| `slow_no_bus_lane_why` | Reason, for yes and cannot tell | text |
| `slow_no_bus_lane_sure` | How sure a yes is | text |
| `slow_no_bus_lane_rank` | Rank, by the bus time lost per km | rank |
| `speed_am_kmh` | Traffic beside the stop, weekday 07:30-09:30, typical morning | km/h |
| `speed_night_kmh` | The same at night, 22:00-05:00 | km/h |
| `bus_min_lost_per_km_h` | Buses per hour times the extra minutes per km against the night speed | minutes |
| `paint_in_drawing` | Boxes and bus lanes that the scale drawing shows and the tables do not count: beside the way out, or beside the stop (stop_paint.csv) | text |
| `also_seen` | Facts worth knowing that raise no flag | text |
| `measures` | Measures to consider, separated by semicolons | text |
| `measures_why` | Why each one | text |
| `measures_against` | What speaks against each one | text |
| `not_suggested` | Usual measures that are not suggested here, and why | text |
| `why_not_sure` | Facts that make a flag less sure | text |
| `check_on_site` | At most five numbered checks from the pavement, the most telling first | text |
| `visit` | How long these checks take, by our own guess, and when to go; all counts of one stop belong to one peak | text |

## Reference data (`data/reference/`, committed)

| File | Contents |
|---|---|
| `network_events_2026.csv` | Officially documented events used to verify anomaly causes: event_id, date_from, date_to, kind (stop closure, route change, renumbering, new service, academic term, school holiday), stops, services, description, source |
| `busroutes_20260422.csv.gz` | DataMall Bus Routes as pulled on 2026-04-22 (ServiceNo, Operator, Direction, StopSequence, BusStopCode, Distance), kept because DataMall serves only the current network |
| `stop_capacity_assumptions.csv` | Numbers behind the berth estimate of `src/stop_demand.py`: name, value, range, unit, source and link |
| `stop_full_lookup.csv` | Share of buses that find 1, 2 or 3 berths full, by berth load; simulated once by `src/stop_demand.py` |
| `lta_stop_design_rules.csv` | LTA's design rules for bus stops, one per row, with document and page: section 10.5.8 and Table 10.21 of the Civil Design Criteria (Dec 2025), Table 2 of the Infrastructure Design Criteria Volume C (Nov 2022). Read as pictures on 25 December 2026 |
| `stop_screen_rules.csv` | Every limit of the stop screen: id, problem, value, unit, rule in words, kind (LTA document, our choice, outside figure, counted here), source, page, the matching row of `lta_stop_design_rules.csv`, date fixed. `src/stop_screen.py` reads its limits from here |
| `stop_screen_measures.csv` | The nine measures that the stop screen names for consideration: problem, what it is, source, what speaks against it, what to check on site |
| `stop_screen_labels_by_eye.csv` | 60 stops, half of them flagged, labelled from numbered drawings without codes or answers, 25 December 2026, by the same AI agent that wrote the screen: number, stop, flagged when drawn, bay or lane, bus priority box, yellow box beside the way out, bus lane, lanes, length in metres, distance from the front of the stop to the signals, note. Read by `src/stop_screen_check.py` |
| `stop_screen_labels_by_eye_2.csv` | The second sample, 60 stops, 25 December 2026, labelled by an AI agent that did not write the screen and saw neither codes nor answers. Columns as above, and group: why the stop was drawn. Without stop, flagged and group the file is, byte for byte, the sheet that was closed before the key was opened (SHA256 318f615711df74e830ca7478b982db35ac807ddbff8393f3df052d92d2d6d2d5) |
| `stop_junctions_by_eye.csv` | 49 stops where `stop_layout.py` sees signals at a junction and `stop_facts.py` does not. Each was looked at in the drawings: junction, crossing only or cannot tell, the ways out of the junction, what is seen |
| `stop_screen_first_count.csv`, `stop_screen_second_count.csv` | Counts of the stop screen's first and second round, before its rules were changed: what, number of stops, source. For the tables of changes in STOP_SCREEN.md |
| `stop_notes.csv` | What LTA has said about single stops (temporary stop, announced bus lane): stop, the problems it bears on, note, source, date read |
| `stop_visits.csv` | Site visits, one row each, in the columns of the form on the page (STOP_SCREEN.md, "The page and site visits"). No row yet |
| `stop_visit_checks.csv` | How the form asks each kind of check of the screen: id, the problem it belongs to, a phrase that stands only in the sentences of this kind, the question for yes or no, the figure asked for |
| `stops_with_b_signal_second_hand.csv` | 31 stops with a bus-only signal (B-signal), as listed on landtransportguru.net. Second-hand and incomplete: for check V3, and named in the rows of these stops. No flag uses it |
| `bus_hub_stops_second_hand.csv` | 35 long stops ("bus hubs"), from the same site. Second-hand and incomplete: for check V4, and named in the rows of these stops. A "too short" flag there is rated lowest; no answer rests on the list |

## Processed walking network (`data/processed/`, rebuilt, not committed)

| File | Contents |
|---|---|
| `walk_nodes.parquet` | node (OSM id), x, y (SVY21) |
| `walk_edges.parquet` | u, v (OSM node ids), length_m. Walkable ways from the BBBike extract, using the osmnx `walk` filter |

## Outputs (`outputs/`)

| File | Grain | Key columns |
|---|---|---|
| `data_quality.csv` | one row per check | check, table, failing_rows, total_rows, pass_rate, note |
| `corridor_links.csv` | directed link | same as `corridor_links` table |
| `corridor_roads.csv` | road | links, km, max_services, mean/max_am_peak_bph (only links with 10+ services whose two stops are on the same road) |
| `schedule_check.json` | one check | The scheduled bus counts against the buses seen at the 41 live stops in the minutes watched, morning peak only (`src/schedule_check.py`): days, stop_hours watched; buses_seen, buses_scheduled and seen_over_scheduled for all services, for those that run through the whole peak and for those that do not; the lowest and highest stop; the same with the earlier rule; the SHA256 of `busarrival_services.csv` |
| `stop_layout.csv`, `stop_demand.csv`, `stop_facts.csv` | stop | Shortened copies of `stops_geo.csv`, `stops_traffic.csv` and `stops_extra.csv` (columns above), the inputs of the stop screen. `stop_layout.csv` gives latitude and longitude instead of x and y, and calls the length that is at least 2.6 m deep `deep_length_m` |
| `stop_paint.csv` | stop with a drawing | see above; made from `docs/plans/`, the fourth input of the stop screen |
| `stop_screen.csv` | stop | see above |
| `stop_screen_summary.json` | one run | counts per problem, measure and fact; the range of our own estimate; how much of what the tables count the second look finds again; checks V1 to V4; dates and SHA256 of the inputs |
| `stop_screen_by_eye.json` | one check | check V5: agreement per fact, how many stops have the thing looked for, answers that stay the same, the same if "no stop line seen" is taken at its word, every difference. `stop_screen_by_eye_2.json` holds the same for the second sample, check V6 |
| `stop_visits.json` | one run | site visits against the flags of the screen: visits, stops, at how many flags the drawing was right, wrong or not told, every visit with what was seen of the problem. No visit yet |
| `network_hourly_profile.csv` | month × day type × hour | tap_in_per_day, tap_out_per_day (whole network) |
| `stop_profile_2026-08.csv` | stop | weekday_tap_in_per_day; am_peak_share (07–08 h); pm_peak_share (17–19 h); peak_hour; boarding_pattern (AM-peak boarding / PM-peak boarding / balanced) |
| `surveillance_2026-08_vs_<base>.csv` | stop | base = 2026-07, 2026-02 or baseline_median (the median of Feb, Jun and Jul); weekday boardings per day in the base month and in Aug; log_ratio; pct_change; network_shift; vs_network; robust_z; flag (surge / drop / blank) |
| `coverage_subzone.csv` / `.geojson` | MP2019 subzone | residents (GHS 2025); area_km2; area_covered; housing_parcels; housing_share_covered; method (dasymetric / even spread); residents_covered; residents_covered_even; stops |
| `coverage_planning_area.csv` | planning area | residents; resident_coverage; resident_coverage_even; residents_outside_400m; stops_per_10k_residents |
| `anomaly_evidence.csv` | flagged stop (median baseline) | monthly weekday series wd_2026-02 … wd_2026-08; services_added and services_removed (April → September, with renumbered services treated as unchanged); od_biggest_changes; near_campus; category; verified_event (event_id from the reference file) |
| `new_stops_2026.csv` | stop | stops with August boardings but no February or June record; services now and in April |
| `od_quality.csv` | month | OD weekday trips vs stop-volume tap-ins; difference_pct; trips with a stop missing from the master |
| `od_planning_area_2026-08.csv` | origin × destination planning area | trips_per_weekday |
| `od_top_pairs_2026-08.csv` | stop pair | trips_per_weekday, am_peak_trips (07:00–08:59) |
| `od_trip_length_2026-08.csv` | distance band | weekday trips by straight-line distance between the tap-in and tap-out stops |
| `od_flagged_stops.csv` | flagged stop × destination planning area | trips_jul, trips_aug, change (always July → August weekday trips/day); flag, pct_change, flag_baseline (2026-07 or baseline_median identifies the surveillance comparison, not the OD comparison). Includes stops flagged by either baseline; July metadata takes precedence when both flag. |
| `coverage_measures.csv` | measure | share of residents reached: straight line 400 m, straight line 308 m, OSM walking network 400 m |
| `coverage_walk_planning_area.csv` / `coverage_walk_subzone.csv` | planning area / subzone | residents, coverage_line, coverage_line13, coverage_walk, gap_pts, residents_outside_walk |
| `priority_screen.csv` | eligible bus link | services, AM_Peak_bph, link_km, match_ratio, v_peak and v_ref (km/h), bus_h_lost_per_h. Each link needs 4+ valid weekday AM and 4+ valid night snapshots. Each valid snapshot needs finite positive speeds/lengths covering at least 50% of that link's length. Missing samples are excluded, never treated as zero speed. A build with no eligible links replaces old results with a header-only CSV. |
| `priority_screen_metadata.json` | screening build | Observed peak/night snapshot ranges and counts (Singapore local time), minimum sample count, number of eligible links, mode, and CSV SHA256. The dashboard shows dates only when the hash matches its CSV. Smoke runs use the separate priority_screen_smoke stem. |

## Files of the public page (`docs/`)

### `docs/stops_index.json` and `docs/cards/`: the stops of `docs/stops.html`, by `src/stop_page.py`

`stops_index.json` is loaded once: `problems` (name, title, what a flag means, order of the list), `sure` (levels of the data), `against` (what speaks against each measure), `checks` (question and figure of each kind of check), `left_out` (reasons), `areas` (name, longitude, latitude: planning areas, each where most of its residents live), `roads`, `columns` (of a visit), `start_with` (buses an hour of the filter), `screen` (start of the SHA-256 of `stop_screen.csv`), and `stops`, one list per stop:

| Place | Content |
|---|---|
| 0, 1, 2 | stop code, name, number of the road in `roads` |
| 3, 4 | longitude and latitude, 0.00001 degree |
| 5 | buses an hour, busier peak |
| 6 | one letter per problem, in the order of `problems`: `y` flag, `n` no flag, `u` cannot tell, `e` our estimate only. For a stop that is left out, the number of the reason in `left_out` |
| 7 | its flags: number of the problem, rank, data (`c` clear, `w` some doubt, `d` check the data first), the line in the list |

`cards/523.json` holds the cards of the stops 52300 to 52399, `{"stops": {"52361": card, ...}}`; an empty field is left out:

| Key | Meaning |
|---|---|
| `why` | reasons for the four answers. For a "no" the page makes the sentence from the same facts |
| `head`, `kind`, `services`, `am`, `pm`, `lanes`, `limit` | direction, kind of stop, services, buses an hour in the morning and evening peak, lanes, speed limit |
| `marks` | distances for the drawing: from and to in metres along the road from the stop, label, 1 for what LTA asks for |
| `sure`, `doubts`, `seen` | data level of an estimate, what makes a flag less sure, facts without a flag |
| `measures`, `not` | measures to consider (name, why, what speaks against it here), usual ones that are not suggested (name, why) |
| `checks`, `time` | checks on site: kind in `stop_visit_checks.csv`, sentence; how long they take and when to go |
| `visits` | what was seen on site, from `stop_visits.json` |

### `docs/plans/`: scale drawings of the stops, by `src/stop_plan.py`

Kerb and road paint around each street stop, for the drawing on the stop card. 4,986 stops in 402 files, 9.2 MB together, the largest file 53 KB. Every stop that the stop screen judges is among them.

**Which file.** One file per hundred stop codes, named after the first three digits: `docs/plans/523.json` holds the stops 52300 to 52399. `{"unit_m": 0.1, "stops": {"52361": record, ...}}`. `docs/stop_plan.js` draws a record; its first lines say how to call it.

**Where things are.** The drawing is turned so that the bus travels to the right at the stop. x is metres ahead of the stop, y is metres to the left of the bus, where the footpath is. The stop position of the layout table is 0, 0. A line is a list of whole numbers in tenths of a metre: x and y of its first point, then the step to each next point. So `[-600, -30, 2400, 0]` runs from (-60, -3) to (180, -3). To go back to the map: easting = E + x sin(deg) - y cos(deg), northing = N + x cos(deg) + y sin(deg).

| Key | Meaning |
|---|---|
| `at` | E and N of the stop position used, SVY21 metres |
| `deg` | direction of travel at the stop, degrees clockwise from north |
| `way` | the road line (OpenStreetMap, smoothed) along which the stop tables measure their distances |
| `from` | metres along the road at the first point of `way`; the stop is at 0. The line runs from 60 m before to 180 m after the stop, less where the mapped road ends at a T-junction |
| `side` | the drawn strip: metres to the left and to the right of `way`. It reaches 10 m behind the kerb of the stop and 28 m to the other side |
| `stop` | where to draw the stop, metres. LTA's pole, or the OpenStreetMap stop where the layout table uses that one. Where the mapped pole lies on the road, in front of the kerb, or more than 6 m behind the kerb (1,507 stops), it is drawn 1 m behind the kerb instead |
| `pole` | LTA's own point, metres; only where `stop` is another one |
| `bay` | outline of the bay from the start of the entry taper to the end of the exit taper; only for bays whose ends are known |
| `bus` | where an 18 m bus is drawn: metres along the road to its front; x and y of the front corner on the kerb side; its direction in degrees, anticlockwise from the x axis |
| `lines` | the lines by kind (next table), each kind a list of lines |

| Kind | What it is | Code in LTA's Lane Marking layer |
|---|---|---|
| `k` | kerb line | Kerb Line layer |
| `w` | broken white line between lanes | B, B1, B2, C, A5 |
| `e` | broken white edge line: across the mouth of a bay, beside a turning lane | A, A2, C1 |
| `c` | broken white centre line | E |
| `m` | solid white line: centre line, edge line, painted island, turning pocket | F, H, M, R, T; J over 25 m |
| `z` | white zigzag line before a zebra crossing | K |
| `t` | stop line | J up to 25 m; M where it is the stop line of an older drawing |
| `x` | edge of a pedestrian or bicycle crossing with signals | A4, A8; J where two lines lie a crossing's width apart |
| `g` | double white give-way line of a side road | D |
| `s` | yellow outline of a stop in the lane | S; G or L where the line outlines a stop |
| `v` | yellow band along a kerb | S or L within 1 m of a kerb; G or N within 1 m of the stop's own kerb |
| `b` | bus lane, yellow line | L, A1, A3 |
| `f` | full-day bus lane, red line and the yellow one beside it | Q, Q1, Q2, A6, A7; L, A1 or A3 beside one of them |
| `p` | bus priority box: yellow box of the give-way-to-buses scheme | Y |
| `q` | give-way line of that scheme | D1 |
| `n` | yellow box | N; L where it closes such a box |
| `o` | line on another level: a bridge above or a road below | any code, when its level is not that of the stop |

A bus priority box is one line in LTA's layer, along the middle of its lane; `docs/stop_plan.js` shows it 3 m wide.

Not drawn: G, I, O and P (parking lines; G only where it is no outline), U, V, W, X and Z (signs and strips on the road surface).

**How exact.** The lines are LTA's, simplified by at most 0.1 m and rounded to 0.1 m. `src/stop_plan_check.py` turns every drawing back to the map and compares it with the raw layers, which it reads on its own: of 8,889 km of kerb and paint in the drawn strips (a line in several drawings counts in each), 91.5 m have no drawn line of the right kind within 0.25 m (near the edge of the strip in sharp bends), and 0.0 m are drawn without a raw line ([`stop_plan_check.json`](../outputs/stop_plan_check.json)). Whether LTA's layers match the street was not checked.

`docs/plans/about.json`: counts, sizes, date of the layers, SHA256 of the input tables, kilometres of paint that is not drawn.

Credit to show under a drawing: `StopPlan.CREDIT` in `docs/stop_plan.js`.

### `docs/basemap.json`: outline of Singapore and main roads, by `src/stop_plan.py`

78 KB. Lines as above, but x is longitude and y is latitude, in steps of `unit_deg` (0.0001 degree, about 11 m). `land`: coast of the main island and of islands over 15 hectares, closed lines (outer edge of URA's planning areas, Master Plan 2019). `roads`: OpenStreetMap roads without slip roads, by class: `1` expressways and other trunk roads, `2` primary roads, `3` secondary roads. Close to the equator a degree of longitude and one of latitude are equally long to 0.03%, so both can be drawn at one scale.

## Conventions

- Stop codes are 5-character strings. Leading zeros matter: "01012" is a different code from 1012.
- Coordinates are stored in WGS84 (EPSG:4326). Distances and areas are computed in SVY21 (EPSG:3414).
- Day counts use the MOM 2026 public holidays. A Monday after a Sunday holiday (1 Jun, 10 Aug, 9 Nov) counts as a holiday.
- The speed for a band is its mid-point: band 1 = 0–9 km/h gives 5 km/h, and band 8 (70+) gives 75 km/h.
