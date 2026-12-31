"""El Archivero de mapas (canal de mapas): ordena las series «¿Y si X desapareciera?» para que salgan en orden.

Cada país es una serie de 3 partes que salen seguidas (la Parte 2 después de la 1, la 3 después de la 2). El Archivero
lee todos los títulos del canal (los programados que dejó la fábrica antigua, los ya publicados y los nuestros) y decide
qué toca ahora:
1. Si una serie se quedó a medias (por ejemplo, solo la Parte 1), la termina primero, con lo que pasó en las partes
   anteriores para que la historia siga. Las series viejas de una sola parte acaban en la Parte 2.
2. Si no, empieza un país nuevo de la lista, sin repetir ninguno.
El número de parte es cosa nuestra: desde el 27 dic no sale en el título (los jueces y el público lo castigaban y cada
vídeo se entiende solo). Se sabe por lo que se apunta al subir cada vídeo (`hecha`, en estado/mapas/series.json), por los
títulos viejos, que sí llevan «(Parte N)», y, si un título no dice nada, es la parte siguiente de su país.
"""
import os
import re

from bots.comun import privado
from bots.estudio import cartografo

PARTES = 3
# Países que no se tocan: guerras o conflictos abiertos (el humor de bolas-país ahí puede hacer daño de verdad)
FUERA = {"UA", "RU", "IL", "PS", "SY", "YE", "SD", "SS", "AF", "MM", "KP", "AQ", "TF", "FK", "EH", "XK", "CY"}
# Orden para el público hispano: primero lo cercano y conocido
ORDEN = ["DE", "JP", "PT", "CN", "CA", "AU", "EC", "BO", "PY", "GT", "CR", "PA", "HN", "SV", "NI", "DO", "PR", "IN",
         "EG", "MA", "KR", "TR", "GR", "NL", "CH", "SE", "NO", "IS", "GL", "NZ", "ZA", "NG", "SA", "TH", "PH", "ID",
         "IE", "BE", "AT", "PL", "DK", "FI", "VN", "MY", "KE", "ET", "PE", "JM", "CU", "VE", "UY", "CO", "CL", "AR",
         "MX", "ES", "US", "BR", "IT", "FR", "GB"]
OTROS_NOMBRES = {"US": ["Estados Unidos", "EEUU", "EE. UU.", "USA"], "GB": ["Reino Unido", "Inglaterra"],
                 "NL": ["Países Bajos", "Holanda"], "KR": ["Corea del Sur", "Corea"], "DO": ["República Dominicana"],
                 "CZ": ["Chequia", "República Checa"], "CD": ["Congo"]}
PARTE = re.compile(r"\(\s*parte\s*(\d+)\s*\)", re.I)


def titulos(clave):
    """Todos los títulos del canal, en orden: programados viejos, publicados y los nuestros."""
    revision = privado.leer(os.path.join("estado", "canales", f"{clave}.json"), {}) or {}
    publicados = [v.get("titulo", "") for v in reversed(revision.get("recientes") or []) if isinstance(v, dict)]
    lista, vistos = [], set()
    for t in publicados + privado.titulos_recientes(clave, 500):
        if t and t not in vistos:
            vistos.add(t)
            lista.append(t)
    return lista


def _limpio(titulo):
    """El título sin emojis, hashtags, «(Parte N)» ni mayúsculas, para comparar (como `turno._titulo_repetido`)."""
    t = re.sub(r"#\w+", "", PARTE.sub(" ", str(titulo or "")).lower())
    return " ".join(re.sub(r"[^\w\s]", " ", t).split())


def titulo_usado(clave, titulo):
    """¿Ese título ya está publicado en el canal o lo lleva un vídeo que espera juez? La fábrica no sube un título
    repetido, así que un vídeo con él se pierde aunque apruebe."""
    n = _limpio(titulo)
    usados = list(titulos(clave)) + list(_subidas())
    try:
        from bots.juzgado import espera
        usados += [(e.get("guion") or {}).get("titulo") for e in espera._vivos(clave)]
    except Exception:
        pass
    return bool(n) and any(_limpio(t) == n for t in usados if t)


def _nombres():
    nombres = {}
    for iso, p in cartografo.mundo()["paises"].items():
        for n in [p["nombre"]] + OTROS_NOMBRES.get(iso, []):
            nombres[n.lower()] = iso
    return sorted(nombres.items(), key=lambda x: -len(x[0]))      # los nombres largos primero («Corea del Sur»)


def pais_del_titulo(titulo, nombres=None):
    """El país protagonista: el que sale antes en el título («México desaparece y Estados Unidos…» → México)."""
    t = titulo.lower()
    mejor = None
    for nombre, iso in nombres or _nombres():
        m = re.search(rf"(?<![\w]){re.escape(nombre)}(?![\w])", t)
        if m and (mejor is None or m.start() < mejor[0]):
            mejor = (m.start(), iso)
    return mejor[1] if mejor else None


SERIES = os.path.join("estado", "mapas", "series.json")      # las series que empezamos nosotros y cuántas partes tienen


def _subidas():
    """{título: (iso, parte)} de lo que ya ha subido la fábrica, según lo apuntado al subirlo."""
    return {titulo: (iso, int(parte)) for iso, s in (privado.leer(SERIES, {}) or {}).items()
            for parte, titulo in (s.get("hechas") or {}).items()}


def series(clave):
    """{iso: {"partes": [1, 2], "titulos": [...]}} en el orden en que empezaron."""
    nombres, subidas = _nombres(), _subidas()
    salida = {}
    lista = titulos(clave)
    for t in lista + [x for x in subidas if x not in lista]:
        iso, parte = subidas.get(t) or (pais_del_titulo(t, nombres), None)
        if not iso:
            continue
        s = salida.setdefault(iso, {"partes": [], "titulos": []})
        if parte is None:
            m = PARTE.search(t)
            parte = int(m.group(1)) if m else max([0] + s["partes"]) + 1
        s["partes"].append(parte)
        s["titulos"].append(t)
    return salida


def hecha(g):
    """Apunta que esta parte ya está subida (o en la cola), con el título con el que sale, aunque no nombre al país."""
    if not g.get("pais") or not g.get("parte"):
        return
    todas = privado.leer(SERIES, {}) or {}
    s = todas.setdefault(g["pais"], {"partes": int(g.get("partes") or PARTES), "empezada": privado.ahora()})
    s.setdefault("hechas", {})[str(g["parte"])] = g.get("titulo")
    privado.escribir(SERIES, todas)


def ya_subida(g):
    return (g.get("pais"), int(g.get("parte") or 0)) in _subidas().values()


def _en_la_sala(clave):
    """{(iso, parte)} de los vídeos que ya esperan juez en la Sala de espera: hacer otro igual es gastar un turno (el 26
    dic había dos «Japón (Parte 1)» esperando y se estaba haciendo un tercero)."""
    from bots.juzgado import espera
    try:
        guiones = [e.get("guion") or {} for e in espera._vivos(clave)]
    except Exception:
        return set()
    return {cual for g in guiones if (cual := _pais_y_parte(g, str(g.get("titulo") or "")))}


def _pais_y_parte(x, titulo, nombres=None):
    """(iso, parte) de un turno o un guion: lo que lleva apuntado o, en los viejos, lo que dice su título."""
    if x.get("pais") and x.get("parte"):
        return x["pais"], int(x["parte"])
    m, iso = PARTE.search(titulo), pais_del_titulo(titulo, nombres)
    return (iso, int(m.group(1))) if m and iso else None


ATASCO = 4          # turnos suspendidos con la misma parte del mismo país: esa serie descansa y va otro país


def atascadas(clave):
    """{(iso, parte)} que llevan ATASCO turnos o más suspendidas entre los últimos turnos de la cuenta (se guardan 20).
    Del 23 al 25 dic el canal gastó 8 turnos seguidos en «Reino Unido (Parte 2)». Cuando esos turnos quedan atrás, la
    serie vuelve a tocar ella sola."""
    turnos = (privado.leer(os.path.join("estado", "central", f"{clave}.json"), {}) or {}).get("turnos") or []
    nombres, veces = _nombres(), {}
    for t in turnos:
        cual = _pais_y_parte(t, str(t.get("titulo") or ""), nombres)
        if t.get("destino_resultado") == "suspendido" and cual:
            veces[cual] = veces.get(cual, 0) + 1
    return {k for k, n in veces.items() if n >= ATASCO}


def del_arreglo(clave, arreglar):
    """El país y la parte del vídeo que se está arreglando (None si no se sabe): un arreglo rehace ese vídeo
    aunque ahora le toque a otro país."""
    titulo = str((arreglar or {}).get("titulo") or "")
    cual = _pais_y_parte((arreglar or {}).get("guion") or {}, titulo)
    if not cual:
        return None
    iso, parte = cual
    partes = int(((privado.leer(SERIES, {}) or {}).get(iso) or {}).get("partes") or max(2, parte))
    return {"pais": iso, "nombre": cartografo.nombre(iso), "parte": parte, "partes": max(parte, partes),
            "anteriores": [t for t in series(clave).get(iso, {}).get("titulos", []) if t != titulo]}


def siguiente(clave):
    """Lo que toca: {"pais", "nombre", "parte", "partes", "anteriores"}."""
    descansan = atascadas(clave) | _en_la_sala(clave)
    hechas = series(clave)
    nuestras = privado.leer(SERIES, {}) or {}
    for iso, s in nuestras.items():                     # 1. terminar nuestras series (la parte que falte, en orden)
        hecho = max(hechas.get(iso, {}).get("partes") or [0])
        if hecho < int(s.get("partes", PARTES)) and iso not in FUERA and (iso, hecho + 1) not in descansan:
            return {"pais": iso, "nombre": cartografo.nombre(iso), "parte": hecho + 1, "partes": int(s.get("partes", PARTES)),
                    "anteriores": hechas.get(iso, {}).get("titulos", [])}
    for iso, s in hechas.items():                       # 2. las viejas que se quedaron en la Parte 1 acaban en la 2
        if iso not in nuestras and s["partes"] == [1] and iso not in FUERA and (iso, 2) not in descansan:
            return {"pais": iso, "nombre": cartografo.nombre(iso), "parte": 2, "partes": 2, "anteriores": s["titulos"]}
    for iso in ORDEN + sorted(cartografo.mundo()["paises"], key=lambda k: -cartografo.mundo()["paises"][k]["area"]):
        if iso not in hechas and iso not in nuestras and iso not in FUERA and cartografo.existe(iso) \
                and cartografo.tiene_bandera(iso):
            return {"pais": iso, "nombre": cartografo.nombre(iso), "parte": 1, "partes": PARTES, "anteriores": []}
    return {"pais": "ES", "nombre": "España", "parte": 1, "partes": PARTES, "anteriores": []}


def apuntar(clave, eleccion, titulo):
    """Apunta la serie (si empieza una nuestra) y lo que se ha escrito, en el cuaderno del Archivero."""
    if eleccion["parte"] == 1:
        nuestras = privado.leer(SERIES, {}) or {}
        nuestras.setdefault(eleccion["pais"], {"partes": eleccion["partes"], "empezada": privado.ahora()})
        privado.escribir(SERIES, nuestras)
    c = privado.cuaderno("archivero_mapas")
    c.apuntar("serie", {"pais": eleccion["pais"], "parte": eleccion["parte"], "partes": eleccion["partes"],
                        "titulo": titulo, "canal": privado.alias(clave)})
    c.guardar()
