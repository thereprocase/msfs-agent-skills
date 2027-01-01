# Sources, anywhere on earth

Names change and coverage grows, so search first: `COUNTRY open data lidar`, `COUNTRY AIP aerodrome chart ICAO`, `CITY orthophoto WMS`. Check license, date, datum and units of each. Ask before you
sign up for anything.

## For every airport

| What | Where |
|---|---|
| Runway ends, distances, lights, obstacles | The national Aeronautical Information Publication (AIP), part AD 2, usually free on the web; in Europe also through Eurocontrol's EAD Basic |
| First table of runways and frequencies | OurAirports (public domain). Good for a start, not for survey accuracy |
| Outlines of pavement, buildings, roads | OpenStreetMap (ODbL: credit and share-alike for the data) |
| Height where no lidar exists | Copernicus DEM GLO-30: 30 m cells, a surface with trees and roofs in it. Good for hills, not for a ramp |
| Satellite pictures over time | Copernicus Browser (10 m), and the history slider of map apps for looking, not for copying |
| Photographs | The person's own, Wikimedia Commons, spotters who give permission, airport and contractor pages for looking |

## By country, as a starting point

| Country | Survey and charts | Lidar or height model | Aerial pictures |
|---|---|---|---|
| United States | FAA NASR (28 days), airport diagrams, airport mapping data | USGS 3DEP | state and county GIS, USGS, NAIP |
| Canada | NAV CANADA, Canada Flight Supplement | HRDEM (NRCan), provinces | provinces, cities |
| United Kingdom | NATS AIP | Environment Agency (England), Scotland and Wales portals | mostly licensed |
| France | SIA | IGN LiDAR HD | IGN BD ORTHO |
| Germany | DFS AIP | state survey portals | state survey portals |
| Netherlands | LVNL | AHN | PDOK |
| Switzerland | skyguide | swisstopo swissALTI3D, swissSURFACE3D | swisstopo SWISSIMAGE |
| Spain | ENAIRE | PNOA-LiDAR (IGN) | PNOA |
| Nordic countries | national AIPs | national survey agencies, mostly open | the same agencies |
| Japan | AIS Japan (free sign-up) | GSI | GSI |
| Australia | Airservices AIP | ELVIS portal | states |
| New Zealand | Airways AIP | LINZ | LINZ |

Elsewhere: the AIP, OpenStreetMap, Copernicus, the simulator's image, and photographs. That is enough for a good airport. Write down what you could not measure.

## Traps that differ by country

- **Coordinates** in an AIP are degrees, minutes, seconds, often rounded to 0.1 or 1 second (3 m or 30 m). Use the published length and true heading to sharpen them, or measure on the image.
- **Datum**: WGS84 nearly everywhere in aviation. Local maps and lidar use local datums; old local ones can be 100 m off. GDA94 and GDA2020 in Australia are 1.8 m apart. Let pyproj convert,
  and name the exact code.
- **North**: chart headings are magnetic unless marked true; grid north of a map differs from true north by up to some degrees. Runway names follow magnetic north, and true north in parts of the far north.
- **Heights**: feet or meters, above mean sea level (geoid) or above the ellipsoid. The two differ by up to 100 m.
- **Units and rules**: taxiway width, paint and lights follow ICAO Annex 14 in most countries, FAA circulars in the United States and some others. Paint differs by country: hold lines, stand lines, apron
  lines. Look at photographs of that airport.
- **Date line**: pictures and tables may jump from 180 to -180. The tools take care of it if you leave the meters to them.
- **Law**: photographs of airports, and above all of military ones, are restricted in some countries. Ask the person, leave it out when in doubt.
