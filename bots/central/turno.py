"""Turno de un canal (o de un barrio de TikTok/Instagram) en la Ciudad Central.

El Reportero trae fuentes si el canal las necesita, el Escritor escribe, el Locutor pone la voz, el Dibujante dibuja, el
Montador monta y el Juez de guardia juzga. Después:
- canal de YouTube: el Subidor lo programa en su hueco (o lo deja en la cola si hoy no hay cupo);
- barrio: se deja en la bandeja «Para subir» con su texto para que lo suba el dueño.
Cada robot apunta en su cuaderno lo que ha hecho, y el estado queda en el repositorio privado para la app.

En los registros de GitHub (que son públicos) solo sale la clave del canal y el paso; títulos y nombres van solo al
repositorio privado.

Uso:  python bots/central/turno.py --canal terror [--hora 2026-12-01T20:00:00Z] [--prueba] [--salida carpeta]
      python bots/central/turno.py --peticion peticiones/prueba.json --prueba --salida privado/pruebas
"""
import argparse
import asyncio
import copy
import datetime as dt
import inspect
import json
import re
import os
import shutil
import sys
import traceback

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "herramientas"))
from bots.central import a_mano  # noqa: E402
from bots.central import clips, dibujante, escritor, fotografo, huecos, montador, parasubir, reportero, subidor, videoteca  # noqa: E402
from bots.comun import ia, privado  # noqa: E402
from bots.juzgado import espera as sala_espera  # noqa: E402
from bots.juzgado import juez_guardia, jurado, sala_ideas, tribunal  # noqa: E402
from bots.coliseo import coliseo  # noqa: E402
from bots.central import obras  # noqa: E402
from bots.estudio import archivero_mapas  # noqa: E402
from bots.estudio import estudio as estudio_animacion  # noqa: E402
import voz as locutor  # noqa: E402  (herramientas/voz.py)

ROBOTS = ("reportero_gta6", "escritor", "locutor", "dibujante", "montador", "juez_guardia", "subidor", "publicador")
# Cada canal tiene su especialista: el mismo motor, pero con su propio cuaderno (memoria) y su puesto en la app.
REPORTERO = {"gta": "reportero_gta6", "curios": "cazador_datos", "versus": "comparador"}
EN_BARRIO = {"escritor": "guionista", "montador": "editor_video"}       # en TikTok/Instagram trabajan el guionista y el editor
EN_MAPAS = {"dibujante": "dibujante_mapas", "escritor": "archivero_mapas"}


def puestos(clave, canal):
    """Qué robot hace cada paso en este canal o barrio (para su cuaderno y para la app)."""
    nombres = {r: r for r in ROBOTS}
    nombres["reportero_gta6"] = REPORTERO.get(clave, "cazador_datos" if canal["destino"] == "parasubir" else "reportero_gta6")
    if canal["destino"] == "parasubir":
        nombres.update(EN_BARRIO)
    if clave == "mapas":
        nombres.update(EN_MAPAS)
    return nombres
CON_FUENTES = ("noticias", "datos", "versus")


class _Hecho(Exception):
    """El turno ya está terminado (lo ha hecho el estudio de animación)."""


def _apuntar_tomas(g):
    """Que el siguiente vídeo no repita las mismas tomas mientras este espera en la Sala."""
    if g.get("tomas_usadas"):
        try:
            videoteca.apuntar_usos(g["tomas_usadas"], aprobado=False)
        except Exception:
            pass


def _serie(g):
    """El país y la parte de un vídeo de mapas, para apuntarlos en el turno (su título no lleva «(Parte N)»)."""
    return {k: g[k] for k in ("pais", "parte") if g.get("formato") == "bolas" and g.get(k)}


def _apuntar_parte(g, resumen):
    """La parte ya subida (o en la cola) no vuelve a tocar. Nunca para el turno."""
    if _serie(g) and resumen.get("destino_resultado") in ("subido", "en_cola"):
        try:
            archivero_mapas.hecha(g)
        except Exception:
            pass


def _a_la_sala(v, paso, resumen, clave, video, g, segundos, id_guion=None, **extra):
    """Un juez suplente da por bueno el vídeo: se guarda en la Sala de espera hasta que lo confirme un juez de primera.
    Devuelve True si queda guardado (el turno acaba ahí, sin suspenso y sin tirar nada)."""
    try:
        sala_espera.guardar(clave, video, g, v, segundos, id_guion=id_guion, obra=resumen.get("obra"), extra=extra)
    except Exception as e:
        paso("juez_guardia", f"no he podido guardar el vídeo en la sala de espera ({type(e).__name__}): espera sin él")
        return False
    _apuntar_tomas(g)
    nota = v.get("nota_suplente", "-")
    paso("juez_guardia", f"el juez suplente lo da por bueno ({nota}/100), pero nada sale sin un juez de primera: el "
         "vídeo se queda en la Sala de espera hasta que lo confirme", f"el juez suplente lo da por bueno ({nota}/100): "
         "espera la confirmación de un juez de primera")
    resumen.update(titulo=g.get("titulo"), destino_resultado="espera_juez", resultado="hecho", nota_suplente=nota,
                   segundos=round(segundos, 1))
    return True


def _sin_juzgar_a_la_sala(v, paso, resumen, clave, video, g, segundos, id_guion=None, **extra):
    """Ningún juez contesta y el vídeo ya está montado: se guarda en la Sala de espera, sin nota, y lo juzga un juez de
    primera en cuanto lo haya. Antes se tiraba (25 dic: 14 de 28 turnos de los canales de clips). True si queda guardado."""
    try:
        if not sala_espera.cabe_sin_juzgar(clave):
            return False
        sala_espera.guardar(clave, video, g, v, segundos, id_guion=id_guion, obra=resumen.get("obra"),
                            extra=dict(extra, sin_juzgar=True))
    except Exception as e:
        paso("juez_guardia", f"no he podido guardar el vídeo en la sala de espera ({type(e).__name__}): espera sin él")
        return False
    _apuntar_tomas(g)
    paso("juez_guardia", "no hay juez ahora (la IA no contesta): el vídeo ya montado se guarda en la Sala de espera y lo "
         "juzga un juez de primera en cuanto lo haya")
    resumen.update(titulo=g.get("titulo"), destino_resultado="espera_juez", resultado="hecho", sin_juzgar=True,
                   segundos=round(segundos, 1))
    for campo in ("veredicto", "nota", "consejo", "juicio", "juicio_app", "fallos", "tribunal"):
        resumen.pop(campo, None)               # son del intento anterior, no de este vídeo
    return True


def _sin_juez(v, a, paso, sala=None):
    """Si no ha habido quien juzgue (la IA no contesta), el turno espera: ni segundo intento, ni suspenso, ni se tira.
    `sala`: lo que hace falta para guardar el vídeo si un juez suplente lo ha dado por bueno (ver _a_la_sala)."""
    if v.get("veredicto") != "sin_juicio" or a.prueba:
        return
    if v.get("preaprobado") and sala and _a_la_sala(v, paso, **sala):
        raise _Hecho()
    if not v.get("preaprobado") and sala and _sin_juzgar_a_la_sala(v, paso, **sala):
        raise _Hecho()
    paso("juez_guardia", "no hay juez ahora (la IA no contesta): el vídeo no se puede juzgar; espera a la siguiente ronda")
    raise ia.SinIA("no hay juez ahora: el vídeo se queda sin juzgar y espera a la siguiente ronda")


def _voz_al_aprobar(canal):
    """¿Esta cuenta graba primero con la voz gratis y solo paga la buena (ElevenLabs) cuando el vídeo vale? (El dueño,
    26 nov: así los suspensos no gastan créditos.)"""
    return bool(canal.get("voz_al_aprobar")) and str(canal.get("voz") or "").startswith("eleven:")


def _voz_buena(clave, canal, g, imagenes, trabajo, video, paso):
    """El vídeo aprobado se vuelve a montar con la voz buena (ElevenLabs, con el modelo que diga la cuenta). Mismo
    guion y mismas fotos: solo cambia la voz. Si ElevenLabs no puede, se queda el vídeo con la voz gratis."""
    if not _voz_al_aprobar(canal) or g.get("voz_motor") == "elevenlabs":
        return video
    carpeta = os.path.join(trabajo, "voz_buena")
    try:
        paso("locutor", "el vídeo vale: graba la voz buena (solo se paga la de los vídeos que salen)",
             "el vídeo vale: graba la voz buena")
        asyncio.run(locutor.generar(g["narracion"], str(canal["voz"]).partition("|")[0], canal.get("velocidad", "+10%"),
                                    "+0Hz", carpeta, modelo=canal.get("voz_modelo")))
        if locutor.MOTOR.get("motor") != "elevenlabs":
            paso("locutor", "la voz buena no ha podido: se queda la voz gratis")
            return video
        locutor.apretar(carpeta, hueco_max=0.9) if canal.get("narrador") == "show" else locutor.apretar(carpeta)
        nuevo = montador.montar(g, imagenes, os.path.join(carpeta, "voz.mp3"), os.path.join(carpeta, "palabras.json"),
                                video[:-4] + "-v.mp4",
                                ambiente=None if juez_guardia.sin_musica(canal) else montador.musica.ambiente_de(canal))
        _voz_de_pago(g, canal)
        return nuevo
    except Exception as e:
        paso("locutor", f"la voz buena no ha podido ({type(e).__name__}): se queda la voz gratis")
        return video


def _voz_de_pago(g, canal):
    """Apunta con qué voz ha salido el vídeo y, si es la de ElevenLabs en su plan gratis, la nombra en los textos (lo
    pide ese plan). Igual que hace el estudio de animación."""
    g["voz_motor"] = locutor.MOTOR.get("motor", "edge")
    if g["voz_motor"] == "elevenlabs" and canal.get("eleven_gratis", True):
        for campo in ("texto_tiktok", "texto_instagram", "descripcion"):
            if g.get(campo) and "elevenlabs.io" not in g[campo]:
                g[campo] = f"{g[campo].rstrip()}\n🎙️ Voz: elevenlabs.io"


def _ideas_con_fotos(propuestas, paso):
    """De las ideas de una cuenta de biografías, solo las de personas con fotos libres bastantes (se mira ANTES de
    gastar guion y voz). Devuelve (ideas que valen, personas sin fotos)."""
    valen, sin = [], []
    for idea in propuestas:
        persona = str(idea.get("persona") or "").strip()
        if persona and fotografo.hay_fotos(persona) >= fotografo.MIN_DISTINTAS:
            valen.append(idea)
        else:
            sin.append(persona or "?")
    paso("dibujante", f"fotos libres: {len(valen)} de {len(propuestas)} ideas tienen bastantes")
    return valen, sin


def de_fuera(error):
    """Fallos que no son del código: la IA sin cupo o saturada, o el servicio gratis de dibujos caído."""
    e = str(error or "")
    return e.startswith("SinIA") or ("faltan" in e and "dibujos" in e)


def _ensayo(clave, canal, g, paso, a, reescribir):
    """El ensayo del Cerebro antes de grabar: si prevé que el guion no llega, el guionista lo reescribe UNA vez con sus
    cambios. Nunca para un vídeo: si algo falla, sigue el guion que había."""
    if a.prueba:
        return g
    try:
        from bots.cerebro import cerebro
        nota, cambios = cerebro.ensayo(g, canal, clave)
        if not cambios:
            if nota is not None:
                paso("escritor", f"ensayo del Cerebro: prevé {nota}/100; el guion va tal cual")
            return g
        paso("escritor", f"ensayo del Cerebro: prevé {nota}/100; el guionista lo reescribe con sus cambios antes de grabar")
        nuevo = reescribir(cambios)
        if isinstance(nuevo, dict) and nuevo.get("escenas"):
            nuevo["ensayo"] = {"nota_prevista": nota}
            return nuevo
    except Exception as e:
        paso("escritor", f"el ensayo del Cerebro no ha podido ser ({type(e).__name__}): sigue el guion que había")
    return g


def _jurado_guion(clave, canal, g, paso, a, reescribir, alegatos=None, veces=2):
    """El Jurado popular lee el guion ANTES de gastar en voz, dibujos y montaje (lo barato filtra primero). Si lo
    rechaza (9 de 12 o más), el Escritor lo reescribe con lo que han dicho, hasta `veces` veces. Devuelve (guion, vale):
    vale=False si sigue sin convencerles (ese guion no se graba). Sin jurado hoy (tope o sin IA), el guion sigue."""
    donde = "YouTube Shorts" if canal.get("destino", "youtube") == "youtube" else "TikTok e Instagram"
    idioma = {"es": "español", "nl": "neerlandés", "en": "inglés"}.get((canal.get("idioma") or "es")[:2], "español")
    turno_id = f"{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S')}-{privado.alias(clave)}"   # junta los intentos
    for vez in range(veces + 1):
        primera = (g.get("escenas") or [{}])[0]
        gancho = g.get("texto_pantalla") or (primera.get("texto") if isinstance(primera, dict) else str(primera)) or ""
        try:
            v = jurado.deliberar(g, canal, alegatos or {}, {"donde": donde, "idioma": idioma, "gancho": gancho,
                                                            "prueba": a.prueba, "turno": turno_id, "intento": vez + 1})
        except Exception as e:
            paso("jurado_popular", f"hoy no se ha podido reunir ({type(e).__name__}): el guion sigue")
            return g, True
        if not v:
            paso("jurado_popular", "hoy no se reúne (tope del día o sin IA): el guion sigue")
            return g, True
        g["jurado"] = v
        paso("jurado_popular", f"{v['inocente']} inocente y {v['culpable']} culpable"
             + (": lo rechaza" if v["rechaza"] else ": el guion sigue"))
        if not v["rechaza"]:
            return g, True
        if vez == veces:
            return g, False
        razones = "; ".join(x["porque"] for x in v["votos"] if x["voto"] == "culpable")[:500]
        paso("escritor", "el jurado popular lo ha rechazado: lo reescribe con lo que han dicho")
        anterior = v
        g = reescribir(f"\n- (El jurado popular ha rechazado el guion anterior, «{g.get('titulo', '')}», con "
                       f"{v['culpable']} votos en contra: {razones}. Escribe otro distinto que lo corrija.)")
        g.setdefault("jurado_anterior", anterior)
    return g, True


def _alegatos_idea(id_idea):
    """Los alegatos de la Sala de Ideas sobre la idea elegida (para que el jurado los lea)."""
    if not id_idea:
        return {}
    j = privado.leer(os.path.join("estado", "juzgado", "juicios", f"{id_idea}.json"), {}) or {}
    return {"defensa": j.get("defensa", ""), "fiscalia": j.get("fiscalia", "")}


def _coliseo(clave, canal, g, v, paso, a, resumen):
    """El vídeo aprobado (90 o más) pasa por el Coliseo: 8 gladiadores pelean por su título, texto y hashtags.
    Si algo falla, sale con su salida de siempre: el Coliseo nunca para un vídeo aprobado."""
    if v.get("veredicto") != "aprobado":
        return g
    if _titulo_repetido(clave, g.get("titulo")):
        return g        # el título del Escritor ya está publicado: sin torneo, y _destino no lo sube repetido
    try:
        nuevo = coliseo.luchar(clave, canal, g, v, paso=paso, prueba=a.prueba)
    except Exception as e:
        paso("coliseo", f"no ha podido hacer el torneo ({type(e).__name__}): sale con su salida de siempre")
        return g
    if nuevo.get("coliseo") and _titulo_repetido(clave, nuevo.get("titulo")):
        paso("coliseo", "el título campeón ya está publicado en el canal: sale con su salida de siempre")
        return g
    if nuevo.get("coliseo"):
        resumen.update(coliseo=nuevo["coliseo"], titulo=nuevo.get("titulo"))
    return nuevo


def _titulo_repetido(clave, titulo):
    """¿Ese título (sin emojis, #shorts ni mayúsculas) ya está hecho en el canal?"""
    def norma(x):
        x = re.sub(r"#\w+", "", str(x or "").lower())
        return " ".join(re.sub(r"[^\w\s]", " ", x).split())
    n = norma(titulo)
    if not n:
        return False
    try:
        hechos = set(privado.titulos_recientes(clave, 200))
        hechos |= {r.get("titulo") for r in (privado.leer(subidor.REGISTRO, []) or []) if r.get("canal") == clave}
        return any(norma(h) == n for h in hechos if h)
    except Exception:
        return False


def _en_la_sala(clave, titulo):
    """¿Ya espera en la Sala de espera un vídeo de esta cuenta con ese título?"""
    try:
        return bool(titulo) and any((e.get("guion") or {}).get("titulo") == titulo for e in sala_espera._vivos(clave))
    except Exception:
        return False


def _destino(clave, canal, video, g, v, segundos, id_guion, cuadernos, ajustes, paso, a, resumen):
    """Lo que pasa con un vídeo ya juzgado: prueba, suspendido, bandeja «Para subir» o subida a YouTube (o la cola)."""
    if a.prueba:
        paso("subidor", "es una prueba: no se sube nada")
        resumen["destino_resultado"] = "prueba"
        if os.environ.get("ALMACEN_PRUEBAS"):   # el vídeo de prueba va a la estantería «pruebas», no al historial
            resumen["video_prueba"] = parasubir.almacen.guardar("pruebas", video)
    elif v["veredicto"] != "aprobado":
        paso("subidor", f"no llega a la nota que pide el dueño ({v.get('total', '-')}/100): no se sube")
        resumen["destino_resultado"] = "suspendido"
    elif _titulo_repetido(clave, g.get("titulo")):
        # el Escritor a veces repite un título ya publicado: un duplicado no se sube (26 nov, en la Sala de gta)
        paso("subidor", f"«{g.get('titulo')}» ya está publicado en el canal: no se sube un vídeo repetido",
             "el título ya está publicado en el canal: no se sube repetido")
        resumen.update(destino_resultado="suspendido", motivo="título repetido")
    elif canal["destino"] == "parasubir":
        ids = parasubir.dejar(clave, canal, video, g, segundos, v)
        cuadernos["publicador"].apuntar("para_subir", {"barrio": clave, "documentos": ids, "guion": id_guion})
        privado.apuntar_titulo(clave, g["titulo"])
        paso("publicador", f"en la bandeja «Para subir»: {', '.join(ids)}", f"en la bandeja ({len(ids)} redes)")
        resumen.update(destino_resultado="para_subir", documentos=ids)
    else:
        hora = huecos.fecha(a.hora) if a.hora else None
        if not hora:
            registro_subidas = privado.leer(subidor.REGISTRO, []) or []
            revision = privado.leer(os.path.join("estado", "canales", f"{clave}.json"), {})
            cola = subidor.en_cola()
            hora = huecos.siguiente(canal["horas"], huecos.ocupados(revision, registro_subidas, cola, clave),
                                    dias_maximos=ajustes["dias_maximos"])
        if hora and subidor.hay_cupo(ajustes):
            r = subidor.subir(clave, canal, video, g, hora)
            paso("subidor", f"{r['resultado']}: {r['mensaje']}", f"{r['resultado']} (código {r['codigo']})")
            resumen.update(destino_resultado=r["resultado"], hora=r.get("hora"), url=r.get("url"))
            cuadernos["subidor"].apuntar("subida", {"canal": clave, "guion": id_guion, "codigo": r["codigo"],
                                                    "hora": r.get("hora"), "video": r.get("id")})
            if r["resultado"] != "subido":
                nombre = subidor.encolar(clave, video, g, r["mensaje"], v)
                paso("subidor", f"guardado en la cola: {nombre}", "guardado en la cola")
                resumen.update(destino_resultado="en_cola", motivo=r["mensaje"], codigo=r["codigo"])
        else:
            motivo = "no hay hueco en los próximos días" if not hora else "hoy no queda cupo de subidas"
            nombre = subidor.encolar(clave, video, g, motivo, v)
            paso("subidor", f"{motivo}: guardado en la cola ({nombre})", f"{motivo}: guardado en la cola")
            resumen.update(destino_resultado="en_cola", motivo=motivo)


def _confirmar(clave, canal, ficha, cuadernos, ajustes, trabajo, paso, resumen, a):
    """Un vídeo de esta cuenta espera en la Sala de espera (un juez suplente lo dio por bueno). Si ahora hay juez de
    primera, lo juzga: aprobado → Coliseo y su destino de siempre; suspendido → fuera (o a arreglar, en el estudio).
    Devuelve True si el turno se acaba aquí; False si la cuenta puede hacer otro vídeo mientras tanto."""
    g = ficha["guion"]
    if _serie(g):                          # los que se guardaron antes del 27 dic llevaban «(Parte N)» en el título
        g["titulo"] = " ".join(archivero_mapas.PARTE.sub(" ", str(g.get("titulo") or "")).split())
    nota_suplente = ficha.get("nota", "-")
    if _serie(g) and archivero_mapas.ya_subida(g):      # se guardaron dos veces la misma parte y la otra ya ha salido
        paso("juez_guardia", "esa parte de la serie ya está subida: no se sube otra casi igual")
        sala_espera.quitar(clave, ficha)
        return False
    esperaba = "sin juzgar" if ficha.get("sin_juzgar") else f"con {nota_suplente}/100 del suplente"

    def sigue_esperando(motivo):
        if not sala_espera.llena(clave):
            paso("juez_guardia", f"«{g.get('titulo', '')}» sigue en la Sala de espera ({motivo}); mientras, la cuenta "
                 "hace otro vídeo", "un vídeo sigue en la Sala de espera; mientras, la cuenta hace otro")
            return False
        paso("juez_guardia", f"{motivo}: la Sala de espera de la cuenta está llena, así que espera al juez de primera "
             "en vez de hacer más vídeos", "la Sala de espera está llena: la cuenta espera al juez de primera")
        resumen.update(titulo=g.get("titulo"), destino_resultado="espera_juez", resultado="hecho",
                       nota_suplente=nota_suplente)
        return True
    if not ia.hay_de_primera("juez"):
        return sigue_esperando("todavía no hay juez de primera")
    paso("juez_guardia", f"hay juez de primera: confirma «{g.get('titulo', '')}», que esperaba {esperaba}",
         f"hay juez de primera: confirma el vídeo que esperaba {esperaba}")
    try:
        video = sala_espera.bajar(ficha, os.path.join(trabajo, "espera"))
    except Exception as e:
        paso("juez_guardia", f"no encuentro el vídeo que esperaba ({type(e).__name__}): se quita de la sala")
        sala_espera.quitar(clave, ficha)
        return False
    v = tribunal.juzgar(video, g, canal, cuadernos["juez_guardia"].para_el_prompt(),
                        os.path.join(trabajo, "juicio-confirmacion"), confirmar=True, publico_previo=ficha.get("publico"))
    if v.get("veredicto") == "sin_juicio":
        return sigue_esperando("el juez de primera no ha contestado")
    sala_espera.quitar(clave, ficha)
    tribunal.nota_suplente(ficha.get("id_suplente"), v)       # el suplente aprende de lo que dice el juez de primera
    segundos, id_guion = float(ficha.get("segundos") or montador.duracion(video)), ficha.get("id_guion")
    version = int(ficha.get("version") or 1)
    v.update(intento=ficha.get("intento", 1), version=version,
             instruccion=None if ficha.get("sin_juzgar") else {"cerebro": ficha.get("suplente"), "total": ficha.get("nota")})
    id_tribunal = tribunal.guardar_juicio(clave, g, v)
    id_juicio = cuadernos["juez_guardia"].apuntar("juicio", {"canal": clave, "guion": id_guion, "confirmacion": True,
                                                             "veredicto": v["veredicto"], "total": v.get("total"),
                                                             "suplente": ficha.get("suplente"), "nota_suplente": ficha.get("nota")})
    if v.get("fallos_graves") and ficha.get("linea") and not a.prueba:      # las pegas del juez de primera también cuentan
        with open(video + ".linea.json", "w", encoding="utf-8") as f:
            json.dump(ficha["linea"], f)
        videoteca.apuntar_pegas(v["fallos_graves"], os.path.join(trabajo, "juicio-confirmacion", "datos.json"),
                                video + ".linea.json", paso)
    if id_guion:
        try:
            cuadernos["escritor"].nota(id_guion, v.get("total"), "nota del Juzgado (juez de primera)", v.get("consejo", ""))
        except Exception:
            pass
    paso("juez_guardia", f"el juez de primera dice: {v['veredicto']} ({v.get('total', '-')}/100) {v.get('consejo', '')}",
         f"el juez de primera dice: {v['veredicto']} ({v.get('total', '-')}/100)")
    resumen.update(titulo=g.get("titulo"), veredicto=v["veredicto"], nota=v.get("total"), consejo=v.get("consejo"),
                   juicio=id_juicio, juicio_app=id_tribunal, segundos=round(segundos, 1), confirmacion=True,
                   nota_suplente=ficha.get("nota"), version=version, formato=g.get("formato"), **_serie(g))
    estudio = bool(ficha.get("estudio"))
    if v["veredicto"] == "aprobado":
        g = _coliseo(clave, canal, g, v, paso, a, resumen)
        _destino(clave, canal, video, g, v, segundos, id_guion, cuadernos, ajustes, paso, a, resumen)
        _apuntar_parte(g, resumen)
        if estudio:
            try:
                estudio_animacion.apuntar(clave, g)
            except Exception:
                pass
    else:
        nota, minimo = v.get("total"), tribunal.minima(canal)
        umbral = int(canal.get("nota_para_arreglar", ajustes.get("nota_para_arreglar", NOTA_PARA_ARREGLAR)))
        versiones = int(ajustes.get("versiones_por_video", VERSIONES))
        if estudio and isinstance(nota, (int, float)) and nota >= umbral and version < versiones:
            try:                # se queda cerca: su versión corregida (con lo que dice el juez de primera), lo siguiente
                arreglar = _para_arreglar(g, v, version + 1, minimo)
                _guardar_arreglo(clave, arreglar)
                resumen["arreglo_pendiente"] = {"version": arreglar.get("version"), "titulo": arreglar.get("titulo")}
            except Exception as e:
                paso("escritor", f"no he podido apuntar el arreglo pendiente ({type(e).__name__})")
        elif g.get("formato") in ("clips", "versus_clips") and not arreglo_pendiente(clave):
            try:                # lo mismo para los de la Videoteca (el 24 dic se tiró un versus con 87)
                arreglar = _arreglo_tomas(g, v, version, _umbral_tomas(canal, ajustes, minimo), versiones, minimo, None)
                if arreglar:
                    _guardar_arreglo(clave, arreglar, tipo="tomas")
                    resumen["arreglo_pendiente"] = {"version": arreglar.get("version"), "titulo": arreglar.get("titulo")}
            except Exception as e:
                paso("escritor", f"no he podido apuntar el arreglo pendiente ({type(e).__name__})")
        paso("subidor", f"el juez de primera no lo aprueba ({v.get('total', '-')}/100): no se sube")
        resumen["destino_resultado"] = "suspendido"
    resumen["resultado"] = "hecho"
    return True


def _toca_hipnotico(clave, canal):
    """El Animador hipnótico hace uno de cada `hipnotico_cada` vídeos del canal (prueba: el Cerebro dirá si funciona)."""
    cada = int(canal.get("hipnotico_cada") or 0)
    if cada < 2:
        return cada == 1
    anteriores = ((privado.leer(os.path.join("estado", "central", f"{clave}.json"), {}) or {}).get("turnos") or [])
    hechos = [t for t in anteriores if t.get("resultado") == "hecho"][-(cada - 1):]
    return len(hechos) >= cada - 1 and not any(t.get("formato") == "hipnotico" for t in hechos)


def _canal_hipnotico(canal):
    """El canal, con lo que necesita el estudio para el formato hipnótico (su voz y su música de siempre)."""
    return dict(canal, formato_estudio="hipnotico", voz_estudio=canal.get("voz_estudio") or canal.get("voz", "es-MX-JorgeNeural"),
                velocidad_estudio=canal.get("velocidad_estudio") or canal.get("velocidad", "+10%"),
                tono_estudio=canal.get("tono_estudio", "+0Hz"),
                musica_estudio=canal.get("musica_estudio") or montador.musica.ambiente_de(canal))


ARREGLOS = os.path.join("estado", "arreglos")      # el vídeo de cada cuenta que espera su versión corregida
NOTA_PARA_ARREGLAR = 72       # desde esta nota, un vídeo suspendido se rehace corrigiendo sus fallos (no se tira)
VERSIONES = 3                 # el vídeo y hasta 2 versiones corregidas; si ni así llega, tema nuevo
CADUCA_ARREGLO = 20           # horas que un arreglo pendiente espera su turno
MARGEN_TOMAS = 5              # canales de la Videoteca: el que se queda a 5 puntos o menos de la nota mínima se arregla


def _guion_a_mano(clave, a):
    """El guion a mano de la cuenta: en un turno de verdad se coge (y se quita de la lista); en una prueba que lo pide
    («a_mano»: true en la petición) solo se mira, para hacer una muestra sin gastarlo."""
    if a.prueba:
        return a_mano.mirar(clave) if getattr(a, "con_mano", False) else None
    g = a_mano.tomar(clave)
    if g:     # copia intacta: si el turno se para antes de juzgarlo, el guion vuelve a la mesa (no se pierde)
        a.mano_sin_juzgar = copy.deepcopy(g)
    return g


def _ruta_arreglo(clave):
    return os.path.join(ARREGLOS, f"{privado.alias(clave)}.json")


def arreglo_pendiente(clave, tipo=None):
    """El vídeo de esta cuenta que se quedó cerca de la nota en el turno anterior y espera su versión corregida
    (None si no hay o si ya es viejo). Lo usa también la fábrica al planear: los arreglos van antes que lo nuevo.
    `tipo`: "tomas" (los de la Videoteca), "estudio" (los animados) o None (cualquiera)."""
    d = privado.leer(_ruta_arreglo(clave), {}) or {}
    if not d.get("guion") or d.get("clave") not in (None, clave):     # el alias puede pasar a otra cuenta: se comprueba
        return None
    if (tipo == "tomas") != (d.get("tipo") == "tomas") and tipo is not None:
        return None
    try:
        hecho = dt.datetime.strptime(d.get("fecha", ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None
    if (dt.datetime.now(dt.timezone.utc) - hecho).total_seconds() > CADUCA_ARREGLO * 3600:
        return None
    return d


def _guardar_arreglo(clave, arreglar, tipo="estudio"):
    """Deja apuntado (o borra, con None) el vídeo que hay que rehacer en el siguiente turno de la cuenta. Al borrar,
    solo borra el de su `tipo`: un turno animado no tira el arreglo pendiente de la Videoteca, ni al revés."""
    if not arreglar:
        antes = privado.leer(_ruta_arreglo(clave), {}) or {}
        if antes.get("guion") and (tipo == "tomas") != (antes.get("tipo") == "tomas"):
            return
    if arreglar:
        antes = privado.leer(_ruta_arreglo(clave), {}) or {}
        misma = antes.get("guion") and antes.get("titulo") == arreglar.get("titulo") and antes.get("version") == arreglar.get("version")
        privado.escribir(_ruta_arreglo(clave), dict(arreglar, clave=clave,
                                                    fecha=antes.get("fecha") if misma else privado.ahora()))
    elif os.path.exists(os.path.join(privado.carpeta(), _ruta_arreglo(clave))):
        privado.escribir(_ruta_arreglo(clave), {"guion": None, "fecha": privado.ahora()})   # ya no hay nada pendiente


def _apuntar_arreglo(clave, arreglar, a, acepta):
    if a.prueba or not acepta:
        return
    try:
        _guardar_arreglo(clave, arreglar)
    except Exception:
        pass


def _para_arreglar(g, v, version, minimo):
    """Lo que necesita el guionista para rehacer el mismo vídeo: el guion que se grabó y lo que le vieron los jueces."""
    veredicto = {k: v.get(k) for k in ("total", "consejo", "fallos_graves", "fiscalia", "defensa", "medidas", "publico")}
    veredicto["votos"] = [{k: x.get(k) for k in ("juez", "nota", "razon")} for x in v.get("votos") or []]
    return {"guion": estudio_animacion.guion_escrito(g), "veredicto": veredicto, "version": version, "minimo": minimo,
            "titulo": g.get("titulo"), "jurado": g.get("jurado")}


def _turno_estudio(clave, canal, cuadernos, nombres, trabajo, paso, resumen, a, lecciones=None, ajustes=None):
    """Turno de una cuenta animada: el estudio hace el vídeo y el Juzgado lo juzga. Si lo suspende por poco, el
    guionista rehace ESE vídeo corrigiendo uno por uno los fallos que le han visto (hasta VERSIONES versiones); si se
    queda lejos, se tira y se hace otro distinto. Lo que no da tiempo a arreglar en este turno queda apuntado y es lo
    primero del siguiente. Devuelve el resumen igual que el turno normal (el «finally» de main lo guarda)."""
    lecciones = lecciones or cuadernos["escritor"].para_el_prompt()
    ajustes = ajustes or privado.ajustes()
    consejo = ""
    intentos = int(canal.get("intentos_estudio", 3))
    umbral = int(canal.get("nota_para_arreglar", ajustes.get("nota_para_arreglar", NOTA_PARA_ARREGLAR)))
    versiones = int(ajustes.get("versiones_por_video", VERSIONES))
    minimo = tribunal.minima(canal)
    _, formato = estudio_animacion.formato_de(canal)
    try:                                           # ¿este formato sabe rehacer un vídeo con sus fallos?
        acepta_arreglo = "arreglar" in inspect.signature(formato.guionizar).parameters
    except (TypeError, ValueError):
        acepta_arreglo = False
    arreglar = None if a.prueba or not acepta_arreglo else arreglo_pendiente(clave, "estudio")   # lo del turno anterior
    aplazado = None                                # el arreglo que espera mientras va primero un guion a mano
    if arreglar and a_mano.cuantos(clave):         # primero los guiones escritos a mano; el arreglo sigue apuntado
        aplazado, arreglar = arreglar, None
    if arreglar and int(arreglar.get("version") or 2) > versiones:
        arreglar = None
    video, sin_juez = None, False
    for intento in range(1, intentos + 1):
        version = int(arreglar.get("version") or 2) if arreglar else 1
        if arreglar:                               # el mismo vídeo, corregido con lo que han dicho los jueces
            nota_antes = (arreglar.get("veredicto") or {}).get("total", "-")
            paso("escritor", f"versión {version} de «{arreglar.get('titulo', '')}» (se quedó en {nota_antes}/100): "
                 "corrige uno por uno los fallos que le vieron los jueces",
                 f"versión {version} del vídeo que se quedó en {nota_antes}/100: corrige sus fallos")
            g0 = formato.guionizar(canal, lecciones, arreglar=arreglar)
            g0.update(cerebro=ia.quien().get("motor", "gemini"), version=version, arreglo_de=arreglar.get("titulo"))
            if arreglar.get("jurado"):             # el Jurado ya votó ese guion: no se reúne otra vez por un arreglo
                g0["jurado"] = arreglar["jurado"]
        elif mano := _guion_a_mano(clave, a):      # un guion que Claude ha escrito a mano para esta cuenta
            paso("escritor", f"guion escrito a mano por Claude: «{mano.get('titulo', '')}»", "guion escrito a mano por Claude")
            g0 = mano
        else:
            paso("escritor", "escribiendo el guion del estudio")
            g0 = formato.guionizar(canal, lecciones + consejo)
            g0["cerebro"] = ia.quien().get("motor", "gemini")
            g0 = _ensayo(clave, canal, g0, paso, a, lambda extra: dict(
                formato.guionizar(canal, lecciones + consejo + extra), cerebro=ia.quien().get("motor", "gemini")))
            g0, vale = _jurado_guion(clave, canal, g0, paso, a,
                                     reescribir=lambda extra: dict(formato.guionizar(canal, lecciones + consejo + extra),
                                                                   cerebro=ia.quien().get("motor", "gemini")))
            if not vale:
                paso("subidor", "el jurado popular no se convence con el guion: no se graba (se ahorran voz y dibujos)")
                resumen.update(titulo=g0.get("titulo"), destino_resultado="suspendido", intento=intento,
                               motivo="el jurado popular rechazó el guion")
                consejo = ("\n- (El jurado popular ha rechazado varias versiones de «" + str(g0.get("titulo", "")) +
                           "»: cambia de tema o de enfoque.)")
                continue
        video, g = estudio_animacion.hacer(canal, lecciones + consejo,
                                           carpeta=os.path.join(trabajo, f"estudio{intento}"),
                                           avisar=lambda t: paso("montador", t), guion=g0)
        for campo in ("version", "arreglo_de"):
            if g0.get(campo) is not None:
                g[campo] = g0[campo]
        g["narracion"] = " ".join(e.get("voz") or e.get("texto", "") for e in g["escenas"])
        g["texto_pantalla"] = g["escenas"][0].get("texto", "")
        id_guion = cuadernos["escritor"].apuntar("guion", {"canal": clave, "titulo": g.get("titulo"),
                                                           "formato": g.get("formato"), "prueba": a.prueba,
                                                           "version": version})
        segundos = montador.duracion(video)
        cuadernos["montador"].apuntar("montaje", {"canal": clave, "guion": id_guion, "segundos": round(segundos, 1),
                                                  "estudio": g.get("formato")})
        audio = os.path.join(trabajo, f"estudio{intento}", "voz.mp3")
        v = tribunal.juzgar(video, g, canal, cuadernos["juez_guardia"].para_el_prompt(),
                            os.path.join(trabajo, f"juicio{intento}"), audio=audio if os.path.exists(audio) else None, prueba=a.prueba)
        if v.get("veredicto") == "sin_juicio" and not a.prueba and v.get("preaprobado") and \
                _a_la_sala(v, paso, resumen, clave, video, g, segundos, id_guion=id_guion, intento=intento,
                           version=version, estudio=True):
            _apuntar_arreglo(clave, aplazado, a, acepta_arreglo)  # esa versión ya no está pendiente (el aplazado, sí)
            raise _Hecho()
        if v.get("veredicto") == "sin_juicio" and not a.prueba and not v.get("preaprobado") and \
                _sin_juzgar_a_la_sala(v, paso, resumen, clave, video, g, segundos, id_guion=id_guion, intento=intento,
                                      version=version, estudio=True):
            _apuntar_arreglo(clave, aplazado, a, acepta_arreglo)
            raise _Hecho()
        if v.get("veredicto") == "sin_juicio" and not a.prueba:
            # no hay juez ahora (ni la IA gratis ni la de pago): nada sale sin juicio y no cuenta como suspenso
            paso("juez_guardia", "no hay juez ahora (la IA no contesta): el vídeo no se puede juzgar; la cuenta espera")
            sin_juez = True
            break
        a.mano_sin_juzgar = None                # ya tiene veredicto: el guion a mano no vuelve a la mesa
        v["intento"] = intento                  # la app enseña «Intento 2» a partir del segundo
        v["version"] = version                  # y «versión corregida» cuando es el mismo vídeo arreglado
        id_tribunal = tribunal.guardar_juicio(clave, g, v, prueba=a.prueba)
        id_juicio = cuadernos["juez_guardia"].apuntar("juicio", {"canal": clave, "guion": id_guion,
                                                                 "veredicto": v["veredicto"], "total": v.get("total")})
        cuadernos["escritor"].nota(id_guion, v.get("total"), "nota del Juzgado", v.get("consejo", ""))
        paso("juez_guardia", f"{v['veredicto']} ({v.get('total', '-')}/100) {v.get('consejo', '')}",
             f"{v['veredicto']} ({v.get('total', '-')}/100)")
        resumen.update(titulo=g.get("titulo"), veredicto=v["veredicto"], nota=v.get("total"), consejo=v.get("consejo"),
                       juicio=id_juicio, juicio_app=id_tribunal, segundos=round(segundos, 1), intento=intento,
                       formato=g.get("formato"), version=version, **_serie(g))
        if v["veredicto"] == "aprobado" or a.prueba:
            arreglar = None
            _apuntar_arreglo(clave, aplazado, a, acepta_arreglo)
            break
        nota = v.get("total")
        anterior = ((arreglar or {}).get("veredicto") or {}).get("total")
        if acepta_arreglo and isinstance(nota, (int, float)) and nota >= umbral and version < versiones:
            if arreglar and isinstance(anterior, (int, float)) and nota < anterior:
                # el arreglo ha salido peor: se vuelve a partir de la versión buena, sabiendo qué no repetir
                arreglar = dict(arreglar, version=version + 1,
                                no_repetir=(arreglar.get("no_repetir") or []) + [str(v.get("consejo") or "")[:300]])
            else:
                arreglar = _para_arreglar(g, v, version + 1, minimo)
            _apuntar_arreglo(clave, arreglar, a, acepta_arreglo)
            if intento < intentos:
                paso("juez_guardia", f"se queda en {nota}/100: no se tira, se rehace corrigiendo lo que han visto los "
                     f"jueces (versión {version + 1})")
            continue
        arreglar = None
        _apuntar_arreglo(clave, aplazado, a, acepta_arreglo)
        consejo = (f"\n- (El Juzgado ha suspendido el intento anterior, «{g.get('titulo', '')}», con "
                   f"{v.get('total', '-')}/100: {v.get('consejo', '')} "
                   + " ".join(f"{x.get('juez')}: {str(x.get('razon'))[:200]}" for x in (v.get("votos") or [])[:3])
                   + " Haz otro vídeo distinto que no tenga esos fallos.)")
        if intento < intentos:
            paso("juez_guardia", "suspendido y lejos de la nota: se tira y se hace otro distinto con lo aprendido")
    if not a.prueba and acepta_arreglo:        # lo que quede por arreglar es lo primero del siguiente turno de la cuenta
        try:
            _guardar_arreglo(clave, arreglar or aplazado)
            if arreglar or aplazado:
                pend = arreglar or aplazado
                resumen["arreglo_pendiente"] = {"version": pend.get("version"), "titulo": pend.get("titulo")}
        except Exception as e:
            paso("escritor", f"no he podido apuntar el arreglo pendiente ({type(e).__name__})")
    if sin_juez:
        resumen.pop("destino_resultado", None)          # no es un suspenso: es una espera
        raise ia.SinIA("no hay juez ahora: el vídeo se queda sin juzgar y la cuenta espera a la siguiente ronda")
    if video is None:          # el jurado popular rechazó todos los guiones: no se ha grabado nada
        paso("subidor", "el jurado popular rechazó todos los guiones: hoy no se graba nada (se ahorran voz y dibujos)")
        resumen.update(destino_resultado="suspendido", resultado="hecho")
        return resumen
    g = _coliseo(clave, canal, g, v, paso, a, resumen)
    if a.prueba:
        paso("subidor", "es una prueba: no se sube nada")
        resumen["destino_resultado"] = "prueba"
        if os.environ.get("ALMACEN_PRUEBAS"):
            resumen["video_prueba"] = parasubir.almacen.guardar("pruebas", video, f"{os.path.basename(trabajo)}.mp4")
    elif v["veredicto"] != "aprobado":
        if arreglar:
            paso("subidor", f"se queda en {v.get('total', '-')}/100: su versión corregida es lo primero del siguiente "
                 "turno")
        else:
            paso("subidor", f"no llega a la nota que pide el dueño ({v.get('total', '-')}/100): se tira, no se sube")
        resumen["destino_resultado"] = "suspendido"
    elif canal.get("destino") != "parasubir":        # un canal de YouTube con un formato del estudio (p. ej. hipnótico)
        _destino(clave, canal, video, g, v, segundos, id_guion, cuadernos, ajustes, paso, a, resumen)
        _apuntar_parte(g, resumen)
        estudio_animacion.apuntar(clave, g)
    else:
        ids = parasubir.dejar(clave, canal, video, g, segundos, v)
        cuadernos["publicador"].apuntar("para_subir", {"barrio": clave, "documentos": ids, "guion": id_guion})
        privado.apuntar_titulo(clave, g.get("titulo", ""))
        estudio_animacion.apuntar(clave, g)
        paso("publicador", f"en la bandeja «Para subir»: {', '.join(ids)}", f"en la bandeja ({len(ids)} redes)")
        resumen.update(destino_resultado="para_subir", documentos=ids)
    resumen["resultado"] = "hecho"
    return resumen


def _lecciones_escritor(clave, cuadernos):
    """Lo que ha aprendido el Escritor y la receta de los Influencers (Radar, Ojeador y Entrenador) para este canal."""
    receta = (privado.leer(os.path.join("estado", "influencers", "recetas.json"), {}) or {}).get("canales", {}).get(clave)
    lecciones = cuadernos["escritor"].para_el_prompt()
    if receta:
        lecciones += "\n- (Receta de los Influencers, de lo que funciona ahora) " + json.dumps(
            {k: v for k, v in receta.items() if k not in ("fecha", "basada_en")}, ensure_ascii=False)
    try:                       # lo que el dueño ha descartado manda más que la nota del Juzgado
        tirados = privado.descartes(clave)
        if tirados:
            lecciones += ("\n- (EL DUEÑO HA DESCARTADO estos vídeos de esta cuenta aunque tuvieran buena nota; no hagas "
                          "más con ese tema, ese enfoque ni ese estilo, y busca algo claramente distinto)\n" + tirados)
        funciona = privado.exitos(clave)
        if funciona:
            lecciones += "\n- (Lo que más visitas le ha dado de verdad a esta cuenta; haz más como lo de arriba)\n" + funciona
    except Exception:
        pass
    try:                       # el plan del Cerebro para el próximo vídeo de esta cuenta (va lo último: es lo más fresco)
        from bots.cerebro import cerebro
        lecciones += cerebro.receta(clave)
    except Exception:
        pass
    return lecciones


def _turno_clip(clave, canal, m, cuadernos, ajustes, trabajo, paso, resumen, a, lecciones):
    """Turno con un clip con licencia libre (CC BY) que el dueño ha grabado y subido en la app. El Portero de clips mira
    que solo salga el juego (recorta o descarta), el Escritor lo narra mirando unas fotos, el Jurado popular vota la
    narración, el Locutor pone la voz y el Montador de clips monta el Short. Después, como todos: Juzgado, Coliseo y
    subida, con el crédito del creador en la descripción."""
    resumen.update(clip=m.get("codigo"), formato="clip")
    paso("montador", f"clip {m.get('codigo')} grabado por el dueño: lo bajo del buzón", "bajando el clip grabado")
    ruta = clips.bajar(m, os.path.join(trabajo, "clip"))
    if m.get("en_videoteca"):            # el Archivero ya lo pasó por el Portero y lo guardó limpio
        toma = next((t for t in videoteca.tomas() if t["id"] == m.get("codigo")), {})
        rev = {"vale": True, "bandas": None, "recorte": None, "sonido": bool(toma.get("sonido")), "problemas": [],
               "fotos": clips.fotos(ruta, os.path.join(trabajo, "clip", "fotos"), cuantas=5)}
        paso("portero_clips", "ya estaba limpio en la videoteca")
    else:
        paso("portero_clips", "mirando que solo salga el juego")
        rev = clips.revisar(ruta, os.path.join(trabajo, "clip", "portero"), m)
        cuadernos["portero_clips"].apuntar("revision", {"canal": clave, "clip": m.get("codigo"), "vale": rev["vale"],
                                                        "recorte": bool(rev["recorte"]), "bandas": bool(rev["bandas"]),
                                                        "sonido": rev["sonido"], "problemas": rev["problemas"]})
    if not rev["vale"]:
        motivo = "sale algo del creador y no se puede quitar: " + (", ".join(rev["problemas"]) or "sin detalle")
        paso("portero_clips", motivo, "el clip no vale: sale algo del creador")
        if not a.prueba:
            clips.descartar(m, motivo[:300])
        resumen.update(destino_resultado="suspendido", motivo="el Portero de clips lo ha descartado", resultado="hecho")
        return
    if not m.get("en_videoteca"):
        paso("portero_clips", ("recorto lo que no es juego; " if rev["recorte"] else "")
             + ("quito las bandas negras; " if rev["bandas"] else "")
             + ("dejo el sonido del juego bajito" if rev["sonido"] else "quito el sonido del clip y pongo música propia"))
    largo = clips._segundos(ruta)
    vistas = rev["fotos"][::2] or rev["fotos"]        # 3 de las 5 fotos (principio, medio y final), ya recortadas
    reglas_juez = cuadernos["juez_guardia"].para_el_prompt() + "\n- " + clips.REGLA
    hoy = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d-%H%M")
    aviso_juez, v, video, segundos, id_guion = "", {}, None, 0.0, None
    for intento in (1, 2):
        if intento == 2:
            paso("escritor", "segunda oportunidad: lo reescribe con el consejo del Juez")
        paso("escritor", "escribiendo la narración del clip")
        g = dict(clips.guionizar(canal, m, lecciones + aviso_juez, segundos=largo, imagenes=vistas),
                 cerebro=ia.quien().get("motor", "gemini"))
        g, vale = _jurado_guion(clave, canal, g, paso, a, reescribir=lambda extra: dict(
            clips.guionizar(canal, m, lecciones + aviso_juez + extra, segundos=largo, imagenes=vistas),
            cerebro=ia.quien().get("motor", "gemini")))
        if not vale:
            paso("subidor", "el jurado popular no se convence con la narración: no se graba (se ahorra la voz)")
            resumen.update(titulo=g.get("titulo"), destino_resultado="suspendido",
                           motivo="el jurado popular rechazó el guion", resultado="hecho")
            if not a.prueba:
                clips.tras_juicio(m, False)
            return
        clips.guardar_guion(trabajo, g)
        id_guion = cuadernos["escritor"].apuntar("guion", {"canal": clave, "titulo": g["titulo"], "clip": m.get("codigo"),
                                                           "prueba": a.prueba})
        paso("escritor", f"«{g['titulo']}»", "narración lista")

        paso("locutor", f"grabando la voz ({canal.get('voz')})", "grabando la voz")
        asyncio.run(locutor.generar(g["narracion"], canal.get("voz", "es-MX-JorgeNeural"), canal.get("velocidad", "+10%"),
                                    "+0Hz", trabajo))
        quitado = locutor.apretar(trabajo)
        _voz_de_pago(g, canal)
        cuadernos["locutor"].apuntar("voz", {"canal": clave, "guion": id_guion, "silencio_quitado": quitado})
        paso("locutor", f"voz lista ({quitado} s de silencios quitados)")

        paso("montador", "montando el Short con el clip")
        video = clips.montar(ruta, g, os.path.join(trabajo, "voz.mp3"), os.path.join(trabajo, "palabras.json"),
                             os.path.join(trabajo, f"{hoy}-{clave}.mp4"), revision=rev,
                             ambiente=montador.musica.ambiente_de(canal))
        segundos = montador.duracion(video)
        cuadernos["montador"].apuntar("montaje", {"canal": clave, "guion": id_guion, "segundos": round(segundos, 1),
                                                  "clip": m.get("codigo")})
        paso("montador", f"vídeo de {segundos:.1f} s")

        paso("juez_guardia", "juzgando el vídeo")
        v = tribunal.juzgar(video, g, canal, reglas_juez, os.path.join(trabajo, f"juicio{intento}"),
                            audio=os.path.join(trabajo, "voz.mp3"), prueba=a.prueba)
        _sin_juez(v, a, paso)      # el clip del dueño no va a la Sala de espera: solo empieza con juez de primera
        v["intento"] = intento
        id_tribunal = tribunal.guardar_juicio(clave, g, v, prueba=a.prueba)
        id_juicio = cuadernos["juez_guardia"].apuntar("juicio", {"canal": clave, "guion": id_guion, "clip": m.get("codigo"),
                                                                 "veredicto": v["veredicto"], "total": v.get("total")})
        cuadernos["escritor"].nota(id_guion, v.get("total"), "nota del Juez de guardia", v.get("consejo", ""))
        paso("juez_guardia", f"{v['veredicto']} ({v.get('total', '-')}/100) {v.get('consejo', '')}",
             f"{v['veredicto']} ({v.get('total', '-')}/100)")
        resumen.update(titulo=g["titulo"], veredicto=v["veredicto"], nota=v.get("total"), consejo=v.get("consejo"),
                       juicio=id_juicio, segundos=round(segundos, 1), intento=intento, fallos=v.get("fallos_graves"),
                       tribunal=v.get("tribunal"), juicio_app=id_tribunal)
        if v["veredicto"] == "aprobado" or a.prueba or not ajustes.get("segunda_oportunidad", True):
            break
        aviso_juez = (f"\n- (Juez de guardia, sobre la versión anterior, suspendida con {v.get('total', '-')}/100) "
                      f"{v.get('consejo', '')} Fallos: {', '.join(v.get('fallos_graves') or []) or 'ninguno grave'}. "
                      "Escribe una narración distinta que lo corrija.)")
    g = _coliseo(clave, canal, g, v, paso, a, resumen)
    _destino(clave, canal, video, g, v, segundos, id_guion, cuadernos, ajustes, paso, a, resumen)
    if not a.prueba:
        clips.tras_juicio(m, v.get("veredicto") == "aprobado", nota=v.get("total"), titulo=g.get("titulo"),
                          destino=resumen.get("destino_resultado"))
    resumen["resultado"] = "hecho"


def _aviso_temas(clave):
    """Para el Escritor: los vídeos que ya ha intentado estos días. El 24 dic, curios hizo nueve veces seguidas el del
    «perfil criminal», todos suspendidos: solo se le enseñaban los títulos publicados."""
    titulos, _ = privado.temas_repetidos(clave)
    if not titulos:
        return ""
    return ("\n- (YA INTENTADOS ESTOS DÍAS en esta cuenta: no repitas su tema ni su enfoque, aunque ese tema haya ido bien "
            "antes; busca otra cosa del juego) " + "; ".join(f"«{t}»" for t in titulos[-20:]))


def _ideas_nuevas(clave, canal, lecciones, contexto, paso):
    """Las ideas para la Sala, sin las que repiten un tema ya intentado dos veces estos días. Si todas repiten, se piden
    otras una vez; si siguen repitiendo, valen las que haya: ninguna cuenta se queda sin vídeo por esto."""
    propuestas = escritor.ideas(canal, lecciones, privado.titulos_recientes(clave), contexto)
    _, gastadas = privado.temas_repetidos(clave)

    def frescas(lista):
        return [i for i in lista if not privado.palabras_tema(i.get("titulo")) & gastadas]
    if not gastadas or not propuestas:
        return propuestas
    buenas = frescas(propuestas)
    if not buenas:
        paso("escritor", "las ideas repiten un tema ya intentado estos días: propone otras")
        vistas = "; ".join(f"«{i.get('titulo')}»" for i in propuestas)
        try:
            otras = escritor.ideas(canal, lecciones + f"\n- (Estas ideas NO valen, están repetidas: {vistas}. Propón "
                                   "temas que no tengan nada que ver.)", privado.titulos_recientes(clave), contexto)
        except ia.SinIA:
            otras = []
        buenas = frescas(otras)
    return buenas or propuestas


def _turno_tomas(clave, canal, cuadernos, ajustes, trabajo, paso, resumen, a, lecciones, fuentes, lista):
    """Turno de un canal de GTA con la Videoteca: el Escritor escribe a partir de las tomas de juego de verdad (cada
    escena enseña lo que dice la voz) y el Montador las corta en planos de 2-3 s; en GTA 5 contra GTA 6, pantalla
    partida por rondas. Después, como todos: Jurado popular, voz, Juzgado, Coliseo y subida."""
    disponibles = videoteca.disponibles(canal)
    resumen.update(formato="versus_clips" if canal.get("tipo") == "versus" else "clips", tomas=len(disponibles))
    paso("escritor", f"esta vez con clips de verdad: {len(disponibles)} tomas en la videoteca")
    catalogo = "TOMAS DE JUEGO DISPONIBLES (el vídeo solo puede enseñar esto):\n" + videoteca.catalogo(
        disponibles, maximo=40 if canal.get("tipo") == "versus" else 30)
    # el que se queda cerca de la nota mínima no se tira: se rehace ESE vídeo corrigiendo lo que vieron los jueces
    minimo = tribunal.minima(canal)
    umbral = _umbral_tomas(canal, ajustes, minimo)
    versiones = int(ajustes.get("versiones_por_video", VERSIONES))
    arreglar = None if a.prueba else arreglo_pendiente(clave, "tomas")    # lo que quedó del turno anterior
    if arreglar and int(arreglar.get("version") or 2) > versiones:
        arreglar = None
    idea, id_idea = None, None
    ya_vistos = _aviso_temas(clave)
    if arreglar:
        paso("escritor", f"primero, arreglar «{arreglar.get('titulo', '')}» (se quedó en "
             f"{(arreglar.get('veredicto') or {}).get('total', '-')}/100)", "primero, arreglar el vídeo que se quedó cerca")
    elif ajustes.get("sala_ideas", True):
        try:
            propuestas = _ideas_nuevas(clave, canal, lecciones + ya_vistos,
                                       f"{fuentes}\n\n{catalogo}" if fuentes else catalogo, paso)
            idea, id_idea = sala_ideas.elegir(clave, canal, propuestas, tribunal._pruebas(clave, canal))
            paso("escritor", f"la Sala de Ideas eligió «{(idea or {}).get('titulo')}» de {len(propuestas)}",
                 f"la Sala de Ideas eligió 1 de {len(propuestas)}")
        except Exception as e:
            paso("escritor", f"sin Sala de Ideas hoy ({type(e).__name__})")
    reglas_juez = cuadernos["juez_guardia"].para_el_prompt() + "\n- " + clips.REGLA
    hoy = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d-%H%M")
    aviso_juez, v, video, segundos, id_guion, g = "", {}, None, 0.0, None, {}
    version = 1
    for intento in (1, 2):
        version = int(arreglar.get("version") or 2) if arreglar else 1
        if arreglar:
            paso("escritor", f"versión {version}: retoca el mismo vídeo, solo lo que le quitó puntos")
            g = videoteca.guionizar(canal, disponibles, lecciones, privado.titulos_recientes(clave), fuentes, idea,
                                    arreglar=arreglar)
            if g.get("retoque"):
                resumen["retoque"] = g["retoque"]
            g.update(version=version, arreglo_de=arreglar.get("titulo"))
            vale = True                    # el Jurado ya dio por bueno ese guion: no se reúne otra vez por un arreglo
        else:
            if intento == 2:
                paso("escritor", "segunda oportunidad: lo reescribe con el consejo del Juez")
            paso("escritor", "escribiendo el guion con las tomas")
            g = videoteca.guionizar(canal, disponibles, lecciones + ya_vistos + aviso_juez,
                                    privado.titulos_recientes(clave), fuentes, idea)
            g, vale = _jurado_guion(clave, canal, g, paso, a, alegatos=_alegatos_idea(id_idea),
                                    reescribir=lambda extra: videoteca.guionizar(
                                        canal, disponibles, lecciones + ya_vistos + aviso_juez + extra,
                                        privado.titulos_recientes(clave), fuentes, idea))
        if not vale:
            paso("subidor", "el jurado popular no se convence con el guion: no se graba (se ahorra la voz)")
            resumen.update(titulo=g.get("titulo"), destino_resultado="suspendido",
                           motivo="el jurado popular rechazó el guion", resultado="hecho")
            return
        if lista:
            reportero.apuntar_usadas(clave, lista, g.get("fuentes_usadas"))
        json.dump(g, open(os.path.join(trabajo, "guion.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        id_guion = cuadernos["escritor"].apuntar("guion", {"canal": clave, "titulo": g["titulo"], "idea": g.get("idea"),
                                                           "formato": g["formato"], "tomas": g["tomas_usadas"],
                                                           "prueba": a.prueba})
        paso("escritor", f"«{g['titulo']}» ({len(g['escenas'])} escenas con {len(g['tomas_usadas'])} tomas)",
             f"guion listo ({len(g['escenas'])} escenas con {len(g['tomas_usadas'])} tomas)")

        paso("locutor", f"grabando la voz ({canal.get('voz')})", "grabando la voz")
        asyncio.run(locutor.generar(g["narracion"], canal.get("voz", "es-MX-JorgeNeural"), canal.get("velocidad", "+10%"),
                                    "+0Hz", trabajo))
        quitado = locutor.apretar(trabajo)
        _voz_de_pago(g, canal)
        cuadernos["locutor"].apuntar("voz", {"canal": clave, "guion": id_guion, "silencio_quitado": quitado})
        paso("locutor", f"voz lista ({quitado} s de silencios quitados)")

        paso("montador", f"bajando {len(g['tomas_usadas'])} tomas de la videoteca y montando")
        rutas = videoteca.bajar(g["tomas_usadas"], os.path.join(trabajo, "tomas"))
        video = videoteca.montar(g, rutas, os.path.join(trabajo, "voz.mp3"), os.path.join(trabajo, "palabras.json"),
                                 os.path.join(trabajo, f"{hoy}-{clave}.mp4"), ambiente=montador.musica.ambiente_de(canal))
        segundos = montador.duracion(video)
        cuadernos["montador"].apuntar("montaje", {"canal": clave, "guion": id_guion, "segundos": round(segundos, 1),
                                                  "formato": g["formato"], "tomas": g["tomas_usadas"]})
        paso("montador", f"vídeo de {segundos:.1f} s con clips de verdad")

        paso("juez_guardia", "juzgando el vídeo")
        v = tribunal.juzgar(video, g, canal, reglas_juez, os.path.join(trabajo, f"juicio{intento}"),
                            audio=os.path.join(trabajo, "voz.mp3"), prueba=a.prueba)
        try:
            _sin_juez(v, a, paso, sala=dict(resumen=resumen, clave=clave, video=video, g=g, segundos=segundos,
                                            id_guion=id_guion, intento=intento, version=version))
        except _Hecho:                      # esta versión ya espera juez en la Sala: no queda nada por arreglar
            if arreglar and not a.prueba:
                _guardar_arreglo(clave, None, tipo="tomas")
            raise
        v["intento"] = intento
        v["version"] = version
        if v.get("fallos_graves") and not a.prueba:     # la toma sucia que vio el juez no vuelve al siguiente vídeo
            videoteca.apuntar_pegas(v["fallos_graves"], os.path.join(trabajo, f"juicio{intento}", "datos.json"),
                                    video + ".linea.json", paso)
        id_tribunal = tribunal.guardar_juicio(clave, g, v, prueba=a.prueba)
        id_juicio = cuadernos["juez_guardia"].apuntar("juicio", {"canal": clave, "guion": id_guion,
                                                                 "veredicto": v["veredicto"], "total": v.get("total")})
        cuadernos["escritor"].nota(id_guion, v.get("total"), "nota del Juez de guardia", v.get("consejo", ""))
        paso("juez_guardia", f"{v['veredicto']} ({v.get('total', '-')}/100) {v.get('consejo', '')}",
             f"{v['veredicto']} ({v.get('total', '-')}/100)")
        resumen.update(titulo=g["titulo"], veredicto=v["veredicto"], nota=v.get("total"), consejo=v.get("consejo"),
                       juicio=id_juicio, segundos=round(segundos, 1), intento=intento, fallos=v.get("fallos_graves"),
                       tribunal=v.get("tribunal"), juicio_app=id_tribunal, juicio_idea=id_idea, version=version)
        arreglar = None if v["veredicto"] == "aprobado" or a.prueba else _arreglo_tomas(g, v, version, umbral, versiones,
                                                                                         minimo, arreglar)
        if v["veredicto"] == "aprobado" or a.prueba or not ajustes.get("segunda_oportunidad", True):
            break
        if arreglar:
            paso("juez_guardia", f"se queda en {v.get('total')}/100, cerca de la nota: no se tira, se rehace corrigiendo "
                 f"lo que han visto los jueces (versión {arreglar['version']})")
            continue
        aviso_juez = (f"\n- (Juez de guardia, sobre la versión anterior, suspendida con {v.get('total', '-')}/100) "
                      f"{v.get('consejo', '')} Fallos: {', '.join(v.get('fallos_graves') or []) or 'ninguno grave'}. "
                      "Escribe un guion distinto que lo corrija.)")
    if not a.prueba:                    # lo que quede por arreglar es lo primero del siguiente turno de la cuenta
        try:
            _guardar_arreglo(clave, arreglar, tipo="tomas")
            if arreglar:
                resumen["arreglo_pendiente"] = {"version": arreglar.get("version"), "titulo": arreglar.get("titulo")}
        except Exception as e:
            paso("escritor", f"no he podido apuntar el arreglo pendiente ({type(e).__name__})")
    g = _coliseo(clave, canal, g, v, paso, a, resumen)
    _destino(clave, canal, video, g, v, segundos, id_guion, cuadernos, ajustes, paso, a, resumen)
    if v.get("veredicto") == "aprobado" and not a.prueba:
        videoteca.apuntar_usos(g.get("tomas_usadas") or [])
    resumen["resultado"] = "hecho"


def _umbral_tomas(canal, ajustes, minimo):
    """Desde qué nota se arregla un vídeo suspendido de la Videoteca en vez de tirarlo."""
    return minimo - int(canal.get("margen_arreglo_tomas", ajustes.get("margen_arreglo_tomas", MARGEN_TOMAS)))


def _arreglo_tomas(g, v, version, umbral, versiones, minimo, antes):
    """¿Se rehace este vídeo de la Videoteca? Solo si se queda cerca de la nota mínima y quedan versiones. Si un arreglo
    sale peor que el vídeo del que venía, se vuelve a partir del bueno, sabiendo qué no repetir."""
    nota = v.get("total")
    if not isinstance(nota, (int, float)) or version >= versiones or v.get("veredicto") == "sin_juicio":
        return None
    anterior = ((antes or {}).get("veredicto") or {}).get("total")      # el arreglo que se hunde también vuelve al bueno
    if antes and isinstance(anterior, (int, float)) and nota < anterior:
        return dict(antes, version=version + 1,
                    no_repetir=(antes.get("no_repetir") or []) + [str(v.get("consejo") or "")[:300]])
    if nota < umbral:
        return None
    veredicto = {k: v.get(k) for k in ("total", "consejo", "fallos_graves", "fiscalia", "defensa", "publico_resumen")}
    veredicto["votos"] = [{k: x.get(k) for k in ("juez", "nota", "razon")} for x in v.get("votos") or []]
    guion = {k: g.get(k) for k in ("titulo", "texto_pantalla", "escenas", "hashtags", "idea") if g.get(k) is not None}
    guion["descripcion"] = str(g.get("descripcion") or "").split("🎬")[0].strip()      # los créditos se ponen al acabar
    return {"tipo": "tomas", "guion": guion, "veredicto": veredicto, "version": version + 1, "minimo": minimo,
            "titulo": g.get("titulo"), "no_repetir": (antes or {}).get("no_repetir") or []}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--canal")
    p.add_argument("--peticion")
    p.add_argument("--hora", help="hueco donde programarlo (ISO); si no se da, lo calcula")
    p.add_argument("--prueba", action="store_true", help="hace el vídeo pero no lo sube ni lo deja para subir")
    p.add_argument("--salida", default="trabajo")
    p.add_argument("--gratis", action="store_true",
                   help="este turno puede escribirlo la IA gratis aunque la cuenta sea «solo Claude» (canal sin vídeos)")
    p.add_argument("--solo-confirmar", action="store_true",
                   help="el canal ya tiene vídeos de sobra: solo confirma lo que espera en la Sala, sin hacer otro")
    a = p.parse_args(argv)
    peticion = json.load(open(a.peticion, encoding="utf-8")) if a.peticion else {}
    clave = privado.resolver(a.canal or peticion["canal"])
    a.con_mano = bool(peticion.get("a_mano"))      # prueba con el siguiente guion a mano (sin quitarlo de la lista)
    a.voz_buena = bool(peticion.get("voz_buena"))  # prueba que se monta al final con la voz buena aunque no apruebe
    a.mano_sin_juzgar = None                       # el guion a mano cogido en este turno, mientras no tenga veredicto
    canal = privado.canal(clave)
    ajustes = privado.ajustes()
    hoy = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d-%H%M")
    trabajo = os.path.join(a.salida, f"{hoy}-{privado.alias(clave)}")
    os.makedirs(trabajo, exist_ok=True)
    nombres = puestos(clave, canal)
    cuadernos = {r: privado.cuaderno(nombres[r]) for r in ROBOTS}
    registro = []

    en_curso = {"robot": "escritor"}

    en_sala = None if a.prueba else sala_espera.siguiente(clave)   # ¿hay un vídeo esperando a un juez de primera?
    try:
        confirma = bool(en_sala) and ia.hay_de_primera("juez")
    except Exception:
        confirma = False
    id_obra = ((en_sala.get("obra") if confirma else None) or      # la confirmación sigue en la ficha de ese vídeo
               (None if a.prueba else obras.retomar(clave)) or     # sigue en la ficha que se quedó esperando
               f"{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S')}-{privado.alias(clave)}".replace(".", "-"))

    def paso(robot, texto, publico=None):
        if robot in cuadernos:
            en_curso["robot"] = robot
        hora = dt.datetime.now(dt.timezone.utc).strftime('%H:%M:%S')
        registro.append(f"[{hora}] {robot}: {texto}")
        print(privado.limpiar(f"[{hora}] {clave} · {robot}: {publico if publico is not None else texto}"), flush=True)
        if not a.prueba and robot != "turno":  # «Ahora en la fábrica» (la app): qué robot lo tiene y qué hace
            obras.apuntar(id_obra, clave, robot=nombres.get(robot, robot),
                          paso=obras.PASOS.get(nombres.get(robot, robot)) or obras.PASOS.get(robot),
                          detalle=publico if publico is not None else texto, titulo=resumen.get("titulo"))

    resumen = {"canal": clave, "nombre": canal["nombre"], "destino": canal["destino"], "prueba": a.prueba,
               "empezado": privado.ahora(), "obra": id_obra}
    ia.SOLO_CLAUDE = canal.get("guionista") == "claude" and not a.gratis   # la Élite puede pedir que solo escriba Claude
    try:
        if en_sala and _confirmar(clave, canal, en_sala, cuadernos, ajustes, trabajo, paso, resumen, a):
            raise _Hecho()
        sigue_en_sala = False
        try:
            sigue_en_sala = bool(en_sala) and confirma and id_obra == en_sala.get("obra") and any(
                e.get("id") == en_sala.get("id") for e in sala_espera._vivos(clave))
        except Exception:
            pass
        if sigue_en_sala:      # el juez de primera no ha contestado: la tarjeta de ese vídeo vuelve a «en la Sala»
            obras.apuntar(id_obra, clave, titulo=(en_sala.get("guion") or {}).get("titulo"), robot="juez_guardia",
                          paso="juzgado", estado="esperando", en_sala=True,
                          detalle="ya está montado: espera en la Sala de espera a que haya un juez de primera"
                          if en_sala.get("sin_juzgar") else
                          f"el juez suplente lo da por bueno ({en_sala.get('nota', '-')}/100): espera en la "
                          "Sala de espera a que lo confirme un juez de primera")
        if getattr(a, "solo_confirmar", False):
            paso("turno", "este canal ya tiene vídeos para más días de los que pidió el dueño: solo venía a confirmar "
                 "la Sala de espera, no hace vídeo nuevo", "solo venía a confirmar la Sala de espera")
            resumen.update(destino_resultado="espera_juez", resultado="hecho", sin_video_nuevo=True)
            raise _Hecho()
        if sigue_en_sala:      # el vídeo nuevo de este turno lleva su propia tarjeta
            id_obra = obras.retomar(clave) or \
                f"{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S')}-{privado.alias(clave)}".replace(".", "-")
            resumen["obra"] = id_obra
        clip = None if canal.get("estudio") == "animacion" else clips.listo_para(clave)
        if clip and not a.prueba and not ia.hay_de_primera("juez"):
            # el clip que grabó el dueño no se juzga con suplentes: espera a un juez de primera
            if canal.get("tipo") == "clips" or canal.get("solo_con_clip"):
                # un canal que SOLO trabaja con clips de juego no hace otra cosa mientras (antes inventaba historias)
                paso("juez_guardia", "el clip del dueño espera a que haya juez de primera; el canal solo hace vídeos "
                     "con clips, así que espera")
                resumen.update(destino_resultado="espera_juez", resultado="hecho", clip_sin_juez=True)
                raise _Hecho()
            paso("juez_guardia", "el clip del dueño espera a que haya juez de primera; mientras, la cuenta hace su vídeo")
            clip = None
        if clip:                    # el dueño ha grabado un clip para este canal: va antes que nada
            cuadernos["portero_clips"] = privado.cuaderno("portero_clips")
            nombres["portero_clips"] = "portero_clips"
            _turno_clip(clave, canal, clip, cuadernos, ajustes, trabajo, paso, resumen, a,
                        _lecciones_escritor(clave, cuadernos))
            raise _Hecho()
        fuentes, lista = None, []
        if canal.get("tipo") in CON_FUENTES and canal.get("fuentes"):
            paso("reportero_gta6", "buscando fuentes")
            fuentes, lista = reportero.fuentes(clave, canal, registro=lambda t: paso("reportero_gta6", t))
            if not fuentes:
                raise RuntimeError("el Reportero no ha encontrado ninguna fuente hoy")
            cuadernos["reportero_gta6"].apuntar("fuentes", {"canal": clave, "cuantas": len(lista)})
            paso("reportero_gta6", f"{len(lista)} fuentes")

        lecciones_escritor = _lecciones_escritor(clave, cuadernos)   # con la receta de los Influencers
        if canal.get("estudio") == "animacion":     # cuentas de vídeos animados (las del dueño): el estudio de animación
            _turno_estudio(clave, canal, cuadernos, nombres, trabajo, paso, resumen, a, lecciones_escritor)
            raise _Hecho()
        if canal.get("destino") == "youtube" and _toca_hipnotico(clave, canal):   # el Animador hipnótico (uno de cada N)
            paso("escritor", "esta vez, formato hipnótico: bolas de neón con la historia narrada")
            _turno_estudio(clave, _canal_hipnotico(canal), cuadernos, nombres, trabajo, paso, resumen, a,
                           lecciones_escritor, ajustes)
            resumen["formato"] = "hipnotico"
            raise _Hecho()
        if videoteca.suficientes(canal):           # canales de GTA con tomas de juego de verdad: nada de dibujos
            _turno_tomas(clave, canal, cuadernos, ajustes, trabajo, paso, resumen, a, lecciones_escritor, fuentes, lista)
            raise _Hecho()
        idea, id_idea = None, None
        sin_fotos = []
        con_fotos = canal.get("fotos") == "commons"
        mano = _guion_a_mano(clave, a)               # un guion que Claude ha escrito a mano para esta cuenta
        if mano:
            paso("escritor", f"guion escrito a mano por Claude: «{mano.get('titulo', '')}»", "guion escrito a mano por Claude")
        if not mano and (ajustes.get("sala_ideas", True) or con_fotos):     # la Sala de Ideas elige la mejor de 3 antes de gastar
            paso("escritor", "proponiendo ideas a la Sala de Ideas")
            try:
                propuestas = escritor.ideas(canal, lecciones_escritor, privado.titulos_recientes(clave), fuentes)
                if con_fotos:                    # solo valen las personas de las que hay fotos libres bastantes
                    propuestas, sin_fotos = _ideas_con_fotos(propuestas, paso)
                    if not propuestas:           # otra tanda de ideas, sabiendo de quién no hay
                        propuestas = escritor.ideas(canal, lecciones_escritor + "\n- (De estas personas NO hay fotos "
                                                    "libres: " + "; ".join(sin_fotos) + ". Propón otras.)",
                                                    privado.titulos_recientes(clave), fuentes)
                        propuestas, mas = _ideas_con_fotos(propuestas, paso)
                        sin_fotos += mas
                    if not propuestas:
                        paso("subidor", "no hay fotos libres de ninguna de las personas propuestas: hoy no se graba")
                        resumen.update(destino_resultado="suspendido", resultado="hecho",
                                       motivo="no hay fotos libres de las personas propuestas")
                        raise _Hecho()
                if ajustes.get("sala_ideas", True):
                    idea, id_idea = sala_ideas.elegir(clave, canal, propuestas, tribunal._pruebas(clave, canal))
                else:
                    idea = propuestas[0] if propuestas else None
                paso("escritor", f"la Sala de Ideas eligió «{(idea or {}).get('titulo')}» de {len(propuestas)}",
                     f"la Sala de Ideas eligió 1 de {len(propuestas)}")
            except _Hecho:
                raise
            except ia.SinIA:
                if con_fotos:           # sin ideas no se sabe de quién hay fotos: mejor esperar que escribir a ciegas
                    raise
                paso("escritor", "sin Sala de Ideas hoy (SinIA)")
            except Exception as e:      # sin Sala de Ideas, el Escritor sigue solo
                paso("escritor", f"sin Sala de Ideas hoy ({type(e).__name__})")
        aviso_juez = ""
        v = None                         # el veredicto del intento anterior (puede no haberlo si no había fotos)
        for intento in (1, 2):           # si el Juez lo suspende, una segunda oportunidad con su consejo
            if intento == 2:
                a.mano_sin_juzgar = None     # el guion a mano ya se juzgó (o no había fotos de esa persona)
                paso("escritor", "segunda oportunidad: lo reescribe con el consejo del Juez")
            if mano and intento == 1:      # el guion a mano va tal cual (sin ensayo ni Jurado, que lo reescribirían)
                g, vale = mano, True
            else:
                paso("escritor", "escribiendo el guion")
                try:
                    g = escritor.escribir(canal, lecciones_escritor + aviso_juez,
                                          privado.titulos_recientes(clave), fuentes, idea=idea)
                except ia.SinIA:
                    # el guion a mano suspendió y no queda IA para reescribirlo: vuelve a la mesa, no se pierde
                    if mano and intento == 2 and not a.prueba and a_mano.devolver(clave, mano, v):
                        paso("escritor", "no queda IA para la segunda oportunidad: el guion a mano vuelve a la mesa "
                             "para otro turno", "el guion a mano vuelve a la mesa para otro turno")
                    raise
                g = _ensayo(clave, canal, g, paso, a, lambda extra: escritor.escribir(
                    canal, lecciones_escritor + aviso_juez + extra, privado.titulos_recientes(clave), fuentes, idea=idea))
                g, vale = _jurado_guion(clave, canal, g, paso, a, alegatos=_alegatos_idea(id_idea),
                                        reescribir=lambda extra: escritor.escribir(
                                            canal, lecciones_escritor + aviso_juez + extra,
                                            privado.titulos_recientes(clave), fuentes, idea=idea))
            if not vale:
                paso("subidor", "el jurado popular no se convence con el guion: no se graba (se ahorran voz y dibujos)")
                resumen.update(titulo=g.get("titulo"), destino_resultado="suspendido",
                               motivo="el jurado popular rechazó el guion", resultado="hecho")
                raise _Hecho()
            if lista:
                reportero.apuntar_usadas(clave, lista, g.get("fuentes_usadas"))
            json.dump(g, open(os.path.join(trabajo, "guion.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            id_guion = cuadernos["escritor"].apuntar("guion", {"canal": clave, "titulo": g["titulo"], "idea": g.get("idea"),
                                                               "prueba": a.prueba})
            paso("escritor", f"«{g['titulo']}» ({len(g['escenas'])} escenas)", f"guion listo ({len(g['escenas'])} escenas)")

            imagenes = None
            if canal.get("fotos") == "commons":       # biografías: fotos libres de verdad, antes de gastar en la voz
                paso("dibujante", f"buscando {len(g['escenas'])} fotos libres en Wikimedia Commons")
                imagenes, origen = fotografo.fotografiar(g["escenas"], os.path.join(trabajo, f"dibujos{intento}"),
                                                         persona=str(g.get("persona") or (idea or {}).get("persona") or ""))
                g["fotos_de"] = origen             # de dónde sale cada foto queda apuntado, pero no se pone en el vídeo
                faltan = imagenes.count(None)
                cuadernos["dibujante"].apuntar("fotos", {"canal": clave, "pedidas": len(imagenes), "faltan": faltan,
                                                         "distintas": len(origen)})
                if faltan > max(1, len(imagenes) // 3):
                    paso("dibujante", f"solo hay fotos libres para {len(imagenes) - faltan} de {len(imagenes)} escenas: "
                         "esa persona no vale")
                    sin_fotos.append(str(g.get("persona") or g.get("titulo") or "?"))
                    aviso_juez = ("\n- (De estas personas NO hay fotos libres bastantes: " + "; ".join(sin_fotos) +
                                  ". Elige OTRA persona de la que sí haya, como dicen las reglas.)")
                    idea = None
                    if intento == 2:
                        paso("subidor", "sin fotos libres de dos personas seguidas: hoy no se graba (cuenta como intento)")
                        resumen.update(titulo=g.get("titulo"), destino_resultado="suspendido", resultado="hecho",
                                       motivo="no hay fotos libres bastantes de esa persona")
                        raise _Hecho()
                    continue
                paso("dibujante", f"{len(imagenes) - faltan}/{len(imagenes)} escenas con foto libre ({len(origen)} fotos distintas)")

            voz = canal.get("voz", "es-MX-JorgeNeural")
            if _voz_al_aprobar(canal):        # se juzga con la voz gratis; la buena solo si el vídeo vale
                voz = str(voz).partition("|")[2] or locutor.VOZ_GRATIS
            paso("locutor", f"grabando la voz ({voz})", "grabando la voz")
            asyncio.run(locutor.generar(g["narracion"], voz, canal.get("velocidad", "+10%"), "+0Hz", trabajo,
                                        modelo=canal.get("voz_modelo")))
            quitado = locutor.apretar(trabajo, hueco_max=0.9) if canal.get("narrador") == "show" \
                else locutor.apretar(trabajo)       # en el Show se dejan las pausas: el chico reacciona en ellas
            _voz_de_pago(g, canal)
            cuadernos["locutor"].apuntar("voz", {"canal": clave, "guion": id_guion, "silencio_quitado": quitado})
            paso("locutor", f"voz lista ({quitado} s de silencios quitados)")

            if imagenes is None:
                t0 = dt.datetime.now(dt.timezone.utc)
                paso("dibujante", f"pidiendo {len(g['escenas'])} dibujos a AI Horde ({canal.get('dibujos')})")
                imagenes = dibujante.dibujar(g["escenas"], canal.get("dibujos", "AlbedoBase XL (SDXL)"),
                                             os.path.join(trabajo, "dibujos"))
                faltan = imagenes.count(None)
                minutos = round((dt.datetime.now(dt.timezone.utc) - t0).total_seconds() / 60, 1)
                cuadernos["dibujante"].apuntar("dibujos", {"canal": clave, "pedidos": len(imagenes), "faltan": faltan,
                                                           "minutos": minutos})
                if faltan > max(1, len(imagenes) // 3):
                    raise RuntimeError(f"faltan {faltan} dibujos de {len(imagenes)}")
                paso("dibujante", f"{len(imagenes) - faltan}/{len(imagenes)} dibujos hechos en {minutos} min")

            paso("montador", "montando el vídeo")
            if canal.get("narrador"):          # el muñeco que cuenta la historia encima de las fotos
                g["narrador"] = canal.get("narrador")
            video = montador.montar(g, imagenes, os.path.join(trabajo, "voz.mp3"), os.path.join(trabajo, "palabras.json"),
                                    os.path.join(trabajo, f"{hoy}-{clave}.mp4"),  # nombre único: el registro lo usa
                                    ambiente=None if juez_guardia.sin_musica(canal)     # el dueño pone su música
                                    else montador.musica.ambiente_de(canal))
            segundos = montador.duracion(video)
            cuadernos["montador"].apuntar("montaje", {"canal": clave, "guion": id_guion, "segundos": round(segundos, 1)})
            paso("montador", f"vídeo de {segundos:.1f} s")

            paso("juez_guardia", "juzgando el vídeo")
            v = tribunal.juzgar(video, g, canal, cuadernos["juez_guardia"].para_el_prompt(),
                                os.path.join(trabajo, f"juicio{intento}"), audio=os.path.join(trabajo, "voz.mp3"), prueba=a.prueba)
            if v.get("veredicto") == "sin_juicio" and v.get("preaprobado") and not a.prueba and \
                    (_titulo_repetido(clave, g.get("titulo")) or _en_la_sala(clave, g.get("titulo"))):
                paso("subidor", f"«{g.get('titulo')}» ya está publicado o esperando en la Sala: no se guarda repetido",
                     "el título ya está publicado o esperando: no se guarda repetido")
                resumen.update(titulo=g.get("titulo"), destino_resultado="suspendido", motivo="título repetido",
                               resultado="hecho")
                raise _Hecho()
            if v.get("veredicto") == "sin_juicio" and v.get("preaprobado") and not a.prueba:
                video = _voz_buena(clave, canal, g, imagenes, trabajo, video, paso)   # a la Sala, ya con la voz buena
                segundos = montador.duracion(video)
            _sin_juez(v, a, paso, sala=dict(resumen=resumen, clave=clave, video=video, g=g, segundos=segundos,
                                            id_guion=id_guion, intento=intento))
            a.mano_sin_juzgar = None                # ya tiene veredicto: el guion a mano no vuelve a la mesa
            v["intento"] = intento                  # la app enseña «Intento 2» a partir del segundo
            id_tribunal = tribunal.guardar_juicio(clave, g, v, prueba=a.prueba)
            id_juicio = cuadernos["juez_guardia"].apuntar("juicio", {"canal": clave, "guion": id_guion,
                                                                     "veredicto": v["veredicto"], "total": v.get("total")})
            cuadernos["escritor"].nota(id_guion, v.get("total"), "nota del Juez de guardia", v.get("consejo", ""))
            paso("juez_guardia", f"{v['veredicto']} ({v.get('total', '-')}/100) {v.get('consejo', '')}",
                 f"{v['veredicto']} ({v.get('total', '-')}/100)")
            resumen.update(titulo=g["titulo"], veredicto=v["veredicto"], nota=v.get("total"), consejo=v.get("consejo"),
                           juicio=id_juicio, segundos=round(segundos, 1), intento=intento,
                           fallos=v.get("fallos_graves"), tribunal=v.get("tribunal"), juicio_app=id_tribunal,
                           juicio_idea=id_idea)
            if v["veredicto"] == "aprobado" or a.prueba or not ajustes.get("segunda_oportunidad", True):
                break
            aviso_juez = (f"\n- (Juzgado, sobre la versión anterior, suspendida con {v.get('total', '-')}/100) "
                          f"{v.get('consejo', '')} Fallos: {', '.join(v.get('fallos_graves') or []) or 'ninguno grave'}. "
                          + " ".join(f"{x.get('juez')} ({x.get('nota')}): {str(x.get('razon'))[:220]}"
                                     for x in (v.get("votos") or [])[:3])
                          + " Escribe un guion que corrija justo eso.)")

        g = _coliseo(clave, canal, g, v, paso, a, resumen)   # el Coliseo solo usa el texto: va antes que la voz
        if (v["veredicto"] == "aprobado" and not _titulo_repetido(clave, g.get("titulo"))) \
                or (a.prueba and getattr(a, "voz_buena", False)):    # la voz buena, solo si el vídeo va a salir
            video = _voz_buena(clave, canal, g, imagenes, trabajo, video, paso)
            segundos = montador.duracion(video)
        _destino(clave, canal, video, g, v, segundos, id_guion, cuadernos, ajustes, paso, a, resumen)
        resumen["resultado"] = "hecho"
    except _Hecho:
        pass
    except Exception as e:  # el turno nunca se queda a medias sin contarlo
        resumen.update(resultado="error", error=f"{type(e).__name__}: {e}", robot=nombres[en_curso["robot"]])
        if de_fuera(resumen["error"]):         # la IA sin cupo o el servicio de dibujos caído: el robot espera, no falla
            cuadernos[en_curso["robot"]].apuntar("espera_ia", {"canal": clave, "motivo": str(e)[:200]})
        else:
            cuadernos[en_curso["robot"]].apuntar("error", {"canal": clave, "error": f"{type(e).__name__}: {str(e)[:300]}"})
        paso("turno", f"ERROR {type(e).__name__}: {e}", f"ERROR {type(e).__name__}")
        if getattr(a, "mano_sin_juzgar", None) and not a.prueba:
            # el guion a mano no llegó a juzgarse: sin juez o IA caída → vuelve el primero, sin gastar vuelta;
            # una avería → una sola vuelta, al final (para que un guion que rompe el montaje no bloquee la cuenta)
            vuelve = (a_mano.reponer(clave, a.mano_sin_juzgar) if de_fuera(resumen["error"])
                      else a_mano.devolver(clave, a.mano_sin_juzgar))
            if vuelve:
                paso("escritor", "el guion a mano no ha llegado a juzgarse: vuelve a la mesa",
                     "el guion a mano vuelve a la mesa")
        detalle = traceback.format_exc()
        with open(os.path.join(trabajo, "fallo.txt"), "w", encoding="utf-8") as f:
            f.write(detalle)
        resumen["traza"] = detalle[-2000:]
        print(privado.limpiar("\n".join(detalle.strip().splitlines()[-12:])), flush=True)
    finally:
        ia.SOLO_CLAUDE = False
        resumen["terminado"] = privado.ahora()
        if not a.prueba:                       # «Ahora en la fábrica»: cómo ha acabado
            fin = resumen.get("destino_resultado") or resumen.get("resultado")
            if resumen.get("resultado") == "error":
                # se queda en el paso donde se paró (no en «sale»): esperando si es cosa de fuera (la IA sin cupo o el
                # servicio de dibujos caído), atasco si es una avería que tienen que mirar los Mecánicos
                robot = nombres[en_curso["robot"]]
                fuera = de_fuera(resumen.get("error"))
                obras.apuntar(id_obra, clave, titulo=resumen.get("titulo"), robot=robot,
                              paso=obras.PASOS.get(robot) or obras.PASOS.get(en_curso["robot"], "guion"),
                              estado="esperando" if fuera else "atasco",
                              detalle=(("la IA no contesta ahora" if str(resumen.get("error")).startswith("SinIA")
                                        else "el servicio gratis de dibujos no contesta ahora")
                                       + ": lo vuelve a intentar en la siguiente ronda") if fuera else
                              "se ha atascado aquí: lo miran los Mecánicos")
            elif fin == "espera_juez" and resumen.get("sin_video_nuevo"):
                pass                             # solo venía a confirmar: la tarjeta del vídeo de la Sala ya está puesta
            elif fin == "espera_juez" and resumen.get("clip_sin_juez"):
                # el clip no se ha juzgado ni está en ninguna Sala: espera a un juez de primera
                obras.apuntar(id_obra, clave, robot="juez_guardia", paso="juzgado", estado="esperando",
                              detalle="el clip espera a que haya un juez de primera (los suplentes no juzgan clips): "
                                      "lo intenta en la siguiente ronda")
            elif fin == "espera_juez":           # un suplente lo dio por bueno: espera en la sala al juez de primera
                obras.apuntar(id_obra, clave, titulo=resumen.get("titulo"), robot="juez_guardia", paso="juzgado",
                              estado="esperando", en_sala=True,
                              detalle="ya está montado: espera en la Sala de espera a que haya un juez de primera"
                              if resumen.get("sin_juzgar") else
                              f"el juez suplente lo da por bueno ({resumen.get('nota_suplente', '-')}/100): "
                              "espera en la Sala de espera a que lo confirme un juez de primera")
            else:
                pendiente = resumen.get("arreglo_pendiente")
                obras.apuntar(id_obra, clave, titulo=resumen.get("titulo"),
                              estado="descartado" if fin == "suspendido" else "terminado",
                              paso={"para_subir": "para_subir", "subido": "subido", "programado": "programado",
                                    "cola": "programado", "suspendido": "juzgado"}.get(fin, "sale"),
                              robot="juez_guardia" if fin == "suspendido" else None,
                              detalle=(f"se queda en {resumen.get('nota', '-')}/100: su versión corregida "
                                       f"(la {pendiente.get('version')}) es lo primero del siguiente turno"
                                       if fin == "suspendido" and pendiente else
                                       f"no llega a la nota ({resumen.get('nota', '-')}/100): se tira"
                                       if fin == "suspendido" else "terminado"))
        with open(os.path.join(trabajo, "registro.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(registro) + "\n")
        json.dump(resumen, open(os.path.join(trabajo, "resumen.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        for c in cuadernos.values():
            c.guardar()
        historial = (privado.leer(os.path.join("estado", "central", f"{clave}.json"), {}) or {}).get("turnos", [])
        historial = (historial + [resumen])[-20:]
        privado.guardar_estado(f"central/{clave}.json", {"canal": clave, "ultimo_turno": resumen, "turnos": historial})
        shutil.rmtree(os.path.join(trabajo, "dibujos", "tmp"), ignore_errors=True)
    return 0 if resumen.get("resultado") == "hecho" else 1


if __name__ == "__main__":
    sys.exit(main())
