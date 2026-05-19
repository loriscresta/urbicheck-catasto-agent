# Catasto Agent — Urbicheck

Microservizio FastAPI per recuperare poligoni catastali e dati della particella
dal WFS INSPIRE pubblico dell'**Agenzia delle Entrate**.

Funziona per **tutta Italia** — nessun dato locale, interroga direttamente AdE.

## Endpoints

| Metodo | Path | Descrizione |
|--------|------|-------------|
| GET | `/health` | Health check |
| POST | `/polygon` | Poligono da lat/lon |
| POST | `/polygon/by-reference` | Poligono da codice comune + foglio + particella |
| GET | `/parcel-info?lat=&lon=` | Info complete + link Geoportale AdE |

## Esempio

```bash
curl -X POST https://catasto-agent-xxx.up.railway.app/polygon \
  -H "Content-Type: application/json" \
  -d '{"lat": 44.91763, "lon": 8.61166}'
```

Risposta:
```json
{
  "found": true,
  "national_cadastral_reference": "IT.AGS.DBT:AL001_0268_05206",
  "foglio": "0268",
  "particella": "05206",
  "area_mq": 46.0,
  "geojson": { "type": "Feature", "geometry": { ... } },
  "centroid": { "lat": 44.91763, "lon": 8.61166 }
}
```

## Deploy

1. Push su GitHub (usa `SETUP.ps1`)
2. Railway → New Project → Deploy from GitHub → `urbicheck-catasto-agent`
3. Imposta env var in Base44: `CATASTO_AGENT_URL = https://catasto-agent-xxx.up.railway.app`

## Architettura Urbicheck

```
Base44 (UI)
    ↓
Orchestratore
    ├── Catasto Agent  (questo) → AdE WFS
    ├── PRG Agent               → Shapefile regionali
    ├── OMI Agent               → AdE OMI [TODO]
    └── Vincoli Agent           → MIBACT/Regioni [TODO]
```
