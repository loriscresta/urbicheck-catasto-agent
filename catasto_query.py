"""
catasto_query.py — Interroga il WFS INSPIRE dell'Agenzia delle Entrate
Endpoint pubblico, nessuna autenticazione richiesta.
Funziona per tutta Italia.
"""

import requests
import logging
import math
from typing import Optional

logger = logging.getLogger(__name__)


class CatastoQuery:
    """
    Client per il WFS INSPIRE AdE — CadastralParcel layer.

    Documentazione WFS AdE:
    https://wms.cartografia.agenziaentrate.gov.it/inspire/wfs/ows?
      SERVICE=WFS&REQUEST=GetCapabilities
    """

    WFS_URL = "https://wms.cartografia.agenziaentrate.gov.it/inspire/wfs/ows"
    LAYER = "CP:CadastralParcel"
    TIMEOUT = 20

    def query_by_coords(
        self,
        lat: float,
        lon: float,
        buffer_deg: float = 0.0002
    ) -> dict:
        """
        Trova la particella catastale che contiene il punto (lat, lon).
        Usa una BBOX con buffer per la query WFS, poi seleziona la particella
        più vicina/contenente il punto.
        """
        minx = lon - buffer_deg
        miny = lat - buffer_deg
        maxx = lon + buffer_deg
        maxy = lat + buffer_deg
        bbox = f"{miny},{minx},{maxy},{maxx},urn:ogc:def:crs:EPSG::4326"

        params = {
            "SERVICE": "WFS",
            "VERSION": "2.0.0",
            "REQUEST": "GetFeature",
            "TYPENAMES": self.LAYER,
            "SRSNAME": "EPSG:4326",
            "BBOX": bbox,
            "OUTPUTFORMAT": "application/json",
            "COUNT": "10"
        }

        try:
            logger.info(f"WFS query BBOX: {minx},{miny},{maxx},{maxy}")
            resp = requests.get(self.WFS_URL, params=params, timeout=self.TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
        except requests.exceptions.Timeout:
            logger.error("WFS AdE timeout")
            return {"found": False, "note": "Timeout WFS AdE (>20s)"}
        except Exception as e:
            logger.error(f"Errore WFS AdE: {e}")
            return {"found": False, "note": f"Errore WFS: {e}"}

        features = data.get("features", [])
        if not features:
            # Prova con buffer più grande
            if buffer_deg < 0.001:
                logger.info("Nessun risultato, riprovo con buffer maggiore")
                return self.query_by_coords(lat, lon, buffer_deg * 3)
            return {"found": False, "note": "Nessuna particella trovata alle coordinate fornite"}

        # Seleziona la feature più vicina al punto (centroide più vicino)
        best = self._select_best_feature(features, lat, lon)
        return self._parse_feature(best)

    def query_by_reference(
        self,
        codice_comune: str,
        foglio: str,
        particella: str,
        subalterno: Optional[str] = None
    ) -> dict:
        """
        Trova la particella tramite riferimento catastale.
        Il formato nationalCadastralReference INSPIRE è tipo:
        IT.AGS.DBT:codice_comune_foglio_particella
        """
        # Normalizza
        foglio_norm = foglio.zfill(4)
        particella_norm = particella.zfill(5)
        comune_up = codice_comune.upper()

        # Pattern di ricerca flessibile (il formato esatto varia per comune)
        filter_cql = (
            f"nationalCadastralReference LIKE '%{comune_up}%' "
            f"AND nationalCadastralReference LIKE '%{foglio_norm}%' "
            f"AND nationalCadastralReference LIKE '%{particella_norm}%'"
        )

        params = {
            "SERVICE": "WFS",
            "VERSION": "2.0.0",
            "REQUEST": "GetFeature",
            "TYPENAMES": self.LAYER,
            "SRSNAME": "EPSG:4326",
            "CQL_FILTER": filter_cql,
            "OUTPUTFORMAT": "application/json",
            "COUNT": "5"
        }

        try:
            logger.info(f"WFS query by reference: {codice_comune} F{foglio} P{particella}")
            resp = requests.get(self.WFS_URL, params=params, timeout=self.TIMEOUT)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            logger.error(f"Errore WFS query by reference: {e}")
            return {"found": False, "note": f"Errore WFS: {e}"}

        features = data.get("features", [])
        if not features:
            return {"found": False, "note": f"Particella F{foglio}/P{particella} non trovata per {codice_comune}"}

        return self._parse_feature(features[0])

    def _select_best_feature(self, features: list, lat: float, lon: float) -> dict:
        """Seleziona la feature con centroide più vicino al punto."""
        best_feat = features[0]
        best_dist = float("inf")

        for feat in features:
            geom = feat.get("geometry", {})
            if not geom:
                continue
            cx, cy = self._centroid(geom)
            dist = math.sqrt((cx - lon) ** 2 + (cy - lat) ** 2)
            if dist < best_dist:
                best_dist = dist
                best_feat = feat

        return best_feat

    def _centroid(self, geom: dict) -> tuple:
        """Calcola centroide approssimato della geometria."""
        gtype = geom.get("type", "")
        coords = geom.get("coordinates", [])

        all_points = []
        if gtype == "Polygon":
            all_points = coords[0] if coords else []
        elif gtype == "MultiPolygon":
            for poly in coords:
                all_points.extend(poly[0] if poly else [])
        elif gtype == "Point":
            return coords[0], coords[1]

        if not all_points:
            return 0.0, 0.0

        xs = [p[0] for p in all_points]
        ys = [p[1] for p in all_points]
        return sum(xs) / len(xs), sum(ys) / len(ys)

    def _parse_feature(self, feat: dict) -> dict:
        """Estrae i campi rilevanti da una feature WFS."""
        props = feat.get("properties", {})
        geom = feat.get("geometry")

        ncr = props.get("nationalCadastralReference", "")
        area_ha = props.get("areaValue")
        area_mq = round(float(area_ha) * 10000, 1) if area_ha else None

        # Estrai foglio e particella dalla reference
        foglio, particella = self._parse_ncr(ncr)

        cx, cy = self._centroid(geom) if geom else (None, None)

        # Costruisci GeoJSON Feature
        geojson_feature = {
            "type": "Feature",
            "properties": {
                "nationalCadastralReference": ncr,
                "foglio": foglio,
                "particella": particella,
                "area_mq": area_mq
            },
            "geometry": geom
        }

        return {
            "found": True,
            "national_cadastral_reference": ncr,
            "foglio": foglio,
            "particella": particella,
            "area_mq": area_mq,
            "geojson": geojson_feature,
            "centroid": {"lat": cy, "lon": cx} if cx is not None else None,
        }

    def _parse_ncr(self, ncr: str) -> tuple:
        """
        Estrae foglio e particella dal nationalCadastralReference INSPIRE.
        Formato tipico: IT.AGS.DBT:CODCOM_FOG_PART o varianti regionali.
        """
        if not ncr:
            return None, None

        # Prova split per separatori comuni
        parts = ncr.replace("IT.AGS.DBT:", "").replace("IT:", "").split("_")
        if len(parts) >= 3:
            return parts[-2], parts[-1]
        elif len(parts) == 2:
            return parts[0], parts[1]

        return None, ncr
