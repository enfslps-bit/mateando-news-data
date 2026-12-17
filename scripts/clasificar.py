import json
import os
import sys
import time
import urllib.error
import urllib.request

MODELO = "gemini-3.5-flash-lite"
URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
       + MODELO + ":generateContent")
UA = "MateandoNewsBot/0.1 (proyecto personal)"
SECCIONES = ("politica", "economia", "sociedad", "cultura", "descartar")
MARCAS_PUBLICIDAD = ("brand-lab", "brandlab", "publinota", "patrocinad")

INSTRUCCIONES = (
    "Sos el editor de un diario digital uruguayo que cubre exclusivamente "
    "Uruguay. Te paso una lista numerada de notas publicadas por medios "
    "uruguayos (medio, canal, categoría, título y resumen). Para CADA nota "
    "devolvé un objeto con estos campos:\n"
    "- id: el número de la nota.\n"
    "- uruguay: true si trata de Uruguay, de uruguayos o de algo que afecta "
    "directamente a Uruguay; false si trata de otro país sin vínculo con "
    "Uruguay.\n"
    "- seccion: una de 'politica' (gobierno, parlamento, partidos, política "
    "internacional que involucra a Uruguay), 'economia' (economía, empresas, "
    "finanzas, empleo, comercio), 'sociedad' (policiales, justicia, salud, "
    "educación, clima, ciudad, vida cotidiana), 'cultura' (arte, música, "
    "cine, libros, espectáculos, historia, ciencia y tecnología) o "
    "'descartar' (deportes, horóscopo, juegos, sorteos, publicidad, notas de "
    "servicio sin valor noticioso, opinión personal).\n"
    "- evento: un número entero. Las notas que cuentan el MISMO hecho "
    "concreto deben tener el mismo número; cada hecho distinto, un número "
    "distinto. No agrupes por tema general, solo por el mismo hecho.\n"
    "- importancia: entero de 1 (menor) a 5 (mayor), según el interés "
    "público para un lector uruguayo.\n"
    "- publicidad: true si parece contenido patrocinado o publicitario.\n"
    "Respondé SOLO con un arreglo JSON, sin texto adicional."
)


def llamar_gemini(clave, texto):
    cuerpo = json.dumps({
        "contents": [{"parts": [{"text": texto}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "maxOutputTokens": 8192,
        },
    }).encode("utf-8")
    datos = None
    for intento in range(1, 4):
        req = urllib.request.Request(URL, data=cuerpo, headers={
            "Content-Type": "application/json",
            "x-goog-api-key": clave,
            "User-Agent": UA,
        })
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                datos = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            print("Gemini respondió HTTP", e.code, e.read()[:300])
            if e.code in (429, 500, 503) and intento < 3:
                time.sleep(30)
                continue
            sys.exit(1)
        except Exception as e:
            print("Error de conexión:", type(e).__name__)
            if intento < 3:
                time.sleep(30)
                continue
            sys.exit(1)
    candidato = datos["candidates"][0]
    if candidato.get("finishReason") == "MAX_TOKENS":
        print("AVISO: la respuesta se cortó por longitud.")
    partes = candidato["content"]["parts"]
    return "".join(p.get("text", "") for p in partes if not p.get("thought"))


def parsear(texto):
    t = texto.strip()
    if t.startswith("```"):
        t = t.strip("`")
        if t.lower().startswith("json"):
            t = t[4:]
    datos = json.loads(t)
    if isinstance(datos, dict):
        for valor in datos.values():
            if isinstance(valor, list):
                return valor
    return datos


def es_publicidad(nota):
    cats = [c.lower() for c in nota.get("categorias", [])]
    return any(m in c for c in cats for m in MARCAS_PUBLICIDAD)


def main():
    clave = os.environ.get("GEMINI_API_KEY", "")
    if not clave:
        print("FALLO: falta GEMINI_API_KEY.")
        sys.exit(1)
    with open("candidatas.json", encoding="utf-8") as f:
        todas = json.load(f)
    notas = [n for n in todas if not es_publicidad(n)]
    excluidas = len(todas) - len(notas)
    print("Notas recibidas:", len(todas))
    print("Excluidas por categoría publicitaria:", excluidas)
    for i, n in enumerate(notas):
        n["id"] = i
    lineas = []
    for n in notas:
        lineas.append("%d | %s | %s | cat: %s | %s | %s" % (
            n["id"], n["medio"], n["canal"],
            ", ".join(n.get("categorias", [])), n["titulo"],
            n.get("resumen", "")[:200]))
    texto = llamar_gemini(clave, INSTRUCCIONES + "\n\nNOTAS:\n" + "\n".join(lineas))
    try:
        clasif = parsear(texto)
    except Exception as e:
        print("FALLO al leer la respuesta de Gemini:", type(e).__name__)
        print("Inicio de la respuesta:", texto[:300])
        sys.exit(1)
    por_id = {}
    for c in clasif:
        try:
            por_id[int(c["id"])] = c
        except (KeyError, TypeError, ValueError):
            continue
    sin_clasificar = 0
    sel = []
    cont = {"no_uruguay": 0, "descartadas": 0, "publicidad_ia": 0}
    for n in notas:
        c = por_id.get(n["id"])
        if c is None:
            sin_clasificar += 1
            continue
        seccion = c.get("seccion")
        if seccion not in SECCIONES:
            seccion = "descartar"
        if not c.get("uruguay"):
            cont["no_uruguay"] += 1
            continue
        if c.get("publicidad"):
            cont["publicidad_ia"] += 1
            continue
        if seccion == "descartar":
            cont["descartadas"] += 1
            continue
        try:
            imp = max(1, min(5, int(c.get("importancia", 1))))
        except (TypeError, ValueError):
            imp = 1
        n["seccion"] = seccion
        n["evento"] = c.get("evento")
        n["importancia"] = imp
        sel.append(n)
    print("Sin clasificar por Gemini:", sin_clasificar)
    print("Otros países:", cont["no_uruguay"],
          "| Descartadas:", cont["descartadas"],
          "| Publicidad detectada:", cont["publicidad_ia"])
    print("SELECCIONADAS:", len(sel))
    eventos = {}
    for n in sel:
        eventos.setdefault(n["evento"], []).append(n)
    print("Hechos distintos:", len(eventos))
    print()
    print("=== HECHOS CUBIERTOS POR 2 O MÁS MEDIOS ===")
    multi = 0
    for ev, lista in eventos.items():
        medios = sorted(set(x["medio"] for x in lista))
        if len(medios) >= 2:
            multi += 1
            print("Hecho", ev, "|", ", ".join(medios))
            for x in lista:
                print("   -", x["medio"], ":", x["titulo"][:90])
    if multi == 0:
        print("(ninguno)")
    print()
    for seccion in ("politica", "economia", "sociedad", "cultura"):
        evs = [(ev, l) for ev, l in eventos.items() if l[0]["seccion"] == seccion]
        evs.sort(key=lambda p: -max(x["importancia"] for x in p[1]))
        print("=== %s: %d hechos ===" % (seccion.upper(), len(evs)))
        for ev, lista in evs[:8]:
            imp = max(x["importancia"] for x in lista)
            medios = ", ".join(sorted(set(x["medio"] for x in lista)))
            print("[%d] %s (%s)" % (imp, lista[0]["titulo"][:85], medios))
    with open("clasificadas.json", "w", encoding="utf-8") as f:
        json.dump(sel, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
