"""
Catasto Agent — Microservizio poligono catastale AdE WFS
Interroga il WFS pubblico dell'Agenzia delle Entrate per tutta Italia.

Endpoints:
  GET  /health                     — health check
  POST /polygon                    — poligono particella da lat/lon
  POST /polygon/by-reference       — poligono da foglio+particella+codice comune
  GET  /parcel-info                — info catastali complete da lat/lon
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import os
import logging

from catasto_query import CatastoQuery

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Catasto Agent — AdE WFS",
    description="Microservizio per poligoni catastali e dati AdE (WFS INSPIRE) — tutta Italia",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

catasto = CatastoQuery()


class PolygonByCoordRequest(BaseModel):
    lat: float
    lon: float
    buffer_deg: Optional[float] = 0.0002   # ~20m, cattura la particella al click


class PolygonByRefRequest(BaseModel):
    codice_comune: str     # Codice catastale comune (es. "AL001" per Alessandria)
    foglio: str            # Numero foglio (es. "268")
    particella: str        # Numero particella (es. "5206")
    subalterno: Optional[str] = None


class PolygonResponse(BaseModel):
    found: bool
    national_cadastral_reference: Optional[str] = None
    foglio: Optional[str] = None
    particella: Optional[str] = None
    area_mq: Optional[float] = None
    geojson: Optional[dict] = None        # GeoJSON Feature con geometria poligono
    centroid: Optional[dict] = None       # {"lat": ..., "lon": ...}
    note: Optional[str] = None


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "Catasto Agent",
        "wfs_endpoint": catasto.WFS_URL
    }


@app.post("/polygon", response_model=PolygonResponse)
def get_polygon_by_coord(req: PolygonByCoordRequest):
    """
    Dato lat/lon, restituisce il poligono catastale della particella
    che contiene quel punto. Funziona per tutta Italia.
    """
    try:
        result = catasto.query_by_coords(
            lat=req.lat,
            lon=req.lon,
            buffer_deg=req.buffer_deg
        )
        return result
    except Exception as e:
        logger.error(f"Errore query polygon by coords: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/polygon/by-reference", response_model=PolygonResponse)
def get_polygon_by_reference(req: PolygonByRefRequest):
    """
    Dato codice comune + foglio + particella, restituisce il poligono.
    """
    try:
        result = catasto.query_by_reference(
            codice_comune=req.codice_comune,
            foglio=req.foglio,
            particella=req.particella,
            subalterno=req.subalterno
        )
        return result
    except Exception as e:
        logger.error(f"Errore query polygon by reference: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/debug")
def debug_wfs(lat: float, lon: float, buffer: float = 0.001):
    """Risposta grezza SOAP AdE — per diagnostica."""
    return catasto.debug_raw(lat=lat, lon=lon, buffer_deg=buffer)


@app.get("/parcel-info")
def get_parcel_info(lat: float, lon: float):
    """
    Info complete su una particella catastale dato lat/lon.
    Restituisce anche link diretto alla mappa del Geoportale AdE.
    """
    result = catasto.query_by_coords(lat=lat, lon=lon)
    if not result.get("found"):
        raise HTTPException(status_code=404, detail="Nessuna particella trovata alle coordinate fornite")

    ncr = result.get("national_cadastral_reference", "")
    return {
        **result,
        "geoportale_ade_url": f"https://www.agenziaentrate.gov.it/portale/web/guest/schede/fabbricatiterreni/consultazione-cartografia-catastale/servizio-di-consultazione-della-cartografia-catastale",
        "wfs_reference": ncr
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8001)))
