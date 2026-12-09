// El Reloj de reserva, en Cloudflare (gratis): cada 10 minutos mira que el Reloj de GitHub (reloj.yml) esté en marcha
// y, si no, lo lanza. Si además la fábrica lleva más de 50 minutos sin arrancar, la lanza también.
// Así los turnos no dependen de que GitHub cumpla sus propios horarios. Lo despliega reloj-nube.yml.
// Variables (las pone el despliegue, nunca este repositorio): REPO (dueño/repositorio) y el secreto GH_TOKEN.

const API = "https://api.github.com";
const FABRICA_MAX_MIN = 50;

async function gh(env, metodo, ruta, cuerpo) {
  return fetch(API + ruta, {
    method: metodo,
    headers: {
      Authorization: `Bearer ${env.GH_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "reloj-nube",
      ...(cuerpo ? { "Content-Type": "application/json" } : {}),
    },
    body: cuerpo ? JSON.stringify(cuerpo) : undefined,
  });
}

async function corriendo(env, turno) {
  for (const estado of ["in_progress", "queued"]) {
    const r = await gh(env, "GET", `/repos/${env.REPO}/actions/workflows/${turno}/runs?status=${estado}&per_page=1`);
    if (!r.ok) throw new Error(`GitHub ${r.status}`);
    if (((await r.json()).total_count || 0) > 0) return true;
  }
  return false;
}

async function minutosDesdeUltimo(env, turno) {
  const r = await gh(env, "GET", `/repos/${env.REPO}/actions/workflows/${turno}/runs?per_page=1`);
  if (!r.ok) throw new Error(`GitHub ${r.status}`);
  const run = ((await r.json()).workflow_runs || [])[0];
  if (!run) return Infinity;
  return (Date.now() - Date.parse(run.created_at)) / 60000;
}

async function lanzar(env, turno) {
  const r = await gh(env, "POST", `/repos/${env.REPO}/actions/workflows/${turno}/dispatches`, { ref: "main" });
  return r.status === 204 ? "lanzado" : `no se pudo (${r.status})`;
}

export async function vuelta(env) {
  const hecho = {};
  hecho.reloj = (await corriendo(env, "reloj.yml")) ? "en marcha" : await lanzar(env, "reloj.yml");
  hecho.fabrica = (await minutosDesdeUltimo(env, "fabrica.yml")) > FABRICA_MAX_MIN ? await lanzar(env, "fabrica.yml") : "al día";
  return hecho;
}

export default {
  async scheduled(_evento, env, ctx) {
    ctx.waitUntil(vuelta(env).then((h) => console.log(JSON.stringify(h)), (e) => console.log(`fallo: ${e.message}`)));
  },
  // Sin contraseña no hace nada: solo dice que está vivo.
  async fetch() {
    return new Response("reloj vivo\n", { headers: { "Content-Type": "text/plain" } });
  },
};
