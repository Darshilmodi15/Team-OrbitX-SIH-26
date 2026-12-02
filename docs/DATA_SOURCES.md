# Data Sources & Attribution

Matsya distinguishes clearly between **verified external observations/forecasts**, **reference geographic layers**, and **derived heuristic assessments**. When a provider is unreachable or a feed is unconfigured, Matsya marks that field `unavailable` instead of synthesizing numbers.

## Active Data Providers

| Domain | Provider | Usage in Matsya | Attribution & License |
|---|---|---|---|
| **Wave & Wind Forecasts** | **INCOIS** (Indian National Centre for Ocean Information Services — OSF / WaveWatch III) | Primary significant wave height, wind speed, and wind direction forecasts for Indian coastal waters | Public Indian government ocean information service (`https://incois.gov.in`) |
| **Supplemental Marine & Coastal Weather** | **Open-Meteo Marine & Forecast APIs** | Swell height/period, wind gusts, sea-surface temperature (SST), ocean currents, visibility, weather codes, and forecast horizons | CC BY 4.0 non-commercial (`https://open-meteo.com/en/terms`) |
| **Indian EEZ & Maritime Boundaries** | **VLIZ Marine Regions** (`MRGID 8480`) | Reference Indian Exclusive Economic Zone and maritime boundary GeoJSON polygons (`data/marine_regions/`) for map overlays and boundary-proximity awareness | CC BY 4.0 (`https://www.marineregions.org`) |
| **Coastline Reference** | **Natural Earth** | Public-domain coastal geometry reference | Public Domain (`https://www.naturalearthdata.com`) |
| **Base Map Tiles & Place Search** | **OpenStreetMap & Nominatim** | Interactive Leaflet coastal base map tiles and coastal place lookup | Open Database License — ODbL (`https://www.openstreetmap.org/copyright`) |
| **Multilingual Voice & Translation** | **Sarvam AI** / **Bhashini (MeitY)** | Translation, speech-to-text (STT), and text-to-speech (TTS) across 11 Indian languages | Subject to provider API terms |

## Data Integrity & Known Boundaries

- **Potential Fishing Zones (PFZ):** Matsya includes the INCOIS coastal sector taxonomy and normalized PFZ contract, and explicitly displays *unavailable* when no live verified INCOIS PFZ point feed is connected. No synthetic PFZ coordinates are fabricated in live mode.
- **Satellite Chlorophyll (ISRO MOSDAC):** Adapter scaffolding exists (`backend/app/services/satellite/mosdac_service.py`) and returns `NOT_IMPLEMENTED` until authenticated live granule ingestion is connected.
- **Maritime Boundaries (IMBL/EEZ):** Boundary overlays and proximity warnings are **reference estimates for situational awareness** and do not establish legal maritime clearance.
- **Decision Support Only:** Matsya supports planning and situational awareness and is **not** an official government warning or search-and-rescue dispatch service. Always consult official IMD, INCOIS, and Indian Coast Guard (`1554`) advisories.
