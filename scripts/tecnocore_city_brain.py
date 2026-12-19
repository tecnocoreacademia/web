#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE CITY 2.0 · JUNTA AUTÓNOMA DE 9 AGENTES (scripts/tecnocore_city_brain.py)
  - Diagnóstico automático de fase: captacion_cero | crecimiento | escala
  - Junta Autónoma multi-turno con debate cruzado (responde_a) y Buzón del Jefe
  - Producción real bajo aprobación humana (cero acciones destructivas sin OK):
      * rodolfo  -> Renderiza vídeo MP4 real (autopilot/generar_reel.py) -> Storage preview
      * paco     -> Propone curso útil + examen autocorregible completo en JSON
      * keka     -> Guías SEO HTML + JSON-LD + PR en GitHub
      * carmela  -> Captación 0 alumnos / cierre leads con WhatsApp wa.me
      * pili     -> Campañas email prelanzamiento Febrero 2027 (acepta_promos + baja)
      * lolo     -> Retos virales, duelos 1vs1 y mensajes Día 1/3/7
      * rufi     -> QA de conversión y mejoras web vía Pull Request
      * evaristo -> Auditoría QA docente de tests y pre-corrección de entregas/mixtos
      * facundo  -> Tarifas 0€-cost, factura PDF modelo/real con Playwright y Storage
================================================================================
"""

import base64
import html
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
LOGO_PATH = REPO_ROOT / "logo.png" if (REPO_ROOT / "logo.png").exists() else (BASE_DIR / "logo.png")
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from pdf_cursos_builder import (  # noqa: E402
    generar_pdf_tema,
    generar_pdfs_practica_y_solucionario,
    subir_pdf_storage,
)

ENV_FILE = BASE_DIR / ".env"
if ENV_FILE.exists():
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _clean_env(name: str, default: str = "") -> str:
    val = os.getenv(name, default).strip()
    if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
        val = val[1:-1].strip()
    return val


GEMINI_API_KEY = _clean_env("GEMINI_API_KEY")
SUPABASE_URL = _clean_env("SUPABASE_URL")
SUPABASE_KEY = _clean_env("SUPABASE_SERVICE_ROLE_KEY") or _clean_env("SUPABASE_KEY")
GITHUB_TOKEN = _clean_env("GITHUB_TOKEN") or _clean_env("GH_PAT")
GITHUB_REPOSITORY = _clean_env("GITHUB_REPOSITORY")
N8N_EMAIL_WEBHOOK_URL = _clean_env("N8N_EMAIL_WEBHOOK_URL")
MAX_EMAILS_DIA = max(1, int(_clean_env("MAX_EMAILS_DIA", "40") or "40"))
MODO_EJECUCION = _clean_env("CITY_MODE", "junta_completa")

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [CITY-2.0] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("TecnoCoreCity2")

AGENTES_META: Dict[str, Dict[str, str]] = {
    "rodolfo":  {"nombre": "Rodolfo",     "apodo": "El Spielberg del Terminal", "dep": "Vídeos & Reels MP4"},
    "paco":     {"nombre": "Paco",        "apodo": "Sudo Quiz",                 "dep": "Cursos & Exámenes"},
    "keka":     {"nombre": "Keka",        "apodo": "La Rata del SEO",           "dep": "SEO, Guías & GEO"},
    "carmela":  {"nombre": "Carmela",     "apodo": "La Cierra-Leads",           "dep": "Captación & Comunidades"},
    "pili":     {"nombre": "Pili",        "apodo": "La Promo con Gracia",       "dep": "Email Marketing"},
    "lolo":     {"nombre": "Lolo",        "apodo": "El Rescata-Vagos",          "dep": "Retención & Retos"},
    "rufi":     {"nombre": "Rufi",        "apodo": "La Policía del HTML",       "dep": "QA & Conversión Web"},
    "evaristo": {"nombre": "Evaristo",    "apodo": "El Boli Rojo",              "dep": "QA Docente & Corrección"},
    "facundo":  {"nombre": "Don Facundo", "apodo": "El Facturero",              "dep": "Precios, Costes 0€ & PDFs"},
}


def slugify(texto: str, max_len: int = 50) -> str:
    norm = unicodedata.normalize("NFKD", str(texto or ""))
    limpio = "".join(c for c in norm if not unicodedata.combining(c))
    return re.sub(r"[^a-zA-Z0-9]+", "-", limpio.lower()).strip("-")[:max_len].strip("-") or "tecnocore-item"


def logo_base64() -> str:
    if LOGO_PATH.exists() and LOGO_PATH.stat().st_size > 0:
        return "data:image/png;base64," + base64.b64encode(LOGO_PATH.read_bytes()).decode("ascii")
    return ""


def detectar_repo_github() -> str:
    if GITHUB_REPOSITORY and "/" in GITHUB_REPOSITORY:
        return GITHUB_REPOSITORY
    try:
        out = subprocess.check_output(["git", "remote", "get-url", "origin"], cwd=str(REPO_ROOT), text=True).strip()
        m = re.search(r"github\.com[:/]([^/]+/[^/.]+)", out)
        if m:
            return m.group(1).removesuffix(".git")
    except Exception:
        pass
    return ""


# ==============================================================================
# ROTADOR BLINDADO DE MODELOS GEMINI (AUTODISCOVERY + REPARADOR JSON + COOLDOWN)
# ==============================================================================
class GeminiRotatorCity:
    EXCLUIR_PATRONES = ("embedding", "imagen", "veo", "tts", "whisper", "lyria", "audio", "robotics", "aqa")
    PRIORIDAD_FLASH = ["gemini-flash-lite-latest", "gemini-flash-latest", "gemini-2.5-flash", "gemini-2.0-flash"]
    PRIORIDAD_PRO = ["gemini-2.5-pro", "gemini-pro-latest", "gemini-flash-latest"]

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.clients: Dict[str, Any] = {}
        self.cooldowns: Dict[str, float] = {}
        self.deshabilitados: Set[str] = set()
        self.sin_json_mime: Set[str] = set()
        self.candidatos: List[Tuple[str, str]] = []
        if not api_key:
            return
        from google import genai
        from google.genai import types
        self.clients["v1beta"] = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))
        self.clients["v1"] = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1"))
        self.candidatos = self._descubrir_candidatos()

    def _descubrir_candidatos(self) -> List[Tuple[str, str]]:
        encontrados: List[Tuple[str, str]] = []
        for ver in ("v1beta", "v1"):
            cli = self.clients.get(ver)
            if not cli:
                continue
            try:
                for m in cli.models.list():
                    clean_name = (getattr(m, "name", "") or "").replace("models/", "").strip()
                    low = clean_name.lower()
                    if not clean_name or "gemini" not in low or any(p in low for p in self.EXCLUIR_PATRONES):
                        continue
                    acciones = getattr(m, "supported_actions", None) or getattr(m, "supported_generation_methods", None)
                    if acciones and not any("generateContent" in str(a) for a in acciones):
                        continue
                    if (ver, clean_name) not in encontrados:
                        encontrados.append((ver, clean_name))
            except Exception as e:
                log.warning(f"⚠️ No se pudo listar modelos en {ver}: {e}")
        if not encontrados:
            for ver in ("v1beta", "v1"):
                for m_name in self.PRIORIDAD_FLASH:
                    encontrados.append((ver, m_name))
        return encontrados

    def _ordenar_pool(self, preferir_pro: bool) -> List[Tuple[str, str]]:
        lista_pref = self.PRIORIDAD_PRO if preferir_pro else self.PRIORIDAD_FLASH
        def score(par: Tuple[str, str]) -> Tuple[int, int]:
            ver, nombre = par
            ver_bonus = 0 if ver == "v1beta" else 1
            for idx, pref in enumerate(lista_pref):
                if nombre == pref or nombre.startswith(pref):
                    return (idx, ver_bonus)
            return (40 if "flash" in nombre else 60, ver_bonus)
        return sorted(self.candidatos, key=score)

    @staticmethod
    def _extraer_json_limpio(texto: str) -> Dict[str, Any]:
        limpio = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip(), flags=re.IGNORECASE)
        inicio, fin = limpio.find("{"), limpio.rfind("}")
        if inicio != -1 and fin > inicio:
            limpio = limpio[inicio : fin + 1]
        try:
            return json.loads(limpio)
        except json.JSONDecodeError:
            reparado = re.sub(r",\s*([}\]])", r"\1", limpio)
            reparado = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", reparado)
            return json.loads(reparado)

    def generar_json(self, prompt: str, temperature: float = 0.65, preferir_pro: bool = False) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("Falta GEMINI_API_KEY.")
        from google.genai import types
        pool = self._ordenar_pool(preferir_pro)
        ultimo_error: Optional[Exception] = None
        for intento in range(1, 16):
            ahora = time.time()
            elegido = next((p for p in pool if f"{p[0]}:{p[1]}" not in self.deshabilitados and self.cooldowns.get(f"{p[0]}:{p[1]}", 0) <= ahora), None)
            if elegido is None:
                disponibles = [p for p in pool if f"{p[0]}:{p[1]}" not in self.deshabilitados]
                if not disponibles:
                    raise RuntimeError("Ningún modelo Gemini disponible.")
                elegido = min(disponibles, key=lambda p: self.cooldowns.get(f"{p[0]}:{p[1]}", 0))
                time.sleep(max(1.0, min(35.0, self.cooldowns.get(f"{elegido[0]}:{elegido[1]}", ahora) - ahora)))
            ver, modelo = elegido
            k = f"{ver}:{modelo}"
            try:
                cfg: Dict[str, Any] = {"temperature": temperature}
                if k not in self.sin_json_mime:
                    cfg["response_mime_type"] = "application/json"
                resp = self.clients[ver].models.generate_content(model=modelo, contents=prompt, config=types.GenerateContentConfig(**cfg))
                texto = (resp.text or "").strip()
                if not texto:
                    raise ValueError("Respuesta vacía")
                return self._extraer_json_limpio(texto)
            except json.JSONDecodeError as je:
                ultimo_error = je
                self.cooldowns[k] = time.time() + 10
            except Exception as e:
                ultimo_error = e
                msg = str(e)
                if "API_KEY_INVALID" in msg:
                    raise RuntimeError("GEMINI_API_KEY inválida.") from e
                if ("400" in msg or "INVALID_ARGUMENT" in msg) and k not in self.sin_json_mime:
                    self.sin_json_mime.add(k)
                    continue
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                    self.cooldowns[k] = time.time() + 90
                elif "503" in msg or "UNAVAILABLE" in msg:
                    self.cooldowns[k] = time.time() + 45
                elif "404" in msg or "NOT_FOUND" in msg:
                    self.deshabilitados.add(k)
                else:
                    self.cooldowns[k] = time.time() + 10
        raise RuntimeError(f"Error Gemini: {ultimo_error}")


_ROTATOR: Optional[GeminiRotatorCity] = None


def llamar_gemini_json(prompt: str, temperature: float = 0.7, preferir_pro: bool = False) -> dict:
    global _ROTATOR
    if _ROTATOR is None:
        _ROTATOR = GeminiRotatorCity(GEMINI_API_KEY)
    return _ROTATOR.generar_json(prompt, temperature=temperature, preferir_pro=preferir_pro)


def html_a_pdf(html_str: str, destino_pdf: Path) -> None:
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory(prefix="tc_city_pdf_") as tmp:
        f_html = Path(tmp) / "doc.html"
        f_html.write_text(html_str, encoding="utf-8")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page()
            page.goto(f_html.as_uri(), wait_until="load", timeout=45000)
            page.pdf(path=str(destino_pdf), format="A4", print_background=True)
            browser.close()


def safe_count(sb: Any, table: str, filters: Optional[List[Tuple[str, Any]]] = None) -> int:
    try:
        q = sb.table(table).select("id", count="exact")
        for col, val in (filters or []):
            q = q.eq(col, val)
        res = q.limit(1).execute()
        return int(res.count or 0)
    except Exception:
        return 0


# ==============================================================================
# DIAGNÓSTICO DE FASE REAL (MODO captacion_cero / crecimiento / escala)
# ==============================================================================
def diagnosticar_academia(sb: Any) -> Dict[str, Any]:
    hoy = date.today()
    apertura = date(2027, 2, 1)
    dias_apertura = max(0, (apertura - hoy).days)
    hace_7 = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()

    alumnos_activos = safe_count(sb, "matriculas", [("estado_matricula", "activa")])
    usuarios_total = safe_count(sb, "usuarios")
    leads_pendientes = safe_count(sb, "leads_web", [("estado_seguimiento", "nuevo")])
    entregas_pendientes = safe_count(sb, "entregas_ejercicios", [("estado_entrega", "entregado")])
    examenes_mixtos = safe_count(sb, "examenes_intentos", [("estado", "pendiente_manual")])
    cursos_publicados = safe_count(sb, "cursos", [("estado", "publicado")])
    cursos_borrador = safe_count(sb, "cursos", [("estado", "borrador")])
    propuestas_pendientes = safe_count(sb, "ia_propuestas", [("estado", "pendiente")])
    facturas_total = safe_count(sb, "ia_facturas")

    visitas_7d = 0
    try:
        v_res = sb.table("visitas_web").select("id", count="exact").gte("created_at", hace_7).limit(1).execute()
        visitas_7d = int(v_res.count or 0)
    except Exception:
        pass

    dudas_7d: List[str] = []
    try:
        d_res = sb.table("ia_dudas_tecnito").select("tema, pregunta_resumida").gte("created_at", hace_7).limit(15).execute()
        dudas_7d = [f"{r.get('tema')}: {r.get('pregunta_resumida')}" for r in (d_res.data or [])]
    except Exception:
        pass

    modo = "captacion_cero" if alumnos_activos < 5 else ("crecimiento" if alumnos_activos < 30 else "escala")

    return {
        "modo_academia": modo,
        "dias_para_apertura": dias_apertura,
        "fecha_apertura": "2027-02-01",
        "alumnos_activos": alumnos_activos,
        "usuarios_total": usuarios_total,
        "leads_pendientes": leads_pendientes,
        "entregas_pendientes": entregas_pendientes,
        "examenes_mixtos_pendientes": examenes_mixtos,
        "cursos_publicados": cursos_publicados,
        "cursos_borrador": cursos_borrador,
        "visitas_7d": visitas_7d,
        "dudas_tecnito_7d": len(dudas_7d),
        "dudas_muestra": dudas_7d[:6],
        "facturas_total": facturas_total,
        "propuestas_pendientes": propuestas_pendientes,
    }


def actualizar_agente(sb: Any, slug: str, estado: str, bocadillo: str, stats: Optional[dict] = None) -> None:
    try:
        upd: Dict[str, Any] = {
            "estado": estado,
            "bocadillo": bocadillo[:220],
            "bocadillo_actual": bocadillo[:220],
            "tarea_actual": bocadillo[:140],
            "ultima_ejecucion": datetime.now(timezone.utc).isoformat(),
            "fecha_actualizacion": datetime.now(timezone.utc).isoformat(),
        }
        if stats is not None:
            upd["stats_json"] = stats
        sb.table("ia_agentes").update(upd).eq("slug", slug).execute()
    except Exception as e:
        log.warning(f"Aviso actualizando agente {slug}: {e}")


# ==============================================================================
# PRODUCTORES REALES POR AGENTE (MP4, CURSO+TEST, EMAIL, PDF, PR)
# ==============================================================================
def producir_video_rodolfo(sb: Any, snap: Dict[str, Any], foco: str) -> Dict[str, Any]:
    """Rodolfo diseña guion + escenas, renderiza MP4 real sin publicar y lo sube a Storage."""
    prompt = f"""
Eres Rodolfo ("El Spielberg del Terminal"), director de vídeo vertical de TecnoCore Academia (SMR/ASIR, Linux, Bash, Redes, SQL, Python).
Situación real: modo={snap['modo_academia']}, alumnos_activos={snap['alumnos_activos']}, visitas_7d={snap['visitas_7d']}, apertura={snap['fecha_apertura']}.
Foco del vídeo: {foco}
Devuelve JSON estricto para autopilot/generar_reel.py:
{{
  "tema_elegido": "Título atractivo del Reel/Short",
  "categoria": "tecnica",
  "voz_ia": "Aoede",
  "copy_publicacion": "Texto corto con CTA a juegos.html / laboratorio.html y hashtags",
  "guion_locucion": "Guion hablado de ~40-55 segundos en español de España, cercano y con gancho en los primeros 3s.",
  "escenas_dinamicas": [
    {{
      "titulo": "Gancho",
      "duracion_relativa": 1.0,
      "html_escena": "<div style='width:1080px;height:1920px;background:#090d16;color:#f8fafc;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:180px 80px;text-align:center;font-family:sans-serif'><h1 style='font-size:64px;color:#06b6d4'>GANCHO VISUAL</h1><p style='font-size:38px;color:#cbd5e1'>Subtítulo claro</p></div>"
    }},
    {{
      "titulo": "Ejemplo Terminal",
      "duracion_relativa": 1.3,
      "html_escena": "<div style='width:1080px;height:1920px;background:#0f172a;color:#f8fafc;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:180px 80px;font-family:monospace'><div style='background:#050912;border:2px solid #06b6d4;border-radius:24px;padding:42px;font-size:36px;color:#10b981;width:100%'>$ chmod 755 script.sh<br>$ ./script.sh</div></div>"
    }},
    {{
      "titulo": "CTA TecnoCore",
      "duracion_relativa": 1.0,
      "html_escena": "<div style='width:1080px;height:1920px;background:#090d16;color:#f8fafc;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:180px 80px;text-align:center;font-family:sans-serif'><h2 style='font-size:56px;color:#eab308'>Practica GRATIS en TecnoCore</h2><p style='font-size:36px;color:#67e8f9'>juegos.html · laboratorio.html</p></div>"
    }}
  ]
}}
"""
    plan = llamar_gemini_json(prompt, temperature=0.75)
    video_preview_url = ""
    video_storage_path = ""
    video_error = ""
    reel_script = REPO_ROOT / "autopilot" / "generar_reel.py"
    if reel_script.exists():
        video_preview_url, video_storage_path, video_error = _renderizar_y_subir_reel(sb, plan, reel_script)
    else:
        video_error = "No se encontró autopilot/generar_reel.py"

    return {
        "video_preview_url": video_preview_url,
        "video_storage_path": video_storage_path,
        "video_error": video_error,
        "copy_redes": plan.get("copy_publicacion", ""),
        "plan_video": plan,
        "destino_sugerido": "YouTube Shorts / TikTok / Instagram",
    }


def _renderizar_y_subir_reel(sb: Any, plan: Dict[str, Any], reel_script: Path) -> Tuple[str, str, str]:
    video_preview_url = ""
    video_storage_path = ""
    video_error = ""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(plan, tf, ensure_ascii=False)
        plan_path = tf.name
    env = os.environ.copy()
    env["AUTOPILOT_NO_PUBLISH"] = "1"
    env["PLATAFORMAS"] = ""
    try:
        proc = subprocess.run(
            [sys.executable, str(reel_script), plan_path],
            env=env,
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=900,
            check=False,
        )
        mp4_local = REPO_ROOT / "autopilot" / "salida_reels" / "reel_tecnocore.mp4"
        if proc.returncode == 0 and mp4_local.exists():
            mp4_bytes = mp4_local.read_bytes()
            fname = f"previews_videos/rodolfo_{slugify(plan.get('tema_elegido','reel'))}_{int(time.time())}.mp4"
            # Crear bucket público videos-ia si no existe (entregas suele restringir video/mp4)
            try:
                sb.storage.create_bucket("videos-ia", options={"public": True, "allowed_mime_types": ["video/mp4", "video/webm"]})
            except Exception:
                pass
            uploaded = False
            last_err = ""
            for bucket in ("videos-ia", "entregas"):
                try:
                    sb.storage.from_(bucket).upload(fname, mp4_bytes, {"content-type": "video/mp4", "upsert": "true"})
                    video_preview_url = sb.storage.from_(bucket).get_public_url(fname)
                    video_storage_path = f"{bucket}/{fname}"
                    uploaded = True
                    log.info(f"🎬 Rodolfo subió preview MP4 real en bucket '{bucket}': {fname}")
                    break
                except Exception as up_e:
                    last_err = str(up_e)
            if not uploaded:
                video_error = f"Error subiendo MP4: {last_err}"
        else:
            tail = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()[-600:]
            video_error = f"generar_reel.py exit={proc.returncode}: {tail}"
            log.warning(f"⚠️ Fallo renderizando MP4 de Rodolfo: {video_error}")
    except Exception as e:
        video_error = str(e)
        log.warning(f"⚠️ Error renderizando/subiendo MP4 de Rodolfo: {e}")
    finally:
        try:
            os.unlink(plan_path)
        except Exception:
            pass
    return video_preview_url, video_storage_path, video_error


def renderizar_videos_pendientes_rodolfo(sb: Any) -> None:
    """Si alguna propuesta de Rodolfo se guardó con plan_video pero sin MP4, la renderiza y sube ahora."""
    reel_script = REPO_ROOT / "autopilot" / "generar_reel.py"
    if not reel_script.exists():
        return
    res = sb.table("ia_propuestas").select("*").eq("agente_slug", "rodolfo").order("created_at", desc=True).limit(5).execute()
    for prop in (res.data or []):
        if prop.get("estado") == "rechazada":
            continue
        payload = prop.get("payload_json") or prop.get("datos_json") or {}
        if payload.get("video_preview_url") or not payload.get("plan_video"):
            continue
        log.info(f"🎬 Reintentando renderizar MP4 pendiente para propuesta #{prop['id']}...")
        url, path, err = _renderizar_y_subir_reel(sb, payload["plan_video"], reel_script)
        payload["video_preview_url"] = url
        payload["video_storage_path"] = path
        payload["video_error"] = err
        if url:
            payload["resultado_ejecucion"] = "Vídeo MP4 de Rodolfo renderizado y listo para descargar."
        sb.table("ia_propuestas").update({"datos_json": payload, "payload_json": payload}).eq("id", prop["id"]).execute()
        if url:
            actualizar_agente(sb, "rodolfo", "esperando_ok", f"🎬 MP4 listo: {prop['titulo'][:60]}")
        break


def producir_curso_paco(snap: Dict[str, Any], foco: str) -> Dict[str, Any]:
    """Paco diseña un curso completo (mínimo 5 temas teóricos + actividades + test) con JSON listo para compilar PDFs."""
    prompt = f"""
Eres Paco ("Sudo Quiz"), arquitecto de cursos y exámenes de TecnoCore Academia (SMR/ASIR).
Modo={snap['modo_academia']} (alumnos_activos={snap['alumnos_activos']}). En captacion_cero prioriza mini-cursos imán gratuitos o cursos estrella muy buscados.
Tema encargado por la Junta: {foco}

REGLA OBLIGATORIA: El curso DEBE tener COMO MÍNIMO 5 temas teóricos ("leccion") repartidos en 2 bloques, MÁS un tema de actividades ("practica_guiada") por bloque y un test autocorregible ("examen_bloque").
Cada tema de teoría tendrá después su propio PDF extenso con portada, logo y dibujitos; cada "practica_guiada" tendrá su PDF de actividades y otro PDF de solucionario aparte.

Devuelve JSON estricto:
{{
  "titulo": "Título claro del curso",
  "subtitulo": "Subtítulo directo con beneficio",
  "codigo_curso": "TC-AUTO-01",
  "categoria": "Sistemas y Linux",
  "nivel": "desde_cero",
  "tipo_acceso": "gratis",
  "precio": 0,
  "por_que_se_busca": "Explicación concreta de por qué lo buscan alumnos de FP/principiantes",
  "publico_objetivo": "1º SMR / 1º ASIR / Autodidactas",
  "bloques": [
    {{
      "bloque_numero": 1,
      "bloque_titulo": "Bloque 1: Fundamentos y Primeros Pasos",
      "lecciones": [
        {{"tipo_item": "leccion", "titulo": "Tema 1: Introducción y arquitectura base", "resumen": "Qué aprenderás en el tema 1", "contenido_teorico": "Explicación clara y didáctica.", "duracion_minutos": 15, "es_gratis_preview": true}},
        {{"tipo_item": "leccion", "titulo": "Tema 2: Primeros comandos y conceptos clave", "resumen": "Qué aprenderás en el tema 2", "contenido_teorico": "Explicación paso a paso.", "duracion_minutos": 18, "es_gratis_preview": true}},
        {{"tipo_item": "leccion", "titulo": "Tema 3: Casos prácticos esenciales", "resumen": "Qué aprenderás en el tema 3", "contenido_teorico": "Ejemplos comentados.", "duracion_minutos": 20, "es_gratis_preview": true}},
        {{"tipo_item": "practica_guiada", "titulo": "Actividades Bloque 1: Laboratorio práctico guiado", "resumen": "Boletín PDF de 5 ejercicios + Solucionario PDF aparte", "contenido_teorico": "Descarga el boletín de actividades del bloque 1 y resuelve los 5 ejercicios antes de revisar el solucionario.", "duracion_minutos": 30, "es_gratis_preview": true}},
        {{"tipo_item": "examen_bloque", "titulo": "Test Autocorregible del Bloque 1", "resumen": "Comprueba tu nivel", "contenido_teorico": "Supera al menos 5/10.", "duracion_minutos": 12, "es_gratis_preview": true}}
      ]
    }},
    {{
      "bloque_numero": 2,
      "bloque_titulo": "Bloque 2: Dominio Real y Resolución de Fallos",
      "lecciones": [
        {{"tipo_item": "leccion", "titulo": "Tema 4: Configuración avanzada y buenas prácticas", "resumen": "Qué aprenderás en el tema 4", "contenido_teorico": "Explicación detallada.", "duracion_minutos": 20, "es_gratis_preview": false}},
        {{"tipo_item": "leccion", "titulo": "Tema 5: Diagnóstico de errores reales y examen FP", "resumen": "Qué aprenderás en el tema 5", "contenido_teorico": "Casos de examen.", "duracion_minutos": 22, "es_gratis_preview": false}},
        {{"tipo_item": "practica_guiada", "titulo": "Actividades Bloque 2: Reto final paso a paso", "resumen": "Boletín PDF de actividades + Solucionario PDF aparte", "contenido_teorico": "Resuelve el reto práctico del bloque 2.", "duracion_minutos": 35, "es_gratis_preview": false}},
        {{"tipo_item": "examen_bloque", "titulo": "Test Final Autocorregible del Curso", "resumen": "Evaluación global del curso", "contenido_teorico": "Demuestra todo lo aprendido.", "duracion_minutos": 15, "es_gratis_preview": false}}
      ]
    }}
  ],
  "examen_json": {{
    "modo": "autocorregible",
    "nota_minima": 5,
    "es_publico_gancho": true,
    "preguntas": [
      {{"tipo": "opcion_unica", "enunciado": "Pregunta técnica clara 1", "codigo_opcional": null, "opciones_json": ["A", "B", "C", "D"], "respuesta_correcta_json": 0, "alternativas_validas_json": [], "puntos": 1, "explicacion": "Por qué A es correcta.", "dificultad": "facil"}},
      {{"tipo": "verdadero_falso", "enunciado": "Afirmación técnica 2", "codigo_opcional": null, "opciones_json": ["Verdadero", "Falso"], "respuesta_correcta_json": 0, "alternativas_validas_json": [], "puntos": 1, "explicacion": "Explicación breve.", "dificultad": "facil"}},
      {{"tipo": "respuesta_corta", "enunciado": "Escribe el comando Linux para listar permisos detallados:", "codigo_opcional": "$ ...", "opciones_json": [], "respuesta_correcta_json": "ls -l", "alternativas_validas_json": ["ls -la", "ls -al"], "puntos": 1, "explicacion": "ls -l muestra permisos, dueño, grupo y tamaño.", "dificultad": "media"}},
      {{"tipo": "opcion_unica", "enunciado": "Pregunta técnica clara 4", "codigo_opcional": null, "opciones_json": ["Opción 1", "Opción 2", "Opción 3", "Opción 4"], "respuesta_correcta_json": 1, "alternativas_validas_json": [], "puntos": 1, "explicacion": "Explicación clara.", "dificultad": "media"}},
      {{"tipo": "verdadero_falso", "enunciado": "Afirmación técnica 5", "codigo_opcional": null, "opciones_json": ["Verdadero", "Falso"], "respuesta_correcta_json": 1, "alternativas_validas_json": [], "puntos": 1, "explicacion": "Explicación final.", "dificultad": "dificil"}}
    ]
  }}
}}
"""
    curso = llamar_gemini_json(prompt, temperature=0.55)
    # Garantizar al menos 5 temas teóricos si la IA devolviera menos
    bloques = curso.get("bloques") if isinstance(curso.get("bloques"), list) else []
    if not bloques:
        bloques = [{"bloque_numero": 1, "bloque_titulo": "Bloque 1: Temario Principal", "lecciones": []}]
        curso["bloques"] = bloques
    teoricos = sum(1 for b in bloques for l in (b.get("lecciones") or []) if (l.get("tipo_item") or "leccion") == "leccion")
    while teoricos < 5:
        teoricos += 1
        bloques[0].setdefault("lecciones", []).insert(
            max(0, len(bloques[0].get("lecciones") or []) - 1),
            {
                "tipo_item": "leccion",
                "titulo": f"Tema {teoricos}: Profundización práctica en {curso.get('titulo') or foco}",
                "resumen": f"Ampliación didáctica del tema {teoricos}.",
                "contenido_teorico": "Contenido ampliado paso a paso.",
                "duracion_minutos": 15,
                "es_gratis_preview": teoricos <= 3,
            },
        )
    return {"curso_propuesto_json": curso, "examen_json": curso.get("examen_json", {})}


def producir_email_pili(snap: Dict[str, Any], foco: str) -> Dict[str, Any]:
    prompt = f"""
Eres Pili ("La Promo con Gracia"), especialista en Email Marketing de TecnoCore Academia.
Modo={snap['modo_academia']}, apertura={snap['fecha_apertura']}. Encargo: {foco}
Devuelve JSON estricto:
{{
  "asunto_a": "Asunto A persuasivo (sin spam)",
  "asunto_b": "Asunto B curioso",
  "preheader": "Texto corto de previsualización",
  "segmento": "todos_optin",
  "cuerpo_html": "<div style='font-family:Poppins,sans-serif;background:#090d16;color:#f8fafc;padding:24px;border-radius:16px'><h2 style='color:#06b6d4'>Titular</h2><p>Texto cercano de Profe Carlos hacia febrero 2027 con enlace a juegos.html y laboratorio.html</p></div>"
}}
"""
    em = llamar_gemini_json(prompt, temperature=0.7)
    return {"email_html": em.get("cuerpo_html", ""), "asunto_a": em.get("asunto_a"), "asunto_b": em.get("asunto_b"), "preheader": em.get("preheader"), "segmento": em.get("segmento", "todos_optin")}


def producir_factura_modelo_facundo(sb: Any, uri_logo: str, snap: Dict[str, Any]) -> Dict[str, Any]:
    """Don Facundo audita tarifas 0€ y genera un PDF de factura modelo en Storage."""
    html_doc = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><style>
    body{{font-family:Poppins,sans-serif;padding:36px;color:#0f172a}}
    .top{{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #06b6d4;padding-bottom:16px}}
    .box{{margin-top:24px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:12px;padding:18px}}
    table{{width:100%;border-collapse:collapse;margin-top:20px}}th,td{{padding:10px;border-bottom:1px solid #e2e8f0;text-align:left}}
    </style></head><body>
    <div class="top">
      <div style="display:flex;align-items:center;gap:12px">{f'<img src="{uri_logo}" style="width:48px;height:48px;border-radius:10px">' if uri_logo else ''}<div><h2 style="margin:0">TecnoCore Academia</h2><small>Carlos José Prieto Delgado · Arcos de la Frontera</small></div></div>
      <div style="text-align:right"><strong>FACTURA MODELO #TC-2027-0001</strong><br><small>Fecha: {date.today().isoformat()}</small></div>
    </div>
    <div class="box"><strong>Estado actual:</strong> Modo {snap['modo_academia']} · {snap['alumnos_activos']} alumnos activos · Infraestructura 0 €/mes (GitHub Pages + Supabase Free + Apps Script).</div>
    <table><thead><tr><th>Concepto</th><th>Modalidad</th><th>Importe</th></tr></thead><tbody>
      <tr><td>Clase Particular SMR/ASIR (1 hora)</td><td>1 a 1 Online/Presencial</td><td>15,00 €</td></tr>
      <tr><td>Grupo Reducido (2-4 alumnos)</td><td>Por alumno / hora</td><td>10,00 €</td></tr>
      <tr><td>Bono Fundadores Febrero 2027 (4h + Campus)</td><td>Oferta Lanzamiento</td><td>49,00 €</td></tr>
    </tbody></table></body></html>"""
    pdf_url = ""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "factura_modelo_facundo.pdf"
            html_a_pdf(html_doc, p)
            fname = f"facturas_modelo/facundo_modelo_{int(time.time())}.pdf"
            sb.storage.from_("entregas").upload(fname, p.read_bytes(), {"content-type": "application/pdf", "upsert": "true"})
            pdf_url = sb.storage.from_("entregas").get_public_url(fname)
    except Exception as e:
        log.warning(f"⚠️ No se pudo compilar PDF modelo de Facundo: {e}")

    return {
        "pdf_url": pdf_url,
        "plan_tarifas": "Individual 15€/h · Grupo 10€/h · Bono Fundadores Feb 2027: 49€",
        "marcador_100": f"{snap['alumnos_activos']} / 100 alumnos · Coste infraestructura: 0,00 €/mes",
    }


def generar_examen_completo_ia(
    titulo_tema: str,
    curso_titulo: str = "",
    num_preguntas: int = 10,
    temas_contexto: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Paco y Evaristo diseñan un examen autocorregible completo de 10 preguntas basado en los temas del bloque."""
    ctx_txt = "\n".join(f"- {t}" for t in (temas_contexto or []) if t)
    prompt = f"""
Sois Paco (Arquitecto de Tests) y Evaristo (Auditor QA Docente) de TecnoCore Academia.
Diseñad un EXAMEN AUTOCORREGIBLE con EXACTAMENTE {num_preguntas} preguntas ÚNICAS y ESPECÍFICAS para: "{titulo_tema}" {f'del curso "{curso_titulo}"' if curso_titulo else ''}.

TEMARIO REAL QUE ENTRA EN ESTE EXAMEN (basad las {num_preguntas} preguntas EXCLUSIVAMENTE en estos temas, sin repetir preguntas genéricas):
{ctx_txt or f'- {titulo_tema} ({curso_titulo})'}

Mezclad los 5 tipos: opcion_unica, opcion_multiple, verdadero_falso, respuesta_corta (comandos exactos) y rellenar_hueco.
Devuelve JSON estricto con EXACTAMENTE {num_preguntas} elementos en "preguntas":
{{
  "titulo": "Examen Autocorregible: {titulo_tema[:80]}",
  "descripcion": "Evaluación práctica diseñada por Paco y validada por Evaristo.",
  "modo": "autocorregible",
  "nota_minima": 5,
  "tiempo_limite_min": 15,
  "es_publico_gancho": true,
  "preguntas": [
    {{
      "tipo": "opcion_unica",
      "enunciado": "Pregunta clara 1",
      "codigo_opcional": null,
      "opciones_json": ["Opción A", "Opción B", "Opción C", "Opción D"],
      "respuesta_correcta_json": 0,
      "alternativas_validas_json": [],
      "puntos": 1,
      "explicacion": "Explicación didáctica de por qué A es correcta.",
      "dificultad": "facil"
    }},
    {{
      "tipo": "respuesta_corta",
      "enunciado": "Comando exacto para...",
      "codigo_opcional": "$ ...",
      "opciones_json": [],
      "respuesta_correcta_json": "comando",
      "alternativas_validas_json": ["variante1", "variante2"],
      "puntos": 1.5,
      "explicacion": "Explicación del comando.",
      "dificultad": "media"
    }}
  ]
}}
"""
    ex = llamar_gemini_json(prompt, 0.5) or {}
    if not isinstance(ex.get("preguntas"), list):
        ex["preguntas"] = []
    return ex


def producir_entregable_agente(sb: Any, slug: str, titulo: str, snap: Dict[str, Any], uri_logo: str) -> Dict[str, Any]:
    if slug == "rodolfo":
        return producir_video_rodolfo(sb, snap, titulo)
    if slug == "paco":
        if any(k in titulo.lower() for k in ("simulacro", "examen", "test autocorregible")) and "curso" not in titulo.lower():
            ex = generar_examen_completo_ia(titulo, "", 10)
            return {"examen_json": ex, "es_examen_independiente": True}
        return producir_curso_paco(snap, titulo)
    if slug == "pili":
        return producir_email_pili(snap, titulo)
    if slug == "facundo":
        return producir_factura_modelo_facundo(sb, uri_logo, snap)
    if slug == "carmela":
        d = llamar_gemini_json(f"Eres Carmela (La Cierra-Leads). En modo {snap['modo_academia']}, redacta un pack accionable para: {titulo}. Devuelve JSON: {{\"guion_captacion\":\"...\",\"mensaje_whatsapp\":\"...\",\"whatsapp_url\":\"https://wa.me/?text=...\",\"donde_publicar\":\"TikTok / Superprof / Discord FP\"}}", 0.7)
        return d
    if slug == "lolo":
        return llamar_gemini_json(f"Eres Lolo (El Rescata-Vagos). Diseña para: {titulo}. Devuelve JSON: {{\"reto_semanal\":\"...\",\"mensaje_bienvenida_d1\":\"...\",\"mensaje_d3\":\"...\"}}", 0.7)
    if slug == "evaristo":
        if any(k in titulo.lower() for k in ("simulacro", "examen", "test")):
            ex = generar_examen_completo_ia(titulo, "", 10)
            return {"examen_json": ex, "es_examen_independiente": True}
        return llamar_gemini_json(f"Eres Evaristo (El Boli Rojo). Audita como docente exigente: {titulo} (modo {snap['modo_academia']}). Devuelve JSON: {{\"auditoria_qa\":[\"✅ ...\",\"❌ ...\"],\"nota_sugerida\":8.5,\"recomendacion\":\"...\"}}", 0.5)
    if slug in ("keka", "rufi"):
        return llamar_gemini_json(f"Eres {AGENTES_META[slug]['nombre']} de TecnoCore. Prepara mejora real para: {titulo}. Devuelve JSON: {{\"archivo_objetivo\":\"guias.html o index.html\",\"bloque_html_sugerido\":\"<section>...</section>\",\"resumen_cambio\":\"...\"}}", 0.5)
    return {}


# ==============================================================================
# JUNTA AUTÓNOMA DE DIRECCIÓN (1 LLAMADA ESTRUCTURADA MULTI-TURNO + ACUERDOS)
# ==============================================================================
def celebrar_junta_directiva(sb: Any, snap: Dict[str, Any], uri_logo: str, solo_agente: Optional[str] = None) -> None:
    log.info(f"🏛️ Convocando Junta Autónoma ({snap['modo_academia']}) | Días a apertura: {snap['dias_para_apertura']}")

    # Leer buzón de temas enviados por Carlos desde ciudad-ia.html
    tema_admin = ""
    buzon_id = None
    try:
        bz_all = sb.table("ia_buzon_junta").select("*").eq("estado", "pendiente").order("created_at", desc=False).limit(20).execute().data or []
        elegido = None
        if solo_agente:
            pref = f"[PARA @{solo_agente}]"
            elegido = next((b for b in bz_all if pref.lower() in str(b.get("tema") or "").lower()), None)
        if not elegido and bz_all:
            elegido = bz_all[0]
        if elegido:
            buzon_id = elegido["id"]
            tema_admin = re.sub(r"^\[PARA @[a-z0-9_]+\]\s*", "", str(elegido.get("tema") or ""), flags=re.IGNORECASE).strip()
    except Exception:
        pass

    if solo_agente and solo_agente in AGENTES_META:
        # Ejecución directa de un único agente solicitado desde workflow o panel
        actualizar_agente(sb, solo_agente, "trabajando", f"Produciendo entregable prioritario en modo {snap['modo_academia']}...")
        titulo = tema_admin or f"Iniciativa prioritaria de {AGENTES_META[solo_agente]['nombre']} ({snap['modo_academia']})"
        payload = producir_entregable_agente(sb, solo_agente, titulo, snap, uri_logo)
        sb.table("ia_propuestas").insert({
            "agente_slug": solo_agente,
            "tipo": "video_rodolfo" if solo_agente == "rodolfo" else ("nuevo_curso" if solo_agente == "paco" else solo_agente),
            "tipo_accion": solo_agente,
            "titulo": titulo,
            "resumen": f"Entregable generado directamente por {AGENTES_META[solo_agente]['nombre']} ({AGENTES_META[solo_agente]['apodo']}).",
            "resumen_ejecutivo": f"Entregable de {AGENTES_META[solo_agente]['dep']} listo para tu OK.",
            "por_que_sirve": f"Diseñado para modo {snap['modo_academia']} ({snap['alumnos_activos']} alumnos activos).",
            "impacto_esperado": "Tráfico y primeros alumnos hacia Febrero 2027",
            "datos_json": payload,
            "payload_json": payload,
            "prioridad": "alta",
            "estado": "pendiente",
        }).execute()
        if buzon_id:
            try:
                sb.table("ia_buzon_junta").update({"estado": "debatido"}).eq("id", buzon_id).execute()
            except Exception:
                pass
        actualizar_agente(sb, solo_agente, "esperando_ok", "✅ Propuesta lista en tu bandeja.")
        return

    # Evitar saturar bandeja si ya hay >= 6 propuestas pendientes
    if snap["propuestas_pendientes"] >= 6 and not tema_admin:
        log.info("📬 Bandeja con >= 6 propuestas pendientes. Saltamos creación de nuevas propuestas en este ciclo.")
        return

    for slug in AGENTES_META:
        actualizar_agente(sb, slug, "en_junta", "Debatiendo en la Junta de Dirección...")

    prompt_junta = f"""
Eres el simulador de la Junta Autónoma de Dirección de TecnoCore City (9 agentes IA con humor, rigor técnico y cero paja corporativa).
SNAPSHOT REAL DE SUPABASE AHORA MISMO:
{json.dumps(snap, ensure_ascii=False)}
TEMA ENVIADO POR CARLOS (EL JEFE): "{tema_admin or 'Ninguno: la Junta elige el foco más urgente para pasar de 0 a primeros alumnos antes de Febrero 2027'}"

Los 9 agentes son: rodolfo (vídeos MP4), paco (cursos + tests autocorregibles), keka (SEO/guías), carmela (captación/leads), pili (emails prelanzamiento), lolo (retención/duelos), rufi (QA web/conversión), evaristo (QA docente/correcciones), facundo (precios/costes 0€/facturas).

Genera JSON estricto con 1 reunión realista multi-turno donde:
- Ronda 1: diagnóstico breve con los datos reales.
- Ronda 2: debate cruzado (unos agentes responden a otros usando "responde_a", ej. Evaristo cuestionando a Paco o Facundo frenando gastos).
- Ronda 3: exactamente 2 o 3 entregables prioritarios reales para producir AHORA.
{{
  "titulo": "Título de la Junta",
  "tema_principal": "Foco principal",
  "resumen_ejecutivo": "Resumen directo en 2 líneas",
  "orden_del_dia": ["Punto 1", "Punto 2", "Punto 3"],
  "mensajes": [
    {{"agente_slug": "facundo", "responde_a": null, "etiqueta": "alerta", "texto": "..."}},
    {{"agente_slug": "paco", "responde_a": "facundo", "etiqueta": "idea", "texto": "..."}},
    {{"agente_slug": "evaristo", "responde_a": "paco", "etiqueta": "debate", "texto": "..."}},
    {{"agente_slug": "rodolfo", "responde_a": "evaristo", "etiqueta": "idea", "texto": "..."}},
    {{"agente_slug": "carmela", "responde_a": "rodolfo", "etiqueta": "acuerdo", "texto": "..."}}
  ],
  "acuerdos": ["Acuerdo 1", "Acuerdo 2"],
  "entregables": [
    {{"agente_slug": "rodolfo", "origen_agente": "carmela", "tipo_accion": "video_rodolfo", "titulo": "Reel concreto de SMR/ASIR", "por_que_sirve": "...", "impacto_esperado": "...", "prioridad": "alta"}},
    {{"agente_slug": "paco", "origen_agente": "evaristo", "tipo_accion": "nuevo_curso", "titulo": "Curso concreto con Test Autocorregible", "por_que_sirve": "...", "impacto_esperado": "...", "prioridad": "alta"}}
  ]
}}
"""
    acta = llamar_gemini_json(prompt_junta, temperature=0.72)

    reunion_res = sb.table("ia_reuniones").insert({
        "edificio_sede": "Junta Autónoma de Dirección",
        "titulo": acta.get("titulo") or "Junta Estratégica TecnoCore 2.0",
        "modo_academia": snap["modo_academia"],
        "tema_principal": tema_admin or acta.get("tema_principal") or "Plan Captación 0 → Primeros Alumnos",
        "convocada_por": "admin" if tema_admin else "cron",
        "orden_del_dia_json": acta.get("orden_del_dia") or [],
        "mensajes_json": acta.get("mensajes") or [],
        "acuerdos_json": acta.get("acuerdos") or [],
        "resumen_ejecutivo": acta.get("resumen_ejecutivo") or "",
    }).execute()
    reunion_id = reunion_res.data[0]["id"] if reunion_res.data else None

    if buzon_id and reunion_id:
        sb.table("ia_buzon_junta").update({"estado": "debatido", "reunion_id": reunion_id}).eq("id", buzon_id).execute()

    for ent in (acta.get("entregables") or [])[:3]:
        slug = ent.get("agente_slug")
        if slug not in AGENTES_META:
            continue
        tit = str(ent.get("titulo") or "Propuesta de mejora")
        actualizar_agente(sb, slug, "trabajando", f"Fabricando: {tit[:80]}")
        payload = producir_entregable_agente(sb, slug, tit, snap, uri_logo)
        sb.table("ia_propuestas").insert({
            "agente_slug": slug,
            "reunion_id": reunion_id,
            "origen_agente": ent.get("origen_agente"),
            "tipo": ent.get("tipo_accion") or slug,
            "tipo_accion": ent.get("tipo_accion") or slug,
            "titulo": tit,
            "resumen": ent.get("por_que_sirve") or "",
            "resumen_ejecutivo": ent.get("por_que_sirve") or "",
            "por_que_sirve": ent.get("por_que_sirve") or "",
            "impacto_esperado": ent.get("impacto_esperado") or "",
            "datos_json": payload,
            "payload_json": payload,
            "prioridad": ent.get("prioridad") or "alta",
            "estado": "pendiente",
        }).execute()
        actualizar_agente(sb, slug, "esperando_ok", f"✅ Esperando tu OK: {tit[:70]}")

    for slug in AGENTES_META:
        # Los que no quedaron esperando_ok vuelven a activo/reposo con frase de junta
        msg_final = next((m["texto"] for m in reversed(acta.get("mensajes") or []) if m.get("agente_slug") == slug), "Listo para el siguiente ciclo.")
        if not any(e.get("agente_slug") == slug for e in (acta.get("entregables") or [])[:3]):
            actualizar_agente(sb, slug, "activo", msg_final)


def _actualizar_progreso_curso_prop(sb: Any, prop_id: Optional[int], payload: Dict[str, Any], fase: str, pct: int, paso: str, errores: Optional[List[str]] = None) -> None:
    if not prop_id:
        return
    try:
        prev = (payload.get("progreso_creacion") or {}).get("bloques_live") or []
        if not prev or prev[-1] != paso[:180]:
            prev = (prev + [paso[:180]])[-8:]
        payload["progreso_creacion"] = {
            "fase": fase,
            "porcentaje": min(100, max(0, int(pct))),
            "paso_actual": paso[:220],
            "bloques_live": prev,
            "errores": (errores or [])[:10],
            "actualizado_en": datetime.now(timezone.utc).isoformat(),
        }
        sb.table("ia_propuestas").update({"payload_json": payload, "datos_json": payload}).eq("id", prop_id).execute()
    except Exception:
        pass


def compilar_pdfs_curso_completo(
    sb: Any,
    curso_id: int,
    curso_titulo: str,
    uri_logo: str,
    prop_id: Optional[int] = None,
    payload: Optional[Dict[str, Any]] = None,
) -> Tuple[int, int, int, List[str]]:
    """Garantiza >=5 temas teóricos + práctica guiada + examen completo, reportando progreso en vivo y verificando 0 faltantes."""
    c_exists = sb.table("cursos").select("id").eq("id", curso_id).limit(1).execute().data
    if not c_exists:
        log.info(f"ℹ️ Curso #{curso_id} ya no existe en BD; se omite compilación.")
        return -1, -1, 0, []

    pl_ref = payload if isinstance(payload, dict) else {}
    errores: List[str] = []
    _actualizar_progreso_curso_prop(sb, prop_id, pl_ref, "iniciando", 12, f"Auditando estructura de '{curso_titulo[:50]}'...")

    lecs = (
        sb.table("lecciones")
        .select("*")
        .eq("curso_id", curso_id)
        .order("bloque_numero", desc=False)
        .order("orden_leccion", desc=False)
        .execute()
        .data
        or []
    )

    # Si un curso venía incompleto (< 5 temas teóricos o sin practica_guiada), lo completamos antes de compilar PDFs
    teoricos_actuales = [l for l in lecs if (l.get("tipo_item") or "leccion") == "leccion"]
    practicas_actuales = [l for l in lecs if (l.get("tipo_item") or "") == "practica_guiada"]
    next_ord = max([int(l.get("orden_leccion") or 1) for l in lecs] or [0]) + 1
    b_num = max([int(l.get("bloque_numero") or 1) for l in lecs] or [1])
    b_tit_def = next((l.get("bloque_titulo") for l in reversed(lecs) if l.get("bloque_titulo")), f"Bloque {b_num}")

    faltan_temas = max(0, 5 - len(teoricos_actuales))
    if faltan_temas > 0 or not practicas_actuales:
        plan_extra = llamar_gemini_json(
            f'Completa el curso "{curso_titulo}" generando {faltan_temas} títulos de temas teóricos nuevos y 1 práctica guiada. '
            f'Devuelve JSON: {{"temas": [{{"titulo": "...", "resumen": "..."}}], "practica_titulo": "Actividades prácticas: ..."}}',
            0.55,
        ) or {}
        extra_temas = plan_extra.get("temas") or []
        for idx in range(faltan_temas):
            t_info = extra_temas[idx] if idx < len(extra_temas) else {}
            tit_t = str(t_info.get("titulo") or f"Tema {len(teoricos_actuales) + idx + 1}: Ampliación práctica de {curso_titulo}")[:140]
            sb.table("lecciones").insert({
                "curso_id": curso_id,
                "bloque_numero": b_num,
                "bloque_titulo": b_tit_def,
                "orden_leccion": next_ord,
                "titulo": tit_t,
                "slug": slugify(tit_t) + f"-{next_ord}",
                "tipo_item": "leccion",
                "resumen_corto": str(t_info.get("resumen") or "Contenido ampliado paso a paso.")[:250],
                "contenido_teoria": "Manual completo disponible en el PDF de apuntes del tema.",
                "duracion_minutos": 18,
                "es_gratis_preview": False,
                "estado": "publicado",
            }).execute()
            next_ord += 1
        if not practicas_actuales:
            p_tit = str(plan_extra.get("practica_titulo") or f"Actividades Prácticas: {curso_titulo}")[:140]
            sb.table("lecciones").insert({
                "curso_id": curso_id,
                "bloque_numero": b_num,
                "bloque_titulo": b_tit_def,
                "orden_leccion": next_ord,
                "titulo": p_tit,
                "slug": slugify(p_tit) + f"-{next_ord}",
                "tipo_item": "practica_guiada",
                "resumen_corto": "Boletín de ejercicios en PDF + Solucionario oficial aparte.",
                "contenido_teoria": "Descarga el boletín de actividades y resuelve los ejercicios paso a paso.",
                "tiene_actividad": True,
                "mostrar_solucionario": False,
                "duracion_minutos": 30,
                "es_gratis_preview": False,
                "estado": "publicado",
            }).execute()

        lecs = (
            sb.table("lecciones")
            .select("*")
            .eq("curso_id", curso_id)
            .order("bloque_numero", desc=False)
            .order("orden_leccion", desc=False)
            .execute()
            .data
            or []
        )
    pdfs_temas = 0
    pdfs_practicas = 0
    total_bloques = max([int(l.get("bloque_numero") or 1) for l in lecs] or [1])
    total_temas = sum(1 for l in lecs if (l.get("tipo_item") or "leccion") == "leccion")
    total_ej = sum(1 for l in lecs if (l.get("tipo_item") or "") == "practica_guiada")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        total_pasos = max(1, len(lecs))
        for idx_l, lec in enumerate(lecs, 1):
            tipo = lec.get("tipo_item") or "leccion"
            lid = lec["id"]
            b_tit = lec.get("bloque_titulo") or f"Bloque {lec.get('bloque_numero') or 1}"
            pct_live = 15 + int((idx_l / total_pasos) * 78)
            if tipo == "leccion" and not lec.get("pdf_apuntes_url"):
                _actualizar_progreso_curso_prop(sb, prop_id, pl_ref, "compilando_apuntes", pct_live, f"Generando PDF de apuntes ({idx_l}/{total_pasos}): {str(lec.get('titulo') or '')[:55]}", errores)
                pdf_local = tmp_dir / f"tema_{lid}.pdf"
                resumen_ext = generar_pdf_tema(llamar_gemini_json, curso_titulo, b_tit, lec, uri_logo, pdf_local)
                url_pdf = subir_pdf_storage(sb, pdf_local, "apuntes", f"cursos/curso_{curso_id}/tema_{lid}_{int(time.time())}.pdf")
                if url_pdf:
                    upd = {"pdf_apuntes_url": url_pdf}
                    if resumen_ext and len(str(lec.get("contenido_teoria") or "")) < 180:
                        upd["contenido_teoria"] = f"{lec.get('contenido_teoria') or ''}\n\n{resumen_ext}".strip()
                    sb.table("lecciones").update(upd).eq("id", lid).execute()
                    pdfs_temas += 1
                    log.info(f"📖 PDF de apuntes generado para lección #{lid}: {lec.get('titulo')}")
                else:
                    errores.append(f"No se pudo subir PDF de apuntes en lección #{lid} ({lec.get('titulo')})")
            elif tipo == "practica_guiada" and (not lec.get("pdf_boletin_url") or not lec.get("solucionario_url")):
                _actualizar_progreso_curso_prop(sb, prop_id, pl_ref, "compilando_actividades", pct_live, f"Generando Boletín + Solucionario PDF ({idx_l}/{total_pasos}): {str(lec.get('titulo') or '')[:50]}", errores)
                bol_local = tmp_dir / f"actividades_{lid}.pdf"
                sol_local = tmp_dir / f"solucionario_{lid}.pdf"
                escenario = generar_pdfs_practica_y_solucionario(
                    llamar_gemini_json, curso_titulo, b_tit, lec.get("titulo") or "Actividades Prácticas", uri_logo, bol_local, sol_local
                )
                url_bol = subir_pdf_storage(sb, bol_local, "boletines", f"cursos/curso_{curso_id}/actividades_{lid}_{int(time.time())}.pdf")
                url_sol = subir_pdf_storage(sb, sol_local, "boletines", f"cursos/curso_{curso_id}/solucionario_{lid}_{int(time.time())}.pdf")
                upd = {
                    "tiene_actividad": True,
                    "titulo_actividad": lec.get("titulo") or "Actividades del bloque",
                    "instrucciones_actividad": escenario or lec.get("contenido_teoria") or "Descarga el boletín PDF y resuelve los ejercicios.",
                    "mostrar_solucionario": False,
                }
                if url_bol:
                    upd["pdf_boletin_url"] = url_bol
                else:
                    errores.append(f"Falta PDF de actividades en lección #{lid}")
                if url_sol:
                    upd["solucionario_url"] = url_sol
                else:
                    errores.append(f"Falta PDF solucionario en lección #{lid}")
                sb.table("lecciones").update(upd).eq("id", lid).execute()
                if url_bol and url_sol:
                    pdfs_practicas += 1
                    log.info(f"🛠️ PDFs de actividades + solucionario aparte generados para lección #{lid}")
            elif tipo == "examen_bloque":
                _actualizar_progreso_curso_prop(sb, prop_id, pl_ref, "creando_examenes", pct_live, f"Verificando examen autocorregible 10Q ({idx_l}/{total_pasos})...", errores)
                ex_cfg = sb.table("examenes_config").select("id").eq("leccion_id", lid).limit(1).execute().data
                ex_id = ex_cfg[0]["id"] if ex_cfg else None
                num_q = 0
                if ex_id:
                    q_res = sb.table("examenes_preguntas").select("id").eq("examen_id", ex_id).execute().data or []
                    num_q = len(q_res)
                if not ex_id or num_q < 10:
                    b_num_actual = lec.get("bloque_numero") or 1
                    temas_bloque = [
                        f"{l.get('titulo')}: {(l.get('resumen_corto') or l.get('contenido_teoria') or '')[:180]}"
                        for l in lecs
                        if (l.get("bloque_numero") or 1) == b_num_actual and (l.get("tipo_item") or "leccion") != "examen_bloque"
                    ]
                    if not temas_bloque:
                        temas_bloque = [
                            f"{l.get('titulo')}: {(l.get('resumen_corto') or '')[:140]}"
                            for l in lecs
                            if (l.get("tipo_item") or "leccion") != "examen_bloque"
                        ]
                    ex_gen = generar_examen_completo_ia(lec.get("titulo") or b_tit, curso_titulo, 10, temas_bloque)
                    if not ex_id:
                        ins_cfg = sb.table("examenes_config").insert({
                            "leccion_id": lid,
                            "modo": "autocorregible",
                            "nota_minima": float(ex_gen.get("nota_minima") or 5),
                            "tiempo_limite_min": int(ex_gen.get("tiempo_limite_min") or 15),
                            "es_publico_gancho": True,
                        }).execute().data
                        ex_id = ins_cfg[0]["id"] if ins_cfg else None
                    if ex_id and ex_gen.get("preguntas"):
                        if num_q > 0:
                            sb.table("examenes_preguntas").delete().eq("examen_id", ex_id).execute()
                        qs = [
                            {
                                "examen_id": ex_id,
                                "orden": qi,
                                "tipo": q.get("tipo") if q.get("tipo") in ("opcion_unica", "opcion_multiple", "verdadero_falso", "respuesta_corta", "rellenar_hueco") else "opcion_unica",
                                "enunciado": q.get("enunciado") or f"Pregunta {qi}",
                                "codigo_opcional": q.get("codigo_opcional"),
                                "opciones_json": q.get("opciones_json") or [],
                                "respuesta_correcta_json": q.get("respuesta_correcta_json", 0),
                                "alternativas_validas_json": q.get("alternativas_validas_json") or [],
                                "puntos": float(q.get("puntos") or 1),
                                "explicacion": q.get("explicacion") or "",
                                "dificultad": q.get("dificultad") if q.get("dificultad") in ("facil", "media", "dificil") else "media",
                            }
                            for qi, q in enumerate(ex_gen.get("preguntas") or [], 1)
                        ]
                        if qs:
                            sb.table("examenes_preguntas").insert(qs).execute()
                            log.info(f"📝 Examen autocorregible ({len(qs)} preg.) diseñado por Paco+Evaristo para lección #{lid}")

    # Verificación estricta final en BD: confirmar que no falta ningún PDF ni examen
    lecs_check = sb.table("lecciones").select("id, tipo_item, pdf_apuntes_url, pdf_boletin_url, solucionario_url").eq("curso_id", curso_id).execute().data or []
    faltantes = 0
    for lc in lecs_check:
        tp = lc.get("tipo_item") or "leccion"
        if tp == "leccion" and not lc.get("pdf_apuntes_url"):
            faltantes += 1
        elif tp == "practica_guiada":
            if not lc.get("pdf_boletin_url"):
                faltantes += 1
            if not lc.get("solucionario_url"):
                faltantes += 1

    try:
        sb.table("cursos").update({
            "total_bloques": total_bloques,
            "total_temas": total_temas,
            "total_ejercicios": total_ej,
        }).eq("id", curso_id).execute()
    except Exception:
        pass

    if faltantes == 0:
        _actualizar_progreso_curso_prop(sb, prop_id, pl_ref, "completado", 100, f"✅ Curso #{curso_id} verificado: todos los PDFs, solucionarios y exámenes listos.", errores)
    else:
        _actualizar_progreso_curso_prop(sb, prop_id, pl_ref, "con_errores", 90, f"⚠️ Faltan {faltantes} PDF(s) por subir. Se reintentará automáticamente.", errores)
    return pdfs_temas, pdfs_practicas, faltantes, errores


def compilar_cursos_pendientes_pdfs(sb: Any, uri_logo: str) -> None:
    """Completa PDFs de cualquier curso creado por IA cuyas lecciones aún no tengan apuntes/boletín/solucionario."""
    res = sb.table("ia_propuestas").select("*").eq("estado", "ejecutada").order("created_at", desc=False).execute()
    for prop in (res.data or []):
        payload = prop.get("payload_json") or prop.get("datos_json") or {}
        cid = payload.get("curso_creado_id")
        if not cid:
            continue
        if payload.get("pdfs_compilados") is True and not payload.get("pendiente_pdfs"):
            continue
        cid = int(cid)
        ctit = (payload.get("curso_propuesto_json") or {}).get("titulo") or prop.get("titulo") or f"Curso #{cid}"
        try:
            actualizar_agente(sb, "rodolfo", "trabajando", f"Compilando PDFs y exámenes para {ctit[:60]}...")
            actualizar_agente(sb, "paco", "trabajando", f"Compilando PDFs y solucionarios para {ctit[:60]}...")
            t_cnt, p_cnt, faltantes, errs = compilar_pdfs_curso_completo(sb, cid, ctit, uri_logo, prop_id=prop["id"], payload=payload)
            if t_cnt == -1:
                payload["pendiente_pdfs"] = False
                payload["pdfs_compilados"] = True
                payload["resultado_ejecucion"] = f"Curso #{cid} ya no existía en la base de datos (omitido)."
            elif faltantes == 0:
                payload["pendiente_pdfs"] = False
                payload["pdfs_compilados"] = True
                payload["resultado_ejecucion"] = f"✅ Curso #{cid} 100% verificado: {t_cnt} PDFs de temas + {p_cnt} packs (Actividades + Solucionario aparte) + Exámenes IA."
            else:
                payload["pendiente_pdfs"] = True
                payload["pdfs_compilados"] = False
                payload["resultado_ejecucion"] = f"⚠️ Curso #{cid} incompleto (faltan {faltantes} PDFs): {'; '.join(errs[:3])}"
            sb.table("ia_propuestas").update({"datos_json": payload, "payload_json": payload}).eq("id", prop["id"]).execute()
            actualizar_agente(sb, "rodolfo", "activo", f"✅ Verificado curso #{cid} (faltantes: {faltantes}).")
            actualizar_agente(sb, "paco", "activo", f"✅ PDFs compilados para {ctit[:70]}.")
        except Exception as e:
            log.error(f"❌ Error compilando PDFs del curso #{cid}: {e}")


# ==============================================================================
# EJECUCIÓN DE PROPUESTAS SOLO TRAS CLIC EXPLÍCITO DEL ADMIN (estado="aprobada")
# ==============================================================================
def ejecutar_propuestas_aprobadas(sb: Any, uri_logo: str = "") -> None:
    res = sb.table("ia_propuestas").select("*").eq("estado", "aprobada").order("created_at", desc=False).execute()
    for prop in (res.data or []):
        slug = prop.get("agente_slug") or "paco"
        payload = prop.get("payload_json") or prop.get("datos_json") or {}
        try:
            if (prop.get("tipo_accion") == "nuevo_curso" or prop.get("tipo") == "nuevo_curso") and payload.get("curso_propuesto_json"):
                cp = payload["curso_propuesto_json"]
                curso_id = payload.get("curso_creado_id")
                if not curso_id:
                    uniq = f"{int(time.time()) % 100000:05d}"
                    raw_code = re.sub(r"[^A-Z0-9-]+", "", str(cp.get("codigo_curso") or "TC-IA").upper())[:13] or "TC-IA"
                    c_slug = slugify(cp.get("titulo") or prop["titulo"]) + f"-{uniq}"
                    c_ins = sb.table("cursos").insert({
                        "codigo_curso": f"{raw_code}-{uniq}"[:20],
                        "titulo": str(cp.get("titulo") or prop["titulo"])[:150],
                        "subtitulo": str(cp.get("subtitulo") or "")[:250],
                        "slug": c_slug,
                        "descripcion_corta": str(cp.get("por_que_se_busca") or prop.get("resumen") or "")[:280],
                        "categoria": str(cp.get("categoria") or "Sistemas y Linux")[:50],
                        "nivel": cp.get("nivel") if cp.get("nivel") in ("desde_cero", "basico", "intermedio", "avanzado") else "desde_cero",
                        "tipo_acceso": "gratis" if float(cp.get("precio") or 0) == 0 else "pago_unico",
                        "precio": float(cp.get("precio") or 0),
                        "estado": "borrador",  # Nunca publica sin revisión final
                    }).execute()
                    curso_id = c_ins.data[0]["id"]
                    examen_data = payload.get("examen_json") or cp.get("examen_json")
                    for b in (cp.get("bloques") or []):
                        for idx, lec in enumerate(b.get("lecciones") or [], 1):
                            l_ins = sb.table("lecciones").insert({
                                "curso_id": curso_id,
                                "bloque_numero": int(b.get("bloque_numero") or 1),
                                "bloque_titulo": str(b.get("bloque_titulo") or "Bloque 1"),
                                "orden_leccion": idx,
                                "titulo": str(lec.get("titulo") or f"Tema {idx}"),
                                "slug": slugify(lec.get("titulo") or f"tema-{idx}") + f"-{idx}",
                                "tipo_item": lec.get("tipo_item") or "leccion",
                                "resumen_corto": str(lec.get("resumen") or "")[:250],
                                "contenido_teoria": lec.get("contenido_teorico") or "",
                                "duracion_minutos": int(lec.get("duracion_minutos") or 10),
                                "es_gratis_preview": bool(lec.get("es_gratis_preview", True)),
                                "estado": "publicado",
                            }).execute()
                            if (lec.get("tipo_item") == "examen_bloque" or idx == len(b.get("lecciones") or [])) and examen_data and l_ins.data:
                                lec_id = l_ins.data[0]["id"]
                                ex_cfg = sb.table("examenes_config").insert({
                                    "leccion_id": lec_id,
                                    "modo": "autocorregible",
                                    "nota_minima": float(examen_data.get("nota_minima") or 5),
                                    "es_publico_gancho": bool(examen_data.get("es_publico_gancho", True)),
                                }).execute()
                                if ex_cfg.data:
                                    ex_id = ex_cfg.data[0]["id"]
                                    qs = [
                                        {
                                            "examen_id": ex_id,
                                            "orden": qi,
                                            "tipo": q.get("tipo") or "opcion_unica",
                                            "enunciado": q.get("enunciado") or "Pregunta",
                                            "codigo_opcional": q.get("codigo_opcional"),
                                            "opciones_json": q.get("opciones_json") or [],
                                            "respuesta_correcta_json": q.get("respuesta_correcta_json", 0),
                                            "alternativas_validas_json": q.get("alternativas_validas_json") or [],
                                            "puntos": float(q.get("puntos") or 1),
                                            "explicacion": q.get("explicacion") or "",
                                            "dificultad": q.get("dificultad") or "media",
                                        }
                                        for qi, q in enumerate(examen_data.get("preguntas") or [], 1)
                                    ]
                                    if qs:
                                        sb.table("examenes_preguntas").insert(qs).execute()
                                examen_data = None
                    payload["curso_creado_id"] = curso_id

                t_cnt, p_cnt, faltantes, errs = compilar_pdfs_curso_completo(sb, int(curso_id), str(cp.get("titulo") or prop["titulo"]), uri_logo, prop_id=prop["id"], payload=payload)
                payload["pendiente_pdfs"] = faltantes > 0
                payload["pdfs_compilados"] = faltantes == 0
                payload["resultado_ejecucion"] = (
                    f"✅ Curso #{curso_id} completo: {t_cnt} PDFs de temas + {p_cnt} packs (Actividades + Solucionario aparte)."
                    if faltantes == 0
                    else f"⚠️ Curso #{curso_id} con {faltantes} PDF(s) pendientes: {'; '.join(errs[:2])}"
                )

            elif slug == "pili" and payload.get("email_html") and N8N_EMAIL_WEBHOOK_URL:
                # Enviar campaña solo a opt-in respetando MAX_EMAILS_DIA
                u_res = sb.table("usuarios").select("email, nombre_completo, token_baja").eq("acepta_promos", True).eq("baja_email", False).limit(MAX_EMAILS_DIA).execute()
                enviados = 0
                for u in (u_res.data or []):
                    if not u.get("email"):
                        continue
                    req = urllib.request.Request(
                        N8N_EMAIL_WEBHOOK_URL,
                        data=json.dumps({
                            "event": "campana_pili",
                            "to": u["email"],
                            "subject": payload.get("asunto_a") or prop["titulo"],
                            "html": payload["email_html"],
                        }).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    try:
                        urllib.request.urlopen(req, timeout=8)
                        enviados += 1
                    except Exception:
                        pass
                sb.table("ia_campanas_email").insert({
                    "asunto": payload.get("asunto_a") or prop["titulo"],
                    "segmento": payload.get("segmento") or "todos_optin",
                    "total_destinatarios": len(u_res.data or []),
                    "enviados": enviados,
                    "pendientes": max(0, len(u_res.data or []) - enviados),
                    "estado": "enviada",
                }).execute()

            sb.table("ia_propuestas").update({"estado": "ejecutada", "datos_json": payload, "payload_json": payload}).eq("id", prop["id"]).execute()
            actualizar_agente(sb, slug, "activo", "✅ Propuesta ejecutada con éxito.")
        except Exception as e:
            log.error(f"❌ Error ejecutando propuesta #{prop['id']}: {e}")


def main() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY or not GEMINI_API_KEY:
        log.error("❌ Faltan SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY o GEMINI_API_KEY.")
        sys.exit(1)

    from supabase import create_client
    sb = create_client(SUPABASE_URL, SUPABASE_KEY)
    uri_logo = logo_base64()
    snap = diagnosticar_academia(sb)
    log.info(f"📊 Diagnóstico real: {json.dumps(snap, ensure_ascii=False)}")

    if MODO_EJECUCION == "ejecutar_aprobadas":
        ejecutar_propuestas_aprobadas(sb, uri_logo)
        compilar_cursos_pendientes_pdfs(sb, uri_logo)
        return

    if MODO_EJECUCION == "compilar_pdfs_cursos":
        compilar_cursos_pendientes_pdfs(sb, uri_logo)
        return

    ejecutar_propuestas_aprobadas(sb, uri_logo)
    compilar_cursos_pendientes_pdfs(sb, uri_logo)
    renderizar_videos_pendientes_rodolfo(sb)

    mapa_solo = {
        "solo_rodolfo_video": "rodolfo",
        "solo_paco_curso": "paco",
        "solo_keka_seo": "keka",
        "solo_carmela_captacion": "carmela",
        "solo_pili_emails": "pili",
        "solo_evaristo_qa": "evaristo",
        "solo_rufi_web": "rufi",
        "solo_facundo_cuentas": "facundo",
    }
    celebrar_junta_directiva(sb, snap, uri_logo, solo_agente=mapa_solo.get(MODO_EJECUCION))
    log.info("🏙️ Ciclo de TecnoCore City 2.0 completado.")


if __name__ == "__main__":
    main()
