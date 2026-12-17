import json
import re
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape

UA = "MateandoNewsBot/0.1 (proyecto personal)"
HORAS = 36

FUENTES = [
    {"medio": "Montevideo Portal", "canal": "Destacados", "pista": None,
     "url": "https://www.montevideo.com.uy/anxml.aspx?58"},
    {"medio": "Montevideo Portal", "canal": "Noticias", "pista": None,
     "url": "https://www.montevideo.com.uy/anxml.aspx?59"},
    {"medio": "Montevideo Portal", "canal": "Negocios y Tendencias", "pista": "economia",
     "url": "https://www.montevideo.com.uy/anxml.aspx?728"},
    {"medio": "Montevideo Portal", "canal": "Tiempo libre", "pista": "cultura",
     "url": "https://www.montevideo.com.uy/anxml.aspx?60"},
    {"medio": "La Diaria", "canal": "Artículos", "pista": None,
     "url": "https://ladiaria.com.uy/feeds/articulos/"},
]


def bajar(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def limpiar(texto):
    texto = re.sub(r"<[^>]+>", " ", texto or "")
    texto = unescape(texto)
    return re.sub(r"\s+", " ", texto).strip()


def clave_titulo(titulo):
    t = unicodedata.normalize("NFD", titulo.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def texto_de(elem, nombre):
    hijo = elem.find(nombre)
    if hijo is None or hijo.text is None:
        return ""
    return hijo.text.strip()


def a_utc(fecha):
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha.astimezone(timezone.utc)


def fecha_de(item):
    crudo = texto_de(item, "pubDate")
    if crudo:
        try:
            return a_utc(parsedate_to_datetime(crudo))
        except (TypeError, ValueError):
            pass
    crudo = texto_de(item, "{http://purl.org/dc/elements/1.1/}date")
    if crudo:
        try:
            return a_utc(datetime.fromisoformat(crudo.replace("Z", "+00:00")))
        except ValueError:
            pass
    return None


def recolectar():
    ahora = datetime.now(timezone.utc)
    limite = ahora - timedelta(hours=HORAS)
    print("Hora de la ejecución (UTC):", ahora.isoformat())
    links_vistos = set()
    titulos_vistos = set()
    resultado = []
    for fuente in FUENTES:
        print("---", fuente["medio"], "|", fuente["canal"])
        try:
            raiz = ET.fromstring(bajar(fuente["url"]))
        except Exception as e:
            print("   FALLO:", type(e).__name__)
            continue
        items = raiz.findall(".//item")
        cont = {"total": len(items), "viejas": 0, "duplicadas": 0,
                "sin_fecha": 0, "con_resumen": 0, "aceptadas": 0}
        fechas = []
        muestra = None
        for it in items:
            titulo = limpiar(texto_de(it, "title"))
            link = texto_de(it, "link")
            if not titulo or not link:
                continue
            fecha = fecha_de(it)
            if fecha is None:
                cont["sin_fecha"] += 1
            else:
                fechas.append(fecha)
                if fecha < limite:
                    cont["viejas"] += 1
                    continue
            clave = clave_titulo(titulo)
            if link in links_vistos or clave in titulos_vistos:
                cont["duplicadas"] += 1
                continue
            links_vistos.add(link)
            titulos_vistos.add(clave)
            resumen = limpiar(texto_de(it, "description"))[:400]
            if resumen:
                cont["con_resumen"] += 1
            categorias = [limpiar(c.text) for c in it.findall("category") if c.text]
            nota = {
                "medio": fuente["medio"],
                "canal": fuente["canal"],
                "pista_seccion": fuente["pista"],
                "titulo": titulo,
                "link": link,
                "fecha": fecha.isoformat() if fecha else None,
                "resumen": resumen,
                "categorias": categorias,
            }
            resultado.append(nota)
            cont["aceptadas"] += 1
            if muestra is None:
                muestra = nota
        print("   ", cont)
        if fechas:
            print("    fecha más vieja:", min(fechas).isoformat())
            print("    fecha más nueva:", max(fechas).isoformat())
        if muestra:
            print("    ejemplo:", muestra["titulo"][:90])
            print("    categorías:", muestra["categorias"][:5])
            print("    resumen:", muestra["resumen"][:120])
    with open("candidatas.json", "w", encoding="utf-8") as archivo:
        json.dump(resultado, archivo, ensure_ascii=False, indent=1)
    print()
    print("TOTAL de notas candidatas:", len(resultado))


if __name__ == "__main__":
    recolectar()
