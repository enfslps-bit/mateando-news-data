import json
import os
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

UA = "MateandoNewsBot/0.1 (proyecto personal)"


def pedir(url, headers=None, datos=None):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h, data=datos)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read()


def probar_gemini():
    print("=== GEMINI ===")
    clave = os.environ.get("GEMINI_API_KEY", "")
    if not clave:
        print("FALLO: no llegó la clave GEMINI_API_KEY. Revisar el secreto en GitHub.")
        return
    base = "https://generativelanguage.googleapis.com/v1beta"
    cab = {"x-goog-api-key": clave}
    try:
        _, cuerpo = pedir(base + "/models?pageSize=200", cab)
    except urllib.error.HTTPError as e:
        print("FALLO al listar modelos: HTTP", e.code, e.read()[:300])
        return
    except Exception as e:
        print("FALLO al listar modelos:", type(e).__name__)
        return
    modelos = json.loads(cuerpo).get("models", [])
    nombres = [
        m["name"].split("/", 1)[1]
        for m in modelos
        if "generateContent" in m.get("supportedGenerationMethods", [])
    ]
    lite = sorted(n for n in nombres if "flash-lite" in n)
    print("Modelos flash-lite disponibles:", lite)
    elegido = None
    for preferido in ("3.5-flash-lite", "3.1-flash-lite"):
        for n in lite:
            if preferido in n:
                elegido = n
                break
        if elegido:
            break
    if not elegido and lite:
        elegido = lite[0]
    if not elegido:
        print("No se encontró ningún modelo flash-lite.")
        return
    print("Modelo elegido para la prueba:", elegido)
    pedido = {"contents": [{"parts": [{"text": "Respondé solo con la palabra OK."}]}]}
    try:
        _, cuerpo = pedir(
            base + "/models/" + elegido + ":generateContent",
            dict(cab, **{"Content-Type": "application/json"}),
            json.dumps(pedido).encode("utf-8"),
        )
        texto = json.loads(cuerpo)["candidates"][0]["content"]["parts"][0]["text"]
        print("Respuesta del modelo:", texto.strip())
    except urllib.error.HTTPError as e:
        print("FALLO al generar: HTTP", e.code, e.read()[:300])
    except Exception as e:
        print("FALLO al generar:", type(e).__name__)


def probar_feed(nombre, url):
    print("---", nombre, "|", url)
    try:
        estado, cuerpo = pedir(url)
    except urllib.error.HTTPError as e:
        print("   FALLO: HTTP", e.code)
        return
    except Exception as e:
        print("   FALLO:", type(e).__name__)
        return
    try:
        raiz = ET.fromstring(cuerpo)
    except ET.ParseError:
        print("   Respondió (HTTP", estado, ") pero no es un RSS válido.")
        return
    items = raiz.findall(".//item")
    if not items:
        items = raiz.findall(".//{http://www.w3.org/2005/Atom}entry")
    print("   OK: HTTP", estado, "|", len(items), "notas")
    for it in items[:3]:
        t = it.find("title")
        if t is None:
            t = it.find("{http://www.w3.org/2005/Atom}title")
        if t is not None and t.text:
            print("   -", t.text.strip()[:100])


MONTEVIDEO_PORTAL = [
    ("Mvd Portal - Destacados", "https://www.montevideo.com.uy/anxml.aspx?58"),
    ("Mvd Portal - Noticias", "https://www.montevideo.com.uy/anxml.aspx?59"),
    ("Mvd Portal - Negocios y Tendencias", "https://www.montevideo.com.uy/anxml.aspx?728"),
    ("Mvd Portal - Tiempo libre", "https://www.montevideo.com.uy/anxml.aspx?60"),
]

CANDIDATAS_SIN_CONFIRMAR = [
    ("La Diaria (candidata)", "https://ladiaria.com.uy/feeds/articulos/"),
    ("El Pais (candidata)", "https://www.elpais.com.uy/rss"),
    ("El Observador (candidata)", "https://www.elobservador.com.uy/rss"),
    ("La Republica (candidata)", "https://www.republica.com.uy/feed/"),
    ("Busqueda (candidata)", "https://www.busqueda.com.uy/rss"),
]

if __name__ == "__main__":
    probar_gemini()
    print()
    print("=== RSS CONFIRMADOS (Montevideo Portal) ===")
    for n, u in MONTEVIDEO_PORTAL:
        probar_feed(n, u)
    print()
    print("=== RSS CANDIDATOS (sin confirmar, solo prueba) ===")
    for n, u in CANDIDATAS_SIN_CONFIRMAR:
        probar_feed(n, u)
