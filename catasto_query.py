"""
catasto_query.py — Interroga il WFS INSPIRE AdE via SOAP POST
Il WFS dell'Agenzia delle Entrate accetta solo richieste SOAP POST (non HTTP GET).
Risponde con GML che viene convertito in GeoJSON.
"""

import requests
import logging
import math
import xml.etree.ElementTree as ET
from typing import Optional

logger = logging.getLogger(__name__)


class CatastoQuery:
    """
    Client SOAP per il WFS INSPIRE AdE — CadastralParcel layer.
    Usa POST con envelope SOAP + body WFS GetFeature.
    """

    WFS_URL = "https://wms.cartografia.agenziaentrate.gov.it/inspire/wfs/ows"
    TIMEOUT = 30

    def query_by_coords(self, lat: float, lon: float, buffer_deg: float = 0.001) -> dict:
        """
        Trova la particella catastale che contiene il punto (lat, lon).
        Tenta prima con buffer standard, poi più grande.
        """
        result = self._soap_bbox_query(lat, lon, buffer_deg)
        if result.get("found"):
            return result

        if buffer_deg < 0.005:
            logger.info(f"Nessun risultato con buffer {buffer_deg}, riprovo con buffer maggiore")
            return self.query_by_coords(lat, lon, buffer_deg * 4)

        return {"found": False, "note": "Nessuna particella trovata alle coordinate fornite"}

    def debug_raw(self, lat: float, lon: float, buffer_deg: float = 0.001) -> dict:
        """Restituisce la risposta grezza SOAP AdE per debug."""
        soap = self._build_soap(lat, lon, buffer_deg)
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": '""',
        }
        try:
            resp = requests.post(
                self.WFS_URL,
                data=soap.encode("utf-8"),
                headers=headers,
                timeout=self.TIMEOUT
            )
            return {
                "http_status": resp.status_code,
                "content_type": resp.headers.get("Content-Type", ""),
                "response_preview": resp.text[:2000],
                "soap_request_preview": soap[:600],
            }
        except Exception as e:
            return {"error": str(e)}

    # -------------------------------------------------------------------------
    # SOAP internals
    # -------------------------------------------------------------------------

    def _build_soap(self, lat: float, lon: float, buffer_deg: float) -> str:
        """Costruisce l'envelope SOAP per una query BBOX."""
        minlat = lat - buffer_deg
        maxlat = lat + buffer_deg
        minlon = lon - buffer_deg
        maxlon = lon + buffer_deg

        return f"""<?xml version="1.0" encoding="UTF-8"?>
<env:Envelope xmlns:env="http://schemas.xmlsoap.org/soap/envelope/"
              xmlns:wfs="http://www.opengis.net/wfs/2.0"
              xmlns:fes="http://www.opengis.net/fes/2.0"
              xmlns:gml="http://www.opengis.net/gml/3.2">
  <env:Body>
    <wfs:GetFeature service="WFS" version="2.0.0" count="10">
      <wfs:Query typeNames="CP:CadastralParcel">
        <fes:Filter>
          <fes:BBOX>
            <fes:ValueReference>CP:geometry</fes:ValueReference>
            <gml:Envelope srsName="urn:ogc:def:crs:EPSG::4326">
              <gml:lowerCorner>{minlat} {minlon}</gml:lowerCorner>
              <gml:upperCorner>{maxlat} {maxlon}</gml:upperCorner>
            </gml:Envelope>
          </fes:BBOX>
        </fes:Filter>
      </wfs:Query>
    </wfs:GetFeature>
  </env:Body>
</env:Envelope>"""

    def _soap_bbox_query(self, lat: float, lon: float, buffer_deg: float) -> dict:
        """Esegue la richiesta SOAP e processa la risposta."""
        soap = self._build_soap(lat, lon, buffer_deg)
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": '""',
        }

        try:
            logger.info(f"SOAP POST AdE — bbox lat={lat}±{buffer_deg} lon={lon}±{buffer_deg}")
            resp = requests.post(
                self.WFS_URL,
                data=soap.encode("utf-8"),
                headers=headers,
                timeout=self.TIMEOUT
            )
            logger.info(f"SOAP response: HTTP {resp.status_code} | CT: {resp.headers.get('Content-Type','?')}")

            if resp.status_code != 200:
                return {"found": False, "note": f"HTTP {resp.status_code}"}

            if "<env:Fault>" in resp.text or "<Fault>" in resp.text:
                logger.error(f"SOAP Fault: {resp.text[:400]}")
                return {"found": False, "note": f"SOAP Fault ricevuto"}

            return self._parse_gml(resp.text)

        except requests.exceptions.Timeout:
            return {"found": False, "note": "Timeout WFS AdE (>30s)"}
        except Exception as e:
            logger.error(f"SOAP error: {e}")
            return {"found": False, "note": str(e)}

    # -------------------------------------------------------------------------
    # GML → GeoJSON parser
    # -------------------------------------------------------------------------

    def _parse_gml(self, xml_text: str) -> dict:
        """Converte la risposta GML in un dict GeoJSON-friendly."""
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as e:
            logger.error(f"XML parse error: {e} — preview: {xml_text[:300]}")
            return {"found": False, "note": "XML parse error"}

        # Cerca membri WFS
        members = []
        for ns_uri in [
            "http://www.opengis.net/wfs/2.0",
            "http://www.opengis.net/wfs",
            "",
        ]:
            tag = f"{{{ns_uri}}}member" if ns_uri else "member"
            found = root.findall(f".//{tag}")
            if found:
                members = found
                break

        logger.info(f"GML members trovati: {len(members)}")

        if not members:
            logger.warning(f"Nessun member nel GML. Preview: {xml_text[:400]}")
            return {"found": False, "note": "Nessun feature nel GML"}

        return self._parse_member(members[0])

    def _parse_member(self, member: ET.Element) -> dict:
        """Estrae dati e geometria da un GML member."""
        ncr = None
        area_mq = None

        # Scorri tutti gli elementi in cerca di campi noti
        for elem in member.iter():
            local = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if local in ("nationalCadastralReference", "label") and elem.text:
                ncr = elem.text.strip()
            elif local == "areaValue" and elem.text:
                try:
                    area_mq = round(float(elem.text) * 10000, 1)
                except ValueError:
                    pass

        # Estrai geometria
        geom = self._extract_geometry(member)
        if not geom:
            return {"found": False, "note": "Geometria non estratta dal GML"}

        foglio, particella = self._parse_ncr(ncr or "")
        cx, cy = self._centroid_geom(geom)

        return {
            "found": True,
            "national_cadastral_reference": ncr,
            "foglio": foglio,
            "particella": particella,
            "area_mq": area_mq,
            "geojson": {
                "type": "Feature",
                "properties": {
                    "nationalCadastralReference": ncr,
                    "foglio": foglio,
                    "particella": particella,
                    "area_mq": area_mq,
                },
                "geometry": geom,
            },
            "centroid": {"lat": cy, "lon": cx} if cx is not None else None,
        }

    def _extract_geometry(self, root: ET.Element) -> Optional[dict]:
        """Estrae Polygon o MultiPolygon dal GML."""
        for elem in root.iter():
            local = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if local == "Polygon":
                coords = self._polygon_coords(elem)
                if coords:
                    return {"type": "Polygon", "coordinates": [coords]}
            elif local == "MultiSurface":
                return self._multisurface(elem)
        return None

    def _polygon_coords(self, poly_elem: ET.Element) -> list:
        """Estrae lista di [lon, lat] da un gml:Polygon."""
        for elem in poly_elem.iter():
            local = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if local == "posList" and elem.text:
                raw = elem.text.strip().split()
                pts = []
                try:
                    for i in range(0, len(raw) - 1, 2):
                        # GML EPSG:4326 URN → lat first, lon second
                        lat_v = float(raw[i])
                        lon_v = float(raw[i + 1])
                        pts.append([lon_v, lat_v])  # GeoJSON: [lon, lat]
                    return pts
                except (ValueError, IndexError):
                    pass
        return []

    def _multisurface(self, ms_elem: ET.Element) -> Optional[dict]:
        """Converte gml:MultiSurface in GeoJSON."""
        polys = []
        for elem in ms_elem.iter():
            local = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if local == "Polygon":
                coords = self._polygon_coords(elem)
                if coords:
                    polys.append([coords])
        if len(polys) == 1:
            return {"type": "Polygon", "coordinates": polys[0]}
        if len(polys) > 1:
            return {"type": "MultiPolygon", "coordinates": polys}
        return None

    def _centroid_geom(self, geom: dict) -> tuple:
        gtype = geom.get("type", "")
        coords = geom.get("coordinates", [])
        pts = []
        if gtype == "Polygon":
            pts = coords[0] if coords else []
        elif gtype == "MultiPolygon":
            for poly in coords:
                pts.extend(poly[0] if poly else [])
        if not pts:
            return None, None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return sum(xs) / len(xs), sum(ys) / len(ys)

    def _parse_ncr(self, ncr: str) -> tuple:
        if not ncr:
            return None, None
        clean = ncr.replace("IT.AGS.DBT:", "").replace("IT:", "")
        parts = clean.split("_")
        if len(parts) >= 3:
            return parts[-2], parts[-1]
        if len(parts) == 2:
            return parts[0], parts[1]
        return None, ncr
