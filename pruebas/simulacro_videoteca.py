"""Simulacro de la Videoteca de juego con IA, voz, estanterías y subida DE MENTIRA (sin red ni secretos).

1. El Archivero pasa por el Portero los clips grabados: guarda limpios los buenos en la videoteca (con su juego y sus
   etiquetas) y descarta el que enseña al creador.
2. Un GTA 5 contra GTA 6 con tomas: pantalla partida (GTA 5 arriba, GTA 6 abajo), rondas y ganador; el guion solo usa
   tomas que existen y del juego que toca; los créditos de los creadores van en la descripción.
3. Un vídeo de noticias de GTA 6 con tomas en vez de dibujos (el Escritor ve las fuentes y el catálogo de tomas).
4. Un canal sin videoteca sigue como siempre.

    python pruebas/simulacro_videoteca.py
"""
import asyncio  # noqa: F401  (la voz de mentira es una corrutina)
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "herramientas"))
TMP = tempfile.mkdtemp(prefix="simulacro-videoteca-")
PRIV = os.path.join(TMP, "privado")
ESTANTES = os.path.join(TMP, "estanterias")
shutil.copytree(os.path.join(RAIZ, "pruebas", "privado_ejemplo"), PRIV)
os.environ["PRIVADO"] = PRIV
os.environ["MEMORIA_DIR"] = os.path.join(PRIV, "memoria")
os.environ.pop("ANTHROPIC_API_KEY", None)
for k in ("GTA", "TERROR", "VERSUS", "CLIPS"):
    os.environ[f"YT_REFRESH_{k}"] = "x"


def comprobar(cond, que):
    print(("bien  " if cond else "MAL   ") + que, flush=True)
    if not cond:
        sys.exit(1)


def clip_falso(ruta, tono, segundos=14, barras=False):
    """Un clip de juego de mentira; cada toma con su color para distinguirlas."""
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    vf = f"hue=h={tono}" + (",pad=1600:720:160:0:black" if barras else "")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
                    "-t", str(segundos), "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-an", ruta], check=True)
    return ruta


# --- configuración: un versus y el canal de noticias con videoteca ---
cfg = json.load(open(os.path.join(PRIV, "config", "canales.json"), encoding="utf-8"))
cfg["canales"]["gta"]["videoteca"] = True
cfg["canales"]["versus"] = {"nombre": "Versus de prueba", "tipo": "versus", "horas": ["13:00", "20:00"], "videoteca": True,
                            "voz": "es-MX-JorgeNeural", "categoria": "20", "tema": "GTA 5 contra GTA 6, punto por punto"}
cfg["canales"]["clips"] = {"nombre": "Clips de prueba", "tipo": "clips", "horas": ["14:00"], "voz": "es-MX-JorgeNeural",
                           "categoria": "20", "tema": "momentos increíbles de GTA"}
json.dump(cfg, open(os.path.join(PRIV, "config", "canales.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# --- la videoteca que ya había y los clips recién grabados por el dueño ---
YA = [("V-1", "gta6", ["coches", "conducir"]), ("V-2", "gta6", ["policía", "persecución"]), ("V-3", "gta6", ["ciudad"]),
      ("V-4", "gta6", ["playa", "agua"]), ("V-5", "gta5", ["coches"]), ("V-6", "gta5", ["policía"])]
tomas = []
for n, (i, juego, etiquetas) in enumerate(YA):
    clip_falso(os.path.join(ESTANTES, "videoteca", f"{i}.mp4"), n * 50)
    tomas.append({"id": i, "archivo": f"{i}.mp4", "juego": juego, "etiquetas": etiquetas, "segundos": 14.0,
                  "que_se_ve": f"toma de {juego} con {', '.join(etiquetas)}", "sonido": False, "usos": 0,
                  "creador": f"Creador {n % 3}", "enlace": f"https://youtu.be/vid{n % 3}?t={n * 10}", "licencia": "CC BY"})
os.makedirs(os.path.join(PRIV, "estado", "clips"), exist_ok=True)
json.dump({"tomas": tomas}, open(os.path.join(PRIV, "estado", "clips", "videoteca.json"), "w", encoding="utf-8"),
          ensure_ascii=False)
BASE = {"creador": "Creador Nuevo", "enlace": "https://youtu.be/nuevo?t=30", "video": "nuevo", "licencia": "CC BY",
        "estado": "grabado", "tipo": "toma", "para": "videoteca", "sale_creador": "no"}
json.dump({"momentos": [
    dict(BASE, codigo="M-1", archivo="M-1.mp4", juego="gta6", tipo="momento", para="clips", etiquetas=["coches"],
         que_pasa="un coche sale volando por un puente", gancho="¡VUELA!", por_que="es una locura", nota=96),
    dict(BASE, codigo="T-1", archivo="T-1.mp4", juego="gta5", etiquetas=["agua"], que_pasa="el agua del puerto", nota=95),
    dict(BASE, codigo="T-2", archivo="T-2.mp4", juego="gta6", etiquetas=["agua"], que_pasa="olas en la playa", nota=94),
    dict(BASE, codigo="T-3", archivo="T-3.mp4", juego="gta6", etiquetas=["armas"], que_pasa="un tiroteo", nota=93)]},
    open(os.path.join(PRIV, "estado", "clips", "para_grabar.json"), "w", encoding="utf-8"), ensure_ascii=False)

from bots.central import clips, reportero, turno, videoteca  # noqa: E402
from bots.comun import almacen, gemini, privado  # noqa: E402
import subir as herr  # noqa: E402


# --- las estanterías de mentira (el buzón trae la grabación del móvil, con bandas negras) ---
# El Almacén es el de verdad; solo «gh» es de mentira (copia a la estantería lo que se sube). Así se pilla si se sube
# un archivo que no es (13 dic: el repaso de logos volvía a subir la toma original).
class _Hecho:
    returncode, stdout, stderr = 0, "", ""


def falso_gh(*args, comprobar=True):
    if args[:2] == ("release", "upload"):
        destino = os.path.join(ESTANTES, args[2], os.path.basename(args[3]))
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        shutil.copy(args[3], destino)
    return _Hecho()


os.environ.setdefault("REPO_PRIVADO", "dueno/privado")
almacen._gh = falso_gh
_guardar_de_verdad = almacen.guardar


def falso_guardar(etiqueta, ruta, nombre=None):
    _guardar_de_verdad(etiqueta, ruta, nombre)
    return f"https://example.invalid/{etiqueta}/{nombre or os.path.basename(ruta)}"


def falso_bajar(etiqueta, nombre, carpeta):
    os.makedirs(carpeta, exist_ok=True)
    origen = os.path.join(ESTANTES, etiqueta, nombre)
    if os.path.exists(origen):
        shutil.copy(origen, os.path.join(carpeta, nombre))
    elif etiqueta == clips.ESTANTERIA:
        clip_falso(os.path.join(carpeta, nombre), 200, barras=True)
    else:
        raise RuntimeError(f"{nombre} no está en {etiqueta}")
    return os.path.join(carpeta, nombre)


almacen.guardar, almacen.bajar = falso_guardar, falso_bajar
reportero.noticias = lambda b, idioma="es", pais="ES", dias=4: [
    {"titulo": f"Noticia de GTA 6 número {i}", "fuente": "Fuente", "fecha": "2026-11-23 10:00", "enlace": ""} for i in range(3)]
reportero.wikipedia = lambda a, idioma="en", maximo=6000: f"Texto de {a}"

# --- la IA de mentira ---
VISTO = {"portero": 0, "ideas": [], "guiones": [], "retoques": []}


def falso(texto, imagenes=(), **kw):
    if "Portero de clips" in texto:
        VISTO["portero"] += 1
        if VISTO["portero"] == 4:
            return {"limpio": False, "vale": False, "recorte": None, "habla_creador": True,
                    "problemas": ["la cara del creador en medio"], "que_se_ve": "el creador hablando"}
        return {"limpio": True, "vale": True, "recorte": None, "habla_creador": False, "problemas": [],
                "que_se_ve": "el agua se mueve con olas y reflejos"}
    if "Vas a narrar un clip" in texto:
        return {"titulo": "Este coche VUELA en GTA 6 🚗", "texto_pantalla": "¡VUELA!",
                "narracion": "Este coche sale volando por encima del puente y gira en el aire. ¿Lo habías visto?",
                "descripcion": "Física de locos.", "hashtags": ["#gta6"]}
    if "Propón" in texto:
        VISTO["ideas"].append(texto)
        return {"ideas": [{"idea": f"idea {i}", "titulo": f"Título {i}", "gancho": "gancho"} for i in range(1, 4)]}
    if texto.startswith("Eres la Sala de Ideas"):
        return {"juicios": [{"n": 1, "defensa": "a", "fiscalia": "b", "gancho": 70, "reloj": 70, "calle": 70}]}
    if "RETOCA ESTE VÍDEO" in texto:
        VISTO["retoques"].append(texto)
        if VISTO.get("retoque_mudo"):
            return {"cambios": []}
        return {"cambios": [{"escena": 2, "toma": "V-1", "texto": "La ciudad está llena de coches."},
                            {"escena": 3, "toma": "INVENTADA"}, {"escena": 99, "texto": "no existe"}], "titulo": ""}
    if "Esta vez el vídeo NO lleva dibujos" in texto:
        VISTO["guiones"].append(texto)
        narr = ("¿GTA 6 ha dejado en ridículo a GTA 5? Ronda uno, los coches: en GTA 5 se ven bien, pero en GTA 6 "
                "brillan de verdad. Ronda dos, la policía: en GTA 6 te rodean en segundos. Ronda tres, el agua: "
                "las olas de GTA 6 parecen reales. Tres a cero. ¿Con cuál te quedas?")
        if "pantalla partida" in texto and "Corrígelo" in texto:      # a la segunda, como pide el Cerebro
            narr = ("¿Coches, policía o agua? Tres rondas, un ganador. Ronda uno, los coches: en GTA cinco brillan poco. "
                    "En GTA seis reflejan toda la calle. Gana GTA seis. Ronda dos, la policía: en GTA cinco tarda en "
                    "llegar. En GTA seis te rodean en segundos. Gana GTA seis. Ronda tres, el agua: el puerto de GTA "
                    "cinco sorprende. Las olas de GTA seis salen planas. Gana GTA cinco. GTA seis gana dos a uno. "
                    "¿Con cuál te quedas?")
            escenas = [{"texto": "¿Coches, policía o agua? Tres rondas, un ganador.", "gta5": "V-5", "gta6": "V-1"},
                       {"texto": "Ronda uno, los coches: en GTA cinco brillan poco.",
                        "gta5": "V-5", "gta6": "V-1", "rotulo": "RONDA 1: COCHES"},
                       {"texto": "En GTA seis reflejan toda la calle. Gana GTA seis.",
                        "gta5": "V-5", "gta6": "V-1", "rotulo": "RONDA 1: COCHES", "gana": "gta6"},
                       {"texto": "Ronda dos, la policía: en GTA cinco tarda en llegar.",
                        "gta5": "NO-EXISTE", "gta6": "V-2", "rotulo": "RONDA 2: POLICÍA"},
                       {"texto": "En GTA seis te rodean en segundos. Gana GTA seis.",
                        "gta5": "V-6", "gta6": "V-2", "rotulo": "RONDA 2: POLICÍA", "gana": "gta6"},
                       {"texto": "Ronda tres, el agua: el puerto de GTA cinco sorprende.",
                        "gta5": "V-4", "gta6": "T-2", "rotulo": "RONDA 3: AGUA"},
                       {"texto": "Las olas de GTA seis salen planas. Gana GTA cinco.",
                        "gta5": "T-1", "gta6": "T-2", "rotulo": "RONDA 3: AGUA", "gana": "gta5"},
                       {"texto": "GTA seis gana dos a uno. ¿Con cuál te quedas?", "gta5": "T-1", "gta6": "V-3"}]
            return {"idea": "prueba", "titulo": "GTA 6 contra GTA 5: no hay color 😱",
                    "texto_pantalla": "COCHES, POLICÍA Y AGUA", "narracion": narr, "escenas": escenas,
                    "descripcion": "La comparación.", "hashtags": ["#gta6", "gta5"], "fuentes_usadas": [1]}
        if "pantalla partida" in texto:              # a la primera, escenas largas y todo para GTA 6: se lo devuelven
            escenas = [{"texto": "¿GTA 6 ha dejado en ridículo a GTA 5?", "gta5": "V-5", "gta6": "V-1"},
                       {"texto": "Ronda uno, los coches: en GTA 5 se ven bien, pero en GTA 6 brillan de verdad.",
                        "gta5": "V-5", "gta6": "V-1", "rotulo": "RONDA 1: COCHES", "gana": "gta6"},
                       {"texto": "Ronda dos, la policía: en GTA 6 te rodean en segundos.",
                        "gta5": "NO-EXISTE", "gta6": "V-2", "rotulo": "RONDA 2: POLICÍA", "gana": "gta6"},
                       {"texto": "Ronda tres, el agua: las olas de GTA 6 parecen reales.",
                        "gta5": "V-4", "gta6": "T-2", "rotulo": "RONDA 3: AGUA", "gana": "gta6"},
                       {"texto": "Tres a cero. ¿Con cuál te quedas?", "gta5": "T-1", "gta6": "V-3"}]
        else:
            narr = ("Esto acaba de salir sobre GTA 6 y casi nadie lo ha visto. La ciudad está llena de vida. "
                    "Los coches se ensucian y se rompen de verdad. La policía te persigue por toda la costa. "
                    "Y en la playa, el agua se mueve como en la vida real. ¿Qué es lo que más ganas te da?")
            escenas = [{"texto": "Esto acaba de salir sobre GTA 6 y casi nadie lo ha visto.", "toma": "V-3"},
                       {"texto": "La ciudad está llena de vida.", "toma": "V-3", "rotulo": "¡MIRA!"},
                       {"texto": "Los coches se ensucian y se rompen de verdad.", "toma": "V-1"},
                       {"texto": "La policía te persigue por toda la costa.", "toma": "INVENTADA"},
                       {"texto": "Y en la playa, el agua se mueve como en la vida real.", "toma": "V-4"},
                       {"texto": "¿Qué es lo que más ganas te da?", "toma": "T-2"}]
        return {"idea": "prueba", "titulo": "GTA 6 contra GTA 5: no hay color 😱", "texto_pantalla": "¿GTA 6 GANA?",
                "narracion": narr, "escenas": escenas, "descripcion": "La comparación.", "hashtags": ["#gta6", "gta5"],
                "fuentes_usadas": [1]}
    if "miembro del jurado" in texto:
        return {"voto": "inocente", "nota": 85, "porque": "engancha"}
    if "Escribe los dos alegatos" in texto:
        return {"defensa": "Engancha.", "fiscalia": "Podría ser más corto.", "fallos_graves":
                ["Se ve un botón de otra app en el fotograma 2"] if VISTO.get("nota_jueces") else []}
    if "Tres jueces deciden" in texto and VISTO.get("nota_jueces"):     # se queda cerca de la nota mínima
        n = VISTO["nota_jueces"]
        return {"votos": [{"juez": j, "voto": "no_sube", "nota": n, "razon": "le falta un poco"}
                          for j in ("gancho", "reloj", "calle")], "consejo": "quita la interfaz del segundo 3"}
    if "Tres jueces deciden" in texto:
        return {"votos": [{"juez": "gancho", "voto": "sube", "nota": 95, "razon": "bien"},
                          {"juez": "reloj", "voto": "sube", "nota": 94, "razon": "bien"},
                          {"juez": "calle", "voto": "sube", "nota": 93, "razon": "bien"}], "consejo": "así"}
    if "gladiador del Coliseo" in texto:
        carta = re.search(r"Tu carta es «([^»]+)»", texto).group(1)
        return {"titulo": f"GTA 6 humilla a GTA 5 en todo ({carta}) 🔥", "texto": f"Mira la ronda tres. {carta}.",
                "hashtags": ["#gta6", "#gta5"], "por_que": "x"}
    if "Coliseo, combate" in texto and "SALIDA A" in texto:
        a = json.loads(texto.split("SALIDA A: ", 1)[1].split("\n", 1)[0])
        b = json.loads(texto.split("SALIDA B: ", 1)[1].split("\n", 1)[0])
        return {"critica_a_b": "x", "critica_b_a": "y", "a": a, "b": b}
    if "Juez ciego" in texto:
        return {"ganador": 1, "razon": "engancha más", "nota_1": 92, "nota_2": 80}
    raise AssertionError("pregunta inesperada: " + texto[:100])


gemini.preguntar = falso


async def falsa_voz(texto, voz, velocidad, tono, carpeta):
    os.makedirs(carpeta, exist_ok=True)
    palabras = texto.split()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220",
                    "-t", f"{len(palabras) * 0.32 + 0.5:.2f}", "-c:a", "libmp3lame", os.path.join(carpeta, "voz.mp3")],
                   check=True)
    json.dump([{"palabra": p, "inicio": i * 0.32, "fin": i * 0.32 + 0.28} for i, p in enumerate(palabras)],
              open(os.path.join(carpeta, "palabras.json"), "w", encoding="utf-8"), ensure_ascii=False)


turno.locutor.generar = falsa_voz
turno.locutor.apretar = lambda carpeta, **kw: 0.0
SUBIDAS = []


def falso_subir(canal, video, titulo, hora, registro, **kw):
    SUBIDAS.append({"canal": canal, "video": video, "titulo": titulo, "descripcion": kw.get("descripcion", "")})
    lista = json.load(open(registro)) if os.path.exists(registro) else []
    lista.append({"canal": canal, "archivo": os.path.basename(video), "id": f"VID{len(SUBIDAS)}", "titulo": titulo,
                  "publica": hora})
    os.makedirs(os.path.dirname(registro), exist_ok=True)
    json.dump(lista, open(registro, "w"))
    return 0, "OK", f"VID{len(SUBIDAS)}"


herr.subir = falso_subir


def momento(codigo):
    return next(m for m in clips.momentos() if m["codigo"] == codigo)


def color(video, segundo, x, y):
    from PIL import Image
    foto = os.path.join(TMP, "foto.png")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(segundo), "-i", video, "-frames:v", "1", foto],
                   check=True)
    return Image.open(foto).convert("RGB").getpixel((x, y))


def turno_de(clave):
    salida = os.path.join(TMP, f"trabajo-{clave}")
    codigo = turno.main(["--canal", clave, "--salida", salida])
    carpeta = os.path.join(salida, sorted(os.listdir(salida))[-1])
    resumen = json.load(open(os.path.join(carpeta, "resumen.json"), encoding="utf-8"))
    videos = [os.path.join(carpeta, f) for f in os.listdir(carpeta) if f.endswith(".mp4")]
    guion = json.load(open(os.path.join(carpeta, "guion.json"), encoding="utf-8"))
    return codigo, resumen, videos, guion


# 1. El Archivero
guardados = videoteca.archivar()
comprobar(guardados == 3, f"el Archivero guarda limpios los 3 clips buenos ({guardados})")
comprobar(momento("M-1")["estado"] == "grabado" and momento("M-1").get("en_videoteca"),
          "un momento viral queda en la videoteca y sigue esperando su propio Short")
comprobar(momento("T-1")["estado"] == "en_videoteca" and momento("T-2")["estado"] == "en_videoteca",
          "las tomas grabadas quedan en la videoteca")
comprobar(momento("T-3")["estado"] == "descartado", "el clip donde sale el creador se descarta")
nuevas = {t["id"]: t for t in videoteca.tomas()}
comprobar({"T-1", "T-2"} <= set(nuevas) and nuevas["T-1"]["juego"] == "gta5" and "agua" in nuevas["T-1"]["etiquetas"],
          "cada toma nueva lleva su juego y sus etiquetas")
comprobar(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width", "-of", "csv=p=0",
                          os.path.join(ESTANTES, "videoteca", "T-1.mp4")], capture_output=True, text=True).stdout.strip()
          == "1280", "la toma se guarda sin las bandas negras del móvil")
comprobar(videoteca.parejas(videoteca.tomas()) == ["agua", "coches", "policía"],
          f"parejas para el versus: {videoteca.parejas(videoteca.tomas())}")

# 1b. Las tomas de antes del detector de logos se repasan: la del logo se guarda otra vez, ya sin él
logo = os.path.join(ESTANTES, "videoteca", "V-9.mp4")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x360:rate=30", "-t", "8",
                "-vf", "crop=640:360:'mod(t*160,640)':0,drawbox=x=560:y=10:w=64:h=44:color=white:t=fill,"
                "drawbox=x=574:y=20:w=36:h=24:color=black:t=fill", "-c:v", "libx264", "-preset", "ultrafast", "-an", logo],
               check=True)
indice = json.load(open(os.path.join(PRIV, "estado", "clips", "videoteca.json"), encoding="utf-8"))
indice["tomas"].append({"id": "V-9", "archivo": "V-9.mp4", "juego": "gta5", "etiquetas": ["armas"], "segundos": 8.0,
                        "que_se_ve": "toma con el logo del autor", "sonido": False, "usos": 0, "creador": "Logo",
                        "enlace": "https://youtu.be/logo", "licencia": "CC BY"})
json.dump(indice, open(os.path.join(PRIV, "estado", "clips", "videoteca.json"), "w", encoding="utf-8"), ensure_ascii=False)
repasadas = videoteca.repasar_marcas(paso=print)
marcadas = {t["id"]: t.get("marcas") for t in videoteca.tomas()}
ancho = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width", "-of", "csv=p=0", logo],
                       capture_output=True, text=True).stdout.strip()
comprobar(repasadas == 1 and marcadas["V-9"] == "quitadas" and int(ancho) < 640,
          f"la toma con logo se repasa y se guarda sin él ({repasadas}, {ancho} px)")
comprobar(all(m for m in marcadas.values()), "todas las tomas quedan repasadas")

# 1c. Las de un creador con logo fijo (Video Pump) que quedaron como «fijo» sin recortar de verdad: se recortan una vez
vp = os.path.join(ESTANTES, "videoteca", "VP-1.mp4")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30", "-t", "4",
                "-c:v", "libx264", "-preset", "ultrafast", "-an", vp], check=True)
indice = json.load(open(os.path.join(PRIV, "estado", "clips", "videoteca.json"), encoding="utf-8"))
indice["tomas"].append({"id": "VP-1", "archivo": "VP-1.mp4", "juego": "gta6", "etiquetas": ["agua"], "segundos": 4.0,
                        "que_se_ve": "un barco", "sonido": False, "usos": 0, "creador": "Video Pump", "marcas": "fijo",
                        "enlace": "https://archive.org/details/vp", "licencia": "CC BY"})
json.dump(indice, open(os.path.join(PRIV, "estado", "clips", "videoteca.json"), "w", encoding="utf-8"), ensure_ascii=False)


def alto_vp():
    return int(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=height", "-of", "csv=p=0", vp],
                              capture_output=True, text=True).stdout.strip())


videoteca.repasar_marcas(paso=print)
alto1 = alto_vp()
comprobar(alto1 < 500 and {t["id"]: t.get("marcas") for t in videoteca.tomas()}["VP-1"] == videoteca.FIJO_HECHO,
          f"la toma de Video Pump se guarda de verdad sin logo, minimapa ni subtítulos ({alto1} px de alto)")
indice = json.load(open(os.path.join(PRIV, "estado", "clips", "videoteca.json"), encoding="utf-8"))
for t in indice["tomas"]:
    if t["id"] == "VP-1":
        t["marcas"] = "fijo"
json.dump(indice, open(os.path.join(PRIV, "estado", "clips", "videoteca.json"), "w", encoding="utf-8"), ensure_ascii=False)
videoteca.repasar_marcas(paso=print)
comprobar(alto_vp() == alto1, f"una toma ya recortada no se recorta dos veces ({alto_vp()} px)")

# 2. GTA 5 contra GTA 6 con tomas
codigo, resumen, videos, guion = turno_de("versus")
comprobar(codigo == 0 and resumen.get("formato") == "versus_clips" and resumen.get("destino_resultado") == "subido",
          f"el versus con clips se hace y se sube ({resumen.get('error')})")
comprobar(all(videoteca.juego_de(nuevas.get(e["gta5"]) or {"juego": "gta5"}) == "gta5" for e in guion["escenas"])
          and all(e["gta5"] in {t["id"] for t in videoteca.tomas() if t["juego"] == "gta5"} for e in guion["escenas"]),
          "en la mitad de GTA 5 solo van tomas de GTA 5 (las que no existían se cambian)")
comprobar("pantalla partida" in VISTO["guiones"][0] and "agua, coches, policía" in VISTO["guiones"][0],
          "el Escritor sabe qué parejas hay")
comprobar("TOMAS DE JUEGO DISPONIBLES" in VISTO["ideas"][0], "la Sala de Ideas propone ideas con las tomas que hay")
video = videos[0]
comprobar(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", video], capture_output=True, text=True).stdout.strip() == "1080,1920",
          "el vídeo sale en 1080x1920")
if os.environ.get("SIMULACRO_GUARDAR"):           # para mirar los fotogramas a mano
    os.makedirs(os.environ["SIMULACRO_GUARDAR"], exist_ok=True)
    shutil.copy(video, os.path.join(os.environ["SIMULACRO_GUARDAR"], "versus.mp4"))
comprobar(len(VISTO["guiones"]) >= 2 and "pasan de 10 palabras" in VISTO["guiones"][1]
          and "tienen que ser 3" not in VISTO["guiones"][1],
          "un guion con escenas de más de 10 palabras se devuelve al Escritor con el fallo")
comprobar(all(len(re.findall(r"\w+", e["texto"])) <= 10 for e in guion["escenas"])
          and sum(1 for e in guion["escenas"] if e.get("gana")) == 3,
          "el versus sale con 3 rondas y 10 palabras de voz como mucho por escena " + str([(len(re.findall(r"\w+", e["texto"])), e.get("gana")) for e in guion["escenas"]]))
comprobar(videoteca.marcador(guion["escenas"])[2::2] == [(0, 1), (0, 2), (1, 2)]
          and videoteca.veredicto(guion["escenas"]) == "GTA 6 GANA 2-1",
          f"el marcador sube ronda a ronda y da el veredicto ({videoteca.veredicto(guion['escenas'])})")
comprobar(25 <= resumen["segundos"] <= 30, f"dura entre 25 y 30 s ({resumen['segundos']})")
planos = videoteca._planos(guion["escenas"], [2.6, 3.2, 3.2, 3.2, 3.2, 3.2, 3.2, 3.2])
comprobar(max(p[2] for p in planos) <= 2.3 and planos[0][2] < 2, "cambio de plano cada 2 s o menos, el primero antes del 2")
grande, pequeno = color(video, 0.2, 392, 300), color(video, 3.0, 392, 300)
comprobar(grande[0] > 180 and grande[2] < 90 and not (pequeno[0] > 180 and pequeno[2] < 90),
          f"segundo 0: la etiqueta de cada juego sale en grande {grande}")
marco = color(video, 8.4, 6, 1300)                # al acabar la ronda 1, marco verde en la mitad que gana (GTA 6)
comprobar(marco[1] > 150 and marco[0] < 120, f"la ronda termina señalando al ganador {marco}")
rojo, azul = color(video, 3.0, 30, 300), color(video, 3.0, 30, 1112)
comprobar(rojo[0] > 180 and rojo[2] < 90 and azul[2] > 180 and azul[0] < 90,
          f"pantalla partida: rótulo rojo de GTA 5 arriba {rojo} y azul de GTA 6 abajo {azul}")
desc = SUBIDAS[-1]["descripcion"]
comprobar(desc.count("🎬 Clip:") >= 2 and "Creador Nuevo" in desc, "la descripción lleva el crédito de cada creador")
usos = {t["id"]: t.get("usos") for t in videoteca.tomas()}
comprobar(all(usos[i] == 1 for i in guion["tomas_usadas"]), "cada toma usada apunta su uso (para variar la próxima vez)")

# 3. Noticias de GTA 6 con tomas en vez de dibujos
codigo, resumen, videos, guion = turno_de("gta")
comprobar(codigo == 0 and resumen.get("formato") == "clips", f"las noticias van con clips ({resumen.get('error')})")
comprobar(all(e["toma"] in {t["id"] for t in videoteca.tomas() if t["juego"] == "gta6"} for e in guion["escenas"]),
          "solo tomas de GTA 6 en un canal de GTA 6")
comprobar("FUENTES" in VISTO["guiones"][-1] and "pantalla partida" not in VISTO["guiones"][-1],
          "el Escritor de noticias ve las fuentes y el catálogo de tomas")
comprobar(not any("dibujo" in e for e in guion["escenas"]), "ni un dibujo")
comprobar("enseñar ya la cosa de la que habla el título" in VISTO["guiones"][-1],
          "al Escritor se le pide que la primera toma enseñe ya la cosa del título")
# el medidor de cortes del Juzgado (el mismo filtro que herramientas/fotogramas.py) ve el primer corte antes del 2,
# aunque los planos salgan de la misma toma (antes lo veía a los 7-10 s y los jueces suspendían por «arranque lento»)
_log = subprocess.run(["ffmpeg", "-i", videos[0], "-vf", "select='gt(scene,0.25)',showinfo", "-an", "-f", "null", "-"],
                      capture_output=True, text=True).stderr
_cortes = [float(x) for x in re.findall(r"pts_time:([\d.]+)", _log)]
comprobar(_cortes and _cortes[0] < 2.0, f"el Juzgado ve el primer corte antes del segundo 2 ({_cortes[:3]})")
if os.environ.get("SIMULACRO_GUARDAR"):
    shutil.copy(videos[0], os.path.join(os.environ["SIMULACRO_GUARDAR"], "gta.mp4"))

# 3b. El momento viral, ya limpio en la videoteca, se convierte en su Short (sin volver a pasar por el Portero)
antes = VISTO["portero"]
codigo, resumen, videos, guion = turno_de("clips")
comprobar(codigo == 0 and resumen.get("formato") == "clip" and resumen.get("destino_resultado") == "subido"
          and VISTO["portero"] == antes, f"el momento sale de la videoteca y se sube ({resumen.get('error')})")
comprobar(momento("M-1")["estado"] == "usado" and "🎬 Clip: Creador Nuevo" in SUBIDAS[-1]["descripcion"],
          "queda usado y con el crédito en la descripción")

# 4. Sin videoteca, como siempre
comprobar(not videoteca.suficientes(privado.canal("terror")), "un canal sin videoteca sigue con sus dibujos")

# 4b. Un vídeo de la Videoteca que se queda cerca de la nota mínima no se tira: se rehace ESE vídeo
from bots.juzgado import tribunal  # noqa: E402
cerca = tribunal.minima(privado.canal("gta")) - 3
VISTO["nota_jueces"] = cerca
ideas_antes = len(VISTO["ideas"])
codigo, resumen, videos, guion = turno_de("gta")
pend = turno.arreglo_pendiente("gta", "tomas")
comprobar(codigo == 0 and resumen.get("destino_resultado") != "subido" and pend and pend.get("version") == 3
          and pend.get("tipo") == "tomas", f"a {cerca}/100 no se sube y queda apuntada la versión 3 ({pend and pend.get('version')})")
comprobar("RETOCA ESTE VÍDEO (versión 2)" in VISTO["retoques"][-1] and "quita la interfaz" in VISTO["retoques"][-1]
          and "REHAZ" not in VISTO["guiones"][-1] and resumen.get("retoque") == 1,
          "la segunda oportunidad retoca el mismo guion con lo que dijeron los jueces")
comprobar([e["texto"] for e in guion["escenas"]][:3] == ["Esto acaba de salir sobre GTA 6 y casi nadie lo ha visto.",
          "La ciudad está llena de coches.", "Los coches se ensucian y se rompen de verdad."]
          and guion["escenas"][1]["toma"] == "V-1" and guion["narracion"].count("coches") == 2,
          "solo cambia la escena señalada (los códigos y las escenas inventadas no cuentan)")
comprobar(guion["descripcion"].startswith("La comparación.") and "🎬" in guion["descripcion"]
          and "🎬" not in pend["guion"]["descripcion"], "el retoque conserva la descripción y pone sus créditos")
comprobar(videoteca.vetadas(), "la toma con el botón de otra app queda apuntada como sucia")
comprobar(turno.arreglo_pendiente("gta", "estudio") is None, "un turno animado no coge el arreglo de la Videoteca")
turno._guardar_arreglo("gta", None)            # lo que hace un turno animado al acabar: no lo borra
comprobar(turno.arreglo_pendiente("gta", "tomas"), "ni lo borra")
VISTO["nota_jueces"] = None
ideas_antes = len(VISTO["ideas"])
codigo, resumen, videos, guion = turno_de("gta")
comprobar(codigo == 0 and resumen.get("version") == 3 and len(VISTO["ideas"]) == ideas_antes
          and "RETOCA ESTE VÍDEO (versión 3)" in VISTO["retoques"][-1] and resumen.get("destino_resultado") == "subido",
          f"en el turno siguiente va lo primero, sin Sala de Ideas, y aprobado se sube ({resumen.get('destino_resultado')})")
comprobar(turno.arreglo_pendiente("gta", "tomas") is None, "aprobado, ya no queda nada por arreglar")
_bueno = {"tipo": "tomas", "guion": {"titulo": "x"}, "veredicto": {"total": cerca}, "version": 2, "minimo": cerca + 3}
_hundido = turno._arreglo_tomas({"escenas": []}, {"total": cerca - 20, "consejo": "peor"}, 2, cerca - 2, 3, cerca + 3, _bueno)
comprobar(_hundido and _hundido["version"] == 3 and _hundido["guion"] == {"titulo": "x"} and _hundido["no_repetir"] == ["peor"],
          "si el arreglo se hunde, se vuelve al vídeo bueno en vez de tirarlo")
comprobar(turno._arreglo_tomas({"escenas": []}, {"total": cerca - 20}, 1, cerca - 2, 3, cerca + 3, None) is None,
          "uno que nunca estuvo cerca se tira")
VISTO["retoque_mudo"] = True
comprobar(videoteca.retocar(privado.canal("gta"), videoteca.disponibles(privado.canal("gta")), pend) is None,
          "si la IA no dice qué cambiar, no hay retoque (se reescribe como antes)")
VISTO["retoque_mudo"] = False
_duelo = {"titulo": "GTA 5 vs GTA 6: coches", "texto_pantalla": "COCHES", "escenas": [
    {"texto": "¿Qué coche gana?", "gta5": "V-5", "gta6": "V-1"},
    {"texto": "Gana GTA seis.", "gta5": "V-5", "gta6": "V-1", "rotulo": "RONDA 1: COCHES", "gana": "gta6"}]}
_g, _n = videoteca._aplicar_retoque(_duelo, {"cambios": [{"escena": 2, "gta5": "V-1", "gta6": "V-2", "rotulo": "OTRO", "gana": "gta5"}]},
                                    videoteca.tomas(), True)
comprobar(_n == 1 and _g["escenas"][1] == dict(_duelo["escenas"][1], gta6="V-2"),
          "en el versus no cambia el ganador ni el rótulo, y cada mitad enseña su juego")
VISTO["nota_jueces"] = cerca - 10
reportero.noticias = lambda b, idioma="es", pais="ES", dias=4: [
    {"titulo": f"Otra noticia de GTA 6, la {i}", "fuente": "Fuente", "fecha": "2026-11-24 10:00", "enlace": ""} for i in range(3)]
codigo, resumen, videos, guion = turno_de("gta")
comprobar(turno.arreglo_pendiente("gta") is None and "REHAZ" not in VISTO["guiones"][-1],
          "lejos de la nota, se tira y se escribe otro distinto, como siempre")
VISTO["nota_jueces"] = None

# 4c. El tema que ya se ha intentado dos veces estos días no vuelve a salir (el «perfil criminal» de curios, 24 dic)
comprobar(privado.palabras_tema("GTA 6 perfiles criminales 🚔 #shorts") & privado.palabras_tema("Tu nivel criminal")
          and not privado.palabras_tema("GTA 6 vs GTA 5: ¿cuál es más realista? #shorts"),
          "reconoce el mismo tema con otras palabras y no cuenta las que salen en todos los títulos")
_central = os.path.join("estado", "central", "gta.json")
_antes = privado.leer(_central, {})
privado.escribir(_central, dict(_antes, turnos=[
    {"titulo": t, "terminado": privado.ahora(), "version": v} for t, v in (
        ("GTA 6 perfil criminal", 1), ("GTA 6 perfiles criminales", 1), ("El hidroavión", 1), ("El hidroavión", 2))]))
_tandas, _pedidas = [], []
_ideas = turno.escritor.ideas
turno.escritor.ideas = lambda canal, lecciones, titulos, fuentes=None, n=3: (_pedidas.append(lecciones),
                                                                              _tandas.pop(0))[1]
_mudo = lambda *a, **k: None  # noqa: E731
malas, buena = [{"idea": "a", "titulo": "Nivel criminal"}], {"idea": "b", "titulo": "El hidroavión secreto"}
_tandas[:] = [malas + [buena]]
comprobar(turno._ideas_nuevas("gta", {}, "", "", _mudo) == [buena] and len(_pedidas) == 1,
          "quita la idea repetida; un arreglo del mismo vídeo no cuenta como otro intento")
_tandas[:] = [malas, [buena]]
comprobar(turno._ideas_nuevas("gta", {}, "", "", _mudo) == [buena] and "Nivel criminal" in _pedidas[-1],
          "si todas repiten, pide otras una vez")
_tandas[:] = [malas, malas]
comprobar(turno._ideas_nuevas("gta", {}, "", "", _mudo) == malas, "si no hay otras, sigue con las que hay")
comprobar("perfil criminal" in turno._aviso_temas("gta"), "el Escritor ve lo ya intentado")
turno.escritor.ideas = _ideas
privado.escribir(_central, _antes)

# 5. Dos rondas tocan la videoteca a la vez: no se pierde ninguna toma ni ningún uso
junto = privado.fusionar("estado/clips/videoteca.json",
                         {"tomas": [{"id": "A", "usos": 3}, {"id": "B", "usos": 1}]},
                         {"tomas": [{"id": "A", "usos": 2, "ultimo_uso": "x"}, {"id": "C", "usos": 0}]})
por = {t["id"]: t for t in junto["tomas"]}
comprobar(set(por) == {"A", "B", "C"} and por["A"]["usos"] == 3, "al juntar dos versiones no se pierde nada")

# 5a. Una pega de los jueces no se perdona porque el vídeo espere juez; solo si lo aprueba uno de primera. Y las tomas
# apartadas a mano (o todas las de un vídeo de origen) no vuelven a salir en ningún canal
_vet, _canal = videoteca.vetadas(), privado.canal("gta")
_ids = [t["id"] for t in videoteca.disponibles(_canal)]
videoteca._guardar_vetadas({_ids[0]: {"puntos": 1.0}})
turno._apuntar_tomas({"tomas_usadas": [_ids[0]]})
comprobar(videoteca.vetadas()[_ids[0]]["puntos"] == 1.0, "un vídeo que solo espera juez no perdona la toma sucia")
videoteca.apuntar_usos([_ids[0]])
comprobar(videoteca.vetadas()[_ids[0]]["puntos"] == 0.0, "uno aprobado sí")
videoteca._guardar_vetadas(_vet)
_tomas = videoteca.tomas()
videoteca._guardar(_tomas + [dict(_tomas[0], id=f"Z-{i}", juego="gta6", fuente=f"https://x/{'sucio' if i < 2 else i}")
                             for i in range(12)])
privado.escribir(videoteca.APARTADAS, {"fuentes": {"https://x/sucio": "cara del creador"}, "tomas": {"Z-5": "repetida"}})
_hay = {t["id"] for t in videoteca.disponibles(_canal)}
comprobar(not {"Z-0", "Z-1", "Z-5"} & _hay and {"Z-2", "Z-6"} <= _hay, "las tomas apartadas a mano no se usan; las demás, sí")
os.remove(os.path.join(privado.carpeta(), videoteca.APARTADAS))
videoteca._guardar(_tomas)

# 5b. Cada ronda del versus enseña tomas distintas, y el gancho no se pisa con el rótulo de la escena siguiente
_t = [dict(id=i, juego=j, etiquetas=e, que_se_ve=q, usos=0) for i, j, e, q in (
    ("R5-a", "gta5", ["coches"], "un coche"), ("R5-b", "gta5", ["agua"], "el mar"), ("R5-c", "gta5", ["coches"], "coche rojo"),
    ("R6-a", "gta6", ["coches"], "un coche"), ("R6-b", "gta6", ["agua"], "el mar"), ("R6-c", "gta6", ["barcos"], "un barco"))]
_g = {"escenas": [{"texto": "Coches", "gta5": "R5-a", "gta6": "R6-a"},
                  {"texto": "Coches", "gta5": "R5-a", "gta6": "R6-a"}, {"texto": "Gana", "gta5": "R5-a", "gta6": "R6-a", "gana": "gta5"},
                  {"texto": "Otro coche", "gta5": "R5-a", "gta6": "R6-a"}, {"texto": "Gana", "gta5": "R5-a", "gta6": "R6-a", "gana": "gta6"},
                  {"texto": "Final", "gta5": "R5-a", "gta6": "R6-a"}]}
comprobar(len(videoteca._repetidas(_g["escenas"])) == 2, "ve las tomas repetidas en dos rondas (el gancho no cuenta)")
comprobar(videoteca._variar_rondas(_g, _t) == 1 and [e["gta5"] for e in _g["escenas"]] == ["R5-a"] * 3 + ["R5-c"] * 2 + ["R5-a"]
          and _g["escenas"][3]["gta6"] == "R6-a", "cambia la repetida por otra que pega con la voz; si no hay, la deja")
comprobar(videoteca._aire_gancho([0.9, 3.0, 2.0]) == [1.5, 2.4, 2.0] and videoteca._aire_gancho([2.0, 3.0]) == [2.0, 3.0],
          "el gancho corto se queda 1,5 s en pantalla sin pisar el marcador")

# 6. El catálogo que ve el Escritor: lo que pega con el tema arriba y, en el versus, los dos juegos a partes iguales
muchas = ([{"id": f"V5-{n}", "juego": "gta5", "etiquetas": ["ciudad"], "que_se_ve": "calle", "usos": 0} for n in range(30)]
          + [{"id": "V6-barco", "juego": "gta6", "etiquetas": ["barcos", "agua"], "que_se_ve": "una lancha", "usos": 0},
             {"id": "V6-coche", "juego": "gta6", "etiquetas": ["coches", "conducir"], "que_se_ve": "un coche", "usos": 5}])
cat = videoteca.catalogo(muchas, 30)
comprobar("V6-barco" in cat and "V6-coche" in cat, "en el versus salen también las tomas de GTA 6 (antes, 29 de GTA 5 y 1 de GTA 6)")
solo6 = [t for t in muchas if t["juego"] == "gta6"]
comprobar(videoteca.catalogo(solo6, 1, tema="GTA 6: ¿robas coches igual?").startswith("- V6-coche"),
          "si el vídeo va de coches, la toma de coches va arriba aunque esté más usada")
comprobar(videoteca._parecida(muchas, "gta6", "RONDA 1: EL COCHE")["id"] == "V6-coche",
          "«coche» encuentra la toma de «coches»")
suelto = {"texto_pantalla": "EL ATRACO PERFECTO", "escenas": [
    {"texto": "Así se hace un atraco en GTA seis", "toma": "V6-barco"},
    {"texto": "Mira cómo salta la lancha", "toma": "V6-barco"},
    {"texto": "Y el coche sale volando", "toma": "V6-coche"},
    {"texto": "¿Tú qué harías?", "toma": "V6-barco"}]}
comprobar(videoteca._sin_imagen(suelto, solo6, False) == [1],
          "se pilla la escena cuya toma no enseña lo que dice la voz (la pregunta final no cuenta)")
comprobar(any("no habla de nada que se vea" in f for f in videoteca._fallos(
    dict(suelto, narracion="Así se hace un atraco"), {"tipo": "gta"}, False, solo6)),
    "y el Escritor tiene que cambiarla antes de dar el guion por bueno")

primera = json.loads(json.dumps(dict(suelto, titulo="El coche imposible de GTA 6 #shorts")))
comprobar(videoteca._primera_toma(primera, solo6) and primera["escenas"][0]["toma"] == "V6-coche",
          "si el gancho enseña otra cosa, la primera toma se cambia por la que pega con el título")
comprobar(not videoteca._primera_toma(primera, solo6), "y si ya pega, no se toca")

# 6b. La voz no lee notas de montaje («se ve la ciudad de GTA 5», 19 dic) y no rompe frases normales
comprobar(videoteca.limpiar_voz("Se ve la ciudad de GTA 5. aquí vemos el mar") == "La ciudad de GTA 5. El mar",
          "«se ve…» / «aquí vemos…» al empezar una frase se quitan")
comprobar(videoteca.limpiar_voz("GTA 6 se ve mucho mejor. Vemos que salpica") == "GTA 6 se ve mucho mejor. Vemos que salpica",
          "«se ve mejor» y «vemos que» se quedan (son frases de verdad)")
comprobar(any("nota de montaje" in f for f in videoteca._fallos(
    dict(suelto, narracion="x", escenas=[dict(e) for e in suelto["escenas"][:3]]
         + [{"texto": "Conducción rápida en este coche", "toma": "V6-coche"}]), {"tipo": "gta"}, False, solo6)),
    "«en este coche» hace que el Escritor repita el guion")

# 6c. La voz y el marcador dicen el mismo ganador (20 dic) y los subtítulos no acaban en «en», «el»…
esc = [{"texto": "¿Agua, coches o policía?"}, {"texto": "Ronda uno, el agua.", "gana": None},
       {"texto": "Las olas de GTA seis salen planas. Gana GTA cinco.", "gana": "gta6"},
       {"texto": "Ronda dos, los coches."}, {"texto": "Punto para GTA VI.", "gana": "gta6"},
       {"texto": "Ronda tres, la policía."}, {"texto": "GTA 5 arrasa.", "gana": "gta5"},
       {"texto": "GTA seis gana dos a uno. ¿Con cuál te quedas?"}]
esc[1].pop("gana")
cambios = videoteca.cuadrar_veredicto(esc)
comprobar(esc[2]["gana"] == "gta5" and videoteca.veredicto(esc) == "GTA 5 GANA 2-1" and len(cambios) == 2
          and esc[-1]["texto"] == "GTA cinco gana dos a uno. ¿Con cuál te quedas?",
          f"«gana» sigue a la voz y el veredicto final se rehace con el marcador ({esc[-1]['texto']})")
comprobar(videoteca.ganador_dicho("¿Dónde gana GTA 5?") is None and videoteca.cuadrar_veredicto(esc) == [],
          "las preguntas no cuentan como veredicto y un guion que ya casa no se toca")
esc[4]["gana"] = "empate"
esc[4]["texto"] = "Aquí, empate."
esc[6].update(gana="gta6", texto="GTA seis arrasa.")
comprobar(any("empate" in f for f in videoteca._fallos(dict(narracion=" ".join(e["texto"] for e in esc), texto_pantalla="AGUA Y COCHES",
                                                              escenas=esc), {"tipo": "versus"}, True, [])),
          "un versus que acaba en empate vuelve al Escritor")
_esc = [{"texto": "¿Quién atraca mejor?"}, {"texto": "GTA 6 gana.", "gana": "gta6"}, {"texto": "Gana GTA 5.", "gana": "gta5"},
        {"texto": "Y GTA 6 se pone dos a cero. Tienes de una a tres estrellas."}, {"texto": "GTA 6 gana.", "gana": "gta6"},
        {"texto": "GTA seis gana dos a uno. ¿Y tú?"}]
videoteca.cuadrar_veredicto(_esc)
comprobar(_esc[3]["texto"] == "Y GTA 6 se pone uno a uno. Tienes de una a tres estrellas.",
          f"un resultado dicho a mitad de vídeo se cambia por el del marcador ({_esc[3]['texto']})")
_esc = [{"texto": "¡Solo el once por ciento acabó GTA seis!", "rotulo": ""},
        {"texto": "Muchos completaron GTA cinco.", "rotulo": "RONDA 1: JUGADORES", "gana": "gta5"},
        {"texto": "Pocos terminan GTA seis.", "rotulo": "RONDA 2: HISTORIA", "gana": "gta6"},
        {"texto": "Va el reto.", "rotulo": "RONDA 3: RETO", "gana": "gta6"},
        {"texto": "¡Gana GTA cinco!", "rotulo": "RONDA 3: RETO"},
        {"texto": "GTA seis gana dos a uno.", "rotulo": ""}, {"texto": "¿GTA cinco o seis?", "rotulo": ""}]
videoteca.cuadrar_veredicto(_esc)
comprobar(_esc[3]["gana"] == "gta5" and _esc[4]["texto"] == "¡Gana GTA cinco!" and _esc[5]["texto"] == "GTA cinco gana dos a uno."
          and _esc[6]["texto"] == "¿GTA cinco o seis?" and videoteca.cuadrar_veredicto(_esc) == [],
          f"el veredicto se cuadra también en la penúltima escena, y el ganador dicho en una suelta cuenta ({_esc[5]['texto']})")
_esc = [{"texto": "Coches.", "rotulo": "RONDA 1: COCHES", "gana": "gta6"}, {"texto": "¡Gana GTA seis!", "rotulo": "RONDA 1: COCHES",
        "gana": "gta6"}, {"texto": "Agua.", "rotulo": "RONDA 2: AGUA", "gana": "gta6"}, {"texto": "Olas.", "rotulo": "RONDA 2: AGUA",
        "gana": "gta6"}, {"texto": "Policía.", "rotulo": "RONDA 3: POLICÍA", "gana": "gta5"}, {"texto": "GTA cinco gana tres a cero."}]
videoteca.cuadrar_veredicto(_esc)
comprobar(videoteca.marcador(_esc)[-1] == (1, 2) and "gana" not in _esc[0] and _esc[-1]["texto"] == "GTA seis gana dos a uno.",
          f"una ronda contada en dos escenas da un solo punto ({_esc[-1]['texto']})")
_esc = [{"texto": f"Cosa {n}.", "gana": "gta6"} for n in range(5)] + [{"texto": "GTA cinco gana."}]
videoteca.cuadrar_veredicto(_esc)
comprobar(_esc[-1]["texto"] == "GTA seis gana cinco a cero.", "con más de 3 rondas el turno no se cae")
# 30 dic: la voz anuncia cada punto y el resultado, sin notas del guion en pantalla ni títulos que no dicen nada
_esc = [{"texto": "¿Quién roba más rápido?", "rotulo": "GANCHO", "gana": "gta5"},
        {"texto": "GTA cinco apunta con el arma.", "rotulo": "RONDA 1: ATRACO", "gana": "gta5"},
        {"texto": "Con pañuelo en la cara.", "rotulo": "RONDA 2: CAJA"}, {"texto": "Gana GTA 6.", "rotulo": "RONDA 2: CAJA", "gana": "gta6"},
        {"texto": "GTA cinco vuela la caja fuerte.", "rotulo": "RONDA 3: GOLPE", "gana": "gta5"},
        {"texto": "¿Qué ronda le darías a GTA seis?", "rotulo": "MARCADOR 2-1"}]
videoteca.completar_versus(_esc), videoteca.cuadrar_veredicto(_esc), videoteca.anunciar_puntos(_esc)
comprobar("gana" not in _esc[0] and "rotulo" not in _esc[0] and "rotulo" not in _esc[5]
          and _esc[1]["texto"] == "GTA cinco apunta con el arma. Gana GTA cinco." and _esc[3]["texto"] == "Gana GTA 6."
          and _esc[5]["texto"] == "GTA cinco gana dos a uno. ¿Qué ronda le darías a GTA seis?"
          and videoteca.anunciar_puntos(_esc) == [], f"la voz anuncia cada punto y el resultado una sola vez ({_esc[5]['texto']})")
_esc = [{"texto": "¿Mar o río?", "gta5": "a", "gta6": "b"}, {"texto": "Gana GTA 6.", "gana": "gta6", "gta5": "a", "gta6": "b"},
        {"texto": "Gana GTA 6.", "gana": "gta6", "gta5": "a", "gta6": "b"}]
videoteca.anunciar_puntos(_esc)
comprobar(len(_esc) == 4 and _esc[3]["texto"].startswith("GTA seis gana dos a cero.") and _esc[3]["gta5"] == "a",
          "si acaba en la última ronda, se añade el veredicto")
comprobar(videoteca.titulo_sin_tema("GTA 5 vs GTA 6 🚗💨 #shorts") and videoteca.titulo_sin_tema("GTA V contra GTA VI")
          and not videoteca.titulo_sin_tema("GTA 5 vs GTA 6: ¿buceo real? #shorts"), "un título que no dice qué se compara no vale")


def _guion_v(titulo, rondas=3):
    esc = [{"texto": "¿Qué coche corre más?", "gta5": "x", "gta6": "x", "rotulo": ""}]
    for n in range(rondas):
        esc += [{"texto": "Ojo a los coches.", "rotulo": f"RONDA {n + 1}: COCHES"},
                {"texto": f"Gana GTA {5 + n % 2}.", "rotulo": f"RONDA {n + 1}: COCHES", "gana": f"gta{5 + n % 2}"}]
    return {"titulo": titulo, "texto_pantalla": "CARRERA DE COCHES", "narracion": "x", "escenas": esc + [{"texto": "¿Y tú?"}]}


from bots.comun import ia as _ia0  # noqa: E402
_antes, _cola = _ia0.preguntar, []


def _de_cola(*a, **k):
    x = _cola.pop(0)
    if isinstance(x, Exception):
        raise x
    return x


_ia0.preguntar = _de_cola
_v = {"clave": "versus", "tipo": "versus", "nombre": "x"}
_cola[:] = [_guion_v("GTA 5 vs GTA 6 🚗 #shorts"), _guion_v("GTA 5 vs GTA 6: coches", 2), {"escenas": []}]
_g = videoteca.guionizar(_v, muchas)
comprobar(sum(1 for e in _g["escenas"] if e.get("gana")) == 3 and _g["titulo"] == "GTA 5 vs GTA 6: carrera de coches 🚗 #shorts",
          f"si ningún intento sale perfecto se queda el mejor, no el último, y el título dice el tema ({_g['titulo']})")
_cola[:] = [_guion_v("GTA 5 vs GTA 6 🚗 #shorts"), gemini.SinIA("sin cupo")]
comprobar(len(videoteca.guionizar(_v, muchas)["escenas"]) == 8, "si la IA se calla a medias, vale el guion que ya había")
_ia0.preguntar = _antes
from bots.juzgado import publico as _pub  # noqa: E402
_f = _pub.en_palabras({"personas": 100, "paran": 100, "pasan_3s": 60, "mitad": 50, "final": 40, "comparten": 20})
comprobar("paran" not in _f and "100 % es perfecto" in _f, "a los jueces se les dice claro que quedarse el 100 % es bueno")
from bots.central import montador as _mont  # noqa: E402
_g = _mont._gancho("3 vehículos no convencionales junto al mar", lineas_max=2).split("\n")
comprobar(len(_g) == 2 and _g[-1].split()[-1] not in ("JUNTO", "AL", "DE") and _mont.recortar("RONDA 3: LOS COCHES DE LA POLICÍA", 28)
          == "RONDA 3: LOS COCHES", f"el texto en pantalla se corta por palabras enteras y sin nada colgando ({_g})")
import subtitulos as _subs  # noqa: E402
_ws = [{"t": t, "i": n * 0.3, "f": n * 0.3 + 0.25} for n, t in
       enumerate("GTA seis sigue facturando uno en Estados Unidos el primer mes".split())]
_grupos = [" ".join(w["t"] for w in g) for g in _subs.frases(_ws, 3)]
comprobar(not any(g.split()[-1].lower() in _subs.ENLACES for g in _grupos) and sum(len(g.split()) for g in _grupos) == len(_ws),
          f"ningún subtítulo acaba colgando en «en» o «el» ({_grupos})")

# 7. La toma sucia que ve el juez (interfaz de otra app, webcam) no vuelve al siguiente vídeo (16 dic)
gta = privado.canal("gta")
antes = {t["id"] for t in videoteca.disponibles(gta)}
d = os.path.join(TMP, "pegas")
os.makedirs(d, exist_ok=True)
json.dump({"fotogramas": [{"archivo": f"f{n}.jpg", "segundo": s} for n, s in
                          enumerate([0.3, 1.2, 2.5, 6.0, 11.0, 16.0, 19.8], 1)]}, open(os.path.join(d, "datos.json"), "w"))
videoteca.guardar_linea([(0.9, ["V-1"]), (2.0, ["V-2"]), (4.0, ["V-3"]), (6.0, ["V-4"]), (7.0, ["V-1"])],
                        os.path.join(d, "v.mp4.linea.json"))
fallos = ["Presencia de elementos de interfaz (botón 'X') en el fotograma 5", "pantalla negra",
          "Se ve la cara/webcam del creador en los fotogramas 3 y 4"]
comprobar(videoteca.pegas_de_toma(fallos, json.load(open(os.path.join(d, "datos.json")))["fotogramas"],
                                  json.load(open(os.path.join(d, "v.mp4.linea.json")))) == {"V-4": 1.0, "V-2": 1.0, "V-3": 1.0},
          "cada pega apunta a la toma que se ve en ese fotograma (la pantalla negra no es de una toma)")
for _ in range(2):
    videoteca.apuntar_pegas(fallos, os.path.join(d, "datos.json"), os.path.join(d, "v.mp4.linea.json"), paso=lambda *x: None)
ahora_hay = {t["id"] for t in videoteca.disponibles(gta)}
comprobar(not {"V-2", "V-3", "V-4"} & ahora_hay and "V-1" in ahora_hay if videoteca._basta(
    gta, [t for t in videoteca.tomas() if t["juego"] == "gta6" and t["id"] not in ("V-2", "V-3", "V-4")])
    else ahora_hay == antes,
          f"con 2 pegas se aparta del catálogo ({sorted(antes - ahora_hay)})")
sin_numero = videoteca.pegas_de_toma(["Elementos de la interfaz de la plataforma de origen (iconos laterales)"], [],
                                     [{"desde": 0, "hasta": 2, "tomas": ["V-1", "V-5"]}])
comprobar(sin_numero == {"V-1": 1 / 3, "V-5": 1 / 3}, "si el juez no dice el fotograma, un poco a cada toma del vídeo")
comprobar(videoteca.pegas_de_toma(["webcam en el clip de GTA 5, fotograma 1"], [{"segundo": 0.3}],
                                  [{"desde": 0, "hasta": 1, "tomas": ["V-5", "V-1"]}]) == {"V-5": 1.0},
          "en el versus, si dice de qué juego es, solo la de ese juego")
comprobar(videoteca.negras_de_toma([{"desde": 3.2, "hasta": 4.5}, {"desde": 9, "hasta": 9.3}],
                                   json.load(open(os.path.join(d, "v.mp4.linea.json")))) == {"V-3"},
          "la pantalla negra larga apunta a la toma que se veía (un fundido corto no)")
comprobar(videoteca.pegas_de_toma(["Marca de agua de otro creador (Weazel) en el fotograma 1"], [{"segundo": 0.3}],
                                  [{"desde": 0, "hasta": 1, "tomas": ["V-1"]}]) == {},
          "la tele del juego (Weazel) no ensucia la toma")
comprobar(videoteca.pegas_de_toma(["Aparece la cara de una persona real en el fotograma 1"], [{"segundo": 0.3}],
                                  [{"desde": 0, "hasta": 1, "tomas": ["V-1"]}]) == {}
          and videoteca.pegas_de_toma(["La cara del creador en un recuadro de webcam, fotograma 1"], [{"segundo": 0.3}],
                                      [{"desde": 0, "hasta": 1, "tomas": ["V-1"]}]) == {"V-1": 1.0},
          "un personaje de GTA 6 no ensucia la toma; la webcam de un creador sí")
_gris = os.path.join(TMP, "gris.mp4")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30", "-t", "4", "-vf",
                "fade=t=in:st=0:d=0.8:color=0x26242e", "-c:v", "libx264", "-preset", "ultrafast", "-an", _gris], check=True)
_lisos = videoteca.tramos_lisos(_gris)
comprobar(len(_lisos) == 1 and _lisos[0][0] == 0 and 0.1 <= _lisos[0][1] < 0.8 and not videoteca.tramos_lisos(videos[0]),
          f"ve el fundido desde gris del principio de una toma y nada en un vídeo normal ({_lisos})")
import random as _azar  # noqa: E402
comprobar(all(videoteca.elegir_inicio(2.0, 1.9, _lisos, [], _azar.Random(k)) > _lisos[0][1] for k in range(20)),
          "ningún plano empieza en el trozo gris")
from bots.comun import ia as _ia  # noqa: E402
comprobar("WEAZEL" in _ia._actualidad("título: GTA 5 vs GTA 6") and "WEAZEL" not in _ia._actualidad("un vídeo de mapas"),
          "a los jueces de GTA se les cuenta que Weazel es del juego")
previo = videoteca.vetadas()["V-3"]["puntos"]
videoteca._perdonar(["V-3"])
comprobar(videoteca.vetadas()["V-3"]["puntos"] == previo - 1, "un vídeo aprobado con esa toma le quita un punto")

shutil.rmtree(TMP, ignore_errors=True)
print("Simulacro de la videoteca: todo bien")
