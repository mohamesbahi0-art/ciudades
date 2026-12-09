"""El Reloj: lanza cada turno a su hora, porque GitHub se salta muchos de los programados.

Desde el 3 de diciembre GitHub solo lanzaba unos 16-40 turnos programados al día en todo el repositorio (antes ~160):
los de una vez al día salían, pero la fábrica, el Cerebro, los Mecánicos o la app se quedaban en 2 rondas al día.
Lo que sí sale siempre al momento es un turno lanzado «a mano» (workflow_dispatch), así que el Reloj lee el horario
(`cron:`) de cada turno de .github/workflows y, cuando le toca, lo lanza a mano.

- Si el turno ya ha arrancado hace poco (por su horario de siempre, un push o a mano), no lo repite.
- Corre unas 5 h 40 min y, antes de acabar, se relanza a sí mismo (reloj.yml); su propio horario es la reserva.
- El horario de siempre de cada turno se queda como está: si GitHub vuelve a ir bien, no se duplica nada.
- El registro es PÚBLICO: solo escribe el nombre del fichero del turno y la hora.

Uso: python herramientas/reloj.py [--minutos 340] [--una-vez] [--probar]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TURNOS = RAIZ / ".github" / "workflows"
YO = "reloj.yml"
MARGEN_MAX = 10  # minutos: si el turno arrancó hace menos que esto (o que medio hueco), no se relanza
API = "https://api.github.com"

_CRON = re.compile(r"""^\s*-\s*cron:\s*["']([^"']+)["']""", re.M)


# --- Horarios -----------------------------------------------------------------------------------------------------

def _campo(texto: str, lo: int, hi: int) -> set[int]:
    vals: set[int] = set()
    for parte in texto.split(","):
        paso = 1
        if "/" in parte:
            parte, p = parte.split("/", 1)
            paso = int(p)
        if parte == "*":
            a, b = lo, hi
        elif "-" in parte:
            a, b = (int(x) for x in parte.split("-", 1))
        else:
            a = int(parte)
            b = hi if paso > 1 else a
        vals.update(range(a, b + 1, paso))
    return vals


class Cron:
    def __init__(self, expr: str):
        c = expr.split()
        if len(c) != 5:
            raise ValueError(f"cron raro: {expr}")
        self.expr = expr
        self.minuto = _campo(c[0], 0, 59)
        self.hora = _campo(c[1], 0, 23)
        self.dia = _campo(c[2], 1, 31)
        self.mes = _campo(c[3], 1, 12)
        semana = _campo(c[4], 0, 7)
        self.semana = {0 if d == 7 else d for d in semana}
        self.dia_libre = c[2] == "*"
        self.semana_libre = c[4] == "*"

    def toca(self, t: dt.datetime) -> bool:
        if t.minute not in self.minuto or t.hour not in self.hora or t.month not in self.mes:
            return False
        dia_ok = t.day in self.dia
        sem_ok = ((t.weekday() + 1) % 7) in self.semana  # cron: 0 = domingo
        if self.dia_libre or self.semana_libre:
            return dia_ok and sem_ok
        return dia_ok or sem_ok  # como cron: si se dan los dos, vale cualquiera

    def hueco(self, t: dt.datetime) -> int:
        """Minutos hasta la siguiente vez que toca (como mucho, una semana)."""
        for m in range(1, 7 * 24 * 60 + 1):
            if self.toca(t + dt.timedelta(minutes=m)):
                return m
        return 7 * 24 * 60


def horarios(carpeta: Path = TURNOS) -> dict[str, list[Cron]]:
    out: dict[str, list[Cron]] = {}
    for f in sorted(carpeta.glob("*.yml")):
        if f.name == YO:
            continue
        texto = f.read_text(encoding="utf-8")
        if "workflow_dispatch" not in texto:
            continue  # sin «a mano» no se le puede lanzar
        crons = [Cron(e) for e in _CRON.findall(texto)]
        if crons:
            out[f.name] = crons
    return out


def tocan(hor: dict[str, list[Cron]], t: dt.datetime) -> list[tuple[str, int]]:
    """Turnos a los que les toca en el minuto t, con su margen (minutos) para no repetir."""
    res = []
    for nombre, crons in hor.items():
        for c in crons:
            if c.toca(t):
                res.append((nombre, max(1, min(MARGEN_MAX, c.hueco(t) // 2))))
                break
    return res


# --- GitHub -------------------------------------------------------------------------------------------------------

def _pedir(metodo: str, ruta: str, cuerpo: dict | None = None):
    req = urllib.request.Request(
        API + ruta,
        method=metodo,
        data=json.dumps(cuerpo).encode() if cuerpo is not None else None,
        headers={
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "reloj-ciudades",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        datos = r.read()
        return json.loads(datos) if datos else None


def ultimo_arranque(repo: str, turno: str) -> dt.datetime | None:
    d = _pedir("GET", f"/repos/{repo}/actions/workflows/{turno}/runs?per_page=1")
    runs = (d or {}).get("workflow_runs") or []
    if not runs:
        return None
    return dt.datetime.fromisoformat(runs[0]["created_at"].replace("Z", "+00:00"))


def lanzar(repo: str, turno: str, rama: str) -> None:
    _pedir("POST", f"/repos/{repo}/actions/workflows/{turno}/dispatches", {"ref": rama})


def atender(repo: str, rama: str, turno: str, margen: int, ahora: dt.datetime, probar: bool) -> str:
    try:
        ult = ultimo_arranque(repo, turno)
        if ult and (ahora - ult) < dt.timedelta(minutes=margen):
            return "ya en marcha"
        if probar:
            return "lo lanzaría"
        lanzar(repo, turno, rama)
        return "lanzado"
    except urllib.error.HTTPError as e:
        return f"no se pudo ({e.code})"
    except Exception as e:  # la red de GitHub falla a veces: se sigue con los demás
        return f"no se pudo ({type(e).__name__})"


# --- La vuelta ----------------------------------------------------------------------------------------------------

def _minuto(t: dt.datetime) -> dt.datetime:
    return t.replace(second=0, microsecond=0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutos", type=int, default=340, help="cuánto tiempo despierto antes de relanzarse")
    ap.add_argument("--una-vez", action="store_true", help="solo el minuto actual")
    ap.add_argument("--probar", action="store_true", help="no lanza nada, solo dice qué lanzaría")
    ap.add_argument("--horario", action="store_true", help="enseña el horario que ha leído y sale")
    a = ap.parse_args()

    hor = horarios()
    if a.horario:
        for n, cs in hor.items():
            print(f"{n}: {', '.join(c.expr for c in cs)}")
        return 0

    repo = os.environ["GITHUB_REPOSITORY"]
    rama = os.environ.get("RELOJ_RAMA") or os.environ.get("GITHUB_REF_NAME") or "main"
    print(f"Reloj: {len(hor)} turnos con horario.", flush=True)

    fin = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=a.minutos)
    t = _minuto(dt.datetime.now(dt.timezone.utc))
    while True:
        for turno, margen in tocan(hor, t):
            ahora = dt.datetime.now(dt.timezone.utc)
            print(f"{t:%H:%M} {turno}: {atender(repo, rama, turno, margen, ahora, a.probar)}", flush=True)
        if a.una_vez:
            return 0
        t += dt.timedelta(minutes=1)
        if t >= fin:
            return 0
        espera = (t - dt.datetime.now(dt.timezone.utc)).total_seconds()
        if espera > 0:
            time.sleep(espera)
        elif espera < -120:  # nos hemos quedado atrás (una petición lenta): se salta al minuto actual
            t = _minuto(dt.datetime.now(dt.timezone.utc))


if __name__ == "__main__":
    sys.exit(main())
