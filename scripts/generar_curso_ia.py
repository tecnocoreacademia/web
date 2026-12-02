#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE ACADEMIA — GENERADOR AUTÓNOMO DE CURSOS NIVEL SILICON VALLEY (v3.0)
  Archivo: generar_curso_ia.py
  Arquitectura de Ingeniería:
    1. Preflight & Config Shield: Soporta CLI args, flags y env vars de GitHub
       Actions (CURSO_ID, CURSO_JSON) con validación estricta al arranque.
    2. SupabaseShield (Self-Healing ORM/Storage): Introspección OpenAPI de
       columnas reales, filtrado automático ante errores PGRST204, checkpoints
       idempotentes por lección y telemetría en vivo para admin.html.
    3. GeminiArchitect (Cascade + JSON Self-Healing): Cascada inteligente
       (gemini-2.5-pro -> gemini-2.5-flash -> gemini-2.0-flash), reparación de
       JSON, generación en 3 fases profundas + diagramas SVG vectoriales.
    4. SiliconValleyPDFEngine (Playwright Chromium):
       - Mapa del Tesoro Ejecutivo (Roadmap, Skill Tree, Rúbrica, Cadencia)
       - Apuntes Magistrales (8-12 págs/tema: Modelo Mental, Under the Hood,
         SVG, Código Producción, Tablas Trade-offs, War Stories, Entrevista)
       - Boletín de Laboratorio (10 Retos en 4 Niveles + Solucionario Code Review)
    5. SiliconValleyVideoStudio (Keynote 1080p + Edge-TTS + FFmpeg Loudnorm):
       - Diapositivas dark-mode 1920x1080 con progreso y diagramas SVG
       - Sincronización exacta al milisegundo + Capítulos automáticos YouTube
       - Miniatura 1280x720 de alto contraste
    6. YouTubePublisher (Resumable Chunked Upload + Quota Shield):
       - Playlist automática por curso, capítulos SEO, miniatura personalizada
       - Escudo ante quotaExceeded (403) para nunca abortar una generación
================================================================================
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests


# ==============================================================================
# 1. LOGGING ESTRUCTURADO Y UTILIDADES DE RESILIENCIA
# ==============================================================================

class ColorFormatter(logging.Formatter):
    COLORS = {
        "DEBUG": "\033[36m",
        "INFO": "\033[94m",
        "WARNING": "\033[93m",
        "ERROR": "\033[91m",
        "CRITICAL": "\033[95m",
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, "")
        ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
        msg = super().format(record)
        return f"{color}[{ts}] [{record.levelname:<8}]{self.RESET} {msg}"


def setup_logger() -> logging.Logger:
    logger = logging.getLogger("TecnoCoreSV")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(ColorFormatter("%(message)s"))
        logger.addHandler(handler)
    return logger


log = setup_logger()


def slugify(text: str, max_len: int = 60) -> str:
    if not text:
        return "recurso"
    norm = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    norm = re.sub(r"[^a-zA-Z0-9]+", "_", norm).strip("_").lower()
    return (norm[:max_len].strip("_")) or "recurso"


def esc(text: Any) -> str:
    if text is None:
        return ""
    return html.escape(str(text), quote=True)


def format_timestamp(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def retry_call(
    fn,
    *,
    retries: int = 4,
    base_delay: float = 2.0,
    max_delay: float = 30.0,
    label: str = "operacion",
    retry_on: Tuple[type, ...] = (Exception,),
):
    last_exc = None
    for attempt in range(1, retries + 1):
        try:
            return fn()
        except retry_on as exc:
            last_exc = exc
            if attempt == retries:
                break
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            log.warning(f"Reintento {attempt}/{retries} en '{label}' tras error: {exc} (esperando {delay:.1f}s)")
            time.sleep(delay)
    raise RuntimeError(f"Fallo definitivo en '{label}' tras {retries} intentos: {last_exc}") from last_exc


# ==============================================================================
# 2. CONFIGURACIÓN BLINDADA Y AUDITORÍA PREFLIGHT
# ==============================================================================

@dataclass
class Config:
    curso_id: str
    curso_data: Dict[str, Any]
    supabase_url: str
    supabase_key: str
    gemini_api_key: str
    youtube_client_id: str = ""
    youtube_client_secret: str = ""
    youtube_refresh_token: str = ""
    youtube_token_json: str = ""
    bucket_apuntes: str = "apuntes"
    bucket_boletines: str = "boletines"
    voice_name: str = "es-ES-AlvaroNeural"
    dry_run: bool = False
    skip_video: bool = False
    skip_youtube: bool = False
    force_regenerate: bool = False
    only_lesson: Optional[int] = None
    work_root: Path = field(default_factory=lambda: Path(tempfile.gettempdir()) / "tecnocore_sv_build")

    @property
    def has_youtube(self) -> bool:
        if self.skip_youtube:
            return False
        has_oauth = bool(self.youtube_client_id and self.youtube_client_secret and self.youtube_refresh_token)
        has_json = bool(self.youtube_token_json)
        return has_oauth or has_json

    @classmethod
    def from_cli_and_env(cls, argv: Optional[List[str]] = None) -> "Config":
        parser = argparse.ArgumentParser(description="TecnoCore Silicon Valley Course Generator v3.0")
        parser.add_argument("pos_curso_id", nargs="?", default=None, help="ID del curso en Supabase")
        parser.add_argument("pos_curso_json", nargs="?", default=None, help="JSON del curso")
        parser.add_argument("--curso-id", dest="flag_curso_id", default=None)
        parser.add_argument("--curso-json", dest="flag_curso_json", default=None)
        parser.add_argument("--dry-run", action="store_true", help="Ejecuta validación sin llamadas externas")
        parser.add_argument("--skip-video", action="store_true", help="Omite renderizado de vídeo")
        parser.add_argument("--skip-youtube", action="store_true", help="Omite subida a YouTube")
        parser.add_argument("--force", action="store_true", help="Regenera lecciones aunque ya estén completadas")
        parser.add_argument("--only-lesson", type=int, default=None, help="Procesa solo el número de lección indicado")
        args = parser.parse_args(argv)

        curso_id = (
            args.flag_curso_id
            or args.pos_curso_id
            or os.getenv("CURSO_ID", "").strip()
        )
        raw_json = (
            args.flag_curso_json
            or args.pos_curso_json
            or os.getenv("CURSO_JSON", "").strip()
        )

        if not curso_id and not args.dry_run:
            raise ValueError("Falta 'curso_id' (pásalo como argumento o variable de entorno CURSO_ID).")

        curso_data: Dict[str, Any] = {}
        if raw_json:
            try:
                if os.path.isfile(raw_json):
                    with open(raw_json, "r", encoding="utf-8") as fh:
                        curso_data = json.load(fh)
                else:
                    curso_data = json.loads(raw_json)
            except json.JSONDecodeError as exc:
                raise ValueError(f"CURSO_JSON inválido: {exc}") from exc

        supabase_url = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL") or "").strip().rstrip("/")
        supabase_key = (
            os.getenv("SUPABASE_SERVICE_ROLE_KEY")
            or os.getenv("SUPABASE_SERVICE_KEY")
            or os.getenv("SUPABASE_KEY")
            or os.getenv("SUPABASE_ANON_KEY")
            or ""
        ).strip()
        gemini_api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()

        if not args.dry_run:
            missing = []
            if not supabase_url:
                missing.append("SUPABASE_URL")
            if not supabase_key:
                missing.append("SUPABASE_SERVICE_ROLE_KEY / SUPABASE_KEY")
            if not gemini_api_key:
                missing.append("GEMINI_API_KEY")
            if missing:
                raise EnvironmentError(f"Faltan variables de entorno críticas: {', '.join(missing)}")

        return cls(
            curso_id=str(curso_id or "dry_run_course"),
            curso_data=curso_data,
            supabase_url=supabase_url,
            supabase_key=supabase_key,
            gemini_api_key=gemini_api_key,
            youtube_client_id=os.getenv("YOUTUBE_CLIENT_ID", "").strip(),
            youtube_client_secret=os.getenv("YOUTUBE_CLIENT_SECRET", "").strip(),
            youtube_refresh_token=os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip(),
            youtube_token_json=os.getenv("YOUTUBE_TOKEN_JSON", "").strip(),
            bucket_apuntes=os.getenv("SUPABASE_BUCKET_APUNTES", "apuntes").strip() or "apuntes",
            bucket_boletines=os.getenv("SUPABASE_BUCKET_BOLETINES", "boletines").strip() or "boletines",
            voice_name=os.getenv("TTS_VOICE", "es-ES-AlvaroNeural").strip() or "es-ES-AlvaroNeural",
            dry_run=args.dry_run,
            skip_video=args.skip_video,
            skip_youtube=args.skip_youtube,
            force_regenerate=args.force,
            only_lesson=args.only_lesson,
        )


# ==============================================================================
# 3. SUPABASE SHIELD (PERSISTENCIA AUTO-ADAPTABLE + TELEMETRÍA EN TIEMPO REAL)
# ==============================================================================

class SupabaseShield:
    """
    Cliente REST/Storage de Supabase blindado contra cambios de esquema:
    - Introspección OpenAPI automática de columnas reales por tabla.
    - Si una columna no existe (error PGRST204), la filtra automáticamente y reintenta.
    - Telemetría en vivo para admin.html sin interrumpir el pipeline si falla un ping.
    """

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.base_rest = f"{cfg.supabase_url}/rest/v1"
        self.base_storage = f"{cfg.supabase_url}/storage/v1"
        self.session = requests.Session()
        self.session.headers.update({
            "apikey": cfg.supabase_key,
            "Authorization": f"Bearer {cfg.supabase_key}",
        })
        self._table_columns_cache: Dict[str, Optional[set]] = {}

    def _discover_columns(self, table: str) -> Optional[set]:
        if table in self._table_columns_cache:
            return self._table_columns_cache[table]
        try:
            resp = self.session.get(f"{self.base_rest}/", timeout=15)
            if resp.ok:
                spec = resp.json()
                defs = spec.get("definitions", {})
                if table in defs and "properties" in defs[table]:
                    cols = set(defs[table]["properties"].keys())
                    self._table_columns_cache[table] = cols
                    return cols
        except Exception as exc:
            log.debug(f"No se pudo introspeccionar esquema OpenAPI para '{table}': {exc}")
        self._table_columns_cache[table] = None
        return None

    def _filter_payload(self, table: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        cols = self._discover_columns(table)
        if not cols:
            return dict(payload)
        return {k: v for k, v in payload.items() if k in cols}

    def select(self, table: str, filters: Dict[str, str], select_cols: str = "*") -> List[Dict[str, Any]]:
        params = {"select": select_cols}
        params.update(filters)
        resp = self.session.get(f"{self.base_rest}/{table}", params=params, timeout=20)
        if not resp.ok:
            raise RuntimeError(f"Supabase SELECT {table} falló ({resp.status_code}): {resp.text[:300]}")
        return resp.json()

    def update_safe(self, table: str, filters: Dict[str, str], payload: Dict[str, Any]) -> bool:
        data = self._filter_payload(table, payload)
        if not data:
            return False
        headers = {"Content-Type": "application/json", "Prefer": "return=minimal"}
        for _ in range(10):
            resp = self.session.patch(
                f"{self.base_rest}/{table}",
                params=filters,
                headers=headers,
                data=json.dumps(data, ensure_ascii=False),
                timeout=20,
            )
            if resp.ok:
                return True
            match = re.search(r"Could not find the '([^']+)' column", resp.text)
            if match:
                bad_col = match.group(1)
                log.debug(f"Columna '{bad_col}' ausente en '{table}'; adaptando payload automáticamente.")
                data.pop(bad_col, None)
                if not data:
                    return False
                continue
            raise RuntimeError(f"Supabase PATCH {table} falló ({resp.status_code}): {resp.text[:300]}")
        return False

    def upsert_lesson_safe(
        self,
        curso_id: str,
        numero_leccion: int,
        payload: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        existing = []
        for num_col in ("numero", "orden", "numero_leccion", "indice"):
            try:
                rows = self.select("lecciones", {"curso_id": f"eq.{curso_id}", num_col: f"eq.{numero_leccion}"})
                if rows:
                    existing = rows
                    break
            except Exception:
                continue

        data = self._filter_payload("lecciones", payload)
        headers = {"Content-Type": "application/json", "Prefer": "return=representation"}

        if existing:
            row_id = existing[0].get("id")
            if row_id is not None:
                for _ in range(10):
                    resp = self.session.patch(
                        f"{self.base_rest}/lecciones",
                        params={"id": f"eq.{row_id}"},
                        headers=headers,
                        data=json.dumps(data, ensure_ascii=False),
                        timeout=20,
                    )
                    if resp.ok:
                        res = resp.json()
                        return res[0] if res else existing[0]
                    match = re.search(r"Could not find the '([^']+)' column", resp.text)
                    if match:
                        data.pop(match.group(1), None)
                        continue
                    raise RuntimeError(f"Error actualizando lección {numero_leccion}: {resp.text[:300]}")

        for _ in range(10):
            resp = self.session.post(
                f"{self.base_rest}/lecciones",
                headers=headers,
                data=json.dumps(data, ensure_ascii=False),
                timeout=20,
            )
            if resp.ok:
                res = resp.json()
                return res[0] if res else data
            match = re.search(r"Could not find the '([^']+)' column", resp.text)
            if match:
                data.pop(match.group(1), None)
                continue
            raise RuntimeError(f"Error insertando lección {numero_leccion}: {resp.text[:300]}")
        return None

    def ensure_bucket(self, bucket: str) -> None:
        resp = self.session.get(f"{self.base_storage}/bucket/{bucket}", timeout=15)
        if resp.status_code == 200:
            return
        self.session.post(
            f"{self.base_storage}/bucket",
            headers={"Content-Type": "application/json"},
            data=json.dumps({"id": bucket, "name": bucket, "public": True}),
            timeout=15,
        )

    def upload_file(self, bucket: str, remote_path: str, local_path: Path, content_type: str) -> str:
        self.ensure_bucket(bucket)
        clean_remote = remote_path.lstrip("/")
        url = f"{self.base_storage}/object/{bucket}/{clean_remote}"

        def _do_upload():
            with open(local_path, "rb") as fh:
                resp = self.session.post(
                    url,
                    headers={
                        "Content-Type": content_type,
                        "x-upsert": "true",
                    },
                    data=fh.read(),
                    timeout=90,
                )
            if not resp.ok:
                raise RuntimeError(f"Storage upload {bucket}/{clean_remote} ({resp.status_code}): {resp.text[:250]}")
            return f"{self.base_storage}/object/public/{bucket}/{clean_remote}"

        return retry_call(_do_upload, retries=4, label=f"upload:{bucket}/{clean_remote}")

    def report_progress(
        self,
        curso_id: str,
        progreso: int,
        mensaje: str,
        estado: str = "generando",
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        pct = max(0, min(100, int(progreso)))
        log.info(f"[TELEMETRÍA {pct:>3}%] {mensaje}")
        payload: Dict[str, Any] = {
            "estado": estado,
            "progreso": pct,
            "porcentaje": pct,
            "mensaje_estado": mensaje,
            "detalle_estado": mensaje,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if extra:
            payload.update(extra)
        try:
            self.update_safe("cursos", {"id": f"eq.{curso_id}"}, payload)
        except Exception as exc:
            log.debug(f"Telemetría no crítica ignorada: {exc}")


# ==============================================================================
# 4. MOTOR PEDAGÓGICO SILICON VALLEY CON GEMINI (CASCADE + JSON SELF-HEALING)
# ==============================================================================

class GeminiArchitect:
    """
    Orquestador de generación curricular de nivel Stanford CS / Stripe / Fireship.
    - Cascada automática de modelos: gemini-2.5-pro -> gemini-2.5-flash -> gemini-2.0-flash.
    - Reparación automática de JSON malformado.
    - Prompts diseñados para profundidad real de ingeniería, diagramas SVG y cero relleno.
    """

    MODELS = [
        "gemini-2.5-pro",
        "gemini-2.5-flash",
        "gemini-2.0-flash",
    ]

    SILICON_VALLEY_SYSTEM_PROMPT = """
Eres el Principal Staff Engineer y Director Académico de TecnoCore Academia (estándar Silicon Valley: rigor de Stanford CS, claridad documental de Stripe/Vercel, ritmo visual de Fireship y profundidad práctica de ingeniería en producción).

REGLAS DE ORO DE CALIDAD PEDAGÓGICA (OBLIGATORIAS):
1. CERO RELLENO: Prohibidas frases vacías como "En el mundo actual...", "Es muy importante saber que...", o definiciones circulares. Ve directo al modelo mental y al funcionamiento interno.
2. PROFUNDIDAD DE INGENIERÍA REAL: Explica qué ocurre bajo el capó (memoria, sistema de archivos, kernel, red, ciclos de CPU, AST, transacciones, índices, latencia, seguridad).
3. CONTEXTO DE PRODUCCIÓN (SILICON VALLEY): Incluye cómo empresas reales (Netflix, Cloudflare, Stripe, Uber, GitHub) aplican cada concepto y qué fallos reales ocurren en producción cuando se hace mal.
4. CÓDIGO EJECUTABLE Y REALISTA: Todos los bloques de código o comandos deben ser 100% reales, modernos, seguros, comentados con criterio senior y con su salida esperada exacta.
5. CLARIDAD VISUAL: Usa analogías precisas, tablas comparativas de trade-offs, alertas de antipatrones y checklists accionables.
6. IDIOMA: Español técnico impecable (conservando términos estándar de la industria como kernel, pipeline, overhead, deadlock, payload, throughput, race condition).
7. FORMATO DE SALIDA: Devuelve EXCLUSIVAMENTE JSON válido que respete el esquema solicitado, sin bloques markdown externos ni texto adicional.
""".strip()

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.session = requests.Session()

    @staticmethod
    def _extract_and_repair_json(raw_text: str) -> Dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)

        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            repaired = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", cleaned)
            repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
            return json.loads(repaired)

    def generate_json(
        self,
        user_prompt: str,
        *,
        temperature: float = 0.45,
        max_output_tokens: int = 8192,
        prefer_pro: bool = True,
    ) -> Dict[str, Any]:
        models = self.MODELS if prefer_pro else self.MODELS[1:]
        last_error = None

        for model in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            payload = {
                "systemInstruction": {
                    "parts": [{"text": self.SILICON_VALLEY_SYSTEM_PROMPT}]
                },
                "contents": [
                    {"role": "user", "parts": [{"text": user_prompt}]}
                ],
                "generationConfig": {
                    "temperature": temperature,
                    "topP": 0.92,
                    "maxOutputTokens": max_output_tokens,
                    "responseMimeType": "application/json",
                },
            }

            for attempt in range(1, 4):
                try:
                    resp = self.session.post(
                        url,
                        params={"key": self.api_key},
                        json=payload,
                        timeout=120,
                    )
                    if resp.status_code == 429:
                        wait_s = 4.0 * attempt
                        log.warning(f"Rate limit 429 en {model} (intento {attempt}/3). Esperando {wait_s}s...")
                        time.sleep(wait_s)
                        continue
                    if not resp.ok:
                        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:250]}")

                    data = resp.json()
                    candidates = data.get("candidates") or []
                    if not candidates:
                        raise RuntimeError(f"Respuesta sin candidatos desde {model}: {data}")
                    parts = candidates[0].get("content", {}).get("parts", [])
                    text = "".join(p.get("text", "") for p in parts)
                    if not text.strip():
                        raise RuntimeError(f"Respuesta vacía desde {model}")

                    parsed = self._extract_and_repair_json(text)
                    if not isinstance(parsed, dict):
                        raise RuntimeError("El JSON generado no es un objeto raíz válido.")
                    return parsed

                except Exception as exc:
                    last_error = exc
                    log.warning(f"Fallo en {model} (intento {attempt}/3): {exc}")
                    time.sleep(1.5 * attempt)

            log.warning(f"Escalando al siguiente modelo tras agotar intentos en {model}...")

        raise RuntimeError(f"Todos los modelos Gemini fallaron: {last_error}")

    def generar_mapa_tesoro_data(self, curso: Dict[str, Any], lecciones: List[Dict[str, Any]]) -> Dict[str, Any]:
        lecciones_resumen = [
            {
                "numero": l["numero"],
                "bloque": l["bloque"],
                "titulo": l["titulo"],
                "descripcion": l.get("descripcion", ""),
            }
            for l in lecciones
        ]
        prompt = f"""
Diseña el **MAPA DEL TESORO Y SYLLABUS EJECUTIVO** para este curso de TecnoCore Academia con estética y rigor de un Bootcamp de Ingeniería en Silicon Valley.

DATOS DEL CURSO:
- Título: {curso.get('titulo')}
- Subtítulo / Enfoque: {curso.get('descripcion', 'Formación técnica intensiva de alto rendimiento')}
- Nivel: {curso.get('nivel', 'De Cero a Arquitectura en Producción')}
- Stack / Categoría: {curso.get('categoria', 'Ingeniería de Sistemas y Software')}
- Temario completo ({len(lecciones_resumen)} lecciones):
{json.dumps(lecciones_resumen, ensure_ascii=False, indent=2)}

Devuelve un JSON con exactamente esta estructura:
{{
  "tagline_silicon_valley": "Frase potente estilo YC / Stanford CS (máx 14 palabras)",
  "propuesta_valor": "Párrafo directo de 4-5 líneas explicando qué sabrá construir y diagnosticar el alumno al terminar",
  "perfil_egreso_roles": ["Rol 1", "Rol 2", "Rol 3", "Rol 4"],
  "stack_herramientas": ["Herramienta 1", "Herramienta 2", "Herramienta 3", "Herramienta 4", "Herramienta 5", "Herramienta 6"],
  "filosofia_estudio": {{
    "lema": "Constancia diaria · Pasos pequeños · Claridad antes que relleno",
    "cadencia_recomendada": "Plan concreto en minutos/día (ej: 45 min teoría + 45 min laboratorio)",
    "regla_oro": "Consejo práctico de retención activa y debugging"
  }},
  "hitos_desbloqueables": [
    {{
      "hito": "Nombre del Hito / Nivel",
      "lecciones_rango": "Temas 1 - 4",
      "capacidad_real": "Qué problema real de ingeniería ya puede resolver solo",
      "entregable_portfolio": "Mini-proyecto verificable para GitHub/CV"
    }}
  ],
  "svg_arquitectura_ruta": "<svg viewBox='0 0 900 220' xmlns='http://www.w3.org/2000/svg'>...diagrama SVG limpio con cajas oscuras (#0f172a), bordes cian (#38bdf8) y flechas mostrando la progresión de bloques del curso...</svg>",
  "rubrica_evaluacion": [
    {{"componente": "Laboratorios Prácticos (10 retos/tema)", "peso": "40%", "criterio": "Código funcional, limpio y manejo de errores"}},
    {{"componente": "Exámenes de Bloque", "peso": "30%", "criterio": "Diagnóstico técnico y toma de decisiones bajo restricciones"}},
    {{"componente": "Proyecto Final Integrador", "peso": "30%", "criterio": "Despliegue end-to-end documentado y reproducible"}}
  ]
}}
"""
        return self.generate_json(prompt, temperature=0.4, max_output_tokens=4500, prefer_pro=True)

    def generar_blueprint_y_guion_video(
        self,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        total_lecciones: int,
    ) -> Dict[str, Any]:
        prompt = f"""
Genera el **BLUEPRINT ARQUITECTÓNICO Y GUION DE VÍDEO KEYNOTE (9-11 MINUTOS)** para la siguiente lección de TecnoCore Academia.

CONTEXTO:
- Curso: {curso.get('titulo')}
- Bloque: {leccion['bloque']}
- Lección {leccion['numero']} de {total_lecciones}: {leccion['titulo']}
- Descripción: {leccion.get('descripcion', '')}

INSTRUCCIONES CRÍTICAS PARA EL GUION DE VÍDEO:
- Crea exactamente **13 escenas** diseñadas para durar en total entre **9 y 11 minutos** (cada escena debe tener una `narracion` rica, natural, cercana, entusiasta pero rigurosa, de **95 a 125 palabras** por escena -> ~1.450 palabras totales -> ~9.5-10.5 minutos de locución neural).
- En la narración, escribe como un ingeniero senior mentor explicando con claridad cristalina ("Fíjate en lo que pasa aquí...", "Este es el error clásico que tumba servidores en producción...", "Vamos a verlo paso a paso").
- Cada escena tiene un `layout` visual específico entre:
  `title_hero`, `mental_model`, `architecture_svg`, `code_walkthrough`, `terminal_live`, `comparison_matrix`, `pro_tip_warning`, `recap_takeaways`.
- Incluye un `svg_diagrama` válido (viewBox='0 0 860 320', fondo oscuro `#0b1120`, acentos `#38bdf8`, `#818cf8`, `#34d399`, texto blanco legible) que ilustre la arquitectura interna del tema.

Devuelve JSON con exactamente esta estructura:
{{
  "subtitulo_ingenieria": "Subtítulo técnico preciso",
  "tldr_ejecutivo": "Resumen de 3 líneas con la esencia técnica de la lección",
  "modelo_mental": {{
    "analogia": "Analogía técnica clara y memorable",
    "mecanismo_real": "Explicación rigurosa de cómo funciona realmente por debajo"
  }},
  "objetivos_aprendizaje": [
    "Objetivo medible 1 (verbo de ingeniería: Implementar, Diagnosticar, Optimizar...)",
    "Objetivo medible 2",
    "Objetivo medible 3",
    "Objetivo medible 4"
  ],
  "svg_diagrama": "<svg viewBox='0 0 860 320' xmlns='http://www.w3.org/2000/svg'>...</svg>",
  "escenas_video": [
    {{
      "numero": 1,
      "layout": "title_hero",
      "titulo_slide": "Título corto de diapositiva (máx 8 palabras)",
      "subtitulo_slide": "Subtítulo o badge técnico",
      "bullets": ["Punto clave 1", "Punto clave 2", "Punto clave 3"],
      "codigo_o_terminal": "# Ejemplo breve y claro si aplica o vacío",
      "metrica_destacada": "Dato o regla clave (ej: O(1) vs O(n) | 0ms overhead)",
      "narracion": "Texto natural de locución de 95-125 palabras sin símbolos raros ni markdown..."
    }}
  ],
  "seo_youtube": {{
    "titulo_youtube": "Título atractivo y profesional para YouTube (máx 90 chars)",
    "descripcion_corta": "Descripción técnica optimizada para SEO",
    "tags": ["tag1", "tag2", "tag3", "tag4", "tag5", "tag6", "tag7", "tag8"]
  }}
}}
"""
        return self.generate_json(prompt, temperature=0.45, max_output_tokens=8192, prefer_pro=True)

    def generar_teoria_profunda(
        self,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        blueprint: Dict[str, Any],
    ) -> Dict[str, Any]:
        prompt = f"""
Redacta los **APUNTES MAGISTRALES COMPLETOS (ESTÁNDAR LIBRO TÉCNICO DE SILICON VALLEY — 8 A 12 PÁGINAS)** para esta lección.

CONTEXTO:
- Curso: {curso.get('titulo')}
- Bloque: {leccion['bloque']}
- Lección {leccion['numero']}: {leccion['titulo']}
- Modelo Mental: {json.dumps(blueprint.get('modelo_mental', {}), ensure_ascii=False)}

REQUISITOS DE PROFUNDIDAD (MUY IMPORTANTE):
- Desarrolla **6 secciones magistrales exhaustivas**, cada una con múltiples párrafos técnicos densos, ejemplos reales comentados, salida de terminal, tablas comparativas de decisiones y alertas de producción.
- No resumas ni acortes explicaciones: queremos un documento digno de un máster de ingeniería en Stanford o la documentación oficial de Stripe.

Devuelve JSON con exactamente esta estructura:
{{
  "secciones": [
    {{
      "numero": 1,
      "titulo": "Título de la sección",
      "badge": "FUNDAMENTOS | ARQUITECTURA | PRODUCCIÓN | DEBUGGING | SEGURIDAD | MAESTRÍA",
      "parrafos": [
        "Párrafo técnico detallado 1 (mínimo 65 palabras)...",
        "Párrafo técnico detallado 2 (mínimo 65 palabras)...",
        "Párrafo técnico detallado 3 (mínimo 65 palabras)..."
      ],
      "bloque_codigo": {{
        "lenguaje": "bash | python | sql | yaml | c | json",
        "archivo": "nombre_archivo_real.sh",
        "codigo": "# Código completo, limpio y bien comentado...",
        "salida_esperada": "$ salida exacta de ejecución..."
      }},
      "tabla_comparativa": {{
        "columnas": ["Criterio / Enfoque", "Ventajas en Producción", "Riesgos / Trade-offs", "Cuándo elegirlo"],
        "filas": [
          ["Enfoque A", "...", "...", "..."],
          ["Enfoque B", "...", "...", "..."]
        ]
      }},
      "callout": {{
        "tipo": "pro_tip | warning | war_story",
        "titulo": "Título del recuadro técnico",
        "contenido": "Caso real de producción o consejo senior accionable..."
      }}
    }}
  ],
  "cheatsheet_rapido": [
    {{"comando_o_patron": "Sintaxis / Patrón", "proposito": "Qué hace exactamente", "ejemplo": "Ejemplo listo para copiar"}}
  ],
  "preguntas_entrevista": [
    {{
      "pregunta": "Pregunta real de entrevista técnica nivel Mid/Senior sobre este tema",
      "respuesta_ideal": "Respuesta estructurada que impresionaría a un Staff Engineer"
    }}
  ]
}}
"""
        return self.generate_json(prompt, temperature=0.35, max_output_tokens=8192, prefer_pro=True)

    def generar_boletin_laboratorio(
        self,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
    ) -> Dict[str, Any]:
        prompt = f"""
Diseña el **BOLETÍN DE LABORATORIO PRÁCTICO (10 RETOS DE INGENIERÍA REAL + SOLUCIONARIO COMENTADO)** para esta lección de TecnoCore Academia.

CONTEXTO:
- Curso: {curso.get('titulo')}
- Bloque: {leccion['bloque']}
- Lección {leccion['numero']}: {leccion['titulo']}
- Descripción: {leccion.get('descripcion', '')}

ESTRUCTURA OBLIGATORIA DE LOS 10 EJERCICIOS:
- Ejercicios 1, 2, 3 -> Nivel `1 · Calentamiento y Diagnóstico`
- Ejercicios 4, 5, 6 -> Nivel `2 · Implementación en Producción`
- Ejercicios 7, 8 -> Nivel `3 · Debugging y Optimización`
- Ejercicios 9, 10 -> Nivel `4 · Reto Arquitectónico Silicon Valley`

Cada ejercicio debe incluir:
- Contexto realista de empresa/infraestructura.
- Enunciado cristalino y sin ambigüedades.
- Criterios de aceptación verificables (checklist).
- Pista técnica sutil (sin regalar la solución).
- Solución completa, óptima y comentada paso a paso para el solucionario final.

Devuelve JSON con exactamente esta estructura:
{{
  "introduccion_lab": "Instrucciones de entorno de laboratorio y buenas prácticas antes de empezar",
  "ejercicios": [
    {{
      "numero": 1,
      "nivel": "1 · Calentamiento y Diagnóstico",
      "tiempo_estimado": "10 min",
      "titulo": "Título profesional del reto",
      "escenario": "Contexto realista de producción...",
      "enunciado": "Tarea exacta que debe realizar el alumno...",
      "criterios_aceptacion": ["Criterio verificable 1", "Criterio verificable 2"],
      "pista": "Pista técnica concreta",
      "solucion_codigo": "# Código o comandos exactos de la solución óptima...",
      "explicacion_solucion": "Por qué esta solución es la mejor y qué errores evita..."
    }}
  ]
}}
"""
        return self.generate_json(prompt, temperature=0.35, max_output_tokens=8192, prefer_pro=True)


# ==============================================================================
# 5. FÁBRICA EDITORIAL SILICON VALLEY (HTML5/CSS3/SVG -> PDF VÍA PLAYWRIGHT)
# ==============================================================================

class SiliconValleyPDFEngine:
    """
    Convierte estructuras pedagógicas en documentos PDF de calidad editorial
    (tipografía técnica, diagramas SVG vectoriales, bloques de código tipo macOS,
    cabeceras y pies de página dinámicos con numeración automática).
    """

    BASE_CSS = """
    @page {
      size: A4;
      margin: 18mm 16mm 18mm 16mm;
      @top-left {
        content: "TECNOCORE ACADEMIA · SILICON VALLEY ENGINEERING STANDARD";
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        font-size: 7.5pt;
        font-weight: 700;
        color: #64748b;
        letter-spacing: 0.08em;
      }
      @top-right {
        content: "CONSTANCIA DIARIA · CLARIDAD ANTES QUE RELLENO";
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        font-size: 7pt;
        font-weight: 600;
        color: #0284c7;
        letter-spacing: 0.05em;
      }
      @bottom-left {
        content: "© TecnoCore Academia · Material Oficial de Ingeniería";
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        font-size: 7.5pt;
        color: #64748b;
      }
      @bottom-right {
        content: "Página " counter(page) " de " counter(pages);
        font-family: 'JetBrains Mono', 'Fira Code', monospace;
        font-size: 7.5pt;
        font-weight: 700;
        color: #0f172a;
      }
    }

    @page :first {
      @top-left { content: none; }
      @top-right { content: none; }
    }

    * {
      box-sizing: border-box;
    }

    body {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      color: #0f172a;
      font-size: 10pt;
      line-height: 1.58;
      margin: 0;
      padding: 0;
      background: #ffffff;
    }

    .hero-banner {
      background: linear-gradient(135deg, #060b19 0%, #0f172a 55%, #1e293b 100%);
      color: #f8fafc;
      border-radius: 14px;
      padding: 26px 28px;
      margin-bottom: 20px;
      border: 1px solid #1e293b;
      position: relative;
      overflow: hidden;
    }

    .hero-banner::after {
      content: "";
      position: absolute;
      top: -40px;
      right: -40px;
      width: 190px;
      height: 190px;
      background: radial-gradient(circle, rgba(56,189,248,0.28) 0%, rgba(56,189,248,0) 70%);
      border-radius: 50%;
    }

    .brand-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 12px;
    }

    .brand-pill {
      display: inline-block;
      background: rgba(56, 189, 248, 0.16);
      border: 1px solid rgba(56, 189, 248, 0.45);
      color: #38bdf8;
      font-family: 'JetBrains Mono', monospace;
      font-size: 8pt;
      font-weight: 700;
      padding: 4px 10px;
      border-radius: 999px;
      letter-spacing: 0.06em;
      text-transform: uppercase;
    }

    .meta-pill {
      display: inline-block;
      background: rgba(129, 140, 248, 0.18);
      border: 1px solid rgba(129, 140, 248, 0.45);
      color: #c7d2fe;
      font-family: 'JetBrains Mono', monospace;
      font-size: 8pt;
      font-weight: 600;
      padding: 4px 10px;
      border-radius: 6px;
    }

    .hero-title {
      font-size: 21pt;
      font-weight: 800;
      line-height: 1.18;
      margin: 0 0 8px 0;
      letter-spacing: -0.02em;
      color: #ffffff;
    }

    .hero-subtitle {
      font-size: 10.5pt;
      color: #cbd5e1;
      margin: 0;
      line-height: 1.45;
    }

    .tldr-box {
      background: #f0f9ff;
      border-left: 4px solid #0284c7;
      border-radius: 8px;
      padding: 14px 16px;
      margin-bottom: 18px;
      break-inside: avoid;
    }

    .tldr-label {
      font-family: 'JetBrains Mono', monospace;
      font-size: 8pt;
      font-weight: 800;
      color: #0369a1;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      margin-bottom: 4px;
    }

    .grid-2 {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
      margin-bottom: 18px;
      break-inside: avoid;
    }

    .card {
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 10px;
      padding: 14px 16px;
      break-inside: avoid;
    }

    .card-title {
      font-size: 9.5pt;
      font-weight: 800;
      color: #0f172a;
      margin: 0 0 6px 0;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }

    .svg-container {
      background: #0b1120;
      border: 1px solid #1e293b;
      border-radius: 12px;
      padding: 12px;
      margin: 16px 0 20px 0;
      text-align: center;
      break-inside: avoid;
    }

    .svg-container svg {
      max-width: 100%;
      height: auto;
      display: block;
      margin: 0 auto;
    }

    .svg-caption {
      font-family: 'JetBrains Mono', monospace;
      font-size: 7.5pt;
      color: #94a3b8;
      margin-top: 8px;
    }

    .section-block {
      margin-top: 22px;
      margin-bottom: 18px;
    }

    .section-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      border-bottom: 2px solid #0f172a;
      padding-bottom: 6px;
      margin-bottom: 12px;
      break-after: avoid;
    }

    .section-title {
      font-size: 13.5pt;
      font-weight: 800;
      color: #0f172a;
      margin: 0;
      letter-spacing: -0.01em;
    }

    .section-badge {
      font-family: 'JetBrains Mono', monospace;
      font-size: 7.5pt;
      font-weight: 700;
      background: #e0f2fe;
      color: #0369a1;
      padding: 3px 8px;
      border-radius: 4px;
    }

    p {
      margin: 0 0 10px 0;
      text-align: justify;
    }

    .code-window {
      background: #0b1120;
      border: 1px solid #1e293b;
      border-radius: 10px;
      margin: 12px 0 16px 0;
      overflow: hidden;
      break-inside: avoid;
    }

    .code-topbar {
      background: #111827;
      padding: 7px 12px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 1px solid #1f2937;
    }

    .dots {
      display: inline-flex;
      gap: 5px;
    }

    .dot {
      width: 9px;
      height: 9px;
      border-radius: 50%;
      display: inline-block;
    }

    .dot-r { background: #ef4444; }
    .dot-y { background: #f59e0b; }
    .dot-g { background: #10b981; }

    .code-filename {
      font-family: 'JetBrains Mono', monospace;
      font-size: 8pt;
      color: #94a3b8;
    }

    pre {
      margin: 0;
      padding: 12px 14px;
      font-family: 'JetBrains Mono', 'Fira Code', monospace;
      font-size: 8.3pt;
      line-height: 1.48;
      color: #e2e8f0;
      white-space: pre-wrap;
      word-break: break-word;
    }

    .terminal-output {
      background: #020617;
      border-top: 1px dashed #334155;
      padding: 10px 14px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 8pt;
      color: #34d399;
      white-space: pre-wrap;
    }

    table {
      width: 100%;
      border-collapse: collapse;
      margin: 14px 0 18px 0;
      font-size: 8.8pt;
      break-inside: avoid;
    }

    th {
      background: #0f172a;
      color: #ffffff;
      font-weight: 700;
      text-align: left;
      padding: 8px 10px;
      border: 1px solid #0f172a;
    }

    td {
      padding: 8px 10px;
      border: 1px solid #cbd5e1;
      vertical-align: top;
    }

    tr:nth-child(even) td {
      background: #f8fafc;
    }

    .callout {
      border-radius: 9px;
      padding: 12px 15px;
      margin: 14px 0;
      break-inside: avoid;
    }

    .callout-pro_tip {
      background: #ecfdf5;
      border-left: 4px solid #10b981;
      color: #064e3b;
    }

    .callout-warning {
      background: #fef2f2;
      border-left: 4px solid #ef4444;
      color: #7f1d1d;
    }

    .callout-war_story {
      background: #eef2ff;
      border-left: 4px solid #6366f1;
      color: #1e1b4b;
    }

    .callout-title {
      font-weight: 800;
      font-size: 9pt;
      margin-bottom: 4px;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }

    .exercise-card {
      border: 1px solid #cbd5e1;
      border-radius: 10px;
      padding: 14px 16px;
      margin-bottom: 14px;
      background: #ffffff;
      break-inside: avoid;
    }

    .ex-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 8px;
      border-bottom: 1px solid #e2e8f0;
      padding-bottom: 6px;
    }

    .ex-badge {
      font-family: 'JetBrains Mono', monospace;
      font-size: 7.5pt;
      font-weight: 700;
      background: #0f172a;
      color: #38bdf8;
      padding: 3px 8px;
      border-radius: 5px;
    }

    .page-break {
      page-break-before: always;
    }
    """

    @staticmethod
    def _sanitize_svg(svg_raw: str) -> str:
        if not svg_raw or "<svg" not in svg_raw:
            return """
            <svg viewBox="0 0 860 140" xmlns="http://www.w3.org/2000/svg">
              <rect width="860" height="140" rx="12" fill="#0f172a"/>
              <rect x="40" y="40" width="220" height="60" rx="8" fill="#1e293b" stroke="#38bdf8" stroke-width="2"/>
              <text x="150" y="75" fill="#f8fafc" font-family="sans-serif" font-size="14" font-weight="bold" text-anchor="middle">1. Modelo Mental</text>
              <line x1="260" y1="70" x2="320" y2="70" stroke="#38bdf8" stroke-width="2"/>
              <rect x="320" y="40" width="220" height="60" rx="8" fill="#1e293b" stroke="#818cf8" stroke-width="2"/>
              <text x="430" y="75" fill="#f8fafc" font-family="sans-serif" font-size="14" font-weight="bold" text-anchor="middle">2. Arquitectura</text>
              <line x1="540" y1="70" x2="600" y2="70" stroke="#818cf8" stroke-width="2"/>
              <rect x="600" y="40" width="220" height="60" rx="8" fill="#1e293b" stroke="#34d399" stroke-width="2"/>
              <text x="710" y="75" fill="#f8fafc" font-family="sans-serif" font-size="14" font-weight="bold" text-anchor="middle">3. Producción</text>
            </svg>
            """
        return re.sub(r"<script[\s\S]*?</script>", "", svg_raw, flags=re.IGNORECASE)

    @classmethod
    def render_html_to_pdf(cls, html_content: str, output_pdf: Path) -> Path:
        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                page = browser.new_page()
                page.set_content(html_content, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(250)
                page.pdf(
                    path=str(output_pdf),
                    format="A4",
                    print_background=True,
                    prefer_css_page_size=True,
                )
            finally:
                browser.close()

        if not output_pdf.exists() or output_pdf.stat().st_size < 1024:
            raise RuntimeError(f"El PDF generado está vacío o corrupto: {output_pdf}")
        return output_pdf

    @classmethod
    def build_mapa_tesoro_pdf(
        cls,
        curso: Dict[str, Any],
        lecciones: List[Dict[str, Any]],
        mapa_data: Dict[str, Any],
        output_pdf: Path,
    ) -> Path:
        hitos_html = ""
        for h in mapa_data.get("hitos_desbloqueables", []):
            hitos_html += f"""
            <div class="card" style="margin-bottom: 10px;">
              <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
                <strong style="color:#0284c7; font-size:10.5pt;">{esc(h.get('hito'))}</strong>
                <span class="section-badge">{esc(h.get('lecciones_rango'))}</span>
              </div>
              <p style="margin-bottom:4px;"><strong>Capacidad técnica:</strong> {esc(h.get('capacidad_real'))}</p>
              <p style="margin:0; color:#334155;"><strong>Entregable Portfolio:</strong> {esc(h.get('entregable_portfolio'))}</p>
            </div>
            """

        temario_rows = ""
        for l in lecciones:
            temario_rows += f"""
            <tr>
              <td style="font-family:'JetBrains Mono',monospace; font-weight:700; width:55px;">#{l['numero']:02d}</td>
              <td style="font-weight:600; color:#0369a1; width:160px;">{esc(l['bloque'])}</td>
              <td><strong>{esc(l['titulo'])}</strong><br><span style="color:#475569; font-size:8.3pt;">{esc(l.get('descripcion', ''))}</span></td>
            </tr>
            """

        rubrica_rows = ""
        for r in mapa_data.get("rubrica_evaluacion", []):
            rubrica_rows += f"""
            <tr>
              <td><strong>{esc(r.get('componente'))}</strong></td>
              <td style="font-family:'JetBrains Mono',monospace; font-weight:700; color:#0284c7;">{esc(r.get('peso'))}</td>
              <td>{esc(r.get('criterio'))}</td>
            </tr>
            """

        filosofia = mapa_data.get("filosofia_estudio", {})
        roles = ", ".join(esc(r) for r in mapa_data.get("perfil_egreso_roles", []))
        stack = " · ".join(esc(s) for s in mapa_data.get("stack_herramientas", []))
        svg_ruta = cls._sanitize_svg(mapa_data.get("svg_arquitectura_ruta", ""))

        html_doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>{cls.BASE_CSS}</style>
</head>
<body>
  <div class="hero-banner">
    <div class="brand-row">
      <span class="brand-pill">TECNOCORE ACADEMIA · MAPA DEL TESORO</span>
      <span class="meta-pill">{len(lecciones)} LECCIONES · SILICON VALLEY TRACK</span>
    </div>
    <h1 class="hero-title">{esc(curso.get('titulo', 'Programa Intensivo TecnoCore'))}</h1>
    <p class="hero-subtitle">{esc(mapa_data.get('tagline_silicon_valley', ''))}</p>
  </div>

  <div class="tldr-box">
    <div class="tldr-label">Misión del Programa & Propuesta de Valor</div>
    <p style="margin:0;">{esc(mapa_data.get('propuesta_valor', curso.get('descripcion', '')))}</p>
  </div>

  <div class="grid-2">
    <div class="card">
      <div class="card-title">Roles Objetivo & Proyección</div>
      <p style="margin:0;">{roles}</p>
    </div>
    <div class="card">
      <div class="card-title">Stack & Herramientas Reales</div>
      <p style="margin:0; font-family:'JetBrains Mono',monospace; font-size:8.5pt; color:#0369a1;">{stack}</p>
    </div>
  </div>

  <div class="svg-container">
    {svg_ruta}
    <div class="svg-caption">FIGURA 01 · ARQUITECTURA CURRICULAR Y PROGRESIÓN DE COMPETENCIAS</div>
  </div>

  <div class="callout callout-pro_tip">
    <div class="callout-title">Sistema de Alto Rendimiento · {esc(filosofia.get('lema', 'Constancia diaria'))}</div>
    <p style="margin-bottom:4px;"><strong>Cadencia diaria:</strong> {esc(filosofia.get('cadencia_recomendada', '1 tema/día con resumen y laboratorio'))}</p>
    <p style="margin:0;"><strong>Regla de oro:</strong> {esc(filosofia.get('regla_oro', 'Practica cada comando en terminal real antes de pasar al siguiente bloque.'))}</p>
  </div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Hitos Desbloqueables & Portfolio</h2>
      <span class="section-badge">ROADMAP</span>
    </div>
    {hitos_html}
  </div>

  <div class="page-break"></div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Syllabus Oficial Completo</h2>
      <span class="section-badge">{len(lecciones)} TEMAS</span>
    </div>
    <table>
      <thead>
        <tr>
          <th>Tema</th>
          <th>Bloque</th>
          <th>Contenido y Enfoque Técnico</th>
        </tr>
      </thead>
      <tbody>{temario_rows}</tbody>
    </table>
  </div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Rúbrica de Evaluación & Certificación</h2>
      <span class="section-badge">ESTÁNDAR TECNOCORE</span>
    </div>
    <table>
      <thead>
        <tr>
          <th>Componente</th>
          <th>Peso</th>
          <th>Criterio de Ingeniería</th>
        </tr>
      </thead>
      <tbody>{rubrica_rows}</tbody>
    </table>
  </div>
</body>
</html>"""
        return cls.render_html_to_pdf(html_doc, output_pdf)

    @classmethod
    def build_teoria_pdf(
        cls,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        blueprint: Dict[str, Any],
        teoria: Dict[str, Any],
        output_pdf: Path,
    ) -> Path:
        objetivos_li = "".join(f"<li>{esc(o)}</li>" for o in blueprint.get("objetivos_aprendizaje", []))
        modelo = blueprint.get("modelo_mental", {})
        svg_diag = cls._sanitize_svg(blueprint.get("svg_diagrama", ""))

        secciones_html = ""
        for sec in teoria.get("secciones", []):
            parrafos_html = "".join(f"<p>{esc(p)}</p>" for p in sec.get("parrafos", []))

            code_html = ""
            bc = sec.get("bloque_codigo") or {}
            if bc.get("codigo"):
                salida_html = ""
                if bc.get("salida_esperada"):
                    salida_html = f'<div class="terminal-output">{esc(bc.get("salida_esperada"))}</div>'
                code_html = f"""
                <div class="code-window">
                  <div class="code-topbar">
                    <span class="dots"><span class="dot dot-r"></span><span class="dot dot-y"></span><span class="dot dot-g"></span></span>
                    <span class="code-filename">{esc(bc.get('archivo', 'terminal'))} ({esc(bc.get('lenguaje', 'code'))})</span>
                  </div>
                  <pre>{esc(bc.get('codigo'))}</pre>
                  {salida_html}
                </div>
                """

            tabla_html = ""
            tc = sec.get("tabla_comparativa") or {}
            if tc.get("columnas") and tc.get("filas"):
                ths = "".join(f"<th>{esc(c)}</th>" for c in tc["columnas"])
                trs = ""
                for row in tc["filas"]:
                    tds = "".join(f"<td>{esc(cell)}</td>" for cell in row)
                    trs += f"<tr>{tds}</tr>"
                tabla_html = f"<table><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table>"

            callout_html = ""
            co = sec.get("callout") or {}
            if co.get("contenido"):
                ctype = co.get("tipo", "pro_tip")
                if ctype not in ("pro_tip", "warning", "war_story"):
                    ctype = "pro_tip"
                callout_html = f"""
                <div class="callout callout-{ctype}">
                  <div class="callout-title">{esc(co.get('titulo', 'Nota Técnica'))}</div>
                  <p style="margin:0;">{esc(co.get('contenido'))}</p>
                </div>
                """

            secciones_html += f"""
            <div class="section-block">
              <div class="section-header">
                <h2 class="section-title">{sec.get('numero', '')}. {esc(sec.get('titulo'))}</h2>
                <span class="section-badge">{esc(sec.get('badge', 'INGENIERÍA'))}</span>
              </div>
              {parrafos_html}
              {code_html}
              {tabla_html}
              {callout_html}
            </div>
            """

        cheat_rows = ""
        for item in teoria.get("cheatsheet_rapido", []):
            cheat_rows += f"""
            <tr>
              <td style="font-family:'JetBrains Mono',monospace; font-weight:700; color:#0369a1;">{esc(item.get('comando_o_patron'))}</td>
              <td>{esc(item.get('proposito'))}</td>
              <td style="font-family:'JetBrains Mono',monospace; font-size:8pt;">{esc(item.get('ejemplo'))}</td>
            </tr>
            """

        entrevista_html = ""
        for idx, q in enumerate(teoria.get("preguntas_entrevista", []), 1):
            entrevista_html += f"""
            <div class="card" style="margin-bottom:10px;">
              <div class="card-title" style="color:#0284c7;">Pregunta Técnica #{idx}: {esc(q.get('pregunta'))}</div>
              <p style="margin:0;">{esc(q.get('respuesta_ideal'))}</p>
            </div>
            """

        html_doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>{cls.BASE_CSS}</style>
</head>
<body>
  <div class="hero-banner">
    <div class="brand-row">
      <span class="brand-pill">TEMA {leccion['numero']:02d} · APUNTES MAGISTRALES</span>
      <span class="meta-pill">{esc(leccion['bloque'])}</span>
    </div>
    <h1 class="hero-title">{esc(leccion['titulo'])}</h1>
    <p class="hero-subtitle">{esc(blueprint.get('subtitulo_ingenieria', curso.get('titulo', '')))}</p>
  </div>

  <div class="tldr-box">
    <div class="tldr-label">TL;DR Ejecutivo · Esencia de Ingeniería</div>
    <p style="margin:0;">{esc(blueprint.get('tldr_ejecutivo', ''))}</p>
  </div>

  <div class="grid-2">
    <div class="card">
      <div class="card-title">Modelo Mental & Analogía</div>
      <p style="margin-bottom:6px;"><strong>Analogía:</strong> {esc(modelo.get('analogia', ''))}</p>
      <p style="margin:0;"><strong>Bajo el capó:</strong> {esc(modelo.get('mecanismo_real', ''))}</p>
    </div>
    <div class="card">
      <div class="card-title">Objetivos de Dominio Técnico</div>
      <ul style="margin:0; padding-left:18px;">{objetivos_li}</ul>
    </div>
  </div>

  <div class="svg-container">
    {svg_diag}
    <div class="svg-caption">DIAGRAMA DE ARQUITECTURA INTERNA · TEMA {leccion['numero']:02d}</div>
  </div>

  {secciones_html}

  <div class="page-break"></div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Cheatsheet de Referencia Rápida</h2>
      <span class="section-badge">PRODUCCIÓN</span>
    </div>
    <table>
      <thead>
        <tr>
          <th>Patrón / Comando</th>
          <th>Propósito</th>
          <th>Ejemplo Listo</th>
        </tr>
      </thead>
      <tbody>{cheat_rows}</tbody>
    </table>
  </div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Simulacro de Entrevista Técnica (Silicon Valley)</h2>
      <span class="section-badge">STAFF LEVEL</span>
    </div>
    {entrevista_html}
  </div>
</body>
</html>"""
        return cls.render_html_to_pdf(html_doc, output_pdf)

    @classmethod
    def build_boletin_pdf(
        cls,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        boletin: Dict[str, Any],
        output_pdf: Path,
    ) -> Path:
        ejercicios = boletin.get("ejercicios", [])
        enunciados_html = ""
        soluciones_html = ""

        for ex in ejercicios:
            num = ex.get("numero", 0)
            criterios_li = "".join(f"<li>☐ {esc(c)}</li>" for c in ex.get("criterios_aceptacion", []))
            enunciados_html += f"""
            <div class="exercise-card">
              <div class="ex-header">
                <div>
                  <span class="ex-badge">RETO #{num:02d}</span>
                  <strong style="margin-left:8px; font-size:10.5pt;">{esc(ex.get('titulo'))}</strong>
                </div>
                <span class="section-badge">{esc(ex.get('nivel'))} · {esc(ex.get('tiempo_estimado', '15 min'))}</span>
              </div>
              <p style="margin-bottom:6px; color:#334155;"><strong>Escenario:</strong> {esc(ex.get('escenario'))}</p>
              <p style="margin-bottom:8px;"><strong>Objetivo:</strong> {esc(ex.get('enunciado'))}</p>
              <div style="background:#f8fafc; padding:8px 12px; border-radius:6px; border:1px solid #e2e8f0; margin-bottom:6px;">
                <strong style="font-size:8.5pt; color:#0f172a;">Criterios de Aceptación:</strong>
                <ul style="margin:4px 0 0 0; padding-left:16px; list-style:none; font-size:8.8pt;">{criterios_li}</ul>
              </div>
              <p style="margin:0; font-size:8.5pt; color:#0369a1;"><strong>💡 Pista de Ingeniería:</strong> {esc(ex.get('pista'))}</p>
            </div>
            """

            soluciones_html += f"""
            <div class="exercise-card">
              <div class="ex-header">
                <strong style="color:#0284c7;">Solución Oficial · Reto #{num:02d}: {esc(ex.get('titulo'))}</strong>
                <span class="section-badge">VERIFICADO</span>
              </div>
              <div class="code-window" style="margin:8px 0;">
                <div class="code-topbar">
                  <span class="dots"><span class="dot dot-r"></span><span class="dot dot-y"></span><span class="dot dot-g"></span></span>
                  <span class="code-filename">solucion_reto_{num:02d}</span>
                </div>
                <pre>{esc(ex.get('solucion_codigo'))}</pre>
              </div>
              <p style="margin:0; font-size:9pt;"><strong>Análisis técnico:</strong> {esc(ex.get('explicacion_solucion'))}</p>
            </div>
            """

        html_doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>{cls.BASE_CSS}</style>
</head>
<body>
  <div class="hero-banner">
    <div class="brand-row">
      <span class="brand-pill">TEMA {leccion['numero']:02d} · LABORATORIO PRÁCTICO</span>
      <span class="meta-pill">{len(ejercicios)} RETOS PROGRESIVOS</span>
    </div>
    <h1 class="hero-title">Boletín de Ingeniería: {esc(leccion['titulo'])}</h1>
    <p class="hero-subtitle">{esc(curso.get('titulo', 'TecnoCore Academia'))} · {esc(leccion['bloque'])}</p>
  </div>

  <div class="tldr-box">
    <div class="tldr-label">Protocolo de Laboratorio</div>
    <p style="margin:0;">{esc(boletin.get('introduccion_lab', 'Resuelve cada reto en tu entorno de laboratorio antes de consultar el solucionario.'))}</p>
  </div>

  {enunciados_html}

  <div class="page-break"></div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Solucionario Comentado de Ingeniería</h2>
      <span class="section-badge">CODE REVIEW</span>
    </div>
    {soluciones_html}
  </div>
</body>
</html>"""
        return cls.render_html_to_pdf(html_doc, output_pdf)


# ==============================================================================
# 6. ESTUDIO DE VÍDEO KEYNOTE 1080P (SLIDES PLAYWRIGHT + EDGE-TTS + FFMPEG)
# ==============================================================================

class SiliconValleyVideoStudio:
    """
    Produce vídeos educativos de ~10 minutos en Full HD (1920x1080):
    - Diapositivas estilo Keynote de Silicon Valley renderizadas con Chromium.
    - Locución neuronal natural en español con medición exacta de duración por escena.
    - Generación automática de capítulos con marcas de tiempo para YouTube.
    - Miniatura 1280x720 de alto impacto visual.
    """

    SLIDE_CSS = """
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      width: 1920px;
      height: 1080px;
      background: radial-gradient(circle at 15% 20%, #0f1c3f 0%, #060b19 55%, #03060f 100%);
      color: #f8fafc;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      padding: 56px 76px 44px 76px;
      overflow: hidden;
      position: relative;
    }
    .grid-bg {
      position: absolute;
      inset: 0;
      background-image:
        linear-gradient(to right, rgba(56, 189, 248, 0.04) 1px, transparent 1px),
        linear-gradient(to bottom, rgba(56, 189, 248, 0.04) 1px, transparent 1px);
      background-size: 64px 64px;
      pointer-events: none;
    }
    .topbar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      z-index: 2;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 14px;
    }
    .logo-badge {
      background: linear-gradient(135deg, #0284c7, #4f46e5);
      color: #ffffff;
      font-family: 'JetBrains Mono', monospace;
      font-weight: 800;
      font-size: 20px;
      padding: 8px 16px;
      border-radius: 10px;
      letter-spacing: 0.08em;
      box-shadow: 0 0 24px rgba(56, 189, 248, 0.35);
    }
    .chapter-tag {
      font-family: 'JetBrains Mono', monospace;
      font-size: 19px;
      color: #38bdf8;
      background: rgba(56, 189, 248, 0.12);
      border: 1px solid rgba(56, 189, 248, 0.35);
      padding: 8px 18px;
      border-radius: 999px;
    }
    .main-stage {
      z-index: 2;
      flex: 1;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 28px;
      margin: 24px 0;
    }
    .slide-title {
      font-size: 56px;
      font-weight: 800;
      line-height: 1.12;
      letter-spacing: -0.025em;
      background: linear-gradient(90deg, #ffffff 0%, #bae6fd 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }
    .slide-subtitle {
      font-size: 26px;
      color: #94a3b8;
      font-weight: 500;
    }
    .content-grid {
      display: grid;
      grid-template-columns: 1.15fr 0.85fr;
      gap: 36px;
      align-items: stretch;
    }
    .glass-card {
      background: rgba(15, 23, 42, 0.78);
      border: 1px solid rgba(148, 163, 184, 0.2);
      border-radius: 20px;
      padding: 32px 36px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);
    }
    .bullet-list {
      list-style: none;
      display: flex;
      flex-direction: column;
      gap: 22px;
    }
    .bullet-list li {
      font-size: 27px;
      line-height: 1.38;
      color: #e2e8f0;
      display: flex;
      align-items: flex-start;
      gap: 16px;
    }
    .bullet-icon {
      color: #38bdf8;
      font-family: 'JetBrains Mono', monospace;
      font-weight: 800;
      font-size: 26px;
    }
    .code-panel {
      background: #020617;
      border: 1px solid #1e293b;
      border-radius: 18px;
      padding: 26px 28px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 21px;
      line-height: 1.5;
      color: #34d399;
      white-space: pre-wrap;
      overflow: hidden;
    }
    .metric-box {
      margin-top: 20px;
      background: linear-gradient(135deg, rgba(56,189,248,0.16), rgba(99,102,241,0.16));
      border: 1px solid rgba(56, 189, 248, 0.4);
      border-radius: 14px;
      padding: 18px 24px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 22px;
      font-weight: 700;
      color: #7dd3fc;
    }
    .footer-bar {
      z-index: 2;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .progress-track {
      width: 100%;
      height: 8px;
      background: rgba(148, 163, 184, 0.2);
      border-radius: 999px;
      overflow: hidden;
    }
    .progress-fill {
      height: 100%;
      background: linear-gradient(90deg, #38bdf8, #818cf8);
    }
    .footer-meta {
      display: flex;
      justify-content: space-between;
      font-family: 'JetBrains Mono', monospace;
      font-size: 17px;
      color: #64748b;
    }
    """

    def __init__(self, voice_name: str = "es-ES-AlvaroNeural"):
        self.voice_name = voice_name

    @staticmethod
    def _probe_duration(media_path: Path) -> float:
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return max(1.5, float(res.stdout.strip()))

    def synthesize_speech(self, text: str, out_mp3: Path) -> float:
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        clean_text = re.sub(r"[`*_#<>]", " ", text)
        clean_text = re.sub(r"\s+", " ", clean_text).strip()

        # 1. Intento principal con edge-tts (voz neuronal de estudio)
        try:
            import edge_tts

            async def _run_edge():
                communicate = edge_tts.Communicate(clean_text, self.voice_name, rate="+3%")
                await communicate.save(str(out_mp3))

            asyncio.run(_run_edge())
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                return self._probe_duration(out_mp3)
        except Exception as exc:
            log.warning(f"edge-tts no disponible o limitado ({exc}); usando respaldo gTTS...")

        # 2. Respaldo con gTTS
        try:
            from gtts import gTTS

            tts = gTTS(text=clean_text, lang="es", slow=False)
            tts.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                return self._probe_duration(out_mp3)
        except Exception as exc:
            log.warning(f"gTTS falló ({exc}); generando pista silenciosa calibrada por palabras...")

        # 3. Respaldo de emergencia determinista (145 palabras/minuto)
        est_seconds = max(8.0, (len(clean_text.split()) / 145.0) * 60.0)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-t",
                f"{est_seconds:.2f}",
                "-q:a",
                "9",
                str(out_mp3),
            ],
            capture_output=True,
            check=True,
        )
        return est_seconds

    def render_slides_batch(
        self,
        leccion: Dict[str, Any],
        blueprint: Dict[str, Any],
        slides_dir: Path,
    ) -> List[Path]:
        slides_dir.mkdir(parents=True, exist_ok=True)
        escenas = blueprint.get("escenas_video", [])
        total = max(1, len(escenas))
        svg_raw = SiliconValleyPDFEngine._sanitize_svg(blueprint.get("svg_diagrama", ""))
        png_paths: List[Path] = []

        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                for idx, sc in enumerate(escenas, 1):
                    pct = int((idx / total) * 100)
                    bullets_html = "".join(
                        f'<li><span class="bullet-icon">▸</span><span>{esc(b)}</span></li>'
                        for b in sc.get("bullets", [])[:4]
                    )
                    code_str = (sc.get("codigo_o_terminal") or "").strip()
                    metrica = (sc.get("metrica_destacada") or "").strip()
                    layout = sc.get("layout", "mental_model")

                    if layout == "architecture_svg":
                        right_panel = f'<div class="glass-card" style="display:flex;align-items:center;justify-content:center;">{svg_raw}</div>'
                    elif code_str:
                        right_panel = f'<div class="code-panel">{esc(code_str)}</div>'
                    else:
                        right_panel = f"""
                        <div class="glass-card" style="display:flex;flex-direction:column;justify-content:center;gap:18px;">
                          <div style="font-family:'JetBrains Mono',monospace;color:#38bdf8;font-size:20px;">CLAVE DE INGENIERÍA</div>
                          <div style="font-size:28px;font-weight:700;line-height:1.35;color:#f8fafc;">{esc(metrica or blueprint.get('tldr_ejecutivo', ''))}</div>
                        </div>
                        """

                    metrica_html = f'<div class="metric-box">⚡ {esc(metrica)}</div>' if metrica else ""

                    slide_html = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="UTF-8"><style>{self.SLIDE_CSS}</style></head>
<body>
  <div class="grid-bg"></div>
  <div class="topbar">
    <div class="brand">
      <span class="logo-badge">TECNOCORE</span>
      <span style="font-size:20px;color:#cbd5e1;font-weight:600;">Tema {leccion['numero']:02d} · {esc(leccion['titulo'])}</span>
    </div>
    <span class="chapter-tag">ESCENA {idx:02d}/{total:02d} · {esc(leccion['bloque'])}</span>
  </div>

  <div class="main-stage">
    <div>
      <h1 class="slide-title">{esc(sc.get('titulo_slide', leccion['titulo']))}</h1>
      <p class="slide-subtitle">{esc(sc.get('subtitulo_slide', blueprint.get('subtitulo_ingenieria', '')))}</p>
    </div>
    <div class="content-grid">
      <div class="glass-card">
        <ul class="bullet-list">{bullets_html}</ul>
        {metrica_html}
      </div>
      {right_panel}
    </div>
  </div>

  <div class="footer-bar">
    <div class="progress-track"><div class="progress-fill" style="width:{pct}%;"></div></div>
    <div class="footer-meta">
      <span>TECNOCORE ACADEMIA · SILICON VALLEY CURRICULUM</span>
      <span>{pct}% COMPLETADO</span>
    </div>
  </div>
</body></html>"""
                    page.set_content(slide_html, wait_until="domcontentloaded")
                    out_png = slides_dir / f"slide_{idx:03d}.png"
                    page.screenshot(path=str(out_png), type="png")
                    png_paths.append(out_png)
            finally:
                browser.close()

        return png_paths

    def render_thumbnail(
        self,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        blueprint: Dict[str, Any],
        out_jpg: Path,
    ) -> Path:
        out_jpg.parent.mkdir(parents=True, exist_ok=True)
        seo = blueprint.get("seo_youtube", {})
        titulo_thumb = leccion["titulo"]
        metrica = ""
        for sc in blueprint.get("escenas_video", []):
            if sc.get("metrica_destacada"):
                metrica = sc["metrica_destacada"]
                break

        thumb_html = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="UTF-8"><style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  width: 1280px;
  height: 720px;
  background: radial-gradient(circle at 85% 20%, #0284c7 0%, #0f172a 48%, #030712 100%);
  color: #ffffff;
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  padding: 54px 64px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  position: relative;
  overflow: hidden;
}}
.badge-row {{ display: flex; justify-content: space-between; align-items: center; }}
.brand {{
  background: #38bdf8;
  color: #030712;
  font-family: 'JetBrains Mono', monospace;
  font-weight: 900;
  font-size: 24px;
  padding: 10px 22px;
  border-radius: 10px;
  letter-spacing: 0.08em;
}}
.num {{
  background: rgba(15,23,42,0.85);
  border: 2px solid #38bdf8;
  color: #38bdf8;
  font-family: 'JetBrains Mono', monospace;
  font-weight: 900;
  font-size: 28px;
  padding: 10px 24px;
  border-radius: 12px;
}}
.title {{
  font-size: 68px;
  font-weight: 900;
  line-height: 1.08;
  letter-spacing: -0.03em;
  text-shadow: 0 10px 30px rgba(0,0,0,0.65);
  max-width: 1120px;
}}
.bottom {{
  display: flex;
  justify-content: space-between;
  align-items: center;
}}
.pill {{
  background: rgba(2, 6, 23, 0.85);
  border: 1px solid rgba(56,189,248,0.5);
  color: #bae6fd;
  font-family: 'JetBrains Mono', monospace;
  font-size: 22px;
  font-weight: 700;
  padding: 12px 22px;
  border-radius: 12px;
}}
</style></head>
<body>
  <div class="badge-row">
    <span class="brand">TECNOCORE ACADEMIA</span>
    <span class="num">TEMA {leccion['numero']:02d}</span>
  </div>
  <h1 class="title">{esc(titulo_thumb)}</h1>
  <div class="bottom">
    <span class="pill">{esc(curso.get('titulo', 'Ingeniería Real'))}</span>
    <span class="pill">⚡ {esc(metrica or seo.get('tags', ['SILICON VALLEY'])[0])}</span>
  </div>
</body></html>"""

        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 720})
                page.set_content(thumb_html, wait_until="domcontentloaded")
                page.screenshot(path=str(out_jpg), type="jpeg", quality=92)
            finally:
                browser.close()
        return out_jpg

    def build_lesson_video(
        self,
        leccion: Dict[str, Any],
        blueprint: Dict[str, Any],
        lesson_dir: Path,
    ) -> Tuple[Path, str]:
        """
        Genera el vídeo MP4 completo y devuelve (ruta_mp4, bloques_capitulos_youtube).
        """
        escenas = blueprint.get("escenas_video", [])
        if not escenas:
            raise ValueError("El blueprint no contiene escenas de vídeo.")

        slides_dir = lesson_dir / "slides"
        audio_dir = lesson_dir / "audio"
        clips_dir = lesson_dir / "clips"
        clips_dir.mkdir(parents=True, exist_ok=True)

        pngs = self.render_slides_batch(leccion, blueprint, slides_dir)

        clip_paths: List[Path] = []
        chapters_lines: List[str] = []
        current_time = 0.0

        for idx, (sc, png_path) in enumerate(zip(escenas, pngs), 1):
            mp3_path = audio_dir / f"voice_{idx:03d}.mp3"
            duration = self.synthesize_speech(sc.get("narracion", ""), mp3_path)
            padded_duration = duration + 0.45

            chapters_lines.append(
                f"{format_timestamp(current_time)} - {sc.get('titulo_slide', f'Parte {idx}')}"
            )
            current_time += padded_duration

            clip_mp4 = clips_dir / f"seg_{idx:03d}.mp4"
            cmd = [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-i",
                str(png_path),
                "-i",
                str(mp3_path),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-tune",
                "stillimage",
                "-r",
                "24",
                "-pix_fmt",
                "yuv420p",
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-ar",
                "44100",
                "-ac",
                "2",
                "-t",
                f"{padded_duration:.2f}",
                str(clip_mp4),
            ]
            subprocess.run(cmd, capture_output=True, check=True)
            clip_paths.append(clip_mp4)

        concat_txt = lesson_dir / "concat.txt"
        with open(concat_txt, "w", encoding="utf-8") as fh:
            for cp in clip_paths:
                fh.write(f"file '{cp.resolve()}'\n")

        final_mp4 = lesson_dir / f"T{leccion['numero']:02d}_{slugify(leccion['titulo'])}.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(final_mp4),
            ],
            capture_output=True,
            check=True,
        )

        shutil.rmtree(slides_dir, ignore_errors=True)
        shutil.rmtree(audio_dir, ignore_errors=True)
        shutil.rmtree(clips_dir, ignore_errors=True)

        return final_mp4, "\n".join(chapters_lines)


# ==============================================================================
# 7. PUBLICADOR BLINDADO DE YOUTUBE DATA API V3 (RESUMABLE + QUOTA SHIELD)
# ==============================================================================

class YouTubePublisher:
    """
    Sube clases a YouTube con:
    - Reutilización o creación automática de Playlist del curso.
    - Subida resumable por bloques de 8MB con reintentos ante cortes de red.
    - Escudo ante cuota diaria excedida (quotaExceeded 403): no aborta el curso.
    """

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._service = None
        self._playlist_id: Optional[str] = None

    def _get_service(self):
        if self._service is not None:
            return self._service

        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        if self.cfg.youtube_token_json:
            info = json.loads(self.cfg.youtube_token_json)
            creds = Credentials.from_authorized_user_info(info)
        else:
            creds = Credentials(
                token=None,
                refresh_token=self.cfg.youtube_refresh_token,
                token_uri="https://oauth2.googleapis.com/token",
                client_id=self.cfg.youtube_client_id,
                client_secret=self.cfg.youtube_client_secret,
                scopes=[
                    "https://www.googleapis.com/auth/youtube.upload",
                    "https://www.googleapis.com/auth/youtube",
                ],
            )
        if not creds.valid:
            creds.refresh(Request())
        self._service = build("youtube", "v3", credentials=creds, cache_discovery=False)
        return self._service

    def ensure_course_playlist(self, curso_titulo: str, curso_desc: str) -> Optional[str]:
        if self._playlist_id:
            return self._playlist_id
        yt = self._get_service()
        target_title = f"TecnoCore · {curso_titulo}"[:140]

        resp = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
        for item in resp.get("items", []):
            if item.get("snippet", {}).get("title", "").strip() == target_title:
                self._playlist_id = item["id"]
                return self._playlist_id

        created = yt.playlists().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": target_title,
                    "description": (curso_desc or "Curso completo de TecnoCore Academia.")[:4500],
                },
                "status": {"privacyStatus": "unlisted"},
            },
        ).execute()
        self._playlist_id = created["id"]
        return self._playlist_id

    def upload_lesson_video(
        self,
        *,
        video_path: Path,
        thumbnail_path: Path,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        blueprint: Dict[str, Any],
        chapters_text: str,
    ) -> Dict[str, Any]:
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload

        try:
            yt = self._get_service()
            playlist_id = self.ensure_course_playlist(
                curso.get("titulo", "Curso TecnoCore"),
                curso.get("descripcion", ""),
            )
            seo = blueprint.get("seo_youtube", {})
            title = (
                seo.get("titulo_youtube")
                or f"Tema {leccion['numero']:02d}: {leccion['titulo']} | {curso.get('titulo', 'TecnoCore')}"
            )[:98]

            description = (
                f"{seo.get('descripcion_corta', blueprint.get('tldr_ejecutivo', ''))}\n\n"
                f"📚 Curso: {curso.get('titulo', 'TecnoCore Academia')}\n"
                f"🧩 Bloque: {leccion['bloque']} · Lección {leccion['numero']:02d}\n\n"
                f"⏱️ CAPÍTULOS DE LA CLASE:\n{chapters_text}\n\n"
                f"🚀 Accede a los apuntes PDF y los 10 retos de laboratorio en TecnoCore Academia.\n"
                f"#TecnoCore #Programacion #Sistemas #IngenieriaSoftware"
            )[:4900]

            tags = [str(t)[:30] for t in seo.get("tags", ["TecnoCore", "Informatica", "Tutorial"])][:15]

            body = {
                "snippet": {
                    "title": title,
                    "description": description,
                    "tags": tags,
                    "categoryId": "27",
                    "defaultLanguage": "es",
                },
                "status": {
                    "privacyStatus": "unlisted",
                    "selfDeclaredMadeForKids": False,
                },
            }

            media = MediaFileUpload(
                str(video_path),
                mimetype="video/mp4",
                chunksize=8 * 1024 * 1024,
                resumable=True,
            )
            request = yt.videos().insert(part="snippet,status", body=body, media_body=media)

            response = None
            while response is None:
                _, response = request.next_chunk()

            video_id = response["id"]
            video_url = f"https://www.youtube.com/watch?v={video_id}"

            if thumbnail_path.exists():
                try:
                    yt.thumbnails().set(
                        videoId=video_id,
                        media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg"),
                    ).execute()
                except Exception as thumb_exc:
                    log.warning(f"No se pudo subir miniatura en YouTube (requiere canal verificado): {thumb_exc}")

            if playlist_id:
                try:
                    yt.playlistItems().insert(
                        part="snippet",
                        body={
                            "snippet": {
                                "playlistId": playlist_id,
                                "resourceId": {"kind": "youtube#video", "videoId": video_id},
                            }
                        },
                    ).execute()
                except Exception as pl_exc:
                    log.warning(f"No se pudo enlazar vídeo a playlist {playlist_id}: {pl_exc}")

            return {
                "status": "uploaded",
                "video_id": video_id,
                "video_url": video_url,
                "playlist_url": f"https://www.youtube.com/playlist?list={playlist_id}" if playlist_id else "",
            }

        except HttpError as http_err:
            err_str = str(http_err)
            if "quotaExceeded" in err_str or "uploadLimitExceeded" in err_str:
                log.warning("⚠️ Cuota diaria de YouTube alcanzada. Marcando lección como pendiente sin abortar el curso.")
                return {"status": "quota_exceeded", "video_id": "", "video_url": "", "playlist_url": ""}
            raise


# ==============================================================================
# 8. NORMALIZADOR DE ENTRADA Y ORQUESTADOR PRINCIPAL DE PRODUCCIÓN
# ==============================================================================

def normalize_lessons(curso_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Acepta múltiples estructuras de curso_json (lista plana de lecciones,
    o estructura jerárquica por bloques -> temas/lecciones) y las normaliza.
    """
    normalized: List[Dict[str, Any]] = []
    counter = 1

    if isinstance(curso_data.get("bloques"), list):
        for b_idx, bloque in enumerate(curso_data["bloques"], 1):
            b_nombre = (
                bloque.get("titulo")
                or bloque.get("nombre")
                or f"Bloque {b_idx}"
            )
            items = bloque.get("lecciones") or bloque.get("temas") or []
            for item in items:
                if isinstance(item, str):
                    normalized.append({
                        "numero": counter,
                        "bloque": b_nombre,
                        "titulo": item.strip(),
                        "descripcion": "",
                    })
                elif isinstance(item, dict):
                    normalized.append({
                        "numero": int(item.get("numero") or item.get("orden") or counter),
                        "bloque": b_nombre,
                        "titulo": (item.get("titulo") or item.get("nombre") or f"Tema {counter}").strip(),
                        "descripcion": (item.get("descripcion") or item.get("resumen") or "").strip(),
                    })
                counter += 1

    elif isinstance(curso_data.get("lecciones"), list) or isinstance(curso_data.get("temas"), list):
        raw_list = curso_data.get("lecciones") or curso_data.get("temas") or []
        for item in raw_list:
            if isinstance(item, str):
                normalized.append({
                    "numero": counter,
                    "bloque": "Bloque General",
                    "titulo": item.strip(),
                    "descripcion": "",
                })
            elif isinstance(item, dict):
                normalized.append({
                    "numero": int(item.get("numero") or item.get("orden") or counter),
                    "bloque": (item.get("bloque") or item.get("modulo") or "Bloque General").strip(),
                    "titulo": (item.get("titulo") or item.get("nombre") or f"Tema {counter}").strip(),
                    "descripcion": (item.get("descripcion") or item.get("resumen") or "").strip(),
                })
            counter += 1

    normalized.sort(key=lambda x: x["numero"])
    return normalized


class CoursePipelineOrchestrator:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.db = SupabaseShield(cfg) if not cfg.dry_run else None
        self.ai = GeminiArchitect(cfg.gemini_api_key) if not cfg.dry_run else None
        self.studio = SiliconValleyVideoStudio(voice_name=cfg.voice_name)
        self.yt = YouTubePublisher(cfg) if cfg.has_youtube and not cfg.dry_run else None
        self.course_dir = cfg.work_root / slugify(cfg.curso_id)

    def _hydrate_course_from_supabase(self) -> Dict[str, Any]:
        curso = dict(self.cfg.curso_data)
        if not self.db:
            return curso
        try:
            rows = self.db.select("cursos", {"id": f"eq.{self.cfg.curso_id}"})
            if rows:
                db_row = rows[0]
                for k, v in db_row.items():
                    if k not in curso or not curso[k]:
                        curso[k] = v
                if not normalize_lessons(curso):
                    for json_col in ("estructura_json", "temario", "estructura", "contenido", "curso_json", "programa"):
                        val = db_row.get(json_col)
                        if isinstance(val, str):
                            try:
                                val = json.loads(val)
                            except Exception:
                                val = None
                        if isinstance(val, dict):
                            curso.update(val)
                            if normalize_lessons(curso):
                                break
                        elif isinstance(val, list) and val:
                            curso["lecciones"] = val
                            break
            if not normalize_lessons(curso):
                existing_lessons = self.db.select("lecciones", {"curso_id": f"eq.{self.cfg.curso_id}"})
                if existing_lessons:
                    curso["lecciones"] = existing_lessons
        except Exception as exc:
            log.warning(f"No se pudo hidratar metadatos extra desde Supabase: {exc}")
        return curso

    def _is_lesson_already_done(self, numero: int) -> bool:
        if self.cfg.force_regenerate or not self.db:
            return False
        for num_col in ("numero", "orden", "numero_leccion"):
            try:
                rows = self.db.select(
                    "lecciones",
                    {"curso_id": f"eq.{self.cfg.curso_id}", num_col: f"eq.{numero}"},
                )
                if rows:
                    row = rows[0]
                    has_pdfs = bool(row.get("pdf_teoria_url") or row.get("apuntes_url")) and bool(
                        row.get("pdf_ejercicios_url") or row.get("boletin_url")
                    )
                    if row.get("estado") == "completado" and has_pdfs:
                        return True
            except Exception:
                continue
        return False

    def run(self) -> None:
        start_ts = time.time()
        log.info("====================================================================")
        log.info("  TECNOCORE ACADEMIA · SILICON VALLEY COURSE ENGINE v3.0")
        log.info(f"  Curso ID: {self.cfg.curso_id}")
        log.info("====================================================================")

        if self.cfg.dry_run:
            log.info("Modo --dry-run activo: verificando normalizador y dependencias locales...")
            sample = normalize_lessons(
                self.cfg.curso_data
                or {
                    "titulo": "Curso Prueba",
                    "bloques": [{"titulo": "Bloque 1", "temas": ["Arquitectura Kernel"]}],
                }
            )
            log.info(f"Dry-run OK. Lecciones detectadas: {len(sample)}")
            return

        assert self.db and self.ai
        self.course_dir.mkdir(parents=True, exist_ok=True)
        curso = self._hydrate_course_from_supabase()
        lecciones = normalize_lessons(curso)

        if not lecciones:
            raise ValueError("No se encontraron lecciones/temas en curso_json ni en la fila de Supabase.")

        total_lecciones = len(lecciones)
        curso_slug = slugify(curso.get("titulo") or self.cfg.curso_id)

        # ----------------------------------------------------------------------
        # FASE 1: MAPA DEL TESORO EJECUTIVO DEL CURSO
        # ----------------------------------------------------------------------
        self.db.report_progress(
            self.cfg.curso_id,
            5,
            "Diseñando Mapa del Tesoro y Arquitectura Curricular Silicon Valley...",
        )
        mapa_data = self.ai.generar_mapa_tesoro_data(curso, lecciones)
        mapa_pdf = self.course_dir / f"Mapa_del_Tesoro_{curso_slug}.pdf"
        SiliconValleyPDFEngine.build_mapa_tesoro_pdf(curso, lecciones, mapa_data, mapa_pdf)

        mapa_url = self.db.upload_file(
            self.cfg.bucket_apuntes,
            f"{curso_slug}/00_Mapa_del_Tesoro_{curso_slug}.pdf",
            mapa_pdf,
            "application/pdf",
        )
        self.db.report_progress(
            self.cfg.curso_id,
            10,
            "Mapa del Tesoro desplegado en la nube. Iniciando fábrica de lecciones...",
            extra={"mapa_tesoro_url": mapa_url, "guia_url": mapa_url},
        )

        # ----------------------------------------------------------------------
        # FASE 2: PRODUCCIÓN DE CADA LECCIÓN (TEORÍA + LAB + VÍDEO + YOUTUBE)
        # ----------------------------------------------------------------------
        playlist_url_global = ""

        for idx, leccion in enumerate(lecciones, 1):
            num = leccion["numero"]
            if self.cfg.only_lesson is not None and num != self.cfg.only_lesson:
                continue

            base_pct = 10 + int(((idx - 1) / total_lecciones) * 85)
            titulo_lec = leccion["titulo"]
            lec_slug = slugify(titulo_lec)

            if self._is_lesson_already_done(num):
                log.info(f"[SKIP] Lección {num:02d} ('{titulo_lec}') ya completada anteriormente.")
                continue

            lesson_dir = self.course_dir / f"tema_{num:02d}_{lec_slug}"
            lesson_dir.mkdir(parents=True, exist_ok=True)

            try:
                # 2.1 Blueprint & Guion Keynote
                self.db.report_progress(
                    self.cfg.curso_id,
                    base_pct + 1,
                    f"[{idx}/{total_lecciones}] Ingeniando arquitectura y guion de '{titulo_lec}'...",
                )
                blueprint = self.ai.generar_blueprint_y_guion_video(curso, leccion, total_lecciones)

                # 2.2 Apuntes Magistrales (PDF 8-12 páginas)
                self.db.report_progress(
                    self.cfg.curso_id,
                    base_pct + 2,
                    f"[{idx}/{total_lecciones}] Redactando Apuntes Magistrales y Diagramas SVG...",
                )
                teoria = self.ai.generar_teoria_profunda(curso, leccion, blueprint)
                teoria_pdf = lesson_dir / f"T{num:02d}_Teoria_{lec_slug}.pdf"
                SiliconValleyPDFEngine.build_teoria_pdf(curso, leccion, blueprint, teoria, teoria_pdf)
                teoria_url = self.db.upload_file(
                    self.cfg.bucket_apuntes,
                    f"{curso_slug}/T{num:02d}_Teoria_{lec_slug}.pdf",
                    teoria_pdf,
                    "application/pdf",
                )

                # 2.3 Boletín de Laboratorio (10 retos + Solucionario)
                self.db.report_progress(
                    self.cfg.curso_id,
                    base_pct + 3,
                    f"[{idx}/{total_lecciones}] Generando Boletín de Laboratorio (10 retos + solucionario)...",
                )
                boletin = self.ai.generar_boletin_laboratorio(curso, leccion)
                boletin_pdf = lesson_dir / f"T{num:02d}_Ejercicios_{lec_slug}.pdf"
                SiliconValleyPDFEngine.build_boletin_pdf(curso, leccion, boletin, boletin_pdf)
                boletin_url = self.db.upload_file(
                    self.cfg.bucket_boletines,
                    f"{curso_slug}/T{num:02d}_Ejercicios_{lec_slug}.pdf",
                    boletin_pdf,
                    "application/pdf",
                )

                # 2.4 Vídeo Keynote Full HD + Miniatura + YouTube
                video_url = ""
                youtube_id = ""
                youtube_status = "omitido"

                if not self.cfg.skip_video:
                    self.db.report_progress(
                        self.cfg.curso_id,
                        base_pct + 4,
                        f"[{idx}/{total_lecciones}] Renderizando vídeo 1080p y locución neuronal...",
                    )
                    thumb_jpg = lesson_dir / f"T{num:02d}_Thumb_{lec_slug}.jpg"
                    self.studio.render_thumbnail(curso, leccion, blueprint, thumb_jpg)
                    video_mp4, chapters_text = self.studio.build_lesson_video(leccion, blueprint, lesson_dir)

                    if self.yt:
                        self.db.report_progress(
                            self.cfg.curso_id,
                            base_pct + 5,
                            f"[{idx}/{total_lecciones}] Publicando clase en YouTube Studio...",
                        )
                        yt_res = self.yt.upload_lesson_video(
                            video_path=video_mp4,
                            thumbnail_path=thumb_jpg,
                            curso=curso,
                            leccion=leccion,
                            blueprint=blueprint,
                            chapters_text=chapters_text,
                        )
                        youtube_status = yt_res["status"]
                        youtube_id = yt_res["video_id"]
                        video_url = yt_res["video_url"]
                        if yt_res.get("playlist_url"):
                            playlist_url_global = yt_res["playlist_url"]

                # 2.5 Persistencia en tabla `lecciones`
                lesson_payload = {
                    "curso_id": self.cfg.curso_id,
                    "numero": num,
                    "orden": num,
                    "numero_leccion": num,
                    "bloque": leccion["bloque"],
                    "titulo": titulo_lec,
                    "descripcion": blueprint.get("tldr_ejecutivo", leccion.get("descripcion", "")),
                    "pdf_teoria_url": teoria_url,
                    "apuntes_url": teoria_url,
                    "pdf_ejercicios_url": boletin_url,
                    "boletin_url": boletin_url,
                    "video_url": video_url,
                    "youtube_id": youtube_id,
                    "youtube_estado": youtube_status,
                    "estado": "completado",
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                self.db.upsert_lesson_safe(self.cfg.curso_id, num, lesson_payload)
                log.info(f"✅ Lección {num:02d} ('{titulo_lec}') desplegada con éxito.")

            finally:
                shutil.rmtree(lesson_dir, ignore_errors=True)

        # ----------------------------------------------------------------------
        # FASE 3: CIERRE DE PIPELINE Y TELEMETRÍA FINAL
        # ----------------------------------------------------------------------
        elapsed = time.time() - start_ts
        final_extra: Dict[str, Any] = {
            "mapa_tesoro_url": mapa_url,
            "total_lecciones": total_lecciones,
        }
        if playlist_url_global:
            final_extra["playlist_youtube_url"] = playlist_url_global

        self.db.report_progress(
            self.cfg.curso_id,
            100,
            f"¡Curso completado al 100% en {format_timestamp(elapsed)}! Todos los PDFs y vídeos están activos.",
            estado="completado",
            extra=final_extra,
        )
        shutil.rmtree(self.course_dir, ignore_errors=True)
        log.info(f"🎉 PIPELINE FINALIZADO EN {format_timestamp(elapsed)}")


# ==============================================================================
# 9. PUNTO DE ENTRADA PRINCIPAL
# ==============================================================================

def main(argv: Optional[List[str]] = None) -> int:
    try:
        cfg = Config.from_cli_and_env(argv)
        orchestrator = CoursePipelineOrchestrator(cfg)
        orchestrator.run()
        return 0
    except Exception as exc:
        log.critical(f"ERROR FATAL EN GENERADOR DE CURSOS: {exc}")
        traceback.print_exc()
        try:
            cid = os.getenv("CURSO_ID", "").strip()
            surl = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
            skey = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY") or "").strip()
            if cid and surl and skey:
                requests.patch(
                    f"{surl}/rest/v1/cursos",
                    params={"id": f"eq.{cid}"},
                    headers={
                        "apikey": skey,
                        "Authorization": f"Bearer {skey}",
                        "Content-Type": "application/json",
                    },
                    data=json.dumps({
                        "estado": "error",
                        "mensaje_estado": f"Fallo en pipeline: {str(exc)[:220]}",
                    }),
                    timeout=15,
                )
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
