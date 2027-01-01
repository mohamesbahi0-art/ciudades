"""Prueba del Reportero sin red: si Google Noticias falla un momento, insiste; si no contesta, usa los últimos titulares
que llegaron (sin repetir los ya usados y solo si son recientes)."""
import os
import sys
import tempfile

PRIV = tempfile.mkdtemp(prefix="simulacro-reportero-")
os.environ["PRIVADO"] = PRIV
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from bots.central import reportero  # noqa: E402
from bots.comun import privado  # noqa: E402


def comprobar(cond, que):
    print(("bien  " if cond else "MAL   ") + que, flush=True)
    if not cond:
        sys.exit(1)


CANAL = {"fuentes": {"noticias": ["uno", "dos"]}}
LLAMADAS, FALLAN, DORMIDO = [], [0], []
reportero.time.sleep = DORMIDO.append


def falsas(busqueda, idioma="es", pais="ES", dias=4):
    LLAMADAS.append(busqueda)
    if FALLAN[0] > 0:
        FALLAN[0] -= 1
        raise OSError("503")
    return [{"titulo": f"Titular {busqueda} {i}", "fuente": "F", "fecha": f"2027-01-01 10:0{i}", "enlace": ""} for i in range(2)]


reportero.noticias = falsas
FALLAN[0] = 1
texto, lista = reportero.fuentes("gta", CANAL)
comprobar(len(lista) == 4 and DORMIDO == [5], "un fallo suelto: espera un poco, insiste y trae todo")
LLAMADAS.clear()
DORMIDO.clear()
FALLAN[0] = 99
reportero.apuntar_usadas("gta", lista, ["1"])
texto, guardadas = reportero.fuentes("gta", CANAL)
comprobar(len(guardadas) == 3 and lista[0]["titulo"] not in texto, "si no contesta, usa los guardados menos el ya usado")
comprobar(LLAMADAS == ["uno"] * 3 + ["dos"] and sum(DORMIDO) == 25, "insiste 3 veces con la primera y una con las demás")
ruta = reportero._ruta_reserva("gta")
privado.escribir(ruta, dict(privado.leer(ruta), fecha="2026-12-01T00:00:00Z"))
comprobar(reportero.fuentes("gta", CANAL) == (None, []), "los titulares viejos no se usan")
comprobar(reportero.fuentes("curios", CANAL) == (None, []), "sin nada guardado, sigue diciendo que no hay fuentes")
print("TODO BIEN")
