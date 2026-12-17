import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

MODELOS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
BASE = "https://generativelanguage.googleapis.com/v1beta/models/"
UA = "MateandoNewsBot/0.1 (proyecto personal)"
MAX_PARES = 60
POR_NOTA = 3
PARADAS = set((
    "para sobre como tras entre desde hasta este esta estos estas tiene sido "
    "ante pero mas cuando donde segun luego dijo fue fueron seran sera "
    "hacia otro otra otros otras todo toda todos todas cada muy tambien "
    "esto eso aqui alli donde cual cuales quien quienes anos ano dias dia "
    "tras unos unas ellos ellas nuevo nueva nuevos nuevas puede pueden"
).split())

INSTRUCCIONES = (
    "Sos el editor de verificación de un diario uruguayo. Te paso pares de "
    "notas de dos medios distintos. Para CADA par decidí si ambas notas "
    "informan del MISMO hecho concreto (el mismo suceso, anuncio, decisión "
    "o dato). No alcanza con que compartan el tema, el protagonista o el "
    "lugar: tiene que ser el mismo hecho. Si dudás, respondé false.\n"
    "Devolvé SOLO un arreglo JSON con un objeto por par: "
    "{\"par\": número, \"mismo_hecho\": true o false, "
    "\"hecho_comun\": \"una oración con lo que AMBAS notas afirman "
    "explícitamente (vacío si mismo_hecho es false)\"}."
)


def normalizar(texto):
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", t)


def tokens(texto):
    return set(p for p in normalizar(texto).split()
               if len(p) >= 4 and p not in PARADAS)


def generar_pares(notas):
    info = []
    for n in notas:
        tt = tokens(n["titulo"])
        ta = tt | tokens(n.get("resumen", "")[:200])
        info.append((tt, ta))
    candidatos = {}
    for i, a in enumerate(notas):
        for j, b in enumerate(notas):
            if j <= i or a["medio"] == b["medio"]:
                continue
            en_titulo = len(info[i][0] & info[j][0])
            en_todo = len(info[i][1] & info[j][1])
            if en_titulo >= 2 or en_todo >= 4:
                candidatos[(i, j)] = 2 * en_titulo + en_todo
    elegidos = set()
    for k in range(len(notas)):
        propios = sorted((p for p in candidatos if k in p),
                         key=lambda p: -candidatos[p])
        elegidos.update(propios[:POR_NOTA])
    lista = sorted(elegidos, key=lambda p: -candidatos[p])[:MAX_PARES]
    return [(notas[i], notas[j], candidatos[(i, j)]) for i, j in lista]


def llamar_gemini(clave, texto):
    cuerpo = json.dumps({
        "contents": [{"parts": [{"text": texto}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
            "maxOutputTokens": 8192,
        },
    }).encode("utf-8")
    for modelo in MODELOS:
        for intento in range(1, 4):
            req = urllib.request.Request(
                BASE + modelo + ":generateContent", data=cuerpo, headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": clave,
                    "User-Agent": UA,
                })
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    datos = json.loads(r.read())
                cand = datos["candidates"][0]
                partes = cand["content"]["parts"]
                print("Modelo usado:", modelo)
                return "".join(p.get("text", "") for p in partes
                               if not p.get("thought"))
            except urllib.error.HTTPError as e:
                print(modelo, "-> HTTP", e.code)
                if e.code in (429, 500, 503) and intento < 3:
                    time.sleep(30)
                    continue
                break
            except Exception as e:
                print(modelo, "-> error:", type(e).__name__)
                if intento < 3:
                    time.sleep(30)
                    continue
                break
    print("FALLO: ningún modelo respondió.")
    sys.exit(1)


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


def main():
    clave = os.environ.get("GEMINI_API_KEY", "")
    if not clave:
        print("FALLO: falta GEMINI_API_KEY.")
        sys.exit(1)
    with open("clasificadas.json", encoding="utf-8") as f:
        notas = json.load(f)
    pares = generar_pares(notas)
    print("Notas seleccionadas:", len(notas))
    print("Pares candidatos de medios distintos:", len(pares))
    padre = {n["id"]: n["id"] for n in notas}

    def raiz(x):
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    confirmados = []
    if pares:
        bloques = []
        for k, (a, b, _) in enumerate(pares):
            bloques.append("PAR %d\nA (%s): %s | %s\nB (%s): %s | %s" % (
                k, a["medio"], a["titulo"], a.get("resumen", "")[:200],
                b["medio"], b["titulo"], b.get("resumen", "")[:200]))
        texto = llamar_gemini(clave, INSTRUCCIONES + "\n\n" + "\n\n".join(bloques))
        try:
            juicios = parsear(texto)
        except Exception as e:
            print("FALLO al leer la respuesta:", type(e).__name__)
            print("Inicio:", texto[:300])
            sys.exit(1)
        for j in juicios:
            try:
                k = int(j["par"])
            except (KeyError, TypeError, ValueError):
                continue
            if not (0 <= k < len(pares)):
                continue
            hecho = (j.get("hecho_comun") or "").strip()
            if j.get("mismo_hecho") is True and hecho:
                a, b, _ = pares[k]
                confirmados.append((a, b, hecho))
                padre[raiz(a["id"])] = raiz(b["id"])
    grupos = {}
    for n in notas:
        grupos.setdefault(raiz(n["id"]), []).append(n)
    verificadas = 0
    for lista in grupos.values():
        medios = set(x["medio"] for x in lista)
        estado = "verified" if len(medios) >= 2 else "unconfirmed"
        for x in lista:
            x["verification_status"] = estado
            x["grupo"] = min(y["id"] for y in lista)
        if estado == "verified":
            verificadas += len(lista)
    print("Pares confirmados por Gemini:", len(confirmados))
    print("Notas contrastadas (verified):", verificadas,
          "| de fuente única (unconfirmed):", len(notas) - verificadas)
    print()
    print("=== PARES CONFIRMADOS (para revisar a ojo) ===")
    for a, b, hecho in confirmados:
        print("-", a["medio"], ":", a["titulo"][:80])
        print("  ", b["medio"], ":", b["titulo"][:80])
        print("   hecho común:", hecho[:160])
    if not confirmados:
        print("(ninguno)")
    with open("verificadas.json", "w", encoding="utf-8") as f:
        json.dump(notas, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
