"""El Recolector de clips: trae solo, sin que el dueño grabe ni suba nada, clips de GTA 5 y GTA 6 con licencia libre de
Internet Archive (archive.org). Es la biblioteca de internet y deja bajar sus vídeos a cualquiera, también a los robots:
no se salta nada.

Solo licencias que valen para un Short de YouTube: CC BY (nombrando al autor) y CC0 (dominio público). No valen las que
prohíben usos comerciales (NC) o cambios (ND), ni las que obligan a publicar con la misma licencia (SA). Tampoco la
«marca de dominio público», que a veces se pone a vídeos de otros. Fuera también los vídeos filtrados, los tráileres y
las charlas.

Cada día:
1. Busca vídeos nuevos de GTA 5 y GTA 6 con esas licencias.
2. Mira unas muestras de cada vídeo con la IA, sin bajarlo entero: el trozo justo se pide al servidor. Encuentra tomas
   de juego limpio (6 a 25 s, con su juego y sus etiquetas) y momentos virales (90 o más).
3. Corta cada una y la limpia como el Portero de clips: sin bandas, sin lo que no sea juego y sin la voz del creador.
   Después la guarda en la Videoteca con su crédito (autor, enlace y licencia). Los momentos virales quedan listos para
   su propio Short.

Uso:  python bots/central/recolector.py [--maximo 5]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "herramientas"))
from bots.central import clips, videoteca  # noqa: E402
from bots.comun import almacen, gemini, privado  # noqa: E402

ESTADO = os.path.join("estado", "clips", "recolector.json")
AGENTE = {"User-Agent": "ciudades-recolector/1.0 (clips con licencia libre)"}
# (las barras de las licencias confunden al buscador del archivo: se busca «creativecommons» y la licencia se mira aquí)
CONSULTAS = ['"GTA 6"', '"GTA6"', '"GTA VI"', '"GTA 5"', '"GTA V"', '"Grand Theft Auto"']
# Se busca por lo más descargado y también por lo último subido: un vídeo nuevo casi no tiene descargas y no salía nunca
ORDENES = {"downloads desc": 2, "publicdate desc": 1}            # orden: páginas de 100
TOMAS_DE_FIAR = 3                  # un autor con tantas tomas de GTA 6 buenas: valen también sus vídeos sin «GTA» en el título
FUERA = re.compile(r"leak|filtra|s[ıi]zd[ıi]r|trailer|tr[áa]iler|podcast|fridman|reacci|reaction|minecraft|roblox|"
                   r"san andreas|stories|gta\s*(2|3|iv|4)\b|london 1969|advert|anuncio", re.I)
MUESTRA, MUESTRAS = 60, 4          # cuánto mira la IA de cada vídeo largo (en trozos)
TOMAS_POR_VIDEO = 5
TOMAS_GTA6 = 10                    # de GTA 6 hay muy pocos vídeos libres: de cada uno se aprovecha más
NOTA_MOMENTO, CALIDAD_TOMA = 90, 80
# Segunda vuelta: la primera vez solo se miran 4 trozos de 60 s de cada vídeo. Cuando ya no quedan vídeos nuevos en el
# archivo (15 dic: 95 vistos y 0 pendientes; GTA 6 se quedaba en 51 tomas y los vídeos repetían la misma), los largos que
# ya dieron tomas buenas se miran otra vez por otros 4 trozos que no pisan los primeros.
TROZOS = {1: (0.15, 0.4, 0.65, 0.88), 2: (0.04, 0.27, 0.52, 0.77)}
LARGO_VUELTA = 600                 # desde 10 min, esos otros 4 trozos no pisan los primeros; en los más cortos, los huecos
HUECO_MINIMO = 15                  # segundos sin mirar que tiene que tener un hueco para que valga la pena
TOPE_VIDEOTECA = 600               # con tantas tomas ya hay para muchos vídeos: deja de recoger (la estantería no crece sin fin)

VER = """Eres el Recolector de clips de una fábrica de Shorts de GTA. Este es un trozo de {segundos} segundos de un vídeo
con licencia libre ({licencia}) titulado «{titulo}». Busca dentro:
1. «tomas»: trozos de 6 a 25 segundos de juego limpio de GTA 5 o GTA 6 que enseñen claramente UNA cosa, para ilustrar
   otros vídeos. De 1 a 3 etiquetas de esta lista: {etiquetas}.
2. «momentos»: solo si hay algo que de verdad se haría viral solo (gracioso, épico, increíble o un secreto que casi
   nadie sabe), de 90 o más, con su canal: "clips", "curios" o "versus".
REGLA DE ORO: del creador solo se pone su nombre en la descripción. En lo que elijas NO puede verse ni oírse NADA suyo:
ni su cara, ni su webcam, ni su nombre, logo o marca de agua, ni sus textos o animaciones, ni su voz comentando. Tampoco
anuncios, intros o pantallas de espera. Solo el juego. Si algo de eso está pegado a un borde, da un «recorte» que lo
quite (x, y, ancho y alto, de 0 a 1). Si no se puede quitar, no lo elijas. Nada que parezca un tráiler oficial o
material filtrado.
Los tiempos van en segundos desde el principio de ESTE trozo. Si el trozo no es de GTA 5 ni de GTA 6, pon
"juego_principal": "otro" y deja las listas vacías.
Devuelve SOLO un JSON: {{"juego_principal": "gta5|gta6|otro",
"tomas": [{{"desde": 0, "hasta": 0, "juego": "gta5|gta6", "etiquetas": ["..."], "que_se_ve": "una frase",
"habla_creador": false, "recorte": null, "calidad": 0}}],
"momentos": [{{"desde": 0, "hasta": 0, "para": "clips|curios|versus", "juego": "gta5|gta6", "que_pasa": "una frase",
"por_que": "una frase", "gancho": "de 2 a 5 palabras", "habla_creador": false, "recorte": null, "nota": 0}}]}}
(calidad de 0 a 100: lo bien que se ve y lo claro que enseña su etiqueta; nota de 0 a 100: cuánto se haría viral)"""



PLATAFORMAS = re.compile(r"\b(microsoft|xbox|sony|playstation|windows|nintendo|steam|pc)\b", re.I)
ANONIMO = "un usuario de Internet Archive"


def _creador_publico(nombre):
    """El nombre que va en el crédito público. Si en la ficha de origen pone un correo o una consola/plataforma (no
    una persona), se pone «un usuario de Internet Archive» (el enlace y la licencia van al lado): nunca un correo."""
    n = str(nombre or "").strip()
    if not n or n == "?" or "@" in n or PLATAFORMAS.search(n):
        return ANONIMO
    return n[:80]


def _juego_claro(texto):
    """«gta6» o «gta5» si el texto lo dice sin dudas (y no nombra los dos); si no, None."""
    t = str(texto).upper()
    seis = re.search(r"GTA[\s_-]*(6|VI)\b", t)
    cinco = re.search(r"GTA[\s_-]*(5|V)\b", t)
    if seis and not cinco:
        return "gta6"
    if cinco and not seis:
        return "gta5"
    return None

def _pedir(url, espera=60):
    req = urllib.request.Request(url, headers=AGENTE)
    with urllib.request.urlopen(req, timeout=espera) as r:
        return json.loads(r.read())


def url_de(identificador, nombre):
    return f"https://archive.org/download/{identificador}/" + urllib.parse.quote(nombre)


def licencia(url):
    u = str(url or "").lower()
    if re.search(r"/licenses/by/\d", u):
        return "CC BY"
    if "publicdomain/zero" in u:
        return "CC0"
    return None


def _num(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _segundos_de(valor):
    try:
        if isinstance(valor, str) and ":" in valor:
            total = 0.0
            for parte in valor.split(":"):
                total = total * 60 + float(parte)
            return total
        return float(valor or 0)
    except ValueError:
        return 0.0


def _estado():
    return privado.leer(ESTADO, {}) or {}


def _autores_de_fiar():
    """Los autores (con nombre) que ya han dado varias tomas de GTA 6."""
    cuenta = {}
    for t in videoteca.tomas():
        if t.get("juego") == "gta6" and t.get("origen") == "archive.org" and t.get("creador") not in (None, "", "?", ANONIMO):
            cuenta[t["creador"]] = cuenta.get(t["creador"], 0) + 1
    return {a for a, n in cuenta.items() if n >= TOMAS_DE_FIAR}


def _autor(doc):
    a = doc.get("creator")
    return str((a[0] if a else "") if isinstance(a, list) else a or "").strip()[:80]


def buscar():
    """Los vídeos de GTA con licencia que vale, sin los que no convienen (filtraciones, tráileres, charlas...). De los
    autores de fiar entran también los que no dicen «GTA» en el título (28 dic: «Key Lento Police», «The GPS Said Turn
    Right»… eran GTA 6 y se quedaban fuera); van marcados con `seguro` y solo valen si la IA ve GTA 6 en ellos."""
    fiar = _autores_de_fiar()
    docs, vistos = [], set()
    for consulta in CONSULTAS + ['creator:"%s"' % a.replace('"', " ") for a in sorted(fiar)]:
        for orden, paginas in ORDENES.items():
            for pagina in range(1, paginas + 1):
                url = "https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(
                    {"q": f"({consulta}) AND mediatype:movies AND licenseurl:*creativecommons*",
                     "fl[]": ["identifier", "title", "licenseurl", "creator", "downloads"], "rows": 100, "page": pagina,
                     "sort[]": orden, "output": "json"}, doseq=True)
                lote = _pedir(url).get("response", {}).get("docs", [])
                for d in lote:
                    if d.get("identifier") and d["identifier"] not in vistos:
                        vistos.add(d["identifier"])
                        docs.append(d)
                if len(lote) < 100:
                    break
    valen = []
    for d in docs:
        texto = f"{d.get('title') or ''} {d.get('identifier') or ''}"
        if not licencia(d.get("licenseurl")) or FUERA.search(texto):
            continue
        if re.search(r"\bGTA|grand theft auto", str(d.get("title") or ""), re.I):
            valen.append(d)
        elif _autor(d) in fiar:
            valen.append(dict(d, seguro="gta6"))
    # primero los de GTA 6 (son los que faltan); entre iguales, el orden del buscador
    return sorted(valen, key=lambda d: (d.get("seguro") or _juego_claro(f"{d.get('title')} {d['identifier']}")) != "gta6")


def elegir_archivo(meta):
    archivos = [f for f in meta.get("files", []) if re.search(r"\.(mp4|webm|mkv|mov)$", str(f.get("name", "")), re.I)]
    if not archivos:
        return None

    def puntos(f):
        alto = int(_num(f.get("height")))
        return (str(f.get("name", "")).lower().endswith(".mp4"), 0 < alto <= 1080, alto, -int(_num(f.get("size"))))
    return max(archivos, key=puntos)


def _siguiente_id(estado):
    estado["contador"] = int(estado.get("contador") or 0) + 1
    return f"A-{estado['contador']:03d}"


def _cortar(url, desde, segundos, salida):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{desde:.2f}", "-i", url, "-t", f"{segundos:.2f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-b:a", "128k", salida], check=True, capture_output=True, timeout=900)
    return salida


def _portero(que, datos):
    """El Portero de clips apunta en su cuaderno cada clip que limpia o descarta para la Videoteca."""
    try:
        c = privado.cuaderno("portero_clips")
        c.apuntar(que, datos)
        c.guardar()
    except Exception as e:                       # el cuaderno nunca para la recogida
        print(f"portero: no ha podido apuntar ({type(e).__name__})", flush=True)


def _guardar(estado, url, inicio, x, origen, tmp, momento=False):
    """Corta el trozo, lo limpia como el Portero y lo deja en la Videoteca (y, si es un momento, listo para su Short)."""
    desde, hasta = _num(x.get("desde")), _num(x.get("hasta"))
    if not 4 <= hasta - desde <= 35:
        return None
    nuevo = _siguiente_id(estado)
    # si el vídeo de origen dice claramente de qué juego es (título o identificador), eso manda sobre lo que diga la IA
    # en cada toma: la IA etiquetó 11 tomas de GTA 6 como GTA 5 y el versus comparaba GTA 6 contra GTA 6 (26 nov)
    claro = _juego_claro(f"{origen.get('titulo', '')} {origen.get('fuente', '')}")
    dice_ia = x.get("juego") if x.get("juego") in videoteca.JUEGOS else None
    if not claro and origen.get("seguro") and dice_ia != origen["seguro"]:
        _portero("descarta", {"motivo": "el título no dice el juego y la IA no ve GTA 6", "origen": "archive.org"})
        return None
    if claro and dice_ia and claro != dice_ia:
        # el título y la IA no dicen lo mismo (p. ej. un título gancho «GTA 6» con imágenes de GTA 5): mejor sin toma
        _portero("descarta", {"motivo": "el título y lo que se ve no dicen el mismo juego", "origen": "archive.org"})
        return None
    crudo = _cortar(url, inicio + desde, hasta - desde, os.path.join(tmp, f"{nuevo}-crudo.mp4"))
    franjas = clips.bandas(crudo)
    quieto = clips.marcas(crudo, previo=f"crop={franjas}," if franjas else "")   # logos o marcas de agua del autor
    junto = clips.juntar_recortes(clips._recorte_valido(x.get("recorte")), quieto)
    recorte = clips._recorte_valido(junto) if junto else None
    if junto and recorte is None and (junto["ancho"] < 0.98 or junto["alto"] < 0.98):
        _portero("descarta", {"motivo": "quitar lo del autor dejaría muy poca imagen", "origen": "archive.org"})
        return None                                      # quitar lo del autor dejaría muy poca imagen: fuera
    rev = {"bandas": franjas, "recorte": recorte, "sonido": x.get("habla_creador") is False and clips._tiene_audio(crudo)}
    limpio = videoteca.limpiar(crudo, rev, os.path.join(tmp, f"{nuevo}.mp4"))
    _portero("limpia", {"toma": nuevo, "bandas_negras": bool(franjas), "marcas_del_autor": bool(quieto),
                        "recortado": bool(recorte), "voz_del_autor_quitada": not rev["sonido"], "origen": "archive.org"})
    almacen.guardar(videoteca.ESTANTERIA, limpio, f"{nuevo}.mp4")
    juego = claro or dice_ia or origen["juego"]
    que = str(x.get("que_se_ve") or x.get("que_pasa") or "")[:300]
    toma = {"id": nuevo, "archivo": f"{nuevo}.mp4", "juego": juego,
            "etiquetas": videoteca.etiquetas_de({"etiquetas": x.get("etiquetas") or [], "que_se_ve": que}),
            "que_se_ve": que, "segundos": round(clips._segundos(limpio), 1), "sonido": bool(rev["sonido"]),
            "creador": origen["creador"], "enlace": origen["enlace"], "licencia": origen["licencia"],
            "calidad": _num(x.get("nota") if momento else x.get("calidad")), "origen": "archive.org", "marcas": "revisada",
            "fuente": origen["fuente"], "entrada": privado.ahora(), "usos": 0}
    lista = videoteca.tomas() + [toma]
    videoteca._guardar(lista)
    if momento:
        clips.añadir({"codigo": nuevo, "tipo": "momento", "para": x.get("para") if x.get("para") in ("clips", "curios",
                      "versus") else "clips", "estado": "grabado", "en_videoteca": True, "archivo": f"{nuevo}.mp4",
                      "creador": origen["creador"], "enlace": origen["enlace"], "licencia": origen["licencia"],
                      "titulo_original": origen["titulo"], "que_pasa": x.get("que_pasa", ""), "por_que": x.get("por_que", ""),
                      "gancho": x.get("gancho", ""), "nota": _num(x.get("nota")), "juego": juego, "sale_creador": "no",
                      "origen": "archive.org", "elegido": privado.ahora(), "grabadoEl": privado.ahora()})
    return nuevo


def trozos_de(total, vuelta=1):
    """Qué trozos (inicio, segundos) mira la IA. Vuelta 1: 4 de 60 s repartidos (el vídeo entero si es corto). Vuelta 2:
    otros 4 en los largos y, en los demás, los huecos que dejó la primera (28 dic: los de GTA 6 duran menos de 10 min y
    nunca tenían segunda vuelta)."""
    if total <= MUESTRA * 1.5:
        return [(0.0, total)] if vuelta == 1 else []
    if vuelta == 1 or total >= LARGO_VUELTA:
        return [(min(total * f, total - MUESTRA), MUESTRA) for f in TROZOS[vuelta]][:MUESTRAS]
    huecos, fin = [], 0.0
    for inicio, dur in trozos_de(total) + [(total, 0)]:
        if inicio - fin >= HUECO_MINIMO:
            huecos.append((fin, min(inicio - fin, MUESTRA)))
        fin = max(fin, inicio + dur)
    return sorted(sorted(huecos, key=lambda h: -h[1])[:MUESTRAS])


def recoger_video(doc, estado, tmp, paso=print, vuelta=1):
    ident = doc["identifier"]
    meta = _pedir(f"https://archive.org/metadata/{ident}")
    archivo = elegir_archivo(meta)
    if not archivo:
        return {"resultado": "sin vídeo"}
    url = url_de(ident, archivo["name"])
    total = _segundos_de(archivo.get("length")) or clips._segundos(url)
    if total < 6:
        return {"resultado": "demasiado corto"}
    trozos = trozos_de(total, vuelta)
    if not trozos:
        return {"resultado": "corto para otra vuelta"}
    info = meta.get("metadata") or {}
    creador = info.get("creator") or doc.get("creator") or info.get("uploader") or "?"
    creador = _creador_publico(creador[0] if isinstance(creador, list) else creador)
    lic = licencia(info.get("licenseurl") or doc.get("licenseurl"))
    if not lic:
        return {"resultado": "licencia que no vale"}
    titulo = str(info.get("title") or doc.get("title") or "")[:150]
    if FUERA.search(f"{titulo} {ident}"):                 # la ficha completa también: fuera tráileres, filtraciones…
        return {"resultado": "fuera"}
    origen = {"creador": str(creador)[:80], "licencia": lic, "titulo": titulo,
              "enlace": info.get("originalurl") or f"https://archive.org/details/{ident}",
              "fuente": f"https://archive.org/details/{ident}",
              "juego": videoteca.juego_de({"titulo_original": titulo}), "seguro": doc.get("seguro")}
    es_gta6 = "gta6" in (doc.get("seguro"), _juego_claro(f"{titulo} {ident}"))
    tope = TOMAS_GTA6 if es_gta6 else TOMAS_POR_VIDEO
    hecho = {"tomas": [], "momentos": []}
    for k, (inicio, dur) in enumerate(trozos):
        muestra = os.path.join(tmp, f"muestra{k}.mp4")
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{inicio:.1f}", "-i", url, "-t", f"{dur:.1f}",
                            "-vf", "scale=-2:480", "-c:v", "libx264", "-preset", "veryfast", "-crf", "32", "-c:a", "aac",
                            "-b:a", "48k", "-ac", "1", muestra], capture_output=True, timeout=900)
        if r.returncode != 0 or not os.path.exists(muestra) or os.path.getsize(muestra) > gemini.VIDEO_MAXIMO:
            continue
        v = gemini.preguntar(VER.format(segundos=round(dur), licencia=lic, titulo=titulo,
                                        etiquetas=", ".join(videoteca.ETIQUETAS)), video=muestra, temperatura=0.3,
                                 ligero_primero=True)   # los modelos buenos quedan para los jueces (GA-04, 26 nov)
        if not isinstance(v, dict):
            continue
        if v.get("juego_principal") == "otro":
            break                                        # no es de GTA 5 ni de GTA 6
        for t in sorted(v.get("tomas") or [], key=lambda t: -_num(t.get("calidad"))):
            if len(hecho["tomas"]) >= tope:
                break
            if _num(t.get("calidad")) >= CALIDAD_TOMA:
                nuevo = _guardar(estado, url, inicio, t, origen, tmp)
                if nuevo:
                    hecho["tomas"].append(nuevo)
        for m in v.get("momentos") or []:
            if _num(m.get("nota")) >= NOTA_MOMENTO:
                es_momento = m.get("para") in ("clips", "curios")      # lo de versus va a la videoteca (por parejas)
                nuevo = _guardar(estado, url, inicio, m, origen, tmp, momento=es_momento)
                if nuevo:
                    hecho["momentos" if es_momento else "tomas"].append(nuevo)
    return {"resultado": "hecho", **hecho}


def segunda_vuelta(vistos):
    """Los vídeos ya mirados que dieron alguna toma y todavía no han tenido su segunda vuelta (o falló menos de 3 veces),
    primero los del juego con menos tomas y, entre ellos, los que más dieron. Los que se saltaron por cortos antes de
    mirar los huecos (28 dic) la tienen ahora."""
    def pendiente(v):
        v2 = v.get("vuelta2")
        return (not v2 or (v2.get("resultado") == "error" and int(v2.get("fallos") or 0) < 3)
                or (v2.get("resultado") == "corto para otra vuelta" and not v2.get("huecos")))
    lista = videoteca.tomas()
    juego = {t["id"]: t.get("juego") for t in lista}
    cuantas = {j: sum(1 for t in lista if t.get("juego") == j) for j in videoteca.JUEGOS}

    def orden(x):
        ids = (x[1].get("tomas") or []) + (x[1].get("momentos") or [])
        return min((cuantas.get(juego.get(i), len(lista)) for i in ids), default=len(lista)), -len(ids)
    fuera = {f.rstrip("/").split("/")[-1] for f in videoteca.apartadas()[1]}    # llevan al creador en todo el vídeo
    buenos = [(i, v) for i, v in vistos.items() if v.get("resultado") == "hecho" and i not in fuera
              and (v.get("tomas") or v.get("momentos")) and pendiente(v)]
    return [i for i, v in sorted(buenos, key=orden)]


def recoger(maximo=5, paso=print):
    """Mira hasta `maximo` vídeos nuevos. Devuelve cuántas tomas y momentos ha traído."""
    try:
        repasadas = videoteca.repasar_marcas(paso)        # las tomas de antes del detector de logos, también limpias
        if repasadas:
            paso(f"recolector: {repasadas} tomas repasadas sin logos")
    except Exception as e:
        paso(f"recolector: no ha podido repasar los logos ({type(e).__name__})")
    if len(videoteca.tomas()) >= TOPE_VIDEOTECA:
        paso(f"recolector: la videoteca ya tiene {TOPE_VIDEOTECA} tomas o más; hoy no recoge")
        return {"tomas": 0, "momentos": 0, "vistos": 0}
    estado = _estado()
    vistos = estado.setdefault("vistos", {})
    nuevos = [d for d in buscar() if d["identifier"] not in vistos or
              (vistos[d["identifier"]].get("resultado") == "error" and int(vistos[d["identifier"]].get("fallos") or 0) < 3)]
    lote = [(d, 1) for d in nuevos[:maximo]]
    lote += [({"identifier": i}, 2) for i in segunda_vuelta(vistos)][:maximo - len(lote)]
    traidas = {"tomas": 0, "momentos": 0, "vistos": 0}
    primeros = 0
    cuaderno = privado.cuaderno("recolector_clips")
    for doc, vuelta in lote:
        tmp = tempfile.mkdtemp(prefix="recolector-")
        ident = doc["identifier"]
        antes = (vistos.get(ident) or {}) if vuelta == 1 else ((vistos.get(ident) or {}).get("vuelta2") or {})
        try:
            r = recoger_video(doc, estado, tmp, paso, vuelta=vuelta)
        except gemini.SinIA:
            paso("recolector: la IA no contesta; lo demás, mañana")
            break
        except Exception as e:
            r = {"resultado": "error", "fallos": int(antes.get("fallos") or 0) + 1, "error": f"{type(e).__name__}"}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if vuelta == 1:
            vistos[ident] = dict(r, fecha=privado.ahora())
            primeros += 1
        else:                                   # la primera vuelta se queda como estaba
            vistos[ident]["vuelta2"] = dict(r, fecha=privado.ahora(), huecos=True)
        traidas["vistos"] += 1
        traidas["tomas"] += len(r.get("tomas") or [])
        traidas["momentos"] += len(r.get("momentos") or [])
        privado.guardar_estado("clips/recolector.json", estado)
        paso(f"recolector: un vídeo mirado{' otra vez' if vuelta > 1 else ''} ({r['resultado']}): "
             f"{len(r.get('tomas') or [])} tomas y "
             f"{len(r.get('momentos') or [])} momentos")
    if traidas["tomas"] or traidas["momentos"]:
        try:                                    # sin el logo fijo de su autor antes de que las use ningún vídeo
            videoteca.repasar_marcas(paso, maximo=60)
        except Exception as e:
            paso(f"recolector: no ha podido repasar los logos ({type(e).__name__})")
    estado["ultimo"] = privado.ahora()
    estado["pendientes"] = max(0, len(nuevos) - primeros)
    estado["segunda_vuelta"] = len(segunda_vuelta(vistos))
    privado.guardar_estado("clips/recolector.json", estado)
    cuaderno.apuntar("ronda", traidas)
    cuaderno.guardar()
    gemini.apuntar_portero()
    return traidas


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--maximo", type=int, default=5, help="vídeos nuevos que mira en esta pasada")
    a = p.parse_args()
    t = recoger(a.maximo)
    print(f"recolector: {t['vistos']} vídeos mirados, {t['tomas']} tomas y {t['momentos']} momentos nuevos en la videoteca")
    return 0


if __name__ == "__main__":
    sys.exit(main())
