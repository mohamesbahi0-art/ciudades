"""Quién piensa cada trabajo de la fábrica.

- guionista e ideas: Claude primero (de pago, con los créditos del plan del dueño) y, si no puede o se ha gastado la
  parte del día, la IA gratis (Gemini y, detrás, sus suplentes y la cadena de reserva);
- juez y jurado: Gemini de primera (gratis, un jurado distinto del que escribe y que además oye la voz); si no le queda
  cupo, los suplentes gratis (la segunda fila de Google y la cadena) y, si tampoco, Claude;
- lo demás (radar, analista, discoteca…) sigue llamando a la IA gratis directamente.
Los suplentes valen para todo menos para APROBAR un vídeo: eso solo lo hace un juez de primera (Gemini de primera o
Claude). Por eso el Juzgado pide la confirmación con `solo_primera=True` y mira es_suplente().
Mismo contrato que gemini.preguntar: devuelve el JSON y, si nadie contesta, lanza gemini.SinIA.
Qué cerebro pensó la última vez: quien() → {"motor": "claude"|"gemini"|"gemma"|"groq"…, ...}.
"""
import datetime as dt

from bots.comun import claude, gemini

SinIA = gemini.SinIA
ULTIMO = {}
SOLO_CLAUDE = False        # el turno lo enciende en las cuentas donde la Élite ha visto que el guion gratis no llega
ESCRIBEN = ("guionista", "arreglo")


DE_PRIMERA = ("claude",) + tuple(gemini.DE_PRIMERA)

# Lo que ya ha pasado y la IA puede no saber (su información es de antes). Taller 17 dic: los jurados y los jueces
# llamaban «bulo» a las noticias de GTA 6 porque creían que el juego no había salido, y gta y curios suspendían por eso.
# Cada hecho entra solo si la pregunta habla de alguna de sus palabras. Se amplía o se cambia sin tocar código en
# config/fabrica.json → «actualidad»: [{"si": ["palabra", ...], "hecho": "..."}] (va delante de estos).
ACTUALIDAD = [
    {"si": ["gta 6", "gta vi", "gta6", "grand theft auto vi"],
     "hecho": ("GTA 6 (Grand Theft Auto VI) YA ha salido: se puso a la venta en noviembre de 2026, en consolas. Hay "
               "millones de jugadores, partidas, récords, fallos, baneos, parches y noticias reales de jugadores. Que un vídeo hable de cosas que pasan al jugarlo NO es un bulo por eso; "
               "juzga si el dato concreto es creíble y está bien contado.")},
    # 22 dic: un versus con un 89 suspendió por «una marca de agua de otro creador (Weazel)»: es la tele del juego
    {"si": ["gta 5", "gta v", "gta5", "gta 6", "gta6", "grand theft auto"],
     "hecho": ("«WEAZEL» (Weazel News) es una cadena de televisión inventada que sale dentro de los juegos de GTA: si se "
               "ve su rótulo en la imagen, es parte del juego, NO la marca de agua de otro creador ni un fallo. Los "
               "nombres, webs o logos de creadores o de apps de verdad sí son fallo.")},
    # 1-2 ene: la gente de las escenas de GTA 6 salía como «la cara de una persona real», con Gemini y con los suplentes
    {"si": ["gta 6", "gta vi", "gta6", "grand theft auto vi"],
     "hecho": ("Los PERSONAJES de GTA 6 parecen gente de verdad: piel, caras, ropa y playas casi de película. Una persona "
               "dentro de la escena (en la playa, en una cocina, en la calle) es un personaje del juego, NO una persona real ni "
               "la cara de otro creador. La cara de un creador se reconoce porque va en un recuadro de webcam encima del "
               "juego o hablando a cámara con micrófono: eso sí es fallo.")},
]


def _actualidad(texto):
    """La fecha de hoy y los hechos que vienen al caso, para poner al final de la pregunta."""
    try:
        from bots.comun import privado
        extra = (privado.ajustes() or {}).get("actualidad") or []
    except Exception:
        extra = []
    bajo = texto.lower()
    hechos = []
    for h in list(extra) + ACTUALIDAD:
        if isinstance(h, dict) and h.get("hecho") and any(str(p).lower() in bajo for p in h.get("si") or []):
            if h["hecho"] not in hechos:
                hechos.append(h["hecho"])
    hoy = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    cabeza = f"(Hoy es {hoy}. Tu información puede ser de antes de esta fecha."
    if hechos:
        cabeza += " Lo que ya ha pasado, y es verdad aunque no lo sepas: " + " ".join(hechos)
    return "\n\n" + cabeza + ")"


def quien():
    return dict(ULTIMO)


def es_suplente(motor=None):
    """¿Contestó un suplente (la segunda fila o la cadena de reserva) y no un cerebro de primera?"""
    return str(motor or ULTIMO.get("motor") or "gemini") not in DE_PRIMERA


def hay_de_primera(papel="juez"):
    """¿Hay ahora un cerebro de primera para ese papel? Gemini de primera con cupo (según la última ronda: no se gasta
    una pregunta en comprobarlo) o Claude con presupuesto."""
    try:
        if not gemini.primera_agotada():
            return True
    except Exception:
        pass
    try:
        return bool(claude.puede(papel))
    except Exception:
        return False


def _con_claude(texto, papel, kw):
    r = claude.preguntar(texto, papel, imagenes=kw.get("imagenes", ()), json_salida=kw.get("json_salida", True),
                         sin_audio=bool(kw.get("audio")))
    ULTIMO.clear()
    ULTIMO.update(claude.ULTIMO)
    return r


def _con_gemini(texto, papel, kw):
    r = gemini.preguntar(texto, **kw)
    ULTIMO.clear()
    ULTIMO.update(motor=gemini.QUIEN.get("servicio", "gemini"), papel=papel)      # «gemini» o el servicio de reserva
    return r


def preguntar(texto, papel=None, solo_primera=False, **kw):
    """papel: «guionista», «ideas», «juez»… (o nada: la IA gratis). El resto de opciones, como en gemini.preguntar.
    solo_primera: solo cerebros de primera (Gemini de primera o Claude); lo usa el Juzgado para confirmar un aprobado.
    Al final de la pregunta va la fecha de hoy y lo que ya ha pasado (ACTUALIDAD), para que no juzgue con datos viejos."""
    if isinstance(texto, str):
        texto = texto + _actualidad(texto)
    try:
        a = claude.ajustes() if papel else {}
    except Exception:
        a = {}
    if solo_primera:
        try:
            return _con_gemini(texto, papel, dict(kw, fila="primera"))
        except gemini.SinIA as e:
            if papel and claude.puede(papel):
                try:
                    return _con_claude(texto, papel, kw)
                except claude.NoPuede as e2:
                    raise gemini.SinIA(f"{e} · Claude tampoco: {e2}") from e2
            raise
    if papel and claude.primero(papel, a) and claude.puede(papel):
        try:
            return _con_claude(texto, papel, kw)
        except claude.NoPuede as e:
            if SOLO_CLAUDE and papel in ESCRIBEN and not claude.llave_mala():
                raise gemini.SinIA(f"esta cuenta solo escribe con Claude y ahora no puede ({e})") from e
            print(f"cerebro: Claude no ha podido ({e}); piensa la IA gratis", flush=True)
        return _con_gemini(texto, papel, kw)
    if SOLO_CLAUDE and papel in ESCRIBEN and not claude.llave_mala():     # con la llave rechazada no hay hora que esperar
        raise gemini.SinIA("esta cuenta solo escribe con Claude y ahora no tiene presupuesto: espera a su hora")
    if not (papel and claude.de_reserva(papel, a)):
        return _con_gemini(texto, papel, kw)
    # Con Claude de reserva (jueces y jurado): Gemini de primera → los suplentes gratis → Claude. Así el dinero de
    # Claude no se va en suspender vídeos flojos: queda para confirmar los que un suplente da por buenos.
    try:
        return _con_gemini(texto, papel, dict(kw, fila="primera"))
    except gemini.SinIA as e:
        try:
            r = _con_gemini(texto, papel, dict(kw, fila="segunda"))
            print(f"cerebro: Gemini de primera no contesta; piensa un suplente gratis ({ULTIMO.get('motor')})", flush=True)
            return r
        except gemini.SinIA as e2:
            if claude.puede(papel):
                print("cerebro: ni Gemini ni los suplentes contestan; piensa Claude", flush=True)
                try:
                    return _con_claude(texto, papel, kw)
                except claude.NoPuede as e3:
                    raise gemini.SinIA(f"{e} · los suplentes: {e2} · Claude: {e3}") from e3
            raise gemini.SinIA(f"{e} · y los suplentes tampoco: {e2}") from e2
