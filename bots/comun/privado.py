"""Acceso a lo privado (repositorio ciudades-memoria, que los turnos sacan en la carpeta de la variable PRIVADO):
configuración de canales, estado para la app y memoria de los robots."""
import datetime as dt
import json
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(RAIZ, "herramientas"))
import memoria  # noqa: E402  (herramientas/memoria.py)


def carpeta():
    return os.environ.get("PRIVADO") or os.path.join(RAIZ, "..", "ciudades-memoria")


def ahora():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def leer(ruta_relativa, defecto=None):
    """Lee un JSON del repositorio privado; si no está o está roto, devuelve el valor por defecto."""
    try:
        with open(os.path.join(carpeta(), ruta_relativa), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return defecto


def escribir(ruta_relativa, datos):
    ruta = os.path.join(carpeta(), ruta_relativa)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)


def config():
    return leer(os.path.join("config", "canales.json"), {"canales": {}, "barrios": {}})


CAMBIOS_ELITE = os.path.join("estado", "elite", "ajustes.json")


def cambios_elite():
    """Lo que la Élite ha cambiado por encima de la configuración: {"canales": {clave: {campo: valor}}, "fabrica":
    {"ruta.con.puntos": valor}}. Se aplica al leer y no toca los ficheros de config/: quitarlo de aquí lo deshace."""
    d = leer(CAMBIOS_ELITE, {}) or {}
    canales = {k: dict(v) for k, v in (d.get("canales") or {}).items()}
    # y lo que ha cambiado el Cerebro (estado/cerebro/ajustes.json), que manda sobre la Élite
    for clave, cambios in ((leer(os.path.join("estado", "cerebro", "ajustes.json"), {}) or {}).get("canales") or {}).items():
        canales.setdefault(clave, {}).update({k: v for k, v in (cambios or {}).items() if not k.startswith("_")})
    return {"canales": canales, "fabrica": d.get("fabrica") or {}}


def ajustes():
    """Ajustes de la fábrica (config/fabrica.json), con valores prudentes si falta alguno y con lo que haya cambiado la
    Élite por encima."""
    base = {"subidas_por_dia": 8, "videos_por_ronda": 3, "dias_maximos": 30, "cola_maxima": 4,
            "pendientes_por_barrio": 3, "minutos_por_ronda": 150, "prioridad": []}
    base.update(leer(os.path.join("config", "fabrica.json"), {}) or {})
    for ruta, valor in cambios_elite()["fabrica"].items():
        nodo = base
        partes = str(ruta).split(".")
        for parte in partes[:-1]:
            if not isinstance(nodo.get(parte), dict):
                nodo[parte] = {}
            else:
                nodo[parte] = dict(nodo[parte])
            nodo = nodo[parte]
        nodo[partes[-1]] = valor
    return base


NOTA_MINIMA = 90          # la de siempre si no hay escalera en config/fabrica.json


def nota_minima(cuando=None):
    """La nota mínima para publicar HOY. La decide el dueño con una escalera en config/fabrica.json:
    "nota_minima_escalera": [{"desde": "AAAA-MM-DD", "nota": 80}, {"desde": ..., "nota": 90}, ...]. Vale el último
    escalón cuya fecha ya ha llegado. Nadie más la toca (ni la Élite ni el Cerebro)."""
    hoy = (cuando or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%d")
    try:
        escalera = (leer(os.path.join("config", "fabrica.json"), {}) or {}).get("nota_minima_escalera") or []
        validos = sorted((str(e["desde"]), int(e["nota"])) for e in escalera if isinstance(e, dict) and "desde" in e)
        nota = NOTA_MINIMA
        for desde, n in validos:
            if desde <= hoy:
                nota = n
        return nota
    except Exception:
        return NOTA_MINIMA


def canal(clave):
    """Un canal de YouTube o un barrio (cuenta de TikTok/Instagram), con su clave y su destino."""
    cfg = config()
    if clave in cfg.get("canales", {}):
        datos = dict(cfg["canales"][clave], destino="youtube")
    elif clave in cfg.get("barrios", {}):
        datos = dict(cfg["barrios"][clave], destino="parasubir")
        datos.setdefault("nombre", clave)
    else:
        # sin nombres: este mensaje sale en los registros públicos de GitHub
        raise SystemExit(f"No conozco ese canal o barrio. Canales: {', '.join(cfg.get('canales', {}))}; "
                         f"barrios: del barrio-1 al barrio-{len(cfg.get('barrios', {}))}")
    datos.update(cambios_elite()["canales"].get(clave) or {})      # lo que la Élite ha cambiado en esta cuenta
    datos["clave"] = clave
    return datos


def cuaderno(robot):
    os.environ.setdefault("MEMORIA_DIR", os.path.join(carpeta(), "memoria"))
    return memoria.Cuaderno(robot)


def guardar_estado(ruta_relativa, datos):
    """Deja el estado de un robot o de un canal en estado/ del repositorio privado (lo copia a la app una ronda de Claude)."""
    ruta = os.path.join(carpeta(), "estado", ruta_relativa)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    datos = dict(datos, actualizado=ahora())
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)


def titulos_recientes(clave, cuantos=40):
    """Títulos ya hechos en ese canal (los nuestros y los que dejó programados la fábrica antigua), para no repetir."""
    propios = leer(os.path.join("estado", "titulos", f"{clave}.json"), []) or []
    if cuantos >= 10_000:
        return propios
    revision = leer(os.path.join("estado", "canales", f"{clave}.json"), {}) or {}
    antiguos = [p["titulo"] for p in revision.get("programados", [])]
    if revision.get("ultimo_publicado"):
        antiguos.append(revision["ultimo_publicado"]["titulo"])
    vistos, lista = set(), []
    for t in antiguos + propios:
        if t not in vistos:
            vistos.add(t)
            lista.append(t)
    return lista[-cuantos:]


def intentados(clave, dias=3):
    """Títulos de los vídeos de este canal que ya pasaron por el Juzgado estos días (también los suspendidos), para no
    repetir el mismo tema una y otra vez (los jueces lo castigan como «muy visto»)."""
    import datetime as _dt
    import glob
    vistos, hoy = [], _dt.datetime.now(_dt.timezone.utc)
    for d in range(dias, -1, -1):
        dia = (hoy - _dt.timedelta(days=d)).strftime("%Y%m%d")
        for ruta in sorted(glob.glob(os.path.join(carpeta(), "estado", "juzgado", "juicios", f"{dia}-*.json"))):
            try:
                j = json.load(open(ruta, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if j.get("canal") == clave and j.get("titulo") and j["titulo"] not in vistos:
                vistos.append(j["titulo"])
    return vistos[-40:]


# palabras que salen en casi cualquier título y no dicen de qué va el vídeo
_VACIAS = {"shorts", "gta", "este", "esta", "esto", "para", "pero", "como", "cual", "cuál", "quién", "quien", "todo", "todos",
           "todas", "tiene", "tienes", "puedes", "sabías", "sabes", "seis", "cinco", "contra", "versus", "según", "desde",
           "hasta", "sobre", "entre", "real", "reales", "vida", "juego", "juegos", "jugar", "jugando", "vídeo", "video",
           "oculto", "oculta", "ocultos", "ocultas", "secreto", "secretos", "mejor", "gana", "realista", "comparativa",
           "duelo", "tres", "ronda", "rondas", "juntos", "mira", "nuevo", "nueva", "función", "hace", "hacer", "dice", "jugadores", "jugador"}


def palabras_tema(titulo):
    """Las palabras que dicen de qué va un título, en corto («criminales» y «criminal» son la misma): sin emojis,
    hashtags, números de una o dos cifras ni palabras que salen en todos."""
    limpio = re.sub(r"#\w+", " ", str(titulo or "").lower())
    return {p[:5] for p in re.findall(r"\w+", limpio)
            if p not in _VACIAS and (len(p) >= 4 or (p.isdigit() and len(p) >= 3))}


def temas_repetidos(clave, dias=3, veces=2):
    """(títulos intentados estos días, palabras que ya han salido en `veces` o más de esos vídeos). Mira los turnos de la
    cuenta, también los suspendidos; un arreglo o una confirmación del mismo vídeo no cuenta otra vez."""
    import datetime as _dt
    desde = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M:%SZ")
    turnos = (leer(os.path.join("estado", "central", f"{clave}.json"), {}) or {}).get("turnos") or []
    titulos = [t["titulo"] for t in turnos if t.get("titulo") and str(t.get("terminado") or "") >= desde
               and int(t.get("version") or 1) == 1 and not t.get("confirmacion") and not t.get("prueba")]
    cuenta = {}
    for t in titulos:
        for p in palabras_tema(t):
            cuenta[p] = cuenta.get(p, 0) + 1
    return list(dict.fromkeys(titulos)), {p for p, n in cuenta.items() if n >= veces}


def exitos(clave, cuantos=6):
    """Los vídeos de la cuenta del dueño que más visitas han tenido: lo que el Contador de redes lee cada 3 horas de su
    TikTok (estado/redes/contador.json) y, si aún no hay, la foto fija de estado/referencias/<alias>-tiktok.json. Así los
    guionistas ven siempre lo que está funcionando de verdad, y también lo que menos (para no repetirlo)."""
    videos = ((leer(os.path.join("estado", "redes", "contador.json"), {}) or {}).get("videos") or {}).get(clave) or \
        (leer(os.path.join("estado", "referencias", f"{alias(clave)}-tiktok.json"), {}) or {}).get("videos") or []
    videos = sorted((v for v in videos if isinstance(v, dict) and v.get("visitas")), key=lambda v: -v["visitas"])
    def linea(v):
        return f"- {v['visitas']:,} visitas · {v.get('segundos', '?')} s · {str(v.get('titulo'))[:110]}".replace(",", ".")
    texto = "\n".join(linea(v) for v in videos[:cuantos])
    if len(videos) >= cuantos + 3:
        texto += "\nLos que MENOS (no hagas más como estos):\n" + "\n".join(linea(v) for v in videos[-3:])
    return texto


def descartes(clave, cuantos=8):
    """Lo que el dueño ha descartado en «Para subir» de esta cuenta, con su motivo: lo suyo manda más que cualquier nota."""
    import glob
    vistos = {}
    for ruta in sorted(glob.glob(os.path.join(carpeta(), "parasubir", "*.json"))):
        try:
            with open(ruta, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if d.get("barrio") == clave and d.get("estado") == "descartado" and d.get("titulo"):
            vistos[d["titulo"]] = f"- «{str(d['titulo'])[:80]}» (nota {d.get('nota', '-')}): {str(d.get('motivo') or 'sin motivo')[:120]}"
    return "\n".join(list(vistos.values())[-cuantos:])


def apuntar_titulo(clave, titulo):
    ruta = os.path.join(carpeta(), "estado", "titulos", f"{clave}.json")
    lista = titulos_recientes(clave, 10_000)
    lista.append(titulo)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(lista[-500:], f, ensure_ascii=False, indent=1)


def _por_id(*listas, clave="id"):
    vistos, salida = {}, []
    for lista in listas:
        for x in lista or []:
            k = x.get(clave) if isinstance(x, dict) else json.dumps(x, sort_keys=True, ensure_ascii=False)
            if k is None:
                k = json.dumps(x, sort_keys=True, ensure_ascii=False)
            if k in vistos:
                salida[vistos[k]] = x          # gana la versión más nueva (la nuestra va después)
            else:
                vistos[k] = len(salida)
                salida.append(x)
    return salida


def _fusionar_capturas(suyo, nuestro):
    """La cola del Investigador de webs (estado/capturas/cola.json): el Cerebro apunta pedidos y el turno de capturas
    cambia su estado y sus cuentas. De cada pedido gana la versión más avanzada: un estado final no vuelve atrás; si no,
    la de más intentos (así lo colgado que vuelve a «pendiente» gana a la copia vieja «en_curso»), después la tocada más
    tarde y después la del estado más avanzado. Dominios: el mayor castigo y el mayor número de fallos. Uso: el máximo
    de cada cifra de cada día («capturas» y «devueltas»: solo se suman, nunca se restan, así que el máximo no pierde
    nada; solo lo cuenta el turno, uno a la vez)."""
    rango = {"pendiente": 0, "en_curso": 1}             # los demás estados son finales

    def peso(p):
        final = p.get("estado") not in rango
        return final, int(p.get("intentos") or 0), str(p.get("cambiado") or ""), 2 if final else rango[p.get("estado")]

    pedidos = {}
    for p in (suyo.get("pedidos") or []) + (nuestro.get("pedidos") or []):
        if not isinstance(p, dict) or not p.get("id"):
            continue
        antes = pedidos.get(p["id"])
        mas, menos = (p, antes or {}) if antes is None or peso(p) >= peso(antes) else (antes, p)
        pedidos[p["id"]] = dict(menos, **mas)
    dominios = {}
    for lado in (suyo, nuestro):
        for d, v in (lado.get("dominios") or {}).items():
            if not isinstance(v, dict):
                continue
            a = dominios.get(d) or {}
            junto = dict(a, **v)
            junto["fallos"] = max(int(a.get("fallos") or 0), int(v.get("fallos") or 0))
            for k in ("vetado_hasta", "ultima"):
                junto[k] = max(str(a.get(k) or ""), str(v.get(k) or "")) or None
            if a and str(a.get("vetado_hasta") or "") > str(v.get("vetado_hasta") or ""):
                junto["motivo"] = a.get("motivo")
            if a.get("del_dueno") or v.get("del_dueno"):
                junto["del_dueno"] = True
            dominios[d] = junto
    uso = {}
    for lado in (suyo, nuestro):
        for dia, cuentas in (lado.get("uso") or {}).items():
            for k, n_ in (cuentas or {}).items():
                uso.setdefault(dia, {})[k] = max(uso.get(dia, {}).get(k, 0), n_)
    junto = dict(suyo, **nuestro)

    def numero(p):
        cifras = str(p.get("id"))[4:]
        return int(cifras) if cifras.isdigit() else 0
    junto.update(pedidos=sorted(pedidos.values(), key=numero), dominios=dominios, uso=uso,
                 modelos_vetados=dict(suyo.get("modelos_vetados") or {}, **(nuestro.get("modelos_vetados") or {})),
                 ultimo=max(int(suyo.get("ultimo") or 0), int(nuestro.get("ultimo") or 0)),
                 actualizado=max(str(suyo.get("actualizado") or ""), str(nuestro.get("actualizado") or "")))
    return junto


def _fusionar_conexiones(suyo, nuestro):
    """Las conexiones de redes (estado/redes/conexiones.json): las tocan «Conectar redes» y la lectura de Instagram, que
    no van en la misma cola. De cada cuenta y red gana la entrada cambiada más tarde («cambiado»); con empate, la
    nuestra. Las cuentas que solo están en una versión se quedan."""
    junto = dict(suyo, **nuestro)
    for clave in set(suyo) & set(nuestro):
        a, b = suyo[clave], nuestro[clave]
        if not (isinstance(a, dict) and isinstance(b, dict)):
            continue
        fila = dict(a, **b)
        for red in set(a) & set(b):
            if isinstance(a[red], dict) and isinstance(b[red], dict) and \
                    str(a[red].get("cambiado") or "") > str(b[red].get("cambiado") or ""):
                fila[red] = a[red]
        junto[clave] = fila
    return junto


def fusionar(ruta, suyo, nuestro):
    """Junta dos versiones del mismo JSON cuando dos robots lo han tocado a la vez, sin perder lo de ninguno."""
    if suyo is None:
        return nuestro
    if nuestro is None:
        return suyo
    if ruta == "estado/capturas/cola.json" and isinstance(suyo, dict) and isinstance(nuestro, dict):
        return _fusionar_capturas(suyo, nuestro)
    if ruta == "estado/redes/conexiones.json" and isinstance(suyo, dict) and isinstance(nuestro, dict):
        return _fusionar_conexiones(suyo, nuestro)
    if ruta.startswith("memoria/") and isinstance(suyo, dict) and isinstance(nuestro, dict):
        junto = dict(suyo, **nuestro)
        for k in ("diario", "lecciones", "experimentos"):
            junto[k] = _por_id(suyo.get(k, []), nuestro.get(k, []))
        junto["diario"] = sorted(junto["diario"], key=lambda e: e.get("fecha", ""))
        return junto
    if ruta.startswith("parasubir/") and isinstance(suyo, dict):
        return suyo if suyo.get("estado") in ("subido", "descartado") else nuestro   # lo que marca el dueño manda
    if isinstance(suyo, list) and isinstance(nuestro, list):
        if ruta.startswith("registro/"):
            # cada vídeo, con lo que sepan los dos: si uno le puso una marca (p. ej. «aviso_ia_quitado») y el otro
            # traía una copia vieja sin ella, la marca no se pierde; en lo que digan distinto, gana la nuestra
            previos = {x.get("id"): x for x in suyo if isinstance(x, dict) and x.get("id")}
            nuestro = [dict(previos[x["id"]], **x) if isinstance(x, dict) and x.get("id") in previos else x
                       for x in nuestro]
            return _por_id(suyo, nuestro, clave="id")
        if ruta.startswith("estado/historial/"):
            return sorted(_por_id(suyo, nuestro, clave="fecha"), key=lambda x: x.get("fecha", ""))
        return _por_id(suyo, nuestro)
    if ruta == "estado/claude.json" and isinstance(suyo, dict) and isinstance(nuestro, dict):
        # el gasto de Claude de dos turnos a la vez: cuentan las llamadas de los dos; el aviso, el del más reciente
        nuevo, viejo = (nuestro, suyo) if (nuestro.get("actualizado") or "") >= (suyo.get("actualizado") or "") \
            else (suyo, nuestro)
        junto = dict(viejo, **nuevo)
        junto["gastos"] = sorted(_por_id(suyo.get("gastos", []), nuestro.get("gastos", [])),
                                 key=lambda g: g.get("fecha", ""))
        dias = dict(suyo.get("dias") or {})
        for d, v in (nuestro.get("dias") or {}).items():
            dias[d] = max(dias.get(d, 0), v)
        detalle = {}
        for g in junto["gastos"]:
            detalle[g.get("dia")] = detalle.get(g.get("dia"), 0) + (g.get("usd") or 0)
        dias.update({d: round(v, 4) for d, v in detalle.items()})
        junto["dias"] = dias
        return junto
    if ruta == "estado/obras.json" and isinstance(suyo, dict) and isinstance(nuestro, dict):
        obras = dict(suyo.get("obras") or {})                # cada vídeo, con lo último que se sepa de él
        for k, o in (nuestro.get("obras") or {}).items():
            if k not in obras or str(o.get("actualizado") or "") >= str(obras[k].get("actualizado") or ""):
                obras[k] = o
        junto = {"obras": obras,
                 "actualizado": max(str(suyo.get("actualizado") or ""), str(nuestro.get("actualizado") or ""))}
        pausas = [x.get("pausa") for x in (suyo, nuestro) if isinstance(x.get("pausa"), dict)]
        if pausas:                                           # la pausa (o su final), la última que se apuntó
            junto["pausa"] = max(pausas, key=lambda x: str(x.get("actualizado") or ""))
        return junto
    if ruta == "estado/cadena.json" and isinstance(suyo, dict) and isinstance(nuestro, dict):
        # la cadena de IA gratis: lo que cada línea ha visto agotado se suma (gana la fecha más lejana) y el uso, lo mayor
        junto = dict(suyo, **nuestro)
        junto["agotados"] = dict(suyo.get("agotados") or {})
        for k, hasta in (nuestro.get("agotados") or {}).items():
            junto["agotados"][k] = max(str(hasta), str(junto["agotados"].get(k) or ""))
        uso = {}
        for lado in (suyo, nuestro):
            for dia, servicios in (lado.get("uso") or {}).items():
                for servicio, cuenta in servicios.items():
                    antes = uso.setdefault(dia, {}).setdefault(servicio, {})
                    for k, n_ in cuenta.items():
                        antes[k] = max(antes.get(k, 0), n_)
        junto["uso"] = uso
        junto["llaves_malas"] = dict(suyo.get("llaves_malas") or {}, **(nuestro.get("llaves_malas") or {}))
        return junto
    if ruta == "estado/cine/sesiones.json" and isinstance(suyo, dict) and isinstance(nuestro, dict):
        # cuatro líneas juzgan a la vez y cada una apunta su sesión del Cine: se juntan todas (las 40 últimas)
        sesiones = {x.get("id"): x for x in (suyo.get("sesiones") or []) + (nuestro.get("sesiones") or []) if x.get("id")}
        return {"sesiones": sorted(sesiones.values(), key=lambda x: str(x.get("fecha") or ""))[-40:],
                "actualizado": max(str(suyo.get("actualizado") or ""), str(nuestro.get("actualizado") or ""))}
    if ruta == "estado/cuota.json" and isinstance(suyo, dict) and isinstance(nuestro, dict):
        if suyo.get("dia") != nuestro.get("dia"):          # el libro de un día nuevo gana entero
            return max(suyo, nuestro, key=lambda c: c.get("dia") or "")
        junto = dict(suyo, **nuestro)
        for k in ("subidas", "intentos"):                  # las subidas de los dos turnos cuentan
            junto[k] = max(suyo.get(k) or 0, nuestro.get(k) or 0)
        otros = dict(suyo.get("otros") or {})
        for quien, unidades in (nuestro.get("otros") or {}).items():
            otros[quien] = max(otros.get(quien, 0), unidades)
        junto["otros"] = otros
        junto["agotada_hasta"] = max([x for x in (suyo.get("agotada_hasta"), nuestro.get("agotada_hasta")) if x] or [None])
        return junto
    if ruta == "estado/clips/para_grabar.json" and isinstance(suyo, dict) and isinstance(nuestro, dict):
        # la lista de clips la tocan el Buscador (momentos nuevos), el Comisario (grabado por el dueño) y la fábrica
        # (usado o descartado): de cada momento gana la versión más avanzada, sin perder datos de la otra
        orden = {"por_grabar": 0, "grabado": 1, "usado": 2, "descartado": 2}
        momentos = {}
        for m in (suyo.get("momentos") or []) + (nuestro.get("momentos") or []):
            antes = momentos.get(m.get("codigo"))
            if antes is None:
                momentos[m.get("codigo")] = m
                continue
            mas, menos = (m, antes) if orden.get(m.get("estado"), 0) >= orden.get(antes.get("estado"), 0) else (antes, m)
            junto = dict(menos, **mas)
            junto["suspensos"] = max(int(antes.get("suspensos") or 0), int(m.get("suspensos") or 0))
            momentos[m.get("codigo")] = junto
        junto = dict(suyo, **nuestro)
        junto["momentos"] = sorted(momentos.values(), key=lambda x: -(x.get("nota") or 0))
        return junto
    if ruta == "estado/clips/videoteca.json" and isinstance(suyo, dict) and isinstance(nuestro, dict):
        tomas = {}
        for t in (suyo.get("tomas") or []) + (nuestro.get("tomas") or []):
            antes = tomas.get(t.get("id"))
            if antes:
                junto = dict(antes)
                junto.update(t)
                junto["usos"] = max(int(antes.get("usos") or 0), int(t.get("usos") or 0))
                junto["ultimo_uso"] = max(antes.get("ultimo_uso") or "", t.get("ultimo_uso") or "") or None
                t = junto
            tomas[t.get("id")] = t
        junto = dict(suyo)
        junto.update(nuestro)
        junto["tomas"] = list(tomas.values())
        return junto
    if ruta == "estado/influencers/recetas.json" and isinstance(suyo, dict) and isinstance(nuestro, dict):
        canales = {}              # la receta del Recetario, la del Radar y la del Ojeador van cada una a lo suyo
        for clave in set(suyo.get("canales") or {}) | set(nuestro.get("canales") or {}):
            a, b = (suyo.get("canales") or {}).get(clave) or {}, (nuestro.get("canales") or {}).get(clave) or {}
            base = dict(b if (b.get("fecha") or "") >= (a.get("fecha") or "") else a)
            for parte in ("radar", "ojeador", "entrenador"):
                partes = [x[parte] for x in (a, b) if x.get(parte)]
                if partes:
                    base[parte] = max(partes, key=lambda r: r.get("fecha") or "")
            canales[clave] = base
        junto = dict(suyo, **nuestro)
        junto["canales"] = canales
        return junto
    if isinstance(suyo, dict) and isinstance(nuestro, dict) and ruta.startswith("estado/central/"):
        junto = dict(suyo, **nuestro)
        junto["turnos"] = sorted(_por_id(suyo.get("turnos", []), nuestro.get("turnos", []), clave="empezado"),
                                 key=lambda t: t.get("empezado", ""))[-20:]
        return junto
    return nuestro


def git_guardar(mensaje, intentos=5):
    """Guarda en el repositorio privado lo que han cambiado los robots (commit + push, con reintentos). Si otro turno
    ha tocado los mismos ficheros a la vez, junta las dos versiones (fusionar) en vez de perder nada."""
    import subprocess
    import time
    c = carpeta()

    def git(*args, texto=True):
        return subprocess.run(["git", "-C", c, *args], capture_output=True, text=texto)

    git("add", "-A", "--", ".", ":(exclude)*.mp4", ":(exclude)*.mp3", ":(exclude)*.webp")
    if git("diff", "--cached", "--quiet").returncode != 0:
        git("commit", "-q", "-m", mensaje)
    for i in range(intentos):
        if git("rev-list", "--count", "@{u}..HEAD").stdout.strip() in ("0", ""):
            if git("fetch", "-q").returncode == 0 and git("rev-list", "--count", "@{u}..HEAD").stdout.strip() == "0":
                return True
        if git("pull", "-q", "--rebase").returncode == 0 and git("push", "-q").returncode == 0:
            return True
        git("rebase", "--abort")
        if git("fetch", "-q").returncode != 0:
            time.sleep(5 * (i + 1))
            continue
        cambiados = [f for f in git("diff", "--name-only", "@{u}...HEAD").stdout.split() if f]
        nuestros = {}
        for f in cambiados:                      # en bytes: puede haber vídeos (las pruebas guardan su mp4)
            r = git("show", f"HEAD:{f}", texto=False)
            nuestros[f] = r.stdout if r.returncode == 0 else None
        git("reset", "-q", "--hard", "@{u}")
        for f, texto in nuestros.items():
            ruta = os.path.join(c, f)
            if texto is None:                    # lo habíamos borrado nosotros (por ejemplo, un vídeo de la cola ya subido)
                if os.path.exists(ruta):
                    os.remove(ruta)
                continue
            if f.endswith(".json"):
                try:
                    suyo = json.load(open(ruta, encoding="utf-8")) if os.path.exists(ruta) else None
                    texto = json.dumps(fusionar(f, suyo, json.loads(texto.decode("utf-8"))), ensure_ascii=False,
                                       indent=1).encode("utf-8")
                except ValueError:
                    pass
            os.makedirs(os.path.dirname(ruta) or c, exist_ok=True)
            with open(ruta, "wb") as fh:
                fh.write(texto)
        git("add", "-A", "--", ".", ":(exclude)*.mp4", ":(exclude)*.mp3", ":(exclude)*.webp")
        for f in nuestros:                       # lo que ya iba en el commit (un vídeo de prueba) sigue yendo
            if f.endswith((".mp4", ".mp3", ".webp")) and nuestros[f] is not None:
                git("add", "-f", f)
        git("commit", "-q", "-m", f"{mensaje} (juntado con otro turno)")
        if git("push", "-q").returncode == 0:
            return True
        time.sleep(5 * (i + 1))
    print("No he podido guardar en el repositorio privado: lo intentará la siguiente ronda.", flush=True)
    return False


# --- Lo que sale en los registros de GitHub es PÚBLICO: los barrios (cuentas de TikTok/Instagram) salen con un alias
# («barrio-2») y los nombres de los canales, con su clave. ---
def _barrios():
    return sorted(config().get("barrios", {}))


def alias(clave):
    b = _barrios()
    return f"barrio-{b.index(clave) + 1}" if clave in b else clave


def resolver(nombre):
    """Del alias a la clave de verdad («barrio-2» → la cuenta), para las peticiones que llegan por el repo público."""
    import re
    m = re.fullmatch(r"barrio-(\d+)", nombre.strip())
    b = _barrios()
    if m and 0 < int(m.group(1)) <= len(b):
        return b[int(m.group(1)) - 1]
    return nombre.strip()


def limpiar(texto):
    import re
    cfg = config()
    for clave, b in cfg.get("barrios", {}).items():
        palabras = {clave, b.get("cuenta", ""), b.get("nombre", ""), re.sub(r"[^a-z0-9]+", "-", clave.lower()).strip("-")}
        for p in sorted((x for x in palabras if x), key=len, reverse=True):
            texto = re.sub(re.escape(p), alias(clave), texto, flags=re.IGNORECASE)
    for clave, c in cfg.get("canales", {}).items():
        if c.get("nombre"):
            texto = texto.replace(c["nombre"], clave)
    return texto
