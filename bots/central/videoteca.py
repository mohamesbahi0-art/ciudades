"""La Videoteca de juego: las tomas de GTA 5 y GTA 6 (licencia libre, CC BY) que el dueño ha grabado, ya limpias por el
Portero de clips y guardadas en la estantería «videoteca» del repositorio privado. Con ellas, los canales de GTA hacen
vídeos donde lo que se ve es justo lo que dice la voz, en vez de dibujos que se mueven (el dueño, 23 nov: «con vídeos que
representen lo que queramos decir es mucho mejor»).

- El Archivero de clips (al empezar cada ronda de la fábrica) pasa cada clip grabado por el Portero; si vale, guarda la
  versión limpia en la videoteca, con su juego, sus etiquetas y lo que se ve, y borra su rama temporal. Cada toma se
  reutiliza en muchos vídeos (cada vez un trozo distinto), así que con pocas grabaciones hay para mucho.
- En el turno de un canal de GTA (gta, curios o versus), si hay tomas suficientes, el Escritor escribe a partir de ellas:
  cada escena dice qué toma enseña y solo cuenta lo que se ve (y lo que digan las fuentes).
- El Montador corta cada toma en planos de 2-3 s (siempre algo nuevo en pantalla). En GTA 5 contra GTA 6, pantalla
  partida: GTA 5 arriba y GTA 6 abajo, a la vez, por rondas, con rótulo y ganador de cada ronda.
- Del creador de cada toma solo va su nombre y el enlace en la descripción.
Si no hay tomas suficientes, el canal sigue como siempre.
"""
import json
import math
import os
import random
import re
import shutil
import statistics
import subprocess
import tempfile
import unicodedata

from bots.central import clips
from bots.comun import almacen, gemini, ia, privado

ESTANTERIA = clips.VIDEOTECA
INDICE = os.path.join("estado", "clips", "videoteca.json")
ETIQUETAS = ["ciudad", "coches", "conducir", "policía", "persecución", "agua", "playa", "explosiones", "armas",
             "personajes", "animales", "clima", "noche", "gráficos", "físicas", "interiores", "aviones", "motos",
             "barcos", "detalle", "humor", "mapa", "tiendas", "naturaleza"]
JUEGOS = {"gta5": "GTA 5", "gta6": "GTA 6"}
MIN_TOMAS = 6            # tomas para hacer con clips un vídeo de un canal de un solo juego...
MIN_FUENTES = 2          # ...sacadas de al menos 2 vídeos distintos (si no, todos los vídeos enseñarían lo mismo)
MIN_PAREJAS = 2          # cosas con toma de GTA 5 y de GTA 6 para hacer un versus
# El Cerebro: primer cambio antes del segundo 2 y un plano nuevo cada 1,5-2 s. 14 dic: el primero, antes del segundo 1 (los
# jueces pedían «el primer corte antes del 0,8-1» en casi todos los juicios de gta, curios y versus: la fuga del segundo 2).
PRIMER_CORTE, PLANO_MAX = 0.9, 2.0
VERSUS = {"seg_min": 25, "seg_max": 30, "pal_min": 55, "pal_max": 80, "esc_min": 7, "esc_max": 9}   # 3 rondas de ~8 s
PALABRAS_ESCENA = {True: 10, False: 14}  # voz por escena como mucho (versus / un solo juego)
COLORES = {"gta5": "0xE8412F", "gta6": "0x2F7BE8"}

GUION = """Eres el Escritor del canal de YouTube Shorts «{nombre}» ({tema}). Esta vez el vídeo NO lleva dibujos: se monta
con tomas de juego de verdad de la videoteca (abajo). Lo que se ve tiene que ser justo lo que dice la voz: elige para cada
escena la toma que enseña lo que cuentas, y no digas nada que no se vea en ella o que no esté en las fuentes.
Vídeo vertical de {seg_min} a {seg_max} segundos, en {idioma}.
{formato}
Reglas que enganchan:
- Los 2 primeros segundos son el gancho: una frase que abre una pregunta o empieza en mitad de la acción (nada de saludos).
- Frases cortas, una idea por frase. Algo nuevo cada 2 segundos (el Montador cambia de plano así). Como mucho
  {pal_escena} palabras de voz por escena.
- De un juego que todavía no ha salido (GTA 6) solo vale lo que SE VE en la toma o lo que traen las fuentes, y dicho así
  («en esta toma se ve…», «en el tráiler se ve…»). Nada de mecánicas, sistemas, secretos ni fechas sin confirmar contados
  como hechos; si no se ve ni está en las fuentes, no lo digas.
- No prometas nada que el vídeo no enseñe o no diga después, y no dejes la última frase a medias.
- El final remata con una pregunta que invite a comentar y, si puede ser, enlaza con la primera frase.
- Escribe los números como se dicen. Entre {pal_min} y {pal_max} palabras en total.
- No nombres a los creadores de las tomas: su crédito va en la descripción.
- Sin miedo, pero con tres límites: verdad sobre gente real, nada de odio contra grupos y nada que rompa las normas de YouTube.
Lo que ha aprendido este canal (lo del dueño manda):
{lecciones}
Títulos ya hechos (imita el estilo, NO repitas sus temas):
{titulos}
{fuentes}
TOMAS DISPONIBLES (usa solo estas, por su código):
{catalogo}
{idea}
Devuelve SOLO un JSON:
{{"idea": "una línea", "titulo": "título de 70 caracteres como mucho, con gancho, 1 o 2 emojis y acabado en #shorts",
  "texto_pantalla": "{pantalla}", "narracion": "todo lo que dice la voz, entero (la suma de los textos de las escenas)",
  "escenas": [{escena}],
  "descripcion": "una o dos frases", "hashtags": ["#3 a 5 hashtags del tema"]{fuentes_usadas}}}
Entre {esc_min} y {esc_max} escenas, en orden, que juntas cubran toda la narración."""

FORMATO_UNO = """- Cada escena enseña UNA toma. Varía: no pongas la misma toma en dos escenas seguidas.
- La toma de la PRIMERA escena tiene que enseñar ya la cosa de la que habla el título (nada de planos de ambiente antes),
  y «texto_pantalla» la nombra con 3 a 5 palabras («EL PERRO EN MOTO»). Si ninguna toma enseña eso, cambia de tema.
- «rotulo» (si quieres): de 1 a 3 palabras grandes que refuerzan lo que se dice («¡MIRA EL AGUA!»)."""
ESCENA_UNO = '{"texto": "las frases exactas que dice la voz en esta escena (sin notas: nada de «toma 1» ni «aquí se ve»)", "toma": "código", "rotulo": "opcional"}'

FORMATO_VERSUS = """- Es un GTA 5 contra GTA 6 en pantalla partida: arriba GTA 5 y abajo GTA 6, a la vez. El Montador pone solo
  la etiqueta de cada juego, el rótulo «GANA GTA 5/6» al acabar cada ronda, el MARCADOR (1-0, 1-1, 2-1) y el veredicto
  final escrito: tú solo marca bien «gana» y di lo mismo con la voz.
- «texto_pantalla»: 3 o 4 palabras que nombran la cosa exacta que se compara («FÍSICAS DE COCHES»). La primera palabra de
  la voz es ese tema, no «En GTA cinco».
- Escena 1: el gancho (sin «gana»), con una pareja de tomas que ya enseña lo que se compara.
- Después, 3 RONDAS de 2 escenas cada una. Cada ronda compara UN detalle concreto que tengan los dos juegos ({parejas}),
  con una toma de GTA 5 y otra de GTA 6 de ese mismo detalle, y que a simple vista se vean distintas. La primera escena
  de la ronda presenta lo que se compara hablándole al espectador («Ojo al agua: en GTA seis hasta salpica»), NUNCA como
  una nota de montaje («se ve la ciudad de GTA 5», «conducción rápida en este coche»): la voz lo lee todo en voz alta.
  La segunda dice quién gana y lleva «gana»: "gta5", "gta6" o "empate". Solo la escena que cierra la ronda lleva «gana».
- Sé justo: no puede ganar siempre el mismo si las tomas no lo enseñan. Si GTA 5 gana en algo concreto, dilo (eso trae
  comentarios).
- Cada ronda enseña tomas DISTINTAS de las otras rondas, en los dos juegos: una toma repetida en dos rondas aburre.
- «rotulo»: el nombre de la ronda, de 1 a 3 palabras («RONDA 1: AGUA»), igual en las dos escenas de la ronda.
- Última escena (sin «gana»): el veredicto con el marcador que sale de tus rondas («GTA seis gana dos a uno») y una
  pregunta corta para comentar sobre el que pierde («¿Qué ronda le darías a GTA cinco?»).
- El título dice QUÉ se compara («GTA 5 vs GTA 6: ¿quién atraca mejor?»), nunca «GTA 5 vs GTA 6» a secas."""
ESCENA_VERSUS = ('{"texto": "las frases exactas que dice la voz en esta escena (10 palabras como mucho; sin notas: nada '
                 'de «toma 1» ni «se ve…»)", '
                 '"gta5": "código de una toma de GTA 5", "gta6": "código de una toma de GTA 6", '
                 '"rotulo": "RONDA 1: AGUA", "gana": "gta6 (solo en la escena que cierra la ronda)"}')


# ---------- el índice de la videoteca ----------

def tomas():
    return [t for t in (privado.leer(INDICE, {}) or {}).get("tomas") or [] if isinstance(t, dict) and t.get("id")]


def _guardar(lista):
    privado.guardar_estado("clips/videoteca.json", {"tomas": lista})


def juego_de(m):
    """GTA 5 o GTA 6, por lo que dijo el Buscador o por el título del vídeo de donde sale."""
    j = str(m.get("juego") or "").lower().replace(" ", "")
    if j in JUEGOS:
        return j
    t = f"{m.get('titulo_original', '')} {m.get('que_pasa', '')}".upper()
    if re.search(r"GTA\s*(5|V)\b|GTAV\b", t) and not re.search(r"GTA\s*(6|VI)\b", t):
        return "gta5"
    return "gta6"


def _normal(texto):
    texto = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def etiquetas_de(m):
    puestas = [e for e in (m.get("etiquetas") or []) if isinstance(e, str)]
    texto = _normal(f"{m.get('que_pasa', '')} {m.get('que_se_ve', '')} {' '.join(puestas)}")
    return sorted({e for e in ETIQUETAS if _normal(e) in texto} | {e for e in puestas if e in ETIQUETAS}) or ["ciudad"]


def disponibles(canal):
    juegos = canal.get("videoteca_juegos") or (["gta5", "gta6"] if canal.get("tipo") == "versus" else ["gta6"])
    fuera = perdidas()                                  # las que ya se sabe que no están en la estantería
    lista = [t for t in tomas() if t.get("juego") in juegos and t.get("id") not in fuera]
    # las que los jueces han pillado sucias (interfaz de otra app, webcam, marca de agua) se apartan, salvo que sin
    # ellas el canal se quedara sin tomas bastantes para hacer vídeos
    malas = {i for i, x in vetadas().items() if float(x.get("puntos") or 0) >= VETO_TOPE}
    a_mano, fuentes = apartadas()
    malas |= {t["id"] for t in lista if t["id"] in a_mano or t.get("fuente") in fuentes}
    limpias = [t for t in lista if t.get("id") not in malas]
    return limpias if malas and _basta(canal, limpias) else lista


def parejas(lista):
    """Las cosas (etiquetas) que tienen toma de GTA 5 y de GTA 6: con ellas se hace una ronda de versus."""
    por = {}
    for t in lista:
        for e in t.get("etiquetas") or []:
            por.setdefault(e, set()).add(t.get("juego"))
    return sorted(e for e, juegos in por.items() if {"gta5", "gta6"} <= juegos)


def suficientes(canal):
    if not canal.get("videoteca"):
        return False
    return _basta(canal, disponibles(canal))


def _basta(canal, lista):
    if canal.get("tipo") == "versus":
        return len(parejas(lista)) >= MIN_PAREJAS
    fuentes = {t.get("fuente") or t.get("enlace") or t.get("creador") for t in lista}
    return len(lista) >= MIN_TOMAS and len(fuentes) >= MIN_FUENTES


def _raices(texto):
    """Las palabras de un texto recortadas a 5 letras («coche» y «coches» cuentan igual)."""
    return {w[:5] for w in re.findall(r"\w+", _normal(texto)) if len(w) > 2} - _VACIAS


_VACIAS = {"gta", "short", "cinco", "seis", "contr", "como", "que", "para", "por", "una", "uno", "los", "las", "del",
           "con", "cual", "mejo", "mejor", "peor", "mas", "esta", "este", "esto", "toma", "juego", "jugad", "sin",
           "tus", "tu", "muest", "vide", "video", "ronda", "gana", "igual", "donde", "cuand", "verda"}


def _de_tema(t, tema):
    return len(tema & _raices(" ".join(t.get("etiquetas") or []) + " " + (t.get("que_se_ve") or "") + " "
                              + (t.get("que_pasa") or "")))


def catalogo(lista, maximo=30, tema=""):
    """Las tomas que ve el Escritor. Primero las que pegan con el tema del vídeo y, entre ellas, las menos usadas.
    Si hay tomas de los dos juegos (el versus), la mitad de cada uno: antes salían 29 de GTA 5 y 1 de GTA 6 (un barco),
    y todos los versus enseñaban barcos y aviones aunque hablaran de coches (12 dic)."""
    raices = _raices(tema)
    sospecha = {i: float(x.get("puntos") or 0) for i, x in vetadas().items()}

    def orden(t):            # las que un juez ya vio sucias, detrás de las limpias que pegan igual
        return (-_de_tema(t, raices), sospecha.get(t.get("id"), 0) > 0, int(t.get("usos") or 0),
                -float(t.get("calidad") or 0))
    juegos = sorted({t.get("juego") for t in lista})
    if len(juegos) > 1:
        cupo = max(1, maximo // len(juegos))
        elegidas = [t for j in juegos for t in sorted((x for x in lista if x.get("juego") == j), key=orden)[:cupo]]
    else:
        elegidas = sorted(lista, key=orden)[:maximo]
    orden_final = sorted(elegidas, key=lambda t: (str(t.get("juego")), orden(t)))
    return "\n".join(f"- {t['id']} [{JUEGOS.get(t.get('juego'), t.get('juego'))}] ({round(float(t.get('segundos') or 0))} s)"
                     f" {', '.join(t.get('etiquetas') or [])}: {t.get('que_se_ve') or t.get('que_pasa') or ''}"[:300]
                     for t in orden_final)


def creditos(ids):
    """Una línea por vídeo de origen: «🎬 Clip: creador · enlace · licencia» (CC BY o dominio público)."""
    por_id = {t["id"]: t for t in tomas()}
    lineas, vistos = [], set()
    for i in ids:
        t = por_id.get(i)
        if not t:
            continue
        enlace = re.sub(r"[?&]t=\d+s?$", "", str(t.get("enlace") or ""))
        if (t.get("creador"), enlace) in vistos:
            continue
        vistos.add((t.get("creador"), enlace))
        lineas.append(f"🎬 Clip: {t.get('creador', '?')} · {enlace} · {clips.texto_licencia(t.get('licencia'))}")
    return lineas


def apuntar_usos(ids, aprobado=True):
    """Un uso más para cada toma. Solo si un juez de primera ha aprobado el vídeo se le quitan pegas: hasta el 1 ene
    también las perdonaba un vídeo que solo esperaba juez, y la marca de agua que vio Gemini volvía 12 horas después."""
    ahora, lista = privado.ahora(), tomas()
    for t in lista:
        if t["id"] in ids:
            t["usos"] = int(t.get("usos") or 0) + 1
            t["ultimo_uso"] = ahora
    _guardar(lista)
    if aprobado:
        _perdonar(ids)


# ---------- el Archivero de clips ----------

def limpiar(clip, rev, salida):
    """La toma limpia: sin bandas negras ni lo que no es juego, como mucho 1920 de ancho y 60 s, y con el sonido del juego
    solo si el Portero lo ha dado por bueno."""
    args = ["ffmpeg", "-y", "-loglevel", "error", "-i", clip, "-t", "60", "-vf",
            f"{clips._previo(rev)}scale='min(1920,iw)':-2,fps=30,format=yuv420p", "-c:v", "libx264", "-preset",
            "veryfast", "-crf", "20"]
    args += ["-c:a", "aac", "-b:a", "128k"] if rev.get("sonido") and clips._tiene_audio(clip) else ["-an"]
    subprocess.run(args + ["-movflags", "+faststart", salida], check=True)
    return salida


def archivar(paso=print, maximo=6):
    """Cada clip grabado que todavía no está en la videoteca pasa por el Portero; si vale, se guarda limpio y se borra su
    rama temporal. Devuelve cuántos se han guardado."""
    pendientes = [m for m in clips.momentos()
                  if m.get("estado") == "grabado" and m.get("archivo") and not m.get("en_videoteca")]
    if not pendientes:
        return 0
    lista, hechos = tomas(), 0
    cuaderno = privado.cuaderno("portero_clips")
    for m in sorted(pendientes, key=lambda x: -clips._nota(x))[:maximo]:
        tmp = tempfile.mkdtemp(prefix="archivero-")
        try:
            ruta = clips.bajar(m, os.path.join(tmp, "clip"))
            rev = clips.revisar(ruta, os.path.join(tmp, "portero"), m)
            cuaderno.apuntar("revision", {"clip": m["codigo"], "vale": rev["vale"], "recorte": bool(rev["recorte"]),
                                          "bandas": bool(rev["bandas"]), "sonido": rev["sonido"],
                                          "problemas": rev["problemas"]})
            if not rev["vale"]:
                motivo = "sale algo del creador y no se puede quitar: " + (", ".join(rev["problemas"]) or "sin detalle")
                clips.descartar(m, motivo[:300])
                paso(f"archivero: {m['codigo']} descartado (sale algo del creador)")
                continue
            nombre = f"{m['codigo']}.mp4"
            limpio = limpiar(ruta, rev, os.path.join(tmp, nombre))
            almacen.guardar(ESTANTERIA, limpio, nombre)
            toma = {"id": m["codigo"], "archivo": nombre, "juego": juego_de(m),
                    "etiquetas": etiquetas_de(dict(m, que_se_ve=rev["que_se_ve"])),
                    "que_se_ve": rev["que_se_ve"] or m.get("que_pasa", ""), "segundos": round(clips._segundos(limpio), 1),
                    "sonido": bool(rev["sonido"]), "creador": m.get("creador"), "enlace": m.get("enlace"),
                    "licencia": m.get("licencia", "CC BY"), "calidad": clips._nota(m), "para": m.get("para"),
                    "entrada": privado.ahora(), "usos": 0, "marcas": "revisada"}
            lista = [t for t in lista if t.get("id") != m["codigo"]] + [toma]
            _guardar(lista)
            es_toma = m.get("tipo") == "toma" or m.get("para") in ("videoteca", "versus")
            clips.marcar(m["codigo"], en_videoteca=True, que_se_ve=toma["que_se_ve"],
                         estado="en_videoteca" if es_toma else None)
            clips.soltar_rama(m)
            hechos += 1
            paso(f"archivero: {m['codigo']} guardado en la videoteca ({JUEGOS[toma['juego']]}: "
                 f"{', '.join(toma['etiquetas'])})")
        except gemini.SinIA:
            paso("archivero: la IA no contesta; los clips grabados esperan a la siguiente ronda")
            break
        except Exception as e:                   # ese clip se queda como estaba y se prueba en la siguiente ronda
            paso(f"archivero: {m['codigo']} no se ha podido guardar ({type(e).__name__})")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    cuaderno.guardar()
    return hechos


# Creadores con un logo y rótulos fijos que el detector no siempre ve: se quita siempre esa franja (lo que se queda).
# Video Pump: logo «VP / VIDEOPUMP» arriba a la derecha y el título del capítulo arriba a la izquierda (26 nov: los
# jueces lo daban como fallo grave en 12 de 40 juicios). Abajo, el minimapa y los subtítulos en inglés (13 dic: salían en
# 1 de cada 3 juicios de gta, curios y versus): se queda la franja del medio.
LOGOS_FIJOS = {"Video Pump": {"x": 0.0, "y": 0.19, "ancho": 1.0, "alto": 0.61}}
FIJO_HECHO = "fijo2"     # «fijo» (hasta el 13 dic) no llegó a guardarse recortado: esas tomas se repasan otra vez


def _alto_por_ancho(ruta):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", ruta], capture_output=True, text=True)
    try:
        ancho, alto = (int(x) for x in r.stdout.strip().split(",")[:2])
        return alto / ancho
    except (ValueError, ZeroDivisionError):
        return 1.0


def repasar_marcas(paso=print, maximo=12):
    """Las tomas guardadas antes del detector de logos: se bajan, se les quita lo que esté quieto en una esquina (logo o
    marca de agua del autor) y se vuelven a guardar. Solo las que no lo tienen hecho; sin IA. Las de un creador con logo
    fijo (LOGOS_FIJOS) se recortan siempre por su franja. Como mucho `maximo` por pasada, para no frenar la ronda."""
    lista, hechas, vistas = tomas(), 0, 0
    for t in lista:
        fijo = LOGOS_FIJOS.get(t.get("creador"))
        if t.get("marcas") and not (fijo and t.get("marcas") != FIJO_HECHO):
            continue
        if vistas >= maximo:
            break
        vistas += 1
        tmp = tempfile.mkdtemp(prefix="repaso-")
        try:
            ruta = almacen.bajar(ESTANTERIA, t["archivo"], tmp)
            if fijo:
                if _alto_por_ancho(ruta) > fijo["alto"] * 0.5625 + 0.05:      # sin recortar todavía (16:9 entero)
                    limpio = limpiar(ruta, {"recorte": fijo, "sonido": t.get("sonido")}, os.path.join(tmp, "limpio.mp4"))
                    almacen.guardar(ESTANTERIA, limpio, t["archivo"])
                t["marcas"] = FIJO_HECHO
                hechas += 1
                paso(f"videoteca: {t['id']} sin el logo ni los rótulos del autor")
                continue
            quieto = clips._recorte_valido(clips.marcas(ruta))
            if quieto:
                limpio = limpiar(ruta, {"recorte": quieto, "sonido": t.get("sonido")}, os.path.join(tmp, "limpio.mp4"))
                almacen.guardar(ESTANTERIA, limpio, t["archivo"])
                t["marcas"] = "quitadas"
                hechas += 1
                paso(f"videoteca: {t['id']} sin el logo del autor")
            else:
                t["marcas"] = "revisada"
        except Exception as e:                # se vuelve a probar en la próxima pasada
            paso(f"videoteca: no he podido repasar {t['id']} ({type(e).__name__})")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    _guardar(lista)
    return hechas


# ---------- el guion con tomas ----------

def _parecida(lista, juego, texto, evitar=()):
    """La toma que mejor pega con un texto (por sus etiquetas y lo que se ve), mejor si no se acaba de usar."""
    raices = _raices(texto)
    candidatas = [t for t in lista if not juego or t.get("juego") == juego] or lista

    def puntos(t):
        return (t["id"] not in evitar, _de_tema(t, raices), -int(t.get("usos") or 0))
    return max(candidatas, key=puntos)


def _palabras(texto):
    return re.findall(r"\w+", str(texto or ""))


def marcador(escenas):
    """El marcador (GTA 5, GTA 6) después de cada escena (sube cuando una ronda termina con ganador)."""
    cuenta, pasos = [0, 0], []
    for e in escenas:
        if e.get("gana") in ("gta5", "gta6"):
            cuenta[0 if e["gana"] == "gta5" else 1] += 1
        pasos.append(tuple(cuenta))
    return pasos


def veredicto(escenas):
    """El rótulo del final: «GTA 6 GANA 2-1» o «EMPATE 1-1» (None si el guion no trae rondas con ganador)."""
    if not any(e.get("gana") for e in escenas):
        return None
    a, b = marcador(escenas)[-1]
    return f"EMPATE {a}-{b}" if a == b else f"{JUEGOS['gta5' if a > b else 'gta6']} GANA {max(a, b)}-{min(a, b)}"


# ---------- que la voz diga el mismo ganador que el marcador ----------
# 19-20 dic: 3 de cada 10 versus suspendían porque la voz y el rótulo no casaban («la narración afirma que gana GTA 6,
# pero el marcador y el texto final dan la victoria a GTA 5»; «menciona un empate y un 2-1 casi a la vez»). El marcador
# y el veredicto escrito los saca el Montador de «gana»; la voz la escribe la IA. Ahora manda lo que dice la voz en cada
# ronda (si nombra un solo ganador, «gana» se pone igual) y la frase del veredicto final se rehace con el marcador.
_NUMEROS = {"cero": "0", "uno": "1", "una": "1", "dos": "2", "tres": "3", "cinco": "5", "seis": "6"}
_NOMBRE_VOZ = {"gta5": "GTA cinco", "gta6": "GTA seis"}
_CIFRA_VOZ = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez"]
_GANA_DESPUES = re.compile(r"\bgta\s*([56])\s*(?:te\s+)?(?:gana|se\s+(?:la\s+|lo\s+)?lleva|vence|arrasa|domina|triunfa)\b")
_GANA_ANTES = re.compile(r"\b(?:gana|ganador(?:a)?:?|punto\s+para|victoria\s+(?:para|de)|se\s+la\s+lleva|vence)\s+"
                         r"(?:el\s+|la\s+)?gta\s*([56])\b")
_RESULTADO = re.compile(r"(?<!\bde )\b([0-3])\s*(?:a|-)\s*([0-3])\b")


def _frases(texto):
    return [f.strip() for f in re.findall(r"[^.!?¡¿]*[.!?]+|[¿¡][^?!]*[?!]+|[^.!?¡¿]+$", str(texto or "")) if f.strip()]


def _cifras(texto):
    t = _normal(texto)
    t = re.sub(r"\bgta\s*vi\b", "gta 6", re.sub(r"\bgta\s*v\b", "gta 5", t))
    return re.sub(r"\b(" + "|".join(_NUMEROS) + r")\b", lambda m: _NUMEROS[m.group(1)], t)


def ganador_dicho(texto):
    """Quién dice la voz que gana («gta5», «gta6» o «empate»), sin contar las preguntas; None si no lo dice claro."""
    dichos = set()
    for frase in _frases(texto):
        if "?" in frase:
            continue
        t = _cifras(frase)
        if re.search(r"\bempat", t):
            dichos.add("empate")
        dichos |= {f"gta{m}" for m in _GANA_DESPUES.findall(t) + _GANA_ANTES.findall(t)}
    return dichos.pop() if len(dichos) == 1 else None


def _resultado_dicho(texto):
    for frase in _frases(texto):
        if "?" not in frase and (m := _RESULTADO.search(_cifras(frase))):
            return tuple(sorted((int(m.group(1)), int(m.group(2))), reverse=True))
    return None


# 21 dic: seguía saliendo «la voz dice dos a cero y el marcador 1-2»: el resultado lo decía la voz a mitad de vídeo
# («GTA 6 se pone dos a cero»), en una escena que no es la final. Ahora cualquier resultado que diga la voz se cambia
# por el del marcador en ese momento.
_RESULTADO_VOZ = re.compile(r"(?<!\bde )\b(cero|uno|una|dos|tres|[0-3])(\s*(?:a|-)\s*)(cero|uno|una|dos|tres|[0-3])\b", re.I)


def _cuadrar_cifras(texto, cuenta):
    """La voz con el resultado (si lo dice, fuera de las preguntas) igual que el marcador `cuenta` = (GTA 5, GTA 6)."""
    alto, bajo = max(cuenta), min(cuenta)
    partes = []
    for frase in _frases(texto):
        if "?" not in frase:
            frase = _RESULTADO_VOZ.sub(lambda m: (f"{_CIFRA_VOZ[alto]} a {_CIFRA_VOZ[bajo]}" if not m.group(1).isdigit()
                                                  else f"{alto}-{bajo}"), frase)
        partes.append(frase)
    return " ".join(partes)


def _ronda(e):
    """El número de la ronda de una escena («RONDA 2: COCHES» → «2»); None si no es de una ronda."""
    m = re.match(r"\s*ronda\s*(\d)", _cifras(e.get("rotulo")))
    return m.group(1) if m else None


# 22 dic: el veredicto iba en la penúltima escena («GTA seis gana dos a uno», con 2-1 para GTA 5) y en la última solo la
# pregunta: se miraba solo la última y, en las demás, solo las cifras, no quién gana.
def cuadrar_veredicto(escenas):
    """Pone «gana» igual que dice la voz en cada ronda y rehace la frase del veredicto final si no casa con el marcador.
    Devuelve lo que ha cambiado (para el registro)."""
    cambios = []
    for n, e in enumerate(escenas):
        if e.get("gana") and (dicho := ganador_dicho(e["texto"])) and dicho != e["gana"]:
            cambios.append(f"ronda de la escena {n + 1}: «gana» {e['gana']} → {dicho} (lo dice la voz)")
            e["gana"] = dicho
    for n, e in enumerate(escenas):        # «¡Gana GTA seis!» en una escena suelta de la ronda, sin «gana»
        ronda, dicho = _ronda(e), ganador_dicho(e["texto"])
        if not ronda or e.get("gana") or not dicho or _resultado_dicho(e["texto"]):
            continue
        con_gana = [x for x in escenas if _ronda(x) == ronda and x.get("gana")]
        if any(ganador_dicho(x["texto"]) for x in con_gana) or any(x["gana"] == dicho for x in con_gana):
            continue
        cambios.append(f"ronda de la escena {n + 1}: gana {dicho} (lo dice la voz en una escena suelta)")
        (con_gana[-1] if con_gana else e)["gana"] = dicho
    # 28 dic: «gana» repetido en dos escenas de la misma ronda sumaba dos puntos (marcador de 4 con 3 rondas, y el turno
    # se caía al decirlo). Cada ronda da un punto: se queda la escena donde la voz lo dice o, si no, la última.
    for ronda in sorted({_ronda(e) for e in escenas if _ronda(e) and e.get("gana")}):
        con_gana = [e for e in escenas if _ronda(e) == ronda and e.get("gana")]
        if len(con_gana) > 1:
            buena = next((e for e in reversed(con_gana) if ganador_dicho(e["texto"]) == e["gana"]), con_gana[-1])
            for e in con_gana:
                if e is not buena:
                    e.pop("gana")
            cambios.append(f"ronda {ronda}: contaba {len(con_gana)} veces y ahora una ({buena['gana']})")
    if any(e.get("gana") for e in escenas):
        for n, (e, cuenta) in enumerate(zip(escenas[:-1], marcador(escenas))):
            if (cifra := _resultado_dicho(e["texto"])) and cifra != (max(cuenta), min(cuenta)):
                nuevo = _cuadrar_cifras(e["texto"], cuenta)
                cambios.append(f"resultado de la escena {n + 1}: «{e['texto']}» → «{nuevo}» (lo dice el marcador)")
                e["texto"] = nuevo
    if not any(e.get("gana") for e in escenas):
        return cambios
    a, b = marcador(escenas)[-1]
    quien = "empate" if a == b else ("gta5" if a > b else "gta6")
    ultima = max(n for n, e in enumerate(escenas) if e.get("gana"))
    for n, e in enumerate(escenas[ultima + 1:], ultima + 1):     # el veredicto puede ir en la última o en la de antes
        dicho, cifra = ganador_dicho(e["texto"]), _resultado_dicho(e["texto"])
        if _ronda(e) and not cifra and n < len(escenas) - 1:
            continue                                             # habla de su ronda, no del final
        if (dicho and dicho != quien) or (cifra and cifra != (max(a, b), min(a, b))):
            buena = (f"Empate a {_CIFRA_VOZ[a]}." if quien == "empate"
                     else f"{_NOMBRE_VOZ[quien]} gana {_CIFRA_VOZ[max(a, b)]} a {_CIFRA_VOZ[min(a, b)]}.")
            nuevo = " ".join([buena] + [f for f in _frases(e["texto"]) if "?" in f])
            cambios.append(f"veredicto (escena {n + 1}): «{e['texto']}» → «{nuevo}»")
            e["texto"] = nuevo
    return cambios


# 30 dic: 1 de cada 4 versus suspendía porque el marcador y la voz no cuadraban: puntos que nadie anunciaba («GTA 5 o
# GTA 6.» con «gana»), el gancho puntuando, finales sin decir quién gana y rótulos con el nombre de la parte («GANCHO»).
_ROTULO_NOTA = re.compile(r"\s*(?:gancho|veredicto|marcador|final|cierre|intro|pregunta|escena)\b", re.I)


def _frase_final(escenas):
    a, b = marcador(escenas)[-1]
    if a == b:
        return f"Empate a {_CIFRA_VOZ[a]}."
    return f"{_NOMBRE_VOZ['gta5' if a > b else 'gta6']} gana {_CIFRA_VOZ[max(a, b)]} a {_CIFRA_VOZ[min(a, b)]}."


def completar_versus(escenas):
    """Lo que falta para que se entienda el duelo: la voz anuncia cada punto y el resultado final, el gancho no puntúa y
    en pantalla no salen notas del guion. Va antes de cuadrar_veredicto. Devuelve lo que ha cambiado."""
    cambios = []
    for n, e in enumerate(escenas):
        if not _ronda(e) and _ROTULO_NOTA.match(str(e.get("rotulo") or "")):
            cambios.append(f"rótulo de la escena {n + 1}: fuera «{e['rotulo']}»")
            e.pop("rotulo")
    puntuan = [e for e in escenas if e.get("gana")]
    if len(puntuan) > 1 and escenas[0].get("gana") and not ganador_dicho(escenas[0]["texto"]):
        escenas[0].pop("gana")
        cambios.append("el gancho ya no puntúa")
    return cambios


def anunciar_puntos(escenas):
    """Después de cuadrar: si la voz no dice quién gana una ronda o el duelo, se añade."""
    cambios = []
    for n, e in enumerate(escenas):
        if not e.get("gana"):
            continue
        ronda = [x for x in escenas if _ronda(x) == _ronda(e)] if _ronda(e) else [e]
        if any(ganador_dicho(x["texto"]) for x in ronda):
            continue
        if re.search(r"\bgana|\blleva\b|\bvence", _normal(e["texto"])) and "?" not in e["texto"]:
            continue                                   # lo dice a su manera: mejor no decirlo dos veces
        frase = "Empate." if e["gana"] == "empate" else f"Gana {_NOMBRE_VOZ[e['gana']]}."
        e["texto"] = f"{e['texto'].rstrip(' .,;:')}{'' if e['texto'].rstrip()[-1:] in '?!' else '.'} {frase}"
        e["anadidas"] = len(_palabras(frase))
        cambios.append(f"escena {n + 1}: la voz anuncia el punto ({e['gana']})")
    con_gana = [n for n, e in enumerate(escenas) if e.get("gana")]
    if len(con_gana) < 2:
        return cambios
    cierre = escenas[con_gana[-1] + 1:]
    if any(ganador_dicho(e["texto"]) or _resultado_dicho(e["texto"]) for e in cierre):
        return cambios
    frase = _frase_final(escenas)
    if cierre:
        cierre[-1].update(texto=f"{frase} {cierre[-1]['texto']}", anadidas=len(_palabras(frase)))
    else:                                              # acababa en la última ronda, sin veredicto escrito ni dicho
        escenas.append({"texto": f"{frase} ¿Estás de acuerdo?", "gta5": escenas[0]["gta5"], "gta6": escenas[0]["gta6"]})
    cambios.append(f"la voz dice el resultado: «{frase}»")
    return cambios


def titulo_sin_tema(titulo):
    """«GTA 5 vs GTA 6 🚗💨 #shorts»: no dice qué se compara (ninguno de los 36 así desde el 10 dic llegó a la nota)."""
    t = re.sub(r"#\w+", " ", _cifras(titulo))
    return not [p for p in _palabras(t) if p not in ("gta", "5", "6", "vs", "contra", "versus", "o", "y")]


def _medidas(canal, versus):
    from bots.central import escritor
    return dict(VERSUS) if versus and not canal.get("segundos") else escritor.medidas(canal)


def _fallos(g, canal, versus, lista=None):
    """Lo que pide el Cerebro y se puede contar: si falla, el Escritor lo repite (con números) antes de darlo por bueno."""
    m, escenas, fallos = _medidas(canal, versus), g["escenas"], []
    tope = PALABRAS_ESCENA[versus]
    largas = [n + 1 for n, e in enumerate(escenas)      # lo que añade anunciar_puntos no es culpa del Escritor
              if len(_palabras(e["texto"])) - int(e.get("anadidas") or 0) > tope + 1]
    if largas:
        fallos.append(f"las escenas {largas} pasan de {tope} palabras de voz: pártelas o recórtalas")
    total = len(_palabras(g.get("narracion")))
    if total > int(m["pal_max"] * 1.15):
        fallos.append(f"la narración tiene {total} palabras y el tope es {m['pal_max']}")
    pantalla = len(_palabras(g.get("texto_pantalla")))
    if not 2 <= pantalla <= (4 if versus else 5):
        fallos.append(f"«texto_pantalla» tiene {pantalla} palabras: de 3 a {4 if versus else 5} que nombren la cosa")
    if versus:
        rondas = [n for n, e in enumerate(escenas) if e.get("gana")]
        if len(rondas) != 3:
            fallos.append(f"hay {len(rondas)} rondas con «gana» y tienen que ser 3")
        if rondas and (rondas[0] == 0 or rondas[-1] == len(escenas) - 1):
            fallos.append("la primera escena (gancho) y la última (veredicto y pregunta) no llevan «gana»")
        a, b = marcador(escenas)[-1]
        if len(rondas) == 3 and a == b:
            fallos.append(f"el marcador acaba en empate {a}-{b} y a los jueces un final sin ganador les parece plano: "
                          "que una ronda la gane alguien")
        if re.match(r"\s*en gta\b", _normal(escenas[0]["texto"])):
            fallos.append("la voz empieza por «En GTA…»: tiene que empezar por la cosa que se compara")
        if titulo_sin_tema(g.get("titulo")):
            fallos.append("el título no dice qué se compara: nómbralo («GTA 5 vs GTA 6: ¿quién atraca mejor?»)")
        repes = _repetidas(escenas)
        if repes:
            fallos.append(f"las tomas {sorted({i for _, _, i in repes})} salen en dos rondas distintas: cada ronda enseña "
                          "otras tomas (y la voz habla de lo que se ve en ellas)")
    notas = [n + 1 for n, e in enumerate(escenas) if _NOTA_MONTAJE.search(e["texto"])]
    if notas:
        fallos.append(f"las escenas {notas} describen la toma como una nota de montaje («en esta imagen», «en este "
                      "coche»): la voz lo lee en alto; háblale al espectador de lo que pasa")
    sueltas = _sin_imagen(g, lista or [], versus)
    if sueltas and (1 in sueltas or len(sueltas) > max(1, (len(escenas) - 1) // 3)):
        fallos.append(f"en las escenas {sueltas} la voz no habla de nada que se vea en su toma: cambia la toma por una "
                      "que lo enseñe (mira lo que se ve en el catálogo) o habla de lo que pasa en ella")
    return fallos


def _rondas(escenas):
    """Las escenas de cada ronda del versus, juntas: [[1, 2], [3, 4], [5, 6]] (sin el gancho ni el final)."""
    rondas, actual = [], []
    for n in range(1, len(escenas) - 1):
        actual.append(n)
        if escenas[n].get("gana"):
            rondas.append(actual)
            actual = []
    return rondas + ([actual] if actual else [])


def _repetidas(escenas):
    """[(ronda, juego, toma)] de las tomas que ya salieron en una ronda anterior. El gancho puede enseñar una de ellas."""
    vistas, repes = set(), []
    for escenas_ronda in _rondas(escenas):
        suyas = {(j, escenas[n].get(j)) for n in escenas_ronda for j in ("gta5", "gta6")}
        repes += [(escenas_ronda, j, i) for j, i in sorted(suyas, key=str) if (j, i) in vistas]
        vistas |= suyas
    return repes


def _variar_rondas(g, lista):
    """Si el Escritor agota sus intentos y dos rondas enseñan la misma toma (30 dic: la misma camioneta por el mismo puente
    en el gancho, dos rondas y el final), se cambia por otra sin usar que pegue igual o mejor con lo que dice la voz. Si
    no la hay, se queda: que la imagen pegue con la voz manda. Devuelve cuántas cambia."""
    escenas, cambios = g.get("escenas") or [], 0
    por_id = {t["id"]: t for t in lista}
    sospecha = {i for i, x in vetadas().items() if float(x.get("puntos") or 0) > 0}
    for escenas_ronda, juego, repe in _repetidas(escenas):
        raices = _raices(" ".join(f"{escenas[n].get('rotulo') or ''} {escenas[n]['texto']}" for n in escenas_ronda))
        usadas = {e.get(juego) for e in escenas}
        minimo = max(1, _de_tema(por_id[repe], raices)) if repe in por_id else 1
        libres = [t for t in lista if t.get("juego") == juego and t["id"] not in usadas and t["id"] not in sospecha
                  and _de_tema(t, raices) >= minimo]
        if not libres:
            continue
        nueva = max(libres, key=lambda t: (_de_tema(t, raices), -int(t.get("usos") or 0)))["id"]
        for n in escenas_ronda:
            if escenas[n].get(juego) == repe:
                escenas[n][juego] = nueva
        cambios += 1
    if cambios:
        g["tomas_usadas"] = sorted({e[j] for e in escenas for j in ("gta5", "gta6")})
    return cambios


def _sin_imagen(g, lista, versus):
    """Las escenas (contadas desde 1) cuya toma no tiene nada que ver con lo que dice la voz: ninguna palabra de la voz o
    del rótulo sale en sus etiquetas ni en lo que se ve. La última (la pregunta final) no cuenta. Los jueces lo daban como
    fallo en 1 de cada 3 juicios de gta, curios y versus («la voz habla de un atraco y se ve un coche paseando», 13 dic)."""
    por_id = {t["id"]: t for t in lista}
    escenas, sueltas = g.get("escenas") or [], []
    for n, e in enumerate(escenas[:-1]):
        raices = _raices(f"{e.get('rotulo') or ''} {e.get('texto') or ''} {g.get('texto_pantalla') if n == 0 else ''}")
        tomas_escena = [por_id.get(e.get(h)) for h in (("gta5", "gta6") if versus else ("toma",))]
        if raices and any(t and not _de_tema(t, raices) for t in tomas_escena):
            sueltas.append(n + 1)
    return sueltas


MOVIDAS = {"coches", "conducir", "persecución", "aviones", "barcos", "motos", "físicas", "explosiones", "armas"}


def _primera_toma(g, lista):
    """La primera imagen decide si la gente se queda. Si el Escritor agota sus intentos y la toma del gancho sigue sin
    enseñar nada de lo que se dice (27 dic: «MIRA TU PERFIL CRIMINAL» sobre el suelo de un dormitorio), se cambia por la
    que mejor pega con el título o, si no la hay, por una con movimiento. Devuelve True si la cambia."""
    escenas = g.get("escenas") or []
    if 1 not in _sin_imagen(g, lista, False):
        return False
    por_id = {t["id"]: t for t in lista}
    raices = _raices(f"{g.get('titulo') or ''} {g.get('texto_pantalla') or ''} {escenas[0].get('texto') or ''}")
    if _de_tema(por_id[escenas[0]["toma"]], raices):
        return False                                        # enseña lo que promete el título
    segunda = escenas[1].get("toma") if len(escenas) > 1 else None
    candidatas = [t for t in lista if t["id"] != segunda]
    buenas = [t for t in candidatas if _de_tema(t, raices)]
    if not buenas:
        if MOVIDAS & set(por_id[escenas[0]["toma"]].get("etiquetas") or []):
            return False                                    # ya arranca con movimiento
        buenas = [t for t in candidatas if MOVIDAS & set(t.get("etiquetas") or [])]
    if not buenas:
        return False
    escenas[0]["toma"] = max(buenas, key=lambda t: (_de_tema(t, raices), len(MOVIDAS & set(t.get("etiquetas") or [])),
                                                    -int(t.get("usos") or 0)))["id"]
    g["tomas_usadas"] = sorted({e["toma"] for e in escenas})
    return True


# El 17 dic los jueces suspendieron vídeos porque la voz leía notas del guion («toma uno», «en esta toma», «tres: aquí
# se ve») y repetía frases al final: la voz leía «narracion» tal cual la escribió la IA, que a veces no era lo mismo que
# los textos de las escenas (y entonces cada plano salía con la frase de otro). Ahora la voz es justo la suma de los
# textos de las escenas, sin notas de montaje.
_NOTAS = [re.compile(x, re.I) for x in (
    r"\([^)]*\)|\[[^\]]*\]|\{[^}]*\}",                                  # (acotaciones) [notas] {marcas}
    r"\b(?:(?:en|con) )?(?:(?:la|esta) )?tomas?\s+(?:n[ºo.]?\s*)?"           # «toma uno», «en la toma 3»
    r"(?:\d+|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|[A-Z]-\d+)\b[,:.]?",
    r"\b(?:(?:en|con) )?(?:esta|la|otra|cada|las|estas) tomas?\b[,:.]?",     # «en esta toma», «la toma»
    r"\b[A-Z]-\d{2,}\b",                                                   # códigos de toma («A-033»)
    r"^\s*(?:escena|plano|parte)\s+(?:\d+|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\s*[:.\-–]\s*",
    r"^\s*(?:\d+|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\s*[:.)\-–]\s+",  # «tres: aquí se ve»
    # 19 dic: en versus la voz leía descripciones de la toma («se ve la ciudad de GTA 5») y los jueces lo daban como
    # «leer las acotaciones del guion» (nota 42). Al empezar una frase, «se ve / aquí vemos / arriba se ve» sobra.
    r"(?:^|(?<=[.!?] ))\s*(?:(?:aquí|ahí|arriba|abajo|en pantalla)\s*,?\s*)?(?:se\s+ven?|vemos)\s+(?!que\b)(?:aquí\s+|ahora\s+)?",
)]


# Lo que suena a nota de montaje aunque no se pueda quitar sin romper la frase: el Escritor la repite.
_NOTA_MONTAJE = re.compile(r"\b(?:en|con) (?:esta|este|la|el) (?:imagen|toma|plano|clip|escena|coche|parte de (?:arriba|abajo))\b"
                           r"|\b(?:aquí|arriba|abajo),? (?:se ven?|vemos)\b", re.I)


def limpiar_voz(texto):
    """Lo que dice la voz, sin las notas de montaje que a veces cuela la IA."""
    t = str(texto or "")
    for patron in _NOTAS:
        t = patron.sub(" ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", re.sub(r"\s+", " ", t)).strip(" ,;:-–")
    t = re.sub(r"([.!?] )([a-záéíóúñ])", lambda m: m.group(1) + m.group(2).upper(), t)
    return t[:1].upper() + t[1:] if t else t


def _arreglar(g, lista, versus):
    """Comprueba que cada escena usa tomas que existen (y del juego que toca); si no, pone la que mejor pega. La voz
    dice exactamente los textos de las escenas, en orden y sin notas de montaje."""
    por_id = {t["id"]: t for t in lista}
    escenas = [e for e in g.get("escenas") or [] if isinstance(e, dict) and str(e.get("texto") or "").strip()]
    for e in escenas:
        e["texto"] = limpiar_voz(e["texto"])
    escenas = [e for e in escenas if _palabras(e["texto"])]
    if escenas:
        g["narracion"] = " ".join(e["texto"] for e in escenas)
    if len(escenas) < 2 or not str(g.get("narracion") or "").strip() or not g.get("titulo"):
        raise ValueError("el guion con tomas no tiene la forma pedida")
    usadas = []
    for e in escenas:
        huecos = ("gta5", "gta6") if versus else ("toma",)
        for hueco in huecos:
            juego = hueco if versus else None
            t = por_id.get(str(e.get(hueco) or "").strip())
            if not t or (juego and t.get("juego") != juego):
                t = _parecida(lista, juego, f"{e.get('rotulo') or ''} {e['texto']}", evitar=usadas[-2:])
            e[hueco] = t["id"]
            usadas.append(t["id"])
        if versus and e.get("gana") not in ("gta5", "gta6", "empate"):
            e.pop("gana", None)
    g["escenas"] = escenas
    if versus and (cambios := completar_versus(escenas) + cuadrar_veredicto(escenas) + anunciar_puntos(escenas)):
        g["narracion"] = " ".join(e["texto"] for e in escenas)
        g["cuadrado"] = cambios
    g["tomas_usadas"] = sorted(set(usadas))
    return g


def _texto_arreglo(arreglar):
    """Lo que necesita el Escritor para rehacer ESE vídeo: su guion y lo que le vieron los jueces y el público."""
    ver = arreglar.get("veredicto") or {}
    votos = " ".join(f"{x.get('juez')}: {str(x.get('razon') or '')[:300]}" for x in (ver.get("votos") or [])[:3])
    no_repetir = "".join(f"\n- No repitas esto, que salió peor: {x}" for x in arreglar.get("no_repetir") or [] if x)
    return (f"\nREHAZ ESTE VÍDEO (versión {arreglar.get('version', 2)}): sacó {ver.get('total', '-')}/100 y para "
            f"publicarse necesita {arreglar.get('minimo', '-')}. Se ha quedado cerca: NO cambies de tema ni de idea. "
            "Corrige uno por uno los fallos que dicen los jueces y el público, y deja igual lo que funciona. Cambia "
            "por otras del catálogo las tomas que tengan fallos (interfaz, marcas de agua, textos de otros, cosas que "
            "no casan con lo que dice la voz). Puedes mejorar el título y el gancho.\n"
            f"GUION ANTERIOR:\n{json.dumps(arreglar.get('guion') or {}, ensure_ascii=False)[:6000]}\n"
            f"LO QUE DIJERON: consejo: {ver.get('consejo') or '-'}\nFallos graves: "
            f"{', '.join(ver.get('fallos_graves') or []) or 'ninguno'}\nFiscalía: {str(ver.get('fiscalia') or '-')[:600]}\n"
            f"Defensa (lo que funciona): {str(ver.get('defensa') or '-')[:400]}\nJueces: {votos or '-'}\n"
            f"Público: {str(ver.get('publico_resumen') or '-')[:600]}{no_repetir}\n")


def _tema(idea=None, arreglar=None):
    """De qué va el vídeo (para poner arriba del catálogo las tomas que lo enseñan)."""
    if arreglar:
        g = arreglar.get("guion") or {}
        return " ".join(str(g.get(k) or "") for k in ("titulo", "texto_pantalla", "idea"))
    if idea:
        return " ".join(str(idea.get(k) or "") for k in ("idea", "titulo", "gancho"))
    return ""


# 2 ene: el arreglo volvía a escribir el vídeo entero y salía peor casi siempre (del 20 dic al 2 ene, los que sacaron de 85 a
# 89 bajaron unos 10 puntos de media): perdía lo que ya gustaba. Ahora se retoca: el guion se queda como está y solo cambian
# las pocas escenas a las que apuntan los jueces.
RETOQUE = """Eres el Montador jefe del canal de YouTube Shorts «{nombre}». RETOCA ESTE VÍDEO (versión {version}): sacó
{total}/100 y necesita {minimo}. Se ha quedado muy cerca, así que casi todo está bien: NO lo escribas otra vez. Cambia solo lo
que le quita puntos, en {tope} escenas como mucho, y deja lo demás exactamente igual.
GUION (escenas numeradas, con lo que se ve en cada una):
{escenas}
Título: {titulo}
Texto grande del principio: {pantalla}

LO QUE DIJERON: consejo: {consejo}
Fallos graves: {fallos}
Fiscalía: {fiscalia}
Lo que funciona (no lo toques): {defensa}
Jueces: {votos}
Público: {publico}{no_repetir}
{fuentes}
TOMAS DISPONIBLES (usa solo estas, por su código):
{catalogo}

Reglas: primero, los fallos graves; después, la primera escena si la gente se va al principio (una toma con más acción que
enseñe lo que promete el título, o una frase que enganche más). La voz tiene que hablar de lo que se ve en su toma, con
{pal_escena} palabras como mucho por escena y sin notas de montaje («en esta toma», «se ve»). No inventes datos que no
estén en el guion o en las fuentes. Una toma con marcas, webcam o interfaz se cambia por otra.{versus}
Devuelve SOLO un JSON, con las escenas que cambian por orden de importancia y solo los campos que cambian:
{{"cambios": [{{"escena": 1, "texto": "la frase nueva (si cambia)", {campos}, "rotulo": "si cambia", "por_que": "qué arregla"}}],
  "titulo": "solo si hay que cambiarlo (70 caracteres como mucho, acabado en #shorts)", "texto_pantalla": "solo si hay que cambiarlo"}}"""


def _tope_retoque(escenas):
    return max(2, math.ceil(len(escenas) / 3))


def _aplicar_retoque(guion, r, lista, versus):
    """El guion anterior con los cambios pedidos (como mucho _tope_retoque escenas). Devuelve (guion, cuántos cambios)."""
    g = json.loads(json.dumps(guion))
    escenas, hechos, tocadas = g["escenas"], 0, set()
    validas = {t["id"]: t.get("juego") for t in lista}
    for c in (r.get("cambios") or []) if isinstance(r, dict) else []:
        try:
            n = int(c.get("escena")) - 1
        except (AttributeError, TypeError, ValueError):
            continue
        if not 0 <= n < len(escenas) or n in tocadas or len(tocadas) >= _tope_retoque(escenas):
            continue
        e, antes = escenas[n], json.dumps(escenas[n], sort_keys=True)
        texto = limpiar_voz(c.get("texto"))
        if _palabras(texto) and texto != e["texto"]:
            e["texto"] = texto
            e.pop("anadidas", None)
        for hueco in ("gta5", "gta6") if versus else ("toma",):
            i = str(c.get(hueco) or "").strip()
            if i in validas and (not versus or validas[i] == hueco):       # un código inventado no cambia nada
                e[hueco] = i
        if str(c.get("rotulo") or "").strip() and not versus:              # en el versus, el rótulo lleva la cuenta de la ronda
            e["rotulo"] = str(c["rotulo"]).strip()
        if json.dumps(e, sort_keys=True) != antes:
            tocadas.add(n)
            hechos += 1
    for campo in ("titulo", "texto_pantalla"):
        nuevo = str((r.get(campo) if isinstance(r, dict) else "") or "").strip()
        if len(nuevo) > 5 and nuevo != g.get(campo) and not nuevo.lower().startswith("solo si"):
            g[campo] = nuevo
            hechos += 1
    return g, hechos


def retocar(canal, lista, arreglar, fuentes=None):
    """El mismo vídeo con solo los cambios que piden los jueces. None si no sale (entonces se reescribe, como antes)."""
    versus = canal.get("tipo") == "versus"
    guion, ver = arreglar.get("guion") or {}, arreglar.get("veredicto") or {}
    try:
        base = _arreglar(json.loads(json.dumps(guion)), lista, versus)      # si una toma ya está apartada, pone otra
    except (ValueError, KeyError):
        return None
    de_serie = len(_fallos(base, canal, versus, lista))
    por_id = {t["id"]: t for t in lista}

    def se_ve(e):
        return " / ".join(f"{e[h]}: {por_id.get(e[h], {}).get('que_se_ve') or '?'}"[:160]
                          for h in (("gta5", "gta6") if versus else ("toma",)))
    corto = lambda campo, n: str(ver.get(campo) or "-")[:n]  # noqa: E731
    texto = RETOQUE.format(
        nombre=canal.get("nombre", ""), version=arreglar.get("version", 2), total=ver.get("total", "-"),
        minimo=arreglar.get("minimo", "-"), tope=_tope_retoque(base["escenas"]), titulo=base.get("titulo"),
        pantalla=base.get("texto_pantalla") or "-",
        escenas="\n".join(f"{n}. «{e['texto']}» [{se_ve(e)}]" + (f" rótulo: {e['rotulo']}" if e.get("rotulo") else "")
                          + (f" · gana: {e['gana']}" if e.get("gana") else "") for n, e in enumerate(base["escenas"], 1)),
        consejo=corto("consejo", 400), fallos=", ".join(map(str, ver.get("fallos_graves") or [])) or "ninguno",
        fiscalia=corto("fiscalia", 600), defensa=corto("defensa", 400), publico=corto("publico_resumen", 600),
        votos=" ".join(f"{x.get('juez')}: {str(x.get('razon') or '')[:300]}" for x in (ver.get("votos") or [])[:3]) or "-",
        no_repetir="".join(f"\n- No repitas esto, que salió peor: {x}" for x in arreglar.get("no_repetir") or [] if x),
        fuentes=f"\nFUENTES:\n{fuentes}\n" if fuentes else "", pal_escena=PALABRAS_ESCENA[versus],
        catalogo=catalogo(lista, maximo=40 if versus else 30, tema=_tema(arreglar=arreglar)),
        versus=(" Es un duelo por rondas: no cambies quién gana cada ronda ni el marcador, y si la frase dice quién gana, "
                "la nueva también.") if versus else "",
        campos='"gta5": "código (si cambia)", "gta6": "código (si cambia)"' if versus else '"toma": "código (si cambia)"')
    ultimo, mejor = "", None
    for _ in range(2):
        try:
            r = ia.preguntar(texto + ultimo, papel="arreglo")
        except gemini.SinIA:
            if mejor:
                break
            raise
        if isinstance(r, list) and r:
            r = r[0]
        g, hechos = _aplicar_retoque(base, r, lista, versus)
        if not hechos:
            ultimo = "\n\nEl intento anterior no cambiaba nada: di qué escenas cambian y por qué valor."
            continue
        try:
            g = _arreglar(g, lista, versus)
        except ValueError as e:
            ultimo = f"\n\nEl intento anterior no valía ({e})."
            continue
        fallos = _fallos(g, canal, versus, lista)
        if mejor is None or len(fallos) < mejor[0]:
            mejor = (len(fallos), g, hechos)
        if len(fallos) <= de_serie:
            break
        ultimo = f"\n\nCon tus cambios: {'; '.join(fallos)}. Corrígelo."
    if not mejor:
        return None
    mejor[1]["retoque"] = mejor[2]
    return mejor[1]


def guionizar(canal, lista, lecciones="", titulos=(), fuentes=None, idea=None, arreglar=None):
    from bots.central import escritor
    versus = canal.get("tipo") == "versus"
    texto = GUION.format(
        nombre=canal.get("nombre", ""), tema=canal.get("tema") or escritor.ESTILOS.get(canal.get("tipo"), ""),
        idioma=escritor.IDIOMAS.get((canal.get("idioma") or "es")[:2], "español de España"),
        formato=FORMATO_VERSUS.format(parejas=", ".join(parejas(lista))) if versus else FORMATO_UNO,
        lecciones=lecciones or "- (nada todavía)", titulos="\n".join(f"- {t}" for t in titulos) or "- (ninguno todavía)",
        fuentes=f"\nFUENTES (lo único que puedes contar como hecho, además de lo que se ve):\n{fuentes}\n" if fuentes else "",
        catalogo=catalogo(lista, maximo=40 if versus else 30, tema=_tema(idea, arreglar)), escena=ESCENA_VERSUS if versus else ESCENA_UNO,
        idea=_texto_arreglo(arreglar) if arreglar else
             (f"\nLa Sala de Ideas ha elegido ESTA idea: escribe su guion con las tomas.\nIdea: {idea.get('idea')}\n"
              f"Título propuesto: {idea.get('titulo')}\nGancho: {idea.get('gancho')}\n") if idea else "",
        fuentes_usadas=',\n  "fuentes_usadas": ["los números de las fuentes usadas"]' if fuentes else "",
        pal_escena=PALABRAS_ESCENA[versus],
        pantalla=("3 o 4 palabras: la cosa exacta que se compara" if versus
                  else "de 3 a 5 palabras que nombran la cosa que se ve en la primera toma"),
        **_medidas(canal, versus))
    ultimo, intentos, mejor = "", 3, None
    retocado = retocar(canal, lista, arreglar, fuentes) if arreglar else None
    if retocado:
        mejor, intentos = (0, retocado), 0
    for n in range(intentos):
        try:
            g = ia.preguntar(texto + ultimo, papel="arreglo" if arreglar else "guionista")   # el arreglo, con su hucha
        except gemini.SinIA:
            if mejor:
                break                            # ya hay un guion con la forma buena: no se pierde el turno
            raise
        if isinstance(g, list) and g:
            g = g[0]
        try:
            g = _arreglar(g if isinstance(g, dict) else {}, lista, versus)
            fallos = _fallos(g, canal, versus, lista)
        except ValueError as e:
            ultimo = f"\n\nEl intento anterior no valía ({e}). Corrígelo y devuelve el JSON entero."
            continue
        cojo = 3 if versus and sum(1 for e in g["escenas"] if e.get("gana")) != 3 else 0     # sin 3 rondas no hay duelo
        if mejor is None or len(fallos) + cojo <= mejor[0]:      # si ninguno sale perfecto vale el que menos fallos
            mejor = (len(fallos) + cojo, g)                      # tiene, no el último (mejor un vídeo que ninguno)
        if not fallos:
            break
        ultimo = f"\n\nEl intento anterior no valía ({'; '.join(fallos)}). Corrígelo y devuelve el JSON entero."
    if not mejor:
        raise gemini.SinIA("el guion con tomas no ha salido con la forma pedida")
    g = mejor[1]
    if versus:
        _variar_rondas(g, lista)
    else:
        _primera_toma(g, lista)
    from bots.central import montador
    g["texto_pantalla"] = " ".join(montador.sin_colgar(str(g.get("texto_pantalla") or "").split()[:4 if versus else 5]))
    if versus and titulo_sin_tema(g["titulo"]) and g["texto_pantalla"]:
        emojis = "".join(re.findall(r"[^\w\s#:.,!?¡¿|-]", re.sub(r"#\w+", "", str(g["titulo"]))))
        g["titulo"] = f"GTA 5 vs GTA 6: {g['texto_pantalla'].lower()} {emojis}".strip()
    g["titulo"] = str(g["titulo"]).strip()[:100]
    if "#shorts" not in g["titulo"].lower():
        g["titulo"] = f"{g['titulo'][:90]} #shorts"
    g["hashtags"] = [h if str(h).startswith("#") else f"#{h}" for h in (g.get("hashtags") or [])][:5] or ["#gta6"]
    g["descripcion"] = "\n\n".join([str(g.get("descripcion") or "").strip(), "\n".join(creditos(g["tomas_usadas"]))]).strip()
    g["formato"] = "versus_clips" if versus else "clips"
    g["cerebro"] = ia.quien().get("motor", "gemini")
    return g


# ---------- el montaje ----------

PERDIDAS = os.path.join("estado", "clips", "perdidas.json")    # tomas apuntadas cuyo archivo no está en la estantería


def perdidas():
    return set((privado.leer(PERDIDAS, {}) or {}).get("ids") or [])


def _apuntar_perdida(i):
    try:
        d = privado.leer(PERDIDAS, {}) or {}
        d["ids"] = sorted(set(d.get("ids") or []) | {i})
        d["actualizado"] = privado.ahora()
        privado.escribir(PERDIDAS, d)
    except Exception:
        pass


# ---------- tomas sucias que han visto los jueces ----------
# Del 13 al 16 dic, 1 de cada 4 suspensos de gta, curios y versus llevaba como fallo grave algo de la toma: la interfaz
# de otra app («botón X», «iconos laterales», flechas), la webcam o la cara del creador, marcas de agua o webs. Se
# cambiaba en el arreglo, pero el siguiente vídeo volvía a coger la misma toma. Ahora el Montador apunta qué toma se ve
# en cada segundo (la «línea») y, tras el juicio, cada toma que sale en un fotograma con esa pega se lleva 1 punto
# (si el juez no dice el fotograma, 1/3 a cada toma del vídeo); la que se ve durante una pantalla negra, también 1.
# Con 2 puntos se aparta (si quedan tomas bastantes para el canal); cada vídeo aprobado en el que sale le quita 1.
VETADAS = os.path.join("estado", "clips", "vetadas.json")
APARTADAS = os.path.join("config", "tomas_apartadas.json")
VETO_TOPE = 2.0
_SUCIO = re.compile(r"interfaz|\bui\b|icono|bot[oó]n|flecha|marca(s)? de agua|logo|webcam|streamer|\bcaras?\b|creador|"
                    r"nombre de(l)? canal|www\.|\.com\b|terceros|otras? apps?|plataforma|minimapa|\bhud\b|fps", re.I)
_FOTOS = re.compile(r"fotogramas?\s+((?:\d+\s*(?:,|y|e|-)?\s*)+)", re.I)


# Rótulos que son del propio juego (la cadena Weazel sale en las teles de GTA): no son la marca de nadie de fuera y la
# toma no está sucia. Lo mismo se les cuenta a los jueces en bots/comun/ia.py (ACTUALIDAD).
_DEL_JUEGO = re.compile(r"\bweazel\b", re.I)
# 1-2 ene: el cocinero o la chica de la playa de las escenas de GTA 6 salían como «la cara de una persona real» (incluso con
# Gemini) y sus tomas, limpias, quedaban apuntadas como sucias. Solo cuenta si además se ve algo de fuera del juego.
_CARA = re.compile(r"\bcaras?\b|\brostros?\b|\bpersonas? real", re.I)
_DE_FUERA = re.compile(r"webcam|recuadro|esquina|streamer|marca(s)? de agua|logo|www\.|\.com\b|interfaz|bot[oó]n|icono|\bhud\b",
                       re.I)


def vetadas():
    return (privado.leer(VETADAS, {}) or {}).get("tomas") or {}


def apartadas():
    """({tomas}, {vídeos de origen}) apartados para siempre al mirar la estantería entera: los que llevan al creador, su
    marca o un dibujo encima en todo el vídeo, o no son de GTA 5/6. Van en config/, que los robots no tocan, y no se
    borra nada: quitarlos de la lista los devuelve (1 ene: 1 de cada 4 tomas de GTA 5 estaba así)."""
    d = privado.leer(APARTADAS, {}) or {}
    return set(d.get("tomas") or {}), set(d.get("fuentes") or {})


def _guardar_vetadas(d):
    privado.escribir(VETADAS, {"tomas": d, "tope": VETO_TOPE, "actualizado": privado.ahora()})


def guardar_linea(planos, ruta):
    """planos: [(segundos, [ids de las tomas que se ven])] en orden. Deja «qué se ve en cada segundo» junto al vídeo."""
    t, linea = 0.0, []
    for d, ids in planos:
        linea.append({"desde": round(t, 2), "hasta": round(t + d, 2), "tomas": list(ids)})
        t += d
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(linea, f)


def _juego_nombrado(texto):
    t = texto.upper().replace(" ", "")
    cinco, seis = bool(re.search(r"GTA(5|V)(?!I)", t)), bool(re.search(r"GTA(6|VI)", t))
    return "gta5" if cinco and not seis else "gta6" if seis and not cinco else None


def pegas_de_toma(fallos, fotos, linea):
    """{id: puntos} de las tomas a las que apuntan los fallos graves de «cosas de otros» en la imagen."""
    juegos = {t["id"]: t.get("juego") for t in tomas()}
    todas = sorted({i for p in linea for i in p.get("tomas") or []})
    puntos = {}
    for fallo in fallos or []:
        fallo = str(fallo)
        solo_cara = _CARA.search(fallo) and not _DE_FUERA.search(fallo)
        if not _SUCIO.search(fallo) or _DEL_JUEGO.search(fallo):
            continue
        juego = _juego_nombrado(fallo)
        numeros = [int(n) for m in _FOTOS.finditer(fallo) for n in re.findall(r"\d+", m.group(1))]
        if numeros:
            culpables, valor = set(), 1.0
            for n in numeros:
                if 1 <= n <= len(fotos):
                    seg = float(fotos[n - 1].get("segundo") or 0)
                    for p in linea:
                        if p["desde"] - 0.05 <= seg < p["hasta"] + 0.05:
                            culpables |= set(p.get("tomas") or [])
        else:
            culpables, valor = set(todas), 1 / 3
        if juego:
            culpables = {i for i in culpables if juegos.get(i) in (juego, None)}
        if solo_cara:            # los personajes de GTA 6 parecen gente de verdad: una cara, sin más, no ensucia la toma
            culpables = {i for i in culpables if juegos.get(i) != "gta6"}
        for i in culpables:
            puntos[i] = max(puntos.get(i, 0), valor)       # un mismo juicio no le cuenta dos veces la misma pega
    return puntos


def negras_de_toma(negras, linea):
    """Las tomas que se ven mientras hay pantalla negra de casi un segundo o más (la que mide el Juzgado)."""
    culpables = set()
    for n in negras or []:
        desde, hasta = float(n.get("desde") or 0), float(n.get("hasta") or 0)
        if hasta - desde < 0.8:
            continue
        for p in linea:
            if p["desde"] < hasta and desde < p["hasta"]:
                culpables |= set(p.get("tomas") or [])
    return culpables


def apuntar_pegas(fallos, datos_juicio, ruta_linea, paso=print):
    """Tras el juicio de un vídeo con tomas: suma los puntos de las tomas sucias. Nunca tumba el turno."""
    try:
        with open(datos_juicio, encoding="utf-8") as f:
            datos = json.load(f)
        fotos = datos.get("fotogramas") or []
        negras = datos.get("pantallas_negras") if any("pantalla negra" in str(x).lower() for x in fallos or []) else []
        with open(ruta_linea, encoding="utf-8") as f:
            linea = json.load(f)
        puntos = pegas_de_toma(fallos, fotos, linea)
        for i in negras_de_toma(negras, linea):     # la pantalla negra sale de una toma con un trozo a oscuras
            puntos[i] = max(puntos.get(i, 0), 1.0)
        if not puntos:
            return []
        d, ahora, apartadas = vetadas(), privado.ahora(), []
        for i, p in puntos.items():
            x = d.setdefault(i, {"puntos": 0})
            antes = float(x.get("puntos") or 0)
            x["puntos"] = round(antes + p, 2)
            x["ultima"] = ahora
            x["motivos"] = ((x.get("motivos") or []) + [next((str(f)[:160] for f in fallos if _SUCIO.search(str(f))),
                                                               "")])[-3:]
            if antes < VETO_TOPE <= x["puntos"]:
                apartadas.append(i)
        _guardar_vetadas(d)
        paso("montador", f"tomas con pegas de los jueces: {', '.join(sorted(puntos))}"
             + (f" (se apartan: {', '.join(apartadas)})" if apartadas else ""))
        return apartadas
    except Exception as e:
        paso("montador", f"no he podido apuntar las tomas sucias ({type(e).__name__})")
        return []


def _perdonar(ids):
    """Una toma que sale en un vídeo aprobado no estaba tan sucia: se le quita 1 punto."""
    try:
        d = vetadas()
        tocadas = [i for i in ids if i in d]
        for i in tocadas:
            d[i]["puntos"] = round(max(0.0, float(d[i].get("puntos") or 0) - 1), 2)
        if tocadas:
            _guardar_vetadas(d)
    except Exception:
        pass


def bajar(ids, carpeta):
    """Baja las tomas del montaje. Una toma cuyo archivo ya no está en la estantería no rompe el turno: se apunta como
    perdida (no se vuelve a elegir) y el vídeo sigue con las demás. Solo falla si no queda ninguna."""
    os.makedirs(carpeta, exist_ok=True)
    por_id, rutas = {t["id"]: t for t in tomas()}, {}
    for i in sorted(set(ids)):
        if i not in por_id:
            continue
        nombre = por_id[i]["archivo"]
        try:
            almacen.bajar(ESTANTERIA, nombre, carpeta)
        except Exception:
            pass
        ruta = os.path.join(carpeta, nombre)
        if not os.path.exists(ruta) or clips._segundos(ruta) < 1:
            print(f"videoteca: la toma {i} no está en la estantería: se aparta y se sigue con las demás", flush=True)
            _apuntar_perdida(i)
            continue
        rutas[i] = ruta
    if not rutas:
        raise RuntimeError("ninguna de las tomas elegidas está en la videoteca")
    # la que falta se cubre con otra que sí está, del mismo juego si puede ser (en versus, cada mitad es de su juego)
    for i in sorted(set(ids)):
        if i in rutas:
            continue
        juego = (por_id.get(i) or {}).get("juego")
        mismas = [r for j, r in rutas.items() if (por_id.get(j) or {}).get("juego") == juego]
        rutas[i] = (mismas or list(rutas.values()))[0]
    return rutas


GANCHO_MINIMO = 1.5


def _aire_gancho(durs):
    """La primera escena dura al menos GANCHO_MINIMO en pantalla (se lo quita a la segunda): antes el texto del gancho se
    quedaba encima del rótulo y el marcador de la escena siguiente («RONBARCOSIYCOS», 30 dic, nota 53)."""
    falta = GANCHO_MINIMO - durs[0]
    if len(durs) > 1 and falta > 0 and durs[1] - falta >= 0.8:
        return [durs[0] + falta, durs[1] - falta] + list(durs[2:])
    return durs


def _planos(escenas, duraciones):
    """Cada escena en planos iguales de 2 s como mucho (el Cerebro: un cambio cada 1,5-2 s); el primero, antes del 2."""
    planos = []
    for n, (e, d) in enumerate(zip(escenas, duraciones)):
        partes = []
        if n == 0 and d > PRIMER_CORTE + 1.0:
            partes.append(PRIMER_CORTE)
        resto = d - sum(partes)
        trozos = max(1, math.ceil((resto - 0.3) / PLANO_MAX))
        partes += [resto / trozos] * trozos
        planos += [(n, e, p, k == len(partes) - 1) for k, p in enumerate(partes)]
    return planos


def _texto(carpeta, nombre, texto):
    with open(os.path.join(carpeta, nombre), "w", encoding="utf-8") as f:
        f.write(texto)
    return nombre


def _rotulo(carpeta, k, texto, y, color="0xFFD43B"):
    from bots.central import montador
    if not texto:
        return ""
    fuente = f":fontfile={clips.FUENTE}" if os.path.exists(clips.FUENTE) else ""
    texto = montador.recortar(str(texto).upper(), 28)
    archivo = _texto(carpeta, f"rotulo{k}.txt", texto)
    tamano = min(74, int(1000 / (0.66 * max(1, len(texto)))))       # que quepa entero a lo ancho
    return (f",drawtext=textfile={archivo}{fuente}:fontsize={tamano}:fontcolor={color}:borderw=7:bordercolor=black"
            f":x=(w-text_w)/2:y={y}")


# cada plano: cuánto del alto de la toma enseña (1 = entero; menos = más cerca) y hacia dónde mira (0 izquierda, 1 derecha).
# Siempre centrado y sin acercarse mucho: lo que dice la voz suele estar en el centro y no puede quedarse fuera.
ENCUADRES = ((1.0, 0.5), (0.78, 0.5), (0.9, 0.5))


def _encuadre(k):
    """Un plano de la misma toma que el anterior se ve igual y no cuenta como cambio (ni para el público ni para el
    medidor de cortes del Juzgado): por eso cada plano alterna el encuadre (entero, más cerca, medio) y lleva destello."""
    return ENCUADRES[k % len(ENCUADRES)]


def _destello(k):
    """Un destello de 2 fotogramas al empezar cada plano (menos el primero): el corte se nota aunque la toma sea oscura
    o muy parecida a la anterior (bajo el agua, de noche)."""
    return "" if k == 0 else ",eq=brightness='0.3*max(0\\,1-t/0.3)':eval=frame"   # se apaga poco a poco: un solo corte


# Las tomas de GTA 5 son partidas grabadas por gente: llevan la interfaz del juego (minimapa abajo a la izquierda, tiempos de
# carrera abajo a la derecha, textos de misión, dinero arriba) y a veces la cámara del creador en una esquina. Se mueve todo
# el rato, así que el detector de logos (lo quieto) no lo ve: los jueces lo daban como fallo grave en 1 de cada 2 versus
# (14 dic). Se enseña solo el centro de la imagen, un poco hacia arriba, y las esquinas se quedan fuera.
SIN_HUD = {"gta5": "crop=trunc(iw*0.72/2)*2:trunc(ih*0.72/2)*2:trunc(iw*0.14):trunc(ih*0.10),"}


def _sin_hud(juego):
    return SIN_HUD.get(juego, "")


def _plano_uno(carpeta, k, ruta, inicio, d, rotulo, juego=None):
    z, x = _encuadre(k)
    lado = f"min(iw\\,ih)*{z:.2f}"                 # sin comas sueltas: van dentro de la cadena de filtros
    corte = f"{lado}:{lado}:(iw-{lado})*{x:.2f}:(ih-{lado})/2"
    filtro = (f"[0:v]fps=30,{_sin_hud(juego)}split=2[f][p];"
              "[f]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:2,eq=brightness=-0.15[fondo];"
              f"[p]crop={corte},scale=1080:1080[c];"       # un cuadrado grande, centrado en la acción
              f"[fondo][c]overlay=0:330{_rotulo(carpeta, k, rotulo, 150)}"
              f"{_destello(k)},format=yuv420p[v]")
    salida = os.path.join(carpeta, f"p{k:03d}.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-ss", f"{inicio:.2f}", "-i", ruta,
                    "-filter_complex", filtro, "-map", "[v]", "-t", f"{d:.3f}", "-an", "-c:v", "libx264", "-preset",
                    "veryfast", "-crf", "20", "-r", "30", salida], cwd=carpeta, check=True)
    return salida


def _marcador(carpeta, k, antes, despues, desde, fuente):
    """El marcador entre el rótulo y la mitad de GTA 5: «GTA 5  1 - 0  GTA 6», que cambia al salir el ganador."""
    l5, l6 = _texto(carpeta, "m5.txt", "GTA 5"), _texto(carpeta, "m6.txt", "GTA 6")
    filtro = (f",drawbox=x=196:y=150:w=200:h=84:color={COLORES['gta5']}@0.95:t=fill"
              f",drawtext=textfile={l5}{fuente}:fontsize=50:fontcolor=white:x=196+(200-text_w)/2:y=168"
              f",drawbox=x=684:y=150:w=200:h=84:color={COLORES['gta6']}@0.95:t=fill"
              f",drawtext=textfile={l6}{fuente}:fontsize=50:fontcolor=white:x=684+(200-text_w)/2:y=168")
    for n, (cuenta, cuando) in enumerate(((antes, f"lt(t,{desde})"), (despues, f"gte(t,{desde})"))):
        if antes == despues and n:
            break
        archivo = _texto(carpeta, f"marca{k}_{n}.txt", f"{cuenta[0]} - {cuenta[1]}")
        filtro += (f",drawtext=textfile={archivo}{fuente}:fontsize=84:fontcolor=white:borderw=6:bordercolor=black"
                   f":x=(w-text_w)/2:y=152" + ("" if antes == despues else f":enable='{cuando}'"))
    return filtro


FONDO_VERSUS = ("scale=108:96:force_original_aspect_ratio=increase,crop=108:96,boxblur=8:2,scale=1080:960,"
                "eq=brightness=-0.22:contrast=0.7")


def _plano_versus(carpeta, k, r5, i5, r6, i6, d, rotulo, gana, cuenta=None, antes=None, grande=False, final=None):
    """Un plano de la pantalla partida. «grande»: las etiquetas de cada juego en grande (el gancho). «cuenta»/«antes»: el
    marcador después y antes de este plano. «final»: el veredicto escrito («GTA 6 GANA 2-1»)."""
    fuente = f":fontfile={clips.FUENTE}" if os.path.exists(clips.FUENTE) else ""
    l5, l6 = _texto(carpeta, "l5.txt", "GTA 5"), _texto(carpeta, "l6.txt", "GTA 6")
    ancho, alto, letra = (380, 128, 96) if grande else (210, 74, 52)
    filtro = (f"[0:v]fps=30,{_sin_hud('gta5')}scale=1080:608:force_original_aspect_ratio=increase,crop=1080:608,split=2[a][fa];"
              "[1:v]fps=30,scale=1080:608:force_original_aspect_ratio=increase,crop=1080:608,split=2[b][fb];"
              # detrás, los dos juegos difuminados y oscuros: con el fondo liso, los jueces veían «un espacio gris vacío»
              # o «la imagen rota» (4 de los 18 versus que juzgó Gemini del 27 al 30 dic)
              f"[fa]{FONDO_VERSUS}[ga];[fb]{FONDO_VERSUS}[gb];[2:v][ga]overlay=0:0:shortest=1[f1];"
              "[f1][gb]overlay=0:960:shortest=1[f];"
              "[f][a]overlay=0:250:shortest=1[t];[t][b]overlay=0:1062:shortest=1"
              f",drawbox=x=24:y=270:w={ancho}:h={alto}:color={COLORES['gta5']}@0.95:t=fill"
              f",drawtext=textfile={l5}{fuente}:fontsize={letra}:fontcolor=white"
              f":x=24+({ancho}-text_w)/2:y=270+({alto}-{letra})/2+{letra // 8}"
              f",drawbox=x=24:y=1082:w={ancho}:h={alto}:color={COLORES['gta6']}@0.95:t=fill"
              f",drawtext=textfile={l6}{fuente}:fontsize={letra}:fontcolor=white"
              f":x=24+({ancho}-text_w)/2:y=1082+({alto}-{letra})/2+{letra // 8}"
              + _rotulo(carpeta, k, final or rotulo, 44, "0x3BD16F" if final else "0xFFD43B"))
    desde = round(d * 0.4, 2)
    if cuenta is not None:
        filtro += _marcador(carpeta, k, antes if antes is not None else cuenta, cuenta, desde, fuente)
    if gana in ("gta5", "gta6", "empate"):          # al final de la ronda, el ganador (en grande, sobre su mitad)
        texto = _texto(carpeta, f"gana{k}.txt", "EMPATE" if gana == "empate" else f"GANA {JUEGOS[gana]}")
        y = {"gta5": 700, "gta6": 1512, "empate": 1700}[gana]
        if gana != "empate":
            filtro += (f",drawbox=x=0:y={250 if gana == 'gta5' else 1062}:w=1080:h=608:color=0x3BD16F:t=14"
                       f":enable='gte(t,{desde})'")
        filtro += (f",drawtext=textfile={texto}{fuente}:fontsize=104:fontcolor=0x3BD16F:borderw=9:bordercolor=black"
                   f":box=1:boxcolor=black@0.55:boxborderw=18:x=(w-text_w)/2:y={y}:enable='gte(t,{desde})'")
    # el destello también en la pantalla partida: sin él, los cortes solo cambian las dos mitades (el fondo y los rótulos
    # se quedan quietos) y el medidor del Juzgado no veía ninguno, ni siquiera al cambiar de pareja (15 dic)
    filtro += f"{_destello(k)},format=yuv420p[v]"
    salida = os.path.join(carpeta, f"p{k:03d}.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-ss", f"{i5:.2f}", "-i", r5,
                    "-stream_loop", "-1", "-ss", f"{i6:.2f}", "-i", r6,
                    "-f", "lavfi", "-i", f"color=c=0x0d0f14:s=1080x1920:r=30:d={d:.3f}",
                    "-filter_complex", filtro, "-map", "[v]", "-t", f"{d:.3f}", "-an", "-c:v", "libx264", "-preset",
                    "veryfast", "-crf", "20", "-r", "30", salida], cwd=carpeta, check=True)
    return salida


# Del 15 al 17 dic, 7 vídeos de gta y curios suspendieron con «pantalla negra» de casi 1-2 s en mitad del vídeo: el plano
# cogía justo el trozo de la toma que está a oscuras (un fundido, una pantalla de carga, un túnel). Vetar la toma entera
# era tarde (el vídeo ya estaba hecho) y tiraba lo bueno que tiene. Ahora el Montador mira antes dónde está oscura cada
# toma y elige para cada plano un trozo sin oscuridad.
OSCURO = "blackdetect=d=0.15:pix_th=0.12:pic_th=0.90"


def tramos_oscuros(ruta):
    """[(desde, hasta)] de los trozos de la toma que se ven negros o casi. Si no se puede medir, [] (como antes)."""
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", ruta, "-vf", OSCURO, "-an", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=120)
        return [(float(a), float(b)) for a, b in
                re.findall(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)", r.stderr)]
    except Exception:
        return []


LISO = 10.0          # cuánto cambian como poco los tonos de una imagen con algo dentro (un fundido a gris o a blanco: 0-9)


def tramos_lisos(ruta):
    """[(desde, hasta)] de los trozos sin nada que ver (un fundido desde gris, un destello blanco): no son negros, así que
    tramos_oscuros no los ve, y el juez los daba como «pantalla gris, imagen rota» (1 ene). Si no se puede medir, []."""
    fps, ancho, alto = 10, 32, 18
    try:
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", ruta, "-vf", f"fps={fps},scale={ancho}:{alto},format=gray",
                            "-an", "-f", "rawvideo", "-"], capture_output=True, timeout=120).stdout
    except Exception:
        return []
    tramos, n = [], ancho * alto
    for k in range(len(r) // n):
        if statistics.pstdev(r[k * n:(k + 1) * n]) >= LISO:
            continue
        desde, hasta = k / fps, (k + 1) / fps
        if tramos and desde - tramos[-1][1] < 0.05:
            tramos[-1] = (tramos[-1][0], hasta)
        else:
            tramos.append((desde, hasta))
    return tramos


def elegir_inicio(hueco, d, oscuros, usados, azar):
    """Dónde empieza el plano de d segundos dentro de [0, hueco]: sin tocar los trozos oscuros (con 0,15 s de margen) y,
    si se puede, lejos de los trozos que ya salieron de esa toma. Si toda la toma está a oscuras, el menos oscuro."""
    def oscuridad(x):
        return sum(max(0.0, min(x + d, b + 0.15) - max(x, a - 0.15)) for a, b in oscuros)
    lejos = min(2.0, hueco / 3)
    candidatos = [round(azar.uniform(0, hueco), 2) for _ in range(24)] + [round(hueco * k / 8, 2) for k in range(9)]
    for x in candidatos:                       # lo de siempre: uno al azar, nuevo y sin oscuridad
        if oscuridad(x) == 0 and all(abs(x - y) > lejos for y in usados):
            return x
    claros = [x for x in candidatos if oscuridad(x) == 0]
    if claros:                                 # sin oscuridad aunque repita un poco
        return max(claros, key=lambda x: min([abs(x - y) for y in usados] or [hueco]))
    return min(candidatos, key=oscuridad)


def montar(g, rutas, voz, palabras_json, salida, ambiente=None):
    """El Short con tomas: planos de 2-3 s de la toma de cada escena (cada vez un trozo distinto), gancho arriba,
    subtítulos y la voz con música propia debajo. En versus, pantalla partida con rótulos, rondas y ganador."""
    from bots.central import montador
    import musica
    import subtitulos
    versus = g.get("formato") == "versus_clips"
    azar = random.Random(os.path.basename(salida))
    tmp = tempfile.mkdtemp()
    try:
        palabras = subtitulos.cargar(palabras_json)
        total = clips._segundos(voz) + 0.4
        durs = montador.duraciones_escenas([{"texto": e["texto"]} for e in g["escenas"]],
                                           [{"inicio": w["i"]} for w in palabras], total)
        durs = _aire_gancho(durs)
        largos = {i: clips._segundos(r) for i, r in rutas.items()}
        try:
            juegos = {t["id"]: t.get("juego") for t in tomas()}
        except Exception:                       # sin el índice, cada toma se enseña entera, como antes
            juegos = {}
        ultimos = {}

        oscuros = {}

        def inicio(i, d):                       # un trozo distinto de la toma en cada plano, nunca uno a oscuras
            hueco = max(0.0, largos[i] - d - 0.1)
            if i not in oscuros:
                oscuros[i] = tramos_oscuros(rutas[i]) + tramos_lisos(rutas[i])
            if hueco < 0.5 and not oscuros[i]:
                return 0.0
            x = elegir_inicio(hueco, d, oscuros[i], ultimos.get(i, []), azar)
            ultimos.setdefault(i, []).append(x)
            return x
        planos = []
        cuentas = [(0, 0)] + marcador(g["escenas"]) if versus else []      # el marcador antes de cada escena
        cierre = veredicto(g["escenas"]) if versus else None
        ultima = len(g["escenas"]) - 1
        linea = []
        for k, (n, e, d, final) in enumerate(_planos(g["escenas"], durs)):
            linea.append((d, [e["gta5"], e["gta6"]] if versus else [e["toma"]]))
            if versus:
                sube = bool(final and e.get("gana"))              # el marcador cambia cuando sale el ganador
                planos.append(_plano_versus(
                    tmp, k, rutas[e["gta5"]], inicio(e["gta5"], d), rutas[e["gta6"]], inicio(e["gta6"], d), d,
                    e.get("rotulo") if n > 0 else None,           # en la primera escena manda el gancho
                    e.get("gana") if final else None, grande=n == 0,
                    cuenta=(cuentas[n + 1] if sube or not e.get("gana") else cuentas[n]) if n > 0 and cierre else None,
                    antes=cuentas[n] if sube else None,
                    final=cierre if n == ultima and n > 0 and not e.get("gana") else None))
                continue
            planos.append(_plano_uno(tmp, k, rutas[e["toma"]], inicio(e["toma"], d), d,
                                     e.get("rotulo") if n > 0 else None, juego=juegos.get(e["toma"])))
        try:
            guardar_linea(linea, os.path.abspath(salida) + ".linea.json")
        except Exception:
            pass
        with open(os.path.join(tmp, "lista.txt"), "w") as f:
            f.writelines(f"file '{p}'\n" for p in planos)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "lista.txt", "-c", "copy",
                        "imagen.mp4"], cwd=tmp, check=True)
        if versus:                              # subtítulos en la franja del medio, entre los dos juegos
            subtitulos.escribir_ass(palabras, os.path.join(tmp, "s.ass"), mayus=True, tamano=80, altura=905)
        else:                                   # debajo del cuadrado del clip
            subtitulos.escribir_ass(palabras, os.path.join(tmp, "s.ass"), mayus=True, altura=300)
        fuente = f":fontfile={clips.FUENTE}" if os.path.exists(clips.FUENTE) else ""
        filtro = "[0:v]ass=s.ass"
        # el gancho nombra la cosa desde el fotograma 0; en versus dura lo que la primera escena (después va el marcador)
        hasta = min(4.0 if versus else 2.6, durs[0])     # nunca encima del rótulo de la escena siguiente
        for n, linea in enumerate(montador._gancho(g.get("texto_pantalla") or g["titulo"], lineas_max=2).split("\n")):
            archivo = _texto(tmp, f"gancho{n}.txt", linea)
            filtro += (f",drawtext=textfile={archivo}{fuente}:fontsize=80:fontcolor=white:borderw=8:bordercolor=black"
                       f":x=(w-text_w)/2:y={40 + n * 96 if versus else 120 + n * 100}:enable='lt(t,{hasta:.2f})'")
        filtro += ",format=yuv420p[v]"
        entradas, audio = ["-i", "imagen.mp4", "-i", os.path.abspath(voz)], "1:a"
        pista = musica.crear(ambiente, total, os.path.join(tmp, "musica.m4a")) if ambiente else None
        if pista:                               # música propia por debajo de la voz (del creador no se oye nada)
            entradas += ["-i", pista]
            filtro += ";[2:a]volume=0.30[m];[1:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]"
            audio = "[a]"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *entradas, "-filter_complex", filtro, "-map", "[v]",
                        "-map", audio, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30",
                        "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.2f}", "-movflags", "+faststart",
                        os.path.abspath(salida)], cwd=tmp, check=True)
        return salida
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
