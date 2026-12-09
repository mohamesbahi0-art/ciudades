"""Simulacro del Reloj (sin red): comprueba que lee bien los horarios de los turnos, que a cada minuto le tocan los que
deben, que no relanza un turno que arrancó hace poco y que sigue si GitHub falla.

    python pruebas/simulacro_reloj.py
"""
import datetime as dt
import os
import sys
import urllib.error

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from herramientas import reloj  # noqa: E402

FALLOS = 0


def ver(cond, que):
    global FALLOS
    print(("ok   " if cond else "MAL  ") + que)
    FALLOS += 0 if cond else 1


U = dt.timezone.utc
t = lambda *a: dt.datetime(*a, tzinfo=U)  # noqa: E731

# Horarios sueltos
ver(reloj.Cron("17,47 * * * *").toca(t(2026, 12, 9, 13, 47)), "17,47 toca a y 47")
ver(not reloj.Cron("17,47 * * * *").toca(t(2026, 12, 9, 13, 48)), "17,47 no toca a y 48")
ver(reloj.Cron("*/15 * * * *").toca(t(2026, 12, 9, 13, 30)), "*/15 toca a y media")
ver(reloj.Cron("7 */3 * * *").toca(t(2026, 12, 9, 15, 7)), "7 */3 toca a las 15:07")
ver(not reloj.Cron("7 */3 * * *").toca(t(2026, 12, 9, 16, 7)), "7 */3 no toca a las 16:07")
ver(reloj.Cron("41 5 * * 3").toca(t(2026, 12, 9, 5, 41)), "los miércoles toca (9-dic es miércoles)")
ver(not reloj.Cron("41 5 * * 1").toca(t(2026, 12, 9, 5, 41)), "lo de los lunes no toca un miércoles")
ver(reloj.Cron("21 7,19 * * *").toca(t(2026, 12, 9, 19, 21)), "lista de horas")
ver(reloj.Cron("0 0 * * 7").toca(t(2026, 12, 13, 0, 0)), "7 también es domingo")
ver(reloj.Cron("17,47 * * * *").hueco(t(2026, 12, 9, 13, 17)) == 30, "hueco de media hora")

# Los turnos de verdad
hor = reloj.horarios()
ver("fabrica.yml" in hor and "mecanicos.yml" in hor and "cerebro.yml" in hor, "lee la fábrica, los Mecánicos y el Cerebro")
ver("reloj.yml" not in hor, "no se lanza a sí mismo")
dia = [t(2026, 12, 9, 0, 0) + dt.timedelta(minutes=m) for m in range(24 * 60)]
fab = sum(1 for m in dia if any(n == "fabrica.yml" for n, _ in reloj.tocan(hor, m)))
ver(fab == 48, f"la fábrica, 48 rondas al día ({fab})")
mar = dict(reloj.tocan(hor, t(2026, 12, 9, 13, 17)))
ver(mar.get("fabrica.yml") == 10, "margen de la fábrica: 10 min")
mar = dict(reloj.tocan(hor, t(2026, 12, 9, 13, 30)))
ver(mar.get("ventanilla.yml") == 7, "margen de la ventanilla: 7 min")

# No repite lo que ya está en marcha y sigue si GitHub falla
ahora = t(2026, 12, 9, 13, 20)
lanzados = []
reloj.lanzar = lambda repo, turno, rama: lanzados.append(turno)
reloj.ultimo_arranque = lambda repo, turno: ahora - dt.timedelta(minutes=3)
ver(reloj.atender("r", "main", "fabrica.yml", 10, ahora, False) == "ya en marcha" and not lanzados, "no repite")
reloj.ultimo_arranque = lambda repo, turno: ahora - dt.timedelta(minutes=40)
ver(reloj.atender("r", "main", "fabrica.yml", 10, ahora, False) == "lanzado" and lanzados == ["fabrica.yml"], "lanza")
reloj.ultimo_arranque = lambda repo, turno: None
ver(reloj.atender("r", "main", "app.yml", 7, ahora, True) == "lo lanzaría" and lanzados == ["fabrica.yml"], "probar no lanza")


def roto(repo, turno):
    raise urllib.error.HTTPError("u", 502, "mal", {}, None)


reloj.ultimo_arranque = roto
ver(reloj.atender("r", "main", "app.yml", 7, ahora, False) == "no se pudo (502)", "sigue si GitHub falla")

print("\nTodo bien." if not FALLOS else f"\n{FALLOS} fallos.")
sys.exit(1 if FALLOS else 0)
