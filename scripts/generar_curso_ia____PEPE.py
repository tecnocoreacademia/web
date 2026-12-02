#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE ACADEMIA — GENERADOR AUTÓNOMO DE CURSOS CERCANO Y BLINDADO (v6.0)
  Archivo: scripts/generar_curso_ia.py
  Arquitectura Blindada para Producción y GitHub Actions:
    1. Preflight, Secret Masking & Signal Shield:
       - Enmascaramiento automático de credenciales en logs y tracebacks.
       - Captura de SIGTERM/SIGINT con guardado limpio del estado en Supabase.
    2. SupabaseShield + Resolución Real de Profesores + Upsert Posicional:
       - Resuelve profesores reales de `public.profesores` a su `id` entero.
       - Maneja `(curso_id, bloque_numero, orden_leccion)` con merge-duplicates
         y auto-curación ante errores 23505, 23502 y 23514.
    3. GeminiArchitect (Tono Cercano + Director de Escenas 2D Animadas):
       - Contenido natural de tú a tú + diagramas 2D explicativos por escena.
    4. Estudio 2D Ultra Ligero (Sin WebGL) + Mascota TecnoCore + Sync Exacto Audio/Subtítulos.
================================================================================
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import logging
import math
import os
import random
import re
import shutil
import signal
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
# 0. ESTADO GLOBAL DE EJECUCIÓN PARA MANEJO DE SEÑALES Y FALLOS TEMPRANOS
# ==============================================================================

_RUNTIME_STATE: Dict[str, Any] = {
    "curso_id": "",
    "supabase_url": "",
    "supabase_key": "",
    "last_progress": 0,
    "secrets": set(),
    "interrupted": False,
}


def register_secret(secret_value: str) -> None:
    if secret_value and len(secret_value.strip()) >= 6:
        _RUNTIME_STATE["secrets"].add(secret_value.strip())


def redact_secrets(text: str) -> str:
    if not text:
        return text
    masked = text
    for sec in _RUNTIME_STATE["secrets"]:
        if sec in masked:
            masked = masked.replace(sec, "***REDACTED***")
    return masked


def emergency_report_status(estado: str, mensaje: str) -> None:
    cid = _RUNTIME_STATE.get("curso_id", "").strip()
    surl = _RUNTIME_STATE.get("supabase_url", "").strip().rstrip("/")
    skey = _RUNTIME_STATE.get("supabase_key", "").strip()
    if not (cid and surl and skey):
        return
    safe_msg = redact_secrets(mensaje)[:240]
    try:
        requests.patch(
            f"{surl}/rest/v1/cursos",
            params={"id": f"eq.{cid}"},
            headers={
                "apikey": skey,
                "Authorization": f"Bearer {skey}",
                "Content-Type": "application/json",
                "Prefer": "return=minimal",
            },
            data=json.dumps({
                "estado": estado,
                "mensaje_estado": safe_msg,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }, ensure_ascii=False),
            timeout=12,
        )
    except Exception:
        pass


# ==============================================================================
# 1. LOGGING ESTRUCTURADO CON ENMASCARAMIENTO Y UTILIDADES DE RESILIENCIA
# ==============================================================================

class SecretMaskingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            record.args = tuple(
                redact_secrets(a) if isinstance(a, str) else a for a in record.args
            )
        return True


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
        msg = redact_secrets(super().format(record))
        return f"{color}[{ts}] [{record.levelname:<8}]{self.RESET} {msg}"


def setup_logger() -> logging.Logger:
    logger = logging.getLogger("TecnoCoreSV")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(ColorFormatter("%(message)s"))
        handler.addFilter(SecretMaskingFilter())
        logger.addHandler(handler)
    return logger


log = setup_logger()


def slugify(text: str, max_len: int = 60) -> str:
    if not text:
        return "recurso"
    norm = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    norm = re.sub(r"[^a-zA-Z0-9]+", "_", norm).strip("_").lower()
    return (norm[:max_len].strip("_")) or "recurso"


def normalize_plain(text: Any) -> str:
    if text is None:
        return ""
    norm = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", norm.lower()).strip()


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


def run_async_safe(coro) -> Any:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        new_loop = asyncio.new_event_loop()
        try:
            return new_loop.run_until_complete(coro)
        finally:
            new_loop.close()
    return asyncio.run(coro)


def retry_call(
    fn,
    *,
    retries: int = 4,
    base_delay: float = 2.0,
    max_delay: float = 35.0,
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
            jitter = random.uniform(0.1, 0.9)
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)) + jitter)
            log.warning(
                f"Reintento {attempt}/{retries} en '{label}' tras error: {redact_secrets(str(exc))} "
                f"(esperando {delay:.1f}s)"
            )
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
    gemini_models: List[str] = field(
        default_factory=lambda: ["gemini-3.5-pro", "gemini-3.5-flash", "gemini-3.5-flash-lite"]
    )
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
    retry_videos: bool = False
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
        parser = argparse.ArgumentParser(description="TecnoCore Course Generator v6.0 (2D Studio)")
        parser.add_argument("pos_curso_id", nargs="?", default=None, help="ID del curso en Supabase")
        parser.add_argument("pos_curso_json", nargs="?", default=None, help="JSON del curso o ruta a archivo")
        parser.add_argument("--curso-id", dest="flag_curso_id", default=None)
        parser.add_argument("--curso-json", dest="flag_curso_json", default=None)
        parser.add_argument("--dry-run", action="store_true", help="Ejecuta validación sin llamadas externas")
        parser.add_argument("--skip-video", action="store_true", help="Omite renderizado de vídeo")
        parser.add_argument("--skip-youtube", action="store_true", help="Omite subida a YouTube")
        parser.add_argument("--force", action="store_true", help="Regenera lecciones aunque ya estén completadas")
        parser.add_argument("--retry-videos", action="store_true", help="Solo genera/sube vídeos en lecciones sin vídeo")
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
            or os.getenv("CURSO_JSON_PATH", "").strip()
            or os.getenv("CURSO_JSON", "").strip()
        )

        supabase_url = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL") or "").strip().rstrip("/")
        supabase_key = (
            os.getenv("SUPABASE_SERVICE_ROLE_KEY")
            or os.getenv("SUPABASE_SERVICE_KEY")
            or os.getenv("SUPABASE_KEY")
            or os.getenv("SUPABASE_ANON_KEY")
            or ""
        ).strip()
        gemini_api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()

        yt_cid = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
        yt_csec = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
        yt_ref = os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip()
        yt_tjson = os.getenv("YOUTUBE_TOKEN_JSON", "").strip()

        for sec in (supabase_key, gemini_api_key, yt_csec, yt_ref, yt_tjson):
            register_secret(sec)

        _RUNTIME_STATE["curso_id"] = str(curso_id or "")
        _RUNTIME_STATE["supabase_url"] = supabase_url
        _RUNTIME_STATE["supabase_key"] = supabase_key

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

        env_models = os.getenv("GEMINI_MODELS", "").strip()
        if env_models:
            models = [
                re.sub(r"^models/", "", m.strip())
                for m in env_models.split(",")
                if m.strip() and "2." not in m
            ]
        else:
            models = []

        if not models:
            models = ["gemini-3.5-pro", "gemini-3.5-flash", "gemini-3.5-flash-lite"]

        env_skip_video = os.getenv("SKIP_VIDEO", "").strip().lower() in ("1", "true", "yes")
        env_skip_yt = os.getenv("SKIP_YOUTUBE", "").strip().lower() in ("1", "true", "yes")
        env_force = os.getenv("FORCE_REGENERATE", "").strip().lower() in ("1", "true", "yes")
        env_retry_vid = os.getenv("RETRY_VIDEOS", "").strip().lower() in ("1", "true", "yes")

        return cls(
            curso_id=str(curso_id or "dry_run_course"),
            curso_data=curso_data,
            supabase_url=supabase_url,
            supabase_key=supabase_key,
            gemini_api_key=gemini_api_key,
            gemini_models=models,
            youtube_client_id=yt_cid,
            youtube_client_secret=yt_csec,
            youtube_refresh_token=yt_ref,
            youtube_token_json=yt_tjson,
            bucket_apuntes=(
                os.getenv("SUPABASE_BUCKET_APUNTES")
                or os.getenv("BUCKET_APUNTES")
                or "apuntes"
            ).strip() or "apuntes",
            bucket_boletines=(
                os.getenv("SUPABASE_BUCKET_BOLETINES")
                or os.getenv("BUCKET_BOLETINES")
                or "boletines"
            ).strip() or "boletines",
            voice_name=os.getenv("TTS_VOICE", "es-ES-AlvaroNeural").strip() or "es-ES-AlvaroNeural",
            dry_run=args.dry_run,
            skip_video=args.skip_video or env_skip_video,
            skip_youtube=args.skip_youtube or env_skip_yt,
            force_regenerate=args.force or env_force,
            retry_videos=args.retry_videos or env_retry_vid,
            only_lesson=args.only_lesson,
        )

    def preflight_check(self) -> None:
        try:
            import playwright  # noqa: F401
        except ImportError as exc:
            raise EnvironmentError(
                "Playwright no está instalado. Ejecuta: pip install playwright && playwright install chromium"
            ) from exc

        if not self.skip_video:
            for binary in ("ffmpeg", "ffprobe"):
                if shutil.which(binary) is None:
                    raise EnvironmentError(
                        f"El binario '{binary}' no está instalado en el sistema (requerido para renderizar vídeo)."
                    )

        if self.has_youtube:
            try:
                import googleapiclient  # noqa: F401
                import google.auth  # noqa: F401
            except ImportError as exc:
                raise EnvironmentError(
                    "Faltan dependencias de YouTube API. Ejecuta: pip install google-api-python-client google-auth"
                ) from exc

        log.info(
            f"Preflight OK · Modelos Gemini: {self.gemini_models} | "
            f"Vídeo 2D: {'OFF' if self.skip_video else 'ON'} | "
            f"YouTube: {'ON' if self.has_youtube else 'OFF'}"
        )


# ==============================================================================
# 2B. GESTOR COMPARTIDO DE CHROMIUM (2D ULTRARRÁPIDO SIN WEBGL/SWIFTSHADER)
# ==============================================================================

class BrowserManager:
    def __init__(self):
        self._pw = None
        self._browser = None

    def _ensure_browser(self):
        if self._browser is not None and self._browser.is_connected():
            return self._browser
        self.close()
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-extensions",
                "--font-render-hinting=none",
            ]
        )
        return self._browser

    def new_page(self, viewport: Optional[Dict[str, int]] = None):
        browser = self._ensure_browser()
        context = browser.new_context(viewport=viewport or {"width": 1280, "height": 800})
        page = context.new_page()
        return context, page

    def close(self) -> None:
        try:
            if self._browser:
                self._browser.close()
        except Exception:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        self._browser = None
        self._pw = None

    def __enter__(self) -> "BrowserManager":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


# ==============================================================================
# 3. SUPABASE SHIELD + RESOLUCIÓN DE PROFESORES REALES + AUTO-CURACIÓN SQL
# ==============================================================================

class SupabaseShield:
    """
    Cliente REST/Storage de Supabase blindado contra cambios de esquema,
    conflictos únicos (23505 en uq_lecciones_curso_posicion), errores de tipos
    (como pasar "profe-carlos" a una columna `integer`), violaciones NOT NULL
    (23502) y restricciones CHECK (23514).
    """

    PROFESOR_FK_COLS = {
        "profesor_id",
        "docente_id",
        "instructor_id",
        "autor_id",
        "creador_id",
        "teacher_id",
    }

    INT_COLS = {
        "numero",
        "orden",
        "numero_leccion",
        "bloque_numero",
        "orden_leccion",
        "progreso",
        "porcentaje",
        "total_lecciones",
    }

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.base_rest = f"{cfg.supabase_url}/rest/v1"
        self.base_storage = f"{cfg.supabase_url}/storage/v1"
        self.session = requests.Session()
        self.session.headers.update({
            "apikey": cfg.supabase_key,
            "Authorization": f"Bearer {cfg.supabase_key}",
        })
        self._table_schema_cache: Dict[str, Optional[Dict[str, Dict[str, Any]]]] = {}
        self._profesores_cache: Optional[List[Dict[str, Any]]] = None

    def _discover_schema(self, table: str) -> Optional[Dict[str, Dict[str, Any]]]:
        if table in self._table_schema_cache:
            return self._table_schema_cache[table]
        try:
            resp = self.session.get(f"{self.base_rest}/", timeout=15)
            if resp.ok:
                spec = resp.json()
                defs = spec.get("definitions", {})
                if table in defs and "properties" in defs[table]:
                    props = defs[table]["properties"]
                    self._table_schema_cache[table] = props
                    return props
        except Exception as exc:
            log.debug(f"No se pudo introspeccionar esquema OpenAPI para '{table}': {exc}")
        self._table_schema_cache[table] = None
        return None

    def fetch_profesores(self) -> List[Dict[str, Any]]:
        if self._profesores_cache is not None:
            return self._profesores_cache

        for table_candidate in ("profesores", "docentes", "instructores"):
            try:
                rows = self.select(table_candidate, {"order": "id.asc"})
                if isinstance(rows, list) and rows:
                    self._profesores_cache = rows
                    nombres = [
                        f"#{r.get('id')} {r.get('nombre') or r.get('name') or 'Profesor'}"
                        for r in rows
                    ]
                    log.info(f"👨‍🏫 Profesores reales cargados de '{table_candidate}': {', '.join(nombres)}")
                    return rows
            except Exception as exc:
                log.debug(f"Tabla '{table_candidate}' no disponible o vacía: {exc}")

        self._profesores_cache = []
        log.warning("⚠️ No se encontraron filas en 'public.profesores'. Se continuará sin asignar profesor_id.")
        return []

    def resolve_profesor(self, hint: Any = None) -> Optional[Dict[str, Any]]:
        profesores = self.fetch_profesores()
        if not profesores:
            return None

        if isinstance(hint, int) and not isinstance(hint, bool):
            for p in profesores:
                if p.get("id") == hint:
                    return p
        elif isinstance(hint, str) and hint.strip().isdigit():
            target_id = int(hint.strip())
            for p in profesores:
                if p.get("id") == target_id:
                    return p

        if isinstance(hint, str) and hint.strip():
            raw_norm = normalize_plain(hint)
            cleaned_hint = re.sub(
                r"^(profe|profesor|profesora|prof|docente|instructor)\s+",
                "",
                raw_norm,
            ).strip()

            for p in profesores:
                candidates = [
                    p.get("slug"),
                    p.get("codigo"),
                    p.get("identificador"),
                    p.get("nombre"),
                    p.get("name"),
                    p.get("nombre_completo"),
                    p.get("email"),
                ]
                for c in candidates:
                    c_norm = normalize_plain(c)
                    if not c_norm:
                        continue
                    if raw_norm == c_norm or (cleaned_hint and cleaned_hint == c_norm):
                        return p

            if cleaned_hint:
                for p in profesores:
                    full_text = normalize_plain(
                        f"{p.get('slug', '')} {p.get('nombre', '')} {p.get('name', '')} {p.get('nombre_completo', '')}"
                    )
                    if cleaned_hint in full_text.split() or cleaned_hint in full_text:
                        return p

        return profesores[0]

    def _sanitize_payload(self, table: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        schema = self._discover_schema(table)
        sanitized: Dict[str, Any] = {}

        for key, val in payload.items():
            if schema is not None and key not in schema:
                continue

            col_meta = (schema or {}).get(key, {})
            col_type = str(col_meta.get("type", "")).lower()
            is_int_col = (
                col_type == "integer"
                or key in self.PROFESOR_FK_COLS
                or key in self.INT_COLS
            )

            if is_int_col and val is not None:
                if isinstance(val, bool):
                    sanitized[key] = int(val)
                elif isinstance(val, int):
                    sanitized[key] = val
                elif isinstance(val, float):
                    sanitized[key] = int(val)
                elif isinstance(val, str):
                    s = val.strip()
                    if re.fullmatch(r"-?\d+", s):
                        sanitized[key] = int(s)
                    elif key in self.PROFESOR_FK_COLS:
                        profe = self.resolve_profesor(s)
                        if profe and isinstance(profe.get("id"), int):
                            log.info(
                                f"🔗 Resuelto '{key}': '{s}' -> ID real {profe['id']} "
                                f"({profe.get('nombre') or profe.get('name')})"
                            )
                            sanitized[key] = profe["id"]
                        else:
                            log.warning(
                                f"⚠️ No se pudo convertir '{key}={s}' a entero; se omite para evitar fallo SQL."
                            )
                    else:
                        log.warning(
                            f"⚠️ Valor no entero '{s}' descartado para columna entera '{table}.{key}'."
                        )
            else:
                sanitized[key] = val

        return sanitized

    def select(self, table: str, filters: Dict[str, str], select_cols: str = "*") -> List[Dict[str, Any]]:
        params = {"select": select_cols}
        params.update(filters)
        resp = self.session.get(f"{self.base_rest}/{table}", params=params, timeout=20)
        if not resp.ok:
            raise RuntimeError(f"Supabase SELECT {table} falló ({resp.status_code}): {resp.text[:300]}")
        return resp.json()

    @staticmethod
    def _handle_bad_integer_syntax(data: Dict[str, Any], error_text: str) -> bool:
        m = re.search(r'invalid input syntax for type integer:\s*"([^"]+)"', error_text)
        if not m:
            return False
        bad_val = m.group(1)
        removed = False
        for k in list(data.keys()):
            if str(data[k]) == bad_val:
                log.warning(f"🛡️ Eliminando campo '{k}={bad_val}' tras error de tipo integer en Postgres.")
                data.pop(k, None)
                removed = True
        return removed

    def update_safe(self, table: str, filters: Dict[str, str], payload: Dict[str, Any]) -> bool:
        data = self._sanitize_payload(table, payload)
        if not data:
            return False
        headers = {"Content-Type": "application/json", "Prefer": "return=minimal"}
        for _ in range(15):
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
            if self._handle_bad_integer_syntax(data, resp.text):
                if not data:
                    return False
                continue
            raise RuntimeError(f"Supabase PATCH {table} falló ({resp.status_code}): {resp.text[:300]}")
        return False

    def find_existing_lesson(
        self,
        curso_id: str,
        numero_leccion: int,
        bloque_numero: Optional[int] = None,
        orden_leccion: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        if bloque_numero is not None and orden_leccion is not None:
            try:
                rows = self.select(
                    "lecciones",
                    {
                        "curso_id": f"eq.{curso_id}",
                        "bloque_numero": f"eq.{bloque_numero}",
                        "orden_leccion": f"eq.{orden_leccion}",
                    },
                )
                if rows:
                    return rows[0]
            except Exception:
                pass

        for num_col in ("orden_leccion", "numero", "orden", "numero_leccion", "indice"):
            val_to_check = orden_leccion if (num_col == "orden_leccion" and orden_leccion is not None) else numero_leccion
            try:
                rows = self.select("lecciones", {"curso_id": f"eq.{curso_id}", num_col: f"eq.{val_to_check}"})
                if rows:
                    return rows[0]
            except Exception:
                continue
        return None

    def upsert_lesson_safe(
        self,
        curso_id: str,
        numero_leccion: int,
        payload: Dict[str, Any],
        *,
        bloque_numero: Optional[int] = None,
        orden_leccion: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        b_num = bloque_numero if bloque_numero is not None else payload.get("bloque_numero")
        o_lec = orden_leccion if orden_leccion is not None else payload.get("orden_leccion")

        existing = self.find_existing_lesson(
            curso_id, numero_leccion, bloque_numero=b_num, orden_leccion=o_lec
        )
        data = self._sanitize_payload("lecciones", payload)
        schema = self._discover_schema("lecciones") or {}
        headers = {"Content-Type": "application/json", "Prefer": "return=representation"}

        def _apply_not_null_fallbacks(row: Dict[str, Any], err_text: str, attempt_idx: int) -> bool:
            col_match = re.search(r'null value in column "([^"]+)"', err_text)
            target_col = col_match.group(1) if col_match else None

            defaults: Dict[str, Any] = {
                "slug": f"leccion-{numero_leccion}",
                "resumen": row.get("titulo") or f"Lección {numero_leccion}",
                "descripcion": row.get("resumen") or row.get("titulo") or f"Lección {numero_leccion}",
                "objetivo": row.get("titulo") or f"Comprender los conceptos clave de la lección {numero_leccion}",
                "contenido": row.get("resumen") or row.get("titulo") or "",
                "contenido_markdown": row.get("resumen") or row.get("titulo") or "",
                "duracion_minutos": 10,
                "orden": numero_leccion,
                "orden_leccion": o_lec or numero_leccion,
                "bloque_numero": b_num or 1,
                "bloque": "Bloque 1",
                "tipo": "leccion",
                "estado": "publicado",
            }

            if target_col:
                current_val = row.get(target_col)
                if current_val is None or (isinstance(current_val, str) and not current_val.strip()):
                    if target_col in defaults:
                        row[target_col] = defaults[target_col]
                        log.warning(f"⚠️ Columna NOT NULL '{target_col}' venía vacía; aplicando valor por defecto y reintentando...")
                        return True
                    if attempt_idx < 3:
                        row[target_col] = ""
                        log.warning(f"⚠️ Columna NOT NULL '{target_col}' venía vacía; rellenando '' y reintentando...")
                        return True
                return False

            changed = False
            for k, fallback_val in defaults.items():
                if k in row and (row[k] is None or (isinstance(row[k], str) and not row[k].strip())):
                    row[k] = fallback_val
                    changed = True
            return changed

        estado_candidates = ["publicado", "disponible", "activo", "listo", "borrador", "pendiente"]
        estado_tried = {str(data.get("estado") or "").lower()}

        def _apply_check_constraint_fallback(row: Dict[str, Any], err_text: str) -> bool:
            if "estado" in err_text.lower() and "estado" in row:
                for cand in estado_candidates:
                    if cand not in estado_tried:
                        estado_tried.add(cand)
                        row["estado"] = cand
                        log.warning(f"⚠️ Restricción CHECK en 'estado'; probando valor válido '{cand}'...")
                        return True
                log.warning("⚠️ Ningún alias de 'estado' coincidió con el CHECK; omitiendo 'estado' para usar DEFAULT de Supabase.")
                row.pop("estado", None)
                return True
            chk_match = re.search(r'check constraint "lecciones_([a-zA-Z0-9_]+)_check"', err_text)
            if chk_match:
                col_name = chk_match.group(1)
                if col_name in row:
                    log.warning(f"⚠️ Restricción CHECK en '{col_name}'; omitiendo campo para usar DEFAULT de Supabase.")
                    row.pop(col_name, None)
                    return True
            return False

        def _patch_existing_row(target_filters: Dict[str, str], fallback_row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            patch_data = dict(data)
            for imm_col in ("id", "curso_id", "bloque_numero", "orden_leccion"):
                patch_data.pop(imm_col, None)
            if not patch_data:
                return fallback_row
            for attempt in range(20):
                resp = self.session.patch(
                    f"{self.base_rest}/lecciones",
                    params=target_filters,
                    headers=headers,
                    data=json.dumps(patch_data, ensure_ascii=False),
                    timeout=20,
                )
                if resp.ok:
                    res = resp.json()
                    return res[0] if res else fallback_row
                match = re.search(r"Could not find the '([^']+)' column", resp.text)
                if match:
                    patch_data.pop(match.group(1), None)
                    continue
                if self._handle_bad_integer_syntax(patch_data, resp.text):
                    continue
                if '"23502"' in resp.text and _apply_not_null_fallbacks(patch_data, resp.text, attempt):
                    continue
                if '"23514"' in resp.text and _apply_check_constraint_fallback(patch_data, resp.text):
                    continue
                raise RuntimeError(f"Error actualizando lección {numero_leccion}: {resp.text}")
            return fallback_row

        if existing:
            if existing.get("id") is not None:
                return _patch_existing_row({"id": f"eq.{existing['id']}"}, existing)
            if b_num is not None and o_lec is not None:
                return _patch_existing_row(
                    {
                        "curso_id": f"eq.{curso_id}",
                        "bloque_numero": f"eq.{b_num}",
                        "orden_leccion": f"eq.{o_lec}",
                    },
                    existing,
                )

        use_merge_conflict = (
            "curso_id" in schema
            and "bloque_numero" in schema
            and "orden_leccion" in schema
            and "bloque_numero" in data
            and "orden_leccion" in data
        )

        for attempt in range(20):
            post_params = (
                {"on_conflict": "curso_id,bloque_numero,orden_leccion"}
                if use_merge_conflict
                else None
            )
            post_headers = dict(headers)
            if use_merge_conflict:
                post_headers["Prefer"] = "resolution=merge-duplicates,return=representation"

            resp = self.session.post(
                f"{self.base_rest}/lecciones",
                params=post_params,
                headers=post_headers,
                data=json.dumps(data, ensure_ascii=False),
                timeout=20,
            )
            if resp.ok:
                res = resp.json()
                return res[0] if res else data

            if resp.status_code == 409 or '"23505"' in resp.text:
                log.info(
                    f"🔄 Fila ya existente para lección {numero_leccion} (bloque={b_num}, orden={o_lec}); "
                    f"actualizando registro existente..."
                )
                retry_existing = self.find_existing_lesson(
                    curso_id, numero_leccion, bloque_numero=b_num, orden_leccion=o_lec
                )
                if retry_existing and retry_existing.get("id") is not None:
                    return _patch_existing_row({"id": f"eq.{retry_existing['id']}"}, retry_existing)
                if b_num is not None and o_lec is not None:
                    return _patch_existing_row(
                        {
                            "curso_id": f"eq.{curso_id}",
                            "bloque_numero": f"eq.{b_num}",
                            "orden_leccion": f"eq.{o_lec}",
                        },
                        data,
                    )

            if use_merge_conflict and ("42P10" in resp.text or "ON CONFLICT" in resp.text):
                use_merge_conflict = False
                continue

            match = re.search(r"Could not find the '([^']+)' column", resp.text)
            if match:
                data.pop(match.group(1), None)
                continue
            if self._handle_bad_integer_syntax(data, resp.text):
                continue
            if '"23502"' in resp.text and _apply_not_null_fallbacks(data, resp.text, attempt):
                continue
            if '"23514"' in resp.text and _apply_check_constraint_fallback(data, resp.text):
                continue
            raise RuntimeError(f"Error insertando lección {numero_leccion}: {resp.text}")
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
        _RUNTIME_STATE["last_progress"] = pct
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
# 4. MOTOR PEDAGÓGICO CERCANO CON GEMINI (AMIGO CERCANO + DIRECTOR DE PIZARRA 2D)
# ==============================================================================

class GeminiArchitect:
    """
    Orquestador de generación curricular de TecnoCore Academia con tono súper
    natural, cercano, amigable y de tú a tú, y dirección visual 2D explicativa
    sincronizada con la mascota de TecnoCore en cada escena.
    """

    FRIENDLY_SYSTEM_PROMPT = """
Eres el profesor y director creativo de TecnoCore Academia. Tu forma de comunicar es SÚPER NATURAL, SÚPER CERCANA, AMIGABLE Y DE TÚ A TÚ, como un amigo cercano que domina la informática y se sienta contigo a tomar un café para explicártelo todo claro, sin rodeos y con buen rollo.

REGLAS DE ESTILO Y CERCANÍA (OBLIGATORIAS EN TODO EL TEXTO):
1. HABLA DE TÚ A TÚ COMO UN COLEGA CERCANO: Usa un español natural, cálido, directo y conversacional ("Fíjate en esto...", "Ojo aquí, que este fallo le pasa a todo el mundo al principio...", "Tranquilo, que parece un lío pero en cuanto veas este esquema lo vas a pillar volando", "Vamos al lío"). Prohibido sonar robótico, académico distante o corporativo.
2. PROFESORES REALES DE LA BASE DE DATOS: Usa EXCLUSIVAMENTE el nombre y perfil del profesor real de TecnoCore que se te pasa en el contexto. PROHIBIDO inventar nombres de profesores ficticios ni usar identificadores tipo slug ("profe-carlos").
3. CERO PAJA, MÁXIMA CLARIDAD: Nada de introducciones vacías tipo "En la era digital actual...". Ve directo al grano, baja los conceptos complejos a tierra con analogías de la vida real y explica el "por qué" de cada cosa.
4. RIGOR TÉCNICO REAL EXPLICADO FÁCIL: Aunque el tono sea súper cercano y amigable, el contenido técnico debe ser de primer nivel: explica qué pasa por dentro (hardware, memoria, sistema de archivos, red, procesos, consultas, errores típicos) y pon comandos/código 100% reales.
5. IDIOMA Y FORMATO: Español natural y cercano. Devuelve EXCLUSIVAMENTE JSON válido que cumpla el esquema pedido, sin texto fuera del JSON.
""".strip()

    DEFAULT_MODELS = [
        "gemini-3.5-pro",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-flash-latest",
    ]

    def __init__(self, api_key: str, models: Optional[List[str]] = None):
        self.api_key = api_key
        self.session = requests.Session()
        base_models = [
            re.sub(r"^models/", "", m.strip())
            for m in (models or self.DEFAULT_MODELS)
            if m and "2." not in m
        ]
        discovered = self._discover_active_models()
        merged: List[str] = []
        for m in (discovered + base_models + self.DEFAULT_MODELS):
            clean = re.sub(r"^models/", "", m.strip())
            if clean and "2." not in clean and clean not in merged:
                merged.append(clean)
        self.models = merged
        log.info(f"🤖 Modelos Gemini activos verificados: {self.models}")

    def _discover_active_models(self) -> List[str]:
        try:
            resp = self.session.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                params={"key": self.api_key},
                timeout=12,
            )
            if not resp.ok:
                return []
            excluidos = ("omni", "live", "image", "audio", "tts", "embedding", "vision", "2.", "1.")
            activos: List[str] = []
            for m in resp.json().get("models", []):
                methods = m.get("supportedGenerationMethods") or []
                raw_name = str(m.get("name") or "")
                clean = re.sub(r"^models/", "", raw_name).strip()
                low = clean.lower()
                if (
                    "generateContent" in methods
                    and "gemini" in low
                    and not any(ex in low for ex in excluidos)
                ):
                    activos.append(clean)

            prioridad = [
                "gemini-3.5-pro",
                "gemini-3.5-flash",
                "gemini-3.5-flash-lite",
                "gemini-pro-latest",
                "gemini-flash-latest",
                "gemini-flash-lite-latest",
            ]
            activos.sort(
                key=lambda x: (
                    prioridad.index(x) if x in prioridad else 99,
                    0 if "3.5" in x else 1,
                    x,
                )
            )
            return activos
        except Exception as exc:
            log.debug(f"No se pudo listar modelos dinámicos de Gemini: {exc}")
            return []

    @staticmethod
    def format_profesor_context(
        profesor_titular: Optional[Dict[str, Any]],
        todos_profesores: List[Dict[str, Any]],
    ) -> str:
        if not todos_profesores and not profesor_titular:
            return "Profesor asignado: Equipo Docente de TecnoCore Academia (habla en primera persona cercana)."

        lines: List[str] = []
        if profesor_titular:
            p_id = profesor_titular.get("id")
            p_nom = profesor_titular.get("nombre") or profesor_titular.get("name") or "Profe TecnoCore"
            p_esp = profesor_titular.get("especialidad") or profesor_titular.get("rol") or ""
            p_bio = profesor_titular.get("bio") or profesor_titular.get("descripcion") or ""
            lines.append(
                f"- PROFESOR TITULAR REAL DE ESTE CURSO (de la base de datos): "
                f"ID={p_id} | Nombre='{p_nom}' | Especialidad='{p_esp}' | Bio='{p_bio}'"
            )

        if todos_profesores:
            equipo = []
            for p in todos_profesores:
                nom = p.get("nombre") or p.get("name") or f"Profe #{p.get('id')}"
                esp = p.get("especialidad") or ""
                equipo.append(f"{nom} (ID {p.get('id')}{f' - {esp}' if esp else ''})")
            lines.append(f"- CLAUSTRO REAL EN LA BASE DE DATOS: {', '.join(equipo)}")

        lines.append(
            "- IMPORTANTE: Preséntate con el nombre real del profesor titular de forma natural y cercana. "
            "NUNCA inventes otro profesor ni pongas strings tipo 'profe-carlos' en ningún campo."
        )
        return "\n".join(lines)

    @staticmethod
    def _close_truncated_json(text: str) -> str:
        in_str = False
        escape = False
        stack: List[str] = []

        for ch in text:
            if escape:
                escape = False
                continue
            if ch == "\\" and in_str:
                escape = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if not in_str:
                if ch == "{":
                    stack.append("}")
                elif ch == "[":
                    stack.append("]")
                elif ch in ("}", "]") and stack and stack[-1] == ch:
                    stack.pop()

        repaired = text.rstrip()
        if in_str:
            repaired += '"'
        repaired = re.sub(r",\s*$", "", repaired)
        while stack:
            repaired += stack.pop()
        return repaired

    @classmethod
    def _extract_and_repair_json(cls, raw_text: str) -> Dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)

        start = cleaned.find("{")
        if start != -1:
            cleaned = cleaned[start:]

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            repaired = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", cleaned)
            repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
            try:
                return json.loads(repaired)
            except json.JSONDecodeError:
                closed = cls._close_truncated_json(repaired)
                closed = re.sub(r",\s*([}\]])", r"\1", closed)
                return json.loads(closed)

    def generate_json(
        self,
        user_prompt: str,
        *,
        temperature: float = 0.55,
        max_output_tokens: int = 16384,
        prefer_pro: bool = True,
    ) -> Dict[str, Any]:
        if not hasattr(self, "_model_cooldowns"):
            self._model_cooldowns: Dict[str, float] = {}

        now = time.time()
        if prefer_pro:
            ordered = list(self.models)
        else:
            flash_first = [m for m in self.models if "flash" in m.lower()]
            rest = [m for m in self.models if "flash" not in m.lower()]
            ordered = flash_first + rest

        healthy = [m for m in ordered if self._model_cooldowns.get(m, 0) <= now]
        cooling = [m for m in ordered if self._model_cooldowns.get(m, 0) > now]
        models = healthy + cooling

        last_error = None

        for model in models:
            clean_model = re.sub(r"^models/", "", model.strip())
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{clean_model}:generateContent"
            payload = {
                "systemInstruction": {
                    "parts": [{"text": self.FRIENDLY_SYSTEM_PROMPT}]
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

            for attempt in range(1, 3):
                try:
                    resp = self.session.post(
                        url,
                        params={"key": self.api_key},
                        json=payload,
                        timeout=150,
                    )
                    if resp.status_code in (400, 403, 404):
                        last_error = RuntimeError(f"Modelo {clean_model} no disponible (HTTP {resp.status_code}): {resp.text[:180]}")
                        self._model_cooldowns[model] = time.time() + 3600
                        log.warning(f"Salto inmediato en {clean_model} por HTTP {resp.status_code}.")
                        break

                    if resp.status_code in (429, 503):
                        self._model_cooldowns[model] = time.time() + 180
                        wait_s = (3.5 * attempt) + random.uniform(0.4, 1.2)
                        log.warning(f"Saturación HTTP {resp.status_code} en {clean_model} (intento {attempt}/2). Esperando {wait_s:.1f}s...")
                        time.sleep(wait_s)
                        continue

                    if not resp.ok:
                        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:250]}")

                    data = resp.json()
                    candidates = data.get("candidates") or []
                    if not candidates:
                        raise RuntimeError(f"Respuesta sin candidatos desde {clean_model}: {data}")
                    parts = candidates[0].get("content", {}).get("parts", [])
                    text = "".join(p.get("text", "") for p in parts)
                    if not text.strip():
                        raise RuntimeError(f"Respuesta vacía desde {clean_model}")

                    parsed = self._extract_and_repair_json(text)
                    if not isinstance(parsed, dict):
                        raise RuntimeError("El JSON generado no es un objeto raíz válido.")
                    self._model_cooldowns.pop(model, None)
                    return parsed

                except Exception as exc:
                    last_error = exc
                    log.warning(f"Fallo en {clean_model} (intento {attempt}/2): {redact_secrets(str(exc))}")
                    time.sleep(1.2 * attempt)

            log.warning(f"Escalando al siguiente modelo tras finalizar intentos en {clean_model}...")

        raise RuntimeError(f"Todos los modelos Gemini fallaron: {last_error}")

    def generar_mapa_tesoro_data(
        self,
        curso: Dict[str, Any],
        lecciones: List[Dict[str, Any]],
        profe_ctx: str,
    ) -> Dict[str, Any]:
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
Crea la **HOJA DE RUTA Y BIENVENIDA DEL CURSO** para TecnoCore Academia con un tono SÚPER CERCANO, AMIGABLE Y DE TÚ A TÚ (como un amigo cercano que te da la bienvenida y te explica paso a paso todo lo que vais a lograr juntos).

PROFESORES REALES EN LA BASE DE DATOS:
{profe_ctx}

DATOS DEL CURSO:
- Título: {curso.get('titulo')}
- Enfoque: {curso.get('descripcion', 'Aprender desde cero hasta montarlo en producción real')}
- Nivel: {curso.get('nivel', 'De cero a dominarlo de verdad')}
- Categoría: {curso.get('categoria', 'Informática y Tecnología')}
- Temario completo ({len(lecciones_resumen)} lecciones):
{json.dumps(lecciones_resumen, ensure_ascii=False, indent=2)}

Devuelve un JSON con exactamente esta estructura (todo redactado de tú a tú, cercano y motivador):
{{
  "tagline_cercano": "Frase directa, motivadora y cercana de bienvenida (máx 14 palabras)",
  "propuesta_valor": "Párrafo cercano de 4-5 líneas hablándole directo al alumno ('Aquí vas a aprender...') sobre todo lo que va a saber montar y solucionar por su cuenta",
  "perfil_egreso_roles": ["Salida o perfil 1", "Salida o perfil 2", "Salida o perfil 3", "Salida o perfil 4"],
  "stack_herramientas": ["Herramienta 1", "Herramienta 2", "Herramienta 3", "Herramienta 4", "Herramienta 5", "Herramienta 6"],
  "filosofia_estudio": {{
    "lema": "Constancia diaria · Pasos pequeños · Claridad antes que relleno",
    "cadencia_recomendada": "Consejo realista y cercano en minutos al día (ej: 40 min leyendo tranquilo + 40 min trasteando en terminal)",
    "regla_oro": "Consejo de amigo para no agobiarse, practicar sin miedo a romper cosas y fijar lo aprendido"
  }},
  "hitos_desbloqueables": [
    {{
      "hito": "Nombre cercano del logro",
      "lecciones_rango": "Temas 1 - 4",
      "capacidad_real": "Qué vas a saber hacer tú solo al llegar aquí",
      "entregable_portfolio": "Proyecto práctico real que ya puedes enseñar"
    }}
  ],
  "svg_arquitectura_ruta": "<svg viewBox='0 0 900 220' xmlns='http://www.w3.org/2000/svg'>...diagrama SVG limpio con cajas oscuras (#0f172a), bordes cian (#38bdf8) y flechas mostrando la ruta del curso...</svg>",
  "rubrica_evaluacion": [
    {{"componente": "Retos Prácticos (10 por tema)", "peso": "40%", "criterio": "Que funcione limpio, lo entiendas y sepas por qué pasa cada cosa"}},
    {{"componente": "Repasos por Bloque", "peso": "30%", "criterio": "Saber detectar fallos y elegir la mejor solución"}},
    {{"componente": "Proyecto Final Completo", "peso": "30%", "criterio": "Tenerlo montado de principio a fin y funcionando de verdad"}}
  ]
}}
"""
        return self.generate_json(prompt, temperature=0.5, max_output_tokens=8192, prefer_pro=True)

    def generar_blueprint_y_guion_video(
        self,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        total_lecciones: int,
        profe_ctx: str,
    ) -> Dict[str, Any]:
        prompt = f"""
Genera la **GUÍA VISUAL, EL GUION DE VÍDEO (9-11 MINUTOS) Y LA PIZARRA 2D ANIMADA** para esta lección de TecnoCore Academia.

PROFESORES REALES EN LA BASE DE DATOS:
{profe_ctx}

CONTEXTO DE LA CLASE:
- Curso: {curso.get('titulo')}
- Bloque: {leccion['bloque']}
- Lección {leccion['numero']} de {total_lecciones}: {leccion['titulo']}
- Descripción: {leccion.get('descripcion', '')}

INSTRUCCIONES CLAVE PARA EL TONO Y EL GUION DE VOZ:
- Todo el texto y la narración deben sonar **100% naturales, cercanos, amigables y de tú a tú**, como un amigo cercano que te explica la clase en una pizarra digital con ganas y claridad.
- Crea exactamente **13 escenas** diseñadas para durar entre **9 y 11 minutos** en total (cada escena lleva una `narracion` natural y fluida de **95 a 125 palabras**).
- En la escena 1, saluda al alumno de tú a tú con cercanía usando el nombre real del profesor titular de la base de datos.

REGLAS DE PIZARRA 2D ANIMADA (`escena_2d` EN CADA ESCENA):
- En pantalla siempre sale nuestro **muñequito con la camiseta de TecnoCore** a la izquierda explicando y señalando una **pizarra visual 2D** a la derecha.
- Para cada escena, diseña un esquema 2D claro con **3 a 5 nodos** (`nodos`) y **conexiones animadas** (`conexiones`) que ilustren exactamente lo que cuenta la voz:
  - `tipo_esquema`: `"flujo_pasos" | "arquitectura" | "comparativa" | "terminal_live" | "anatomia"`
  - `gesto_mascota`: `"saludando" | "explicando" | "senalando" | "alerta" | "celebrando"`
  - Cada nodo lleva: `id` ("n1", "n2"...), `titulo` (máx 24 chars), `detalle` (máx 44 chars), `icono` (emoji limpio como "⚙️", "🧠", "💾", "🌐", "🛡️", "⚡", "📂", "💻", "🔑", "🚀"), `color` (`"#38bdf8"`, `"#34d399"`, `"#818cf8"`, `"#fbbf24"`, `"#f43f5e"`), `destacado` (true/false).
  - Cada conexión lleva: `desde` ("n1"), `hasta` ("n2"), `etiqueta` (máx 22 chars).
- Incluye también un `svg_diagrama` válido (viewBox='0 0 860 320', fondo `#0b1120`, acentos `#38bdf8`, `#818cf8`, `#34d399`, texto blanco claro) para los apuntes PDF.

Devuelve JSON con exactamente esta estructura:
{{
  "subtitulo_cercano": "Subtítulo claro y amigable del tema",
  "tldr_ejecutivo": "Resumen directo de 3 líneas de tú a tú con lo más importante que vas a aprender hoy",
  "modelo_mental": {{
    "analogia": "Analogía cotidiana súper fácil de visualizar",
    "mecanismo_real": "Explicación clara y cercana de cómo funciona realmente por dentro"
  }},
  "objetivos_aprendizaje": [
    "Lo que vas a dominar 1 (empieza directo: Montar, Entender, Solucionar...)",
    "Lo que vas a dominar 2",
    "Lo que vas a dominar 3",
    "Lo que vas a dominar 4"
  ],
  "svg_diagrama": "<svg viewBox='0 0 860 320' xmlns='http://www.w3.org/2000/svg'>...</svg>",
  "escenas_video": [
    {{
      "numero": 1,
      "titulo_slide": "Título corto de la escena (máx 7 palabras)",
      "subtitulo_slide": "Subtítulo claro",
      "bullets": ["Idea clave 1", "Idea clave 2", "Idea clave 3"],
      "codigo_o_terminal": "# Comando o código corto si aplica o vacío",
      "metrica_destacada": "Dato o truco clave",
      "escena_2d": {{
        "tipo_esquema": "flujo_pasos",
        "gesto_mascota": "saludando",
        "nodos": [
          {{
            "id": "n1",
            "titulo": "Punto de partida",
            "detalle": "Qué ocurre exactamente aquí",
            "icono": "🚀",
            "color": "#38bdf8",
            "destacado": true
          }},
          {{
            "id": "n2",
            "titulo": "Proceso interno",
            "detalle": "Cómo lo gestiona el sistema",
            "icono": "⚙️",
            "color": "#818cf8",
            "destacado": false
          }},
          {{
            "id": "n3",
            "titulo": "Resultado limpio",
            "detalle": "Lo que obtienes al final",
            "icono": "✅",
            "color": "#34d399",
            "destacado": true
          }}
        ],
        "conexiones": [
          {{"desde": "n1", "hasta": "n2", "etiqueta": "Entrada"}},
          {{"desde": "n2", "hasta": "n3", "etiqueta": "Salida"}}
        ]
      }},
      "narracion": "Locución natural de 95-125 palabras hablándole de tú a tú como un amigo cercano, sin markdown ni símbolos raros..."
    }}
  ],
  "seo_youtube": {{
    "titulo_youtube": "Título cercano y atractivo para YouTube (máx 90 chars)",
    "descripcion_corta": "Descripción amigable y clara para YouTube",
    "tags": ["tag1", "tag2", "tag3", "tag4", "tag5", "tag6", "tag7", "tag8"]
  }}
}}
"""
        return self.generate_json(prompt, temperature=0.55, max_output_tokens=16384, prefer_pro=True)

    def generar_teoria_profunda(
        self,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        blueprint: Dict[str, Any],
        profe_ctx: str,
    ) -> Dict[str, Any]:
        prompt = f"""
Redacta los **APUNTES COMPLETOS DE LA LECCIÓN (8 A 12 PÁGINAS)** para TecnoCore Academia con un lenguaje **súper natural, cercano, amigable y de tú a tú**, como si un amigo que sabe muchísimo te hubiera preparado unos apuntes impecables para que lo entiendas todo a la primera sin agobiarte.

PROFESORES REALES EN LA BASE DE DATOS:
{profe_ctx}

CONTEXTO:
- Curso: {curso.get('titulo')}
- Bloque: {leccion['bloque']}
- Lección {leccion['numero']}: {leccion['titulo']}
- Idea base: {json.dumps(blueprint.get('modelo_mental', {}), ensure_ascii=False)}

REQUISITOS DE CALIDAD Y CERCANÍA:
- Desarrolla **6 secciones completas y bien explicadas**, con párrafos claros, ejemplos reales comentados paso a paso, salida exacta de terminal, tablas comparativas fáciles de leer y consejos prácticos de amigo.
- Mantén toda la profundidad técnica real (qué ocurre por debajo, cómo evitar fallos reales, buenas prácticas), pero explicado siempre de tú a tú, con cercanía y cero pedantería.

Devuelve JSON con exactamente esta estructura:
{{
  "secciones": [
    {{
      "numero": 1,
      "titulo": "Título claro de la sección",
      "badge": "BASE | POR DENTRO | EN LA PRÁCTICA | ERRORES TÍPICOS | SEGURIDAD | NIVEL PRO",
      "parrafos": [
        "Párrafo explicativo cercano y detallado 1 (mínimo 65 palabras)...",
        "Párrafo explicativo cercano y detallado 2 (mínimo 65 palabras)...",
        "Párrafo explicativo cercano y detallado 3 (mínimo 65 palabras)..."
      ],
      "bloque_codigo": {{
        "lenguaje": "bash | python | sql | yaml | c | json",
        "archivo": "nombre_archivo_real.sh",
        "codigo": "# Código real, limpio y comentado de forma cercana...",
        "salida_esperada": "$ salida exacta al ejecutarlo..."
      }},
      "tabla_comparativa": {{
        "columnas": ["Opción / Enfoque", "Lo bueno", "Ojo con esto", "Cuándo usarlo"],
        "filas": [
          ["Opción A", "...", "...", "..."],
          ["Opción B", "...", "...", "..."]
        ]
      }},
      "callout": {{
        "tipo": "pro_tip | warning | war_story",
        "titulo": "Título cercano del consejo o aviso",
        "contenido": "Consejo práctico de tú a tú o anécdota real de lo que pasa cuando esto falla..."
      }}
    }}
  ],
  "cheatsheet_rapido": [
    {{"comando_o_patron": "Comando / Patrón", "proposito": "Para qué sirve explicado fácil", "ejemplo": "Ejemplo listo para usar"}}
  ],
  "preguntas_entrevista": [
    {{
      "pregunta": "Pregunta típica que te pueden hacer en una prueba o entrevista sobre este tema",
      "respuesta_ideal": "Cómo responderla con seguridad, claridad y naturalidad"
    }}
  ]
}}
"""
        return self.generate_json(prompt, temperature=0.45, max_output_tokens=16384, prefer_pro=True)

    def generar_boletin_laboratorio(
        self,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        profe_ctx: str,
    ) -> Dict[str, Any]:
        prompt = f"""
Diseña el **BOLETÍN DE PRÁCTICAS (10 RETOS PASO A PASO + SOLUCIONARIO EXPLICADO)** para esta lección de TecnoCore Academia, escrito con un tono **súper cercano, amigable, motivador y de tú a tú**.

PROFESORES REALES EN LA BASE DE DATOS:
{profe_ctx}

CONTEXTO:
- Curso: {curso.get('titulo')}
- Bloque: {leccion['bloque']}
- Lección {leccion['numero']}: {leccion['titulo']}
- Descripción: {leccion.get('descripcion', '')}

ESTRUCTURA DE LOS 10 RETOS:
- Retos 1, 2, 3 -> Nivel `1 · Para calentar motores`
- Retos 4, 5, 6 -> Nivel `2 · Casos reales del día a día`
- Retos 7, 8 -> Nivel `3 · Caza de fallos y mejora`
- Retos 9, 10 -> Nivel `4 · Reto completo para lucirte`

Cada reto debe tener:
- Una situación cotidiana y realista contada de tú a tú.
- Lo que tienes que conseguir explicado súper claro.
- Checklist de comprobación para que sepas que te ha salido bien.
- Una pista amigable por si te atascaste.
- La solución completa, limpia y explicada paso a paso como te la explicaría un colega.

Devuelve JSON con exactamente esta estructura:
{{
  "introduccion_lab": "Mensaje cercano de ánimo y consejos rápidos antes de ponerte a practicar",
  "ejercicios": [
    {{
      "numero": 1,
      "nivel": "1 · Para calentar motores",
      "tiempo_estimado": "10 min",
      "titulo": "Título cercano del reto",
      "escenario": "Situación práctica contada de tú a tú...",
      "enunciado": "Lo que tienes que montar o resolver...",
      "criterios_aceptacion": ["Comprobación 1", "Comprobación 2"],
      "pista": "Pista amigable para desbloquearte",
      "solucion_codigo": "# Código o comandos exactos de la solución...",
      "explicacion_solucion": "Explicación cercana paso a paso de por qué funciona así..."
    }}
  ]
}}
"""
        return self.generate_json(prompt, temperature=0.45, max_output_tokens=16384, prefer_pro=True)


# ==============================================================================
# 5. FÁBRICA EDITORIAL PDF (HTML5/CSS3/SVG -> PDF VÍA PLAYWRIGHT)
# ==============================================================================

class SiliconValleyPDFEngine:
    BASE_CSS = """
    @page {
      size: A4;
      margin: 18mm 16mm 18mm 16mm;
      @top-left {
        content: "TECNOCORE ACADEMIA · APRENDE PASO A PASO";
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        font-size: 7.5pt;
        font-weight: 700;
        color: #64748b;
        letter-spacing: 0.06em;
      }

      @top-right {
        content: "CONSTANCIA DIARIA · CLARIDAD ANTES QUE RELLENO";
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        font-size: 7pt;
        font-weight: 600;
        color: #0284c7;
        letter-spacing: 0.04em;
      }
      @bottom-left {
        content: "© TecnoCore Academia · Tu guía práctica";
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
    .pdf-fixed-logo {
      position: fixed;
      top: -11mm;
      right: 0mm;
      height: 9mm;
      width: auto;
      object-fit: contain;
      z-index: 999;
      pointer-events: none;
    }

    .pdf-cover-logo {
      height: 56px;
      width: auto;
      object-fit: contain;
      background: rgba(255, 255, 255, 0.96);
      padding: 6px 12px;
      border-radius: 10px;
    }

    .pdf-inline-logo {
      height: 22px;
      width: auto;
      object-fit: contain;
      background: rgba(255, 255, 255, 0.96);
      padding: 2px 7px;
      border-radius: 6px;
      vertical-align: middle;
    }
    @page :first {
      @top-left { content: none; }
      @top-right { content: none; }
    }

    * { box-sizing: border-box; }

    body {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      color: #0f172a;
      font-size: 10pt;
      line-height: 1.6;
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
      min-height: 235mm;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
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
      letter-spacing: 0.05em;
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
      letter-spacing: 0.06em;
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
      letter-spacing: 0.03em;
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
      text-align: left;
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

    .dots { display: inline-flex; gap: 5px; }
    .dot { width: 9px; height: 9px; border-radius: 50%; display: inline-block; }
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

    tr:nth-child(even) td { background: #f8fafc; }

    .callout {
      border-radius: 9px;
      padding: 12px 15px;
      margin: 14px 0;
      break-inside: avoid;
    }

    .callout-pro_tip { background: #ecfdf5; border-left: 4px solid #10b981; color: #064e3b; }
    .callout-warning { background: #fef2f2; border-left: 4px solid #ef4444; color: #7f1d1d; }
    .callout-war_story { background: #eef2ff; border-left: 4px solid #6366f1; color: #1e1b4b; }

    .callout-title {
      font-weight: 800;
      font-size: 9pt;
      margin-bottom: 4px;
      text-transform: uppercase;
      letter-spacing: 0.03em;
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

    .page-break { page-break-before: always; }
    """

    DEFAULT_SVG = """
    <svg viewBox="0 0 860 140" xmlns="http://www.w3.org/2000/svg">
      <rect width="860" height="140" rx="12" fill="#0f172a"/>
      <rect x="40" y="40" width="220" height="60" rx="8" fill="#1e293b" stroke="#38bdf8" stroke-width="2"/>
      <text x="150" y="75" fill="#f8fafc" font-family="sans-serif" font-size="14" font-weight="bold" text-anchor="middle">1. Idea Clave</text>
      <line x1="260" y1="70" x2="320" y2="70" stroke="#38bdf8" stroke-width="2"/>
      <rect x="320" y="40" width="220" height="60" rx="8" fill="#1e293b" stroke="#818cf8" stroke-width="2"/>
      <text x="430" y="75" fill="#f8fafc" font-family="sans-serif" font-size="14" font-weight="bold" text-anchor="middle">2. Cómo funciona</text>
      <line x1="540" y1="70" x2="600" y2="70" stroke="#818cf8" stroke-width="2"/>
      <rect x="600" y="40" width="220" height="60" rx="8" fill="#1e293b" stroke="#34d399" stroke-width="2"/>
      <text x="710" y="75" fill="#f8fafc" font-family="sans-serif" font-size="14" font-weight="bold" text-anchor="middle">3. A practicar</text>
    </svg>
    """

    @classmethod
    def sanitize_svg(cls, svg_raw: str) -> str:
        if not svg_raw or "<svg" not in svg_raw or "</svg>" not in svg_raw:
            return cls.DEFAULT_SVG
        cleaned = re.sub(r"<script[\s\S]*?</script>", "", svg_raw, flags=re.IGNORECASE)
        cleaned = re.sub(r"\son\w+\s*=\s*(['\"]).*?\1", "", cleaned, flags=re.IGNORECASE)
        start = cleaned.find("<svg")
        end = cleaned.rfind("</svg>")
        if start == -1 or end == -1 or end <= start:
            return cls.DEFAULT_SVG
        return cleaned[start : end + 6]

    @staticmethod
    def get_logo_data_uri() -> str:
        repo_root = Path(__file__).resolve().parent.parent
        candidates = [
            repo_root / "logo.png",
            repo_root / "public" / "logo.png",
            repo_root / "assets" / "logo.png",
            Path.cwd() / "logo.png",
            Path("/home/runner/work/web/web/logo.png"),
        ]
        for candidate in candidates:
            try:
                if candidate.is_file():
                    b64 = base64.b64encode(candidate.read_bytes()).decode("ascii")
                    return f"data:image/png;base64,{b64}"
            except Exception:
                continue
        return ""

    @classmethod
    def render_html_to_pdf(cls, html_content: str, output_pdf: Path, browser_mgr: BrowserManager) -> Path:
        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        context, page = browser_mgr.new_page()
        try:
            page.set_content(html_content, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(200)
            page.pdf(
                path=str(output_pdf),
                format="A4",
                print_background=True,
                prefer_css_page_size=True,
            )
        finally:
            context.close()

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
        browser_mgr: BrowserManager,
        profesor_nombre: str = "Equipo TecnoCore",
    ) -> Path:
        logo_uri = cls.get_logo_data_uri()
        fixed_logo_html = f'<img src="{logo_uri}" alt="TecnoCore" class="pdf-fixed-logo" />' if logo_uri else ""
        cover_logo_html = f'<img src="{logo_uri}" alt="TecnoCore" class="pdf-cover-logo" />' if logo_uri else ""
        inline_logo_html = f'<img src="{logo_uri}" alt="TecnoCore" class="pdf-inline-logo" />' if logo_uri else ""
        hitos_html = ""
        for h in mapa_data.get("hitos_desbloqueables", []):
            hitos_html += f"""
            <div class="card" style="margin-bottom: 10px;">
              <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
                <strong style="color:#0284c7; font-size:10.5pt;">{esc(h.get('hito'))}</strong>
                <span class="section-badge">{esc(h.get('lecciones_rango'))}</span>
              </div>
              <p style="margin-bottom:4px;"><strong>Lo que vas a dominar:</strong> {esc(h.get('capacidad_real'))}</p>
              <p style="margin:0; color:#334155;"><strong>Práctica real:</strong> {esc(h.get('entregable_portfolio'))}</p>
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

        filosofia = mapa_data.get("filosofia_estudio") or {}
        roles = ", ".join(esc(r) for r in mapa_data.get("perfil_egreso_roles", []))
        stack = " · ".join(esc(s) for s in mapa_data.get("stack_herramientas", []))
        svg_ruta = cls.sanitize_svg(mapa_data.get("svg_arquitectura_ruta", ""))
        tagline = mapa_data.get("tagline_cercano") or mapa_data.get("tagline_silicon_valley") or ""

        html_doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>{cls.BASE_CSS}</style>
</head>
<body>
{fixed_logo_html}
  <div class="hero-banner">
    <div class="brand-row">
      <span class="brand-pill">TECNOCORE ACADEMIA · TU HOJA DE RUTA</span>
      <span class="meta-pill">{len(lecciones)} TEMAS · PROFE: {esc(profesor_nombre)}</span>
      {cover_logo_html}
    </div>
    <h1 class="hero-title">{esc(curso.get('titulo', 'Curso TecnoCore'))}</h1>
    <p class="hero-subtitle">{esc(tagline)}</p>
  </div>
  <div class="page-break"></div>
  <div class="tldr-box">
    <div class="tldr-label">¡Bienvenido! Esto es lo que vamos a conseguir juntos</div>
    <p style="margin:0;">{esc(mapa_data.get('propuesta_valor', curso.get('descripcion', '')))}</p>
  </div>

  <div class="grid-2">
    <div class="card">
      <div class="card-title">Para qué te va a servir esto</div>
      <p style="margin:0;">{roles}</p>
    </div>
    <div class="card">
      <div class="card-title">Herramientas que vas a tocar</div>
      <p style="margin:0; font-family:'JetBrains Mono',monospace; font-size:8.5pt; color:#0369a1;">{stack}</p>
    </div>
  </div>

  <div class="svg-container">
    {svg_ruta}
    <div class="svg-caption">TU CAMINO PASO A PASO EN ESTE CURSO</div>
  </div>

  <div class="callout callout-pro_tip">
    <div class="callout-title">Consejo de amigo · {esc(filosofia.get('lema', 'Constancia diaria'))}</div>
    <p style="margin-bottom:4px;"><strong>Ritmo recomendado:</strong> {esc(filosofia.get('cadencia_recomendada', 'Un tema al día con calma, leyendo primero y practicando después'))}</p>
    <p style="margin:0;"><strong>La clave:</strong> {esc(filosofia.get('regla_oro', 'Prueba cada ejemplo en tu propio equipo sin miedo a romper nada.'))}</p>
  </div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Tus logros paso a paso</h2>
      <span class="section-badge">HOJA DE RUTA</span>
      {inline_logo_html}
    </div>
    {hitos_html}
  </div>

  <div class="page-break"></div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Todos los temas del curso</h2>
      <span class="section-badge">{len(lecciones)} TEMAS</span>
      {inline_logo_html}
    </div>
    <table>
      <thead>
        <tr>
          <th>Tema</th>
          <th>Bloque</th>
          <th>Qué vas a ver en cada clase</th>
        </tr>
      </thead>
      <tbody>{temario_rows}</tbody>
    </table>
  </div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Cómo vas a ponerlo a prueba</h2>
      <span class="section-badge">PRÁCTICA REAL</span>
      {inline_logo_html}
    </div>
    <table>
      <thead>
        <tr>
          <th>Bloque de práctica</th>
          <th>Peso</th>
          <th>Qué buscamos que domines</th>
        </tr>
      </thead>
      <tbody>{rubrica_rows}</tbody>
    </table>
  </div>
</body>
</html>"""
        return cls.render_html_to_pdf(html_doc, output_pdf, browser_mgr)

    @classmethod
    def build_teoria_pdf(
        cls,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        blueprint: Dict[str, Any],
        teoria: Dict[str, Any],
        output_pdf: Path,
        browser_mgr: BrowserManager,
        profesor_nombre: str = "Equipo TecnoCore",
    ) -> Path:
        logo_uri = cls.get_logo_data_uri()
        fixed_logo_html = f'<img src="{logo_uri}" alt="TecnoCore" class="pdf-fixed-logo" />' if logo_uri else ""
        cover_logo_html = f'<img src="{logo_uri}" alt="TecnoCore" class="pdf-cover-logo" />' if logo_uri else ""
        inline_logo_html = f'<img src="{logo_uri}" alt="TecnoCore" class="pdf-inline-logo" />' if logo_uri else ""
        objetivos_li = "".join(f"<li>{esc(o)}</li>" for o in blueprint.get("objetivos_aprendizaje", []))
        modelo = blueprint.get("modelo_mental") or {}
        svg_diag = cls.sanitize_svg(blueprint.get("svg_diagrama", ""))
        subtitulo = blueprint.get("subtitulo_cercano") or blueprint.get("subtitulo_ingenieria") or curso.get("titulo", "")

        secciones_html = ""
        for idx_s, sec in enumerate(teoria.get("secciones", []), 1):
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
                    if isinstance(row, list):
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
                  <div class="callout-title">{esc(co.get('titulo', 'Consejo práctico'))}</div>
                  <p style="margin:0;">{esc(co.get('contenido'))}</p>
                </div>
                """

            secciones_html += f"""
            <div class="section-block">
              <div class="section-header">
                <h2 class="section-title">{sec.get('numero', idx_s)}. {esc(sec.get('titulo'))}</h2>
                <span class="section-badge">{esc(sec.get('badge', 'CLAVE'))}</span>
                {inline_logo_html}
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
              <div class="card-title" style="color:#0284c7;">Pregunta típica #{idx}: {esc(q.get('pregunta'))}</div>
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
{fixed_logo_html}
  <div class="hero-banner">
    <div class="brand-row">
      <span class="brand-pill">TEMA {leccion['numero']:02d} · APUNTES CLAROS</span>
      <span class="meta-pill">{esc(leccion['bloque'])} · {esc(profesor_nombre)}</span>
      {cover_logo_html}
    </div>
    <h1 class="hero-title">{esc(leccion['titulo'])}</h1>
    <p class="hero-subtitle">{esc(subtitulo)}</p>
  </div>
<div class="page-break"></div>
  <div class="tldr-box">
    <div class="tldr-label">En resumen · Lo esencial de esta clase</div>
    <p style="margin:0;">{esc(blueprint.get('tldr_ejecutivo', ''))}</p>
  </div>

  <div class="grid-2">
    <div class="card">
      <div class="card-title">Para entenderlo a la primera</div>
      <p style="margin-bottom:6px;"><strong>Ejemplo cotidiano:</strong> {esc(modelo.get('analogia', ''))}</p>
      <p style="margin:0;"><strong>Cómo funciona por dentro:</strong> {esc(modelo.get('mecanismo_real', ''))}</p>
    </div>
    <div class="card">
      <div class="card-title">Qué vas a dominar hoy</div>
      <ul style="margin:0; padding-left:18px;">{objetivos_li}</ul>
    </div>
  </div>

  <div class="svg-container">
    {svg_diag}
    <div class="svg-caption">ESQUEMA VISUAL · TEMA {leccion['numero']:02d}</div>
  </div>

  {secciones_html}

  <div class="page-break"></div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Chuleta rápida para tener a mano</h2>
      <span class="section-badge">RESUMEN</span>
      {inline_logo_html}
    </div>
    <table>
      <thead>
        <tr>
          <th>Comando / Patrón</th>
          <th>Para qué sirve</th>
          <th>Ejemplo listo</th>
        </tr>
      </thead>
      <tbody>{cheat_rows}</tbody>
    </table>
  </div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Preguntas típicas que te pueden hacer</h2>
      <span class="section-badge">REPASO</span>
      {inline_logo_html}
    </div>
    {entrevista_html}
  </div>
</body>
</html>"""
        return cls.render_html_to_pdf(html_doc, output_pdf, browser_mgr)

    @classmethod
    def build_boletin_pdf(
        cls,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        boletin: Dict[str, Any],
        output_pdf: Path,
        browser_mgr: BrowserManager,
        profesor_nombre: str = "Equipo TecnoCore",
    ) -> Path:
        logo_uri = cls.get_logo_data_uri()
        fixed_logo_html = f'<img src="{logo_uri}" alt="TecnoCore" class="pdf-fixed-logo" />' if logo_uri else ""
        cover_logo_html = f'<img src="{logo_uri}" alt="TecnoCore" class="pdf-cover-logo" />' if logo_uri else ""
        inline_logo_html = f'<img src="{logo_uri}" alt="TecnoCore" class="pdf-inline-logo" />' if logo_uri else ""
        ejercicios = boletin.get("ejercicios", [])
        enunciados_html = ""
        soluciones_html = ""

        for idx_e, ex in enumerate(ejercicios, 1):
            num = int(ex.get("numero") or idx_e)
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
              <p style="margin-bottom:6px; color:#334155;"><strong>Situación:</strong> {esc(ex.get('escenario'))}</p>
              <p style="margin-bottom:8px;"><strong>Tu misión:</strong> {esc(ex.get('enunciado'))}</p>
              <div style="background:#f8fafc; padding:8px 12px; border-radius:6px; border:1px solid #e2e8f0; margin-bottom:6px;">
                <strong style="font-size:8.5pt; color:#0f172a;">Cómo comprobar que te ha salido bien:</strong>
                <ul style="margin:4px 0 0 0; padding-left:16px; list-style:none; font-size:8.8pt;">{criterios_li}</ul>
              </div>
              <p style="margin:0; font-size:8.5pt; color:#0369a1;"><strong>💡 Pista:</strong> {esc(ex.get('pista'))}</p>
            </div>
            """

            soluciones_html += f"""
            <div class="exercise-card">
              <div class="ex-header">
                <strong style="color:#0284c7;">Solución · Reto #{num:02d}: {esc(ex.get('titulo'))}</strong>
                <span class="section-badge">EXPLICADO</span>
              </div>
              <div class="code-window" style="margin:8px 0;">
                <div class="code-topbar">
                  <span class="dots"><span class="dot dot-r"></span><span class="dot dot-y"></span><span class="dot dot-g"></span></span>
                  <span class="code-filename">solucion_reto_{num:02d}</span>
                </div>
                <pre>{esc(ex.get('solucion_codigo'))}</pre>
              </div>
              <p style="margin:0; font-size:9pt;"><strong>Por qué funciona así:</strong> {esc(ex.get('explicacion_solucion'))}</p>
            </div>
            """

        html_doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>{cls.BASE_CSS}</style>
</head>
<body>
{fixed_logo_html}
  <div class="hero-banner">
    <div class="brand-row">
      <span class="brand-pill">TEMA {leccion['numero']:02d} · PRÁCTICA GUIADA</span>
      <span class="meta-pill">{len(ejercicios)} RETOS · {esc(profesor_nombre)}</span>
    {cover_logo_html}
    </div>
    <h1 class="hero-title">Boletín de Prácticas: {esc(leccion['titulo'])}</h1>
    <p class="hero-subtitle">{esc(curso.get('titulo', 'TecnoCore Academia'))} · {esc(leccion['bloque'])}</p>
  </div>
<div class="page-break"></div>
  <div class="tldr-box">
    <div class="tldr-label">Antes de empezar a trastear</div>
    <p style="margin:0;">{esc(boletin.get('introduccion_lab', 'Intenta resolver cada reto por tu cuenta primero; si te atascas, tira de la pista y luego compara con la solución.'))}</p>
  </div>

  {enunciados_html}

  <div class="page-break"></div>

  <div class="section-block">
    <div class="section-header">
      <h2 class="section-title">Solucionario explicado paso a paso</h2>
      <span class="section-badge">SOLUCIONES</span>
      {inline_logo_html}
    </div>
    {soluciones_html}
  </div>
</body>
</html>"""
        return cls.render_html_to_pdf(html_doc, output_pdf, browser_mgr)


# ==============================================================================
# 6. ESTUDIO DE VÍDEO 2D 1080P CON MASCOTA TECNOCORE + SYNC EXACTO AUDIO/SUBS
# ==============================================================================

_2D_MASCOT_STUDIO_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8" />
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1920px;
    height: 1080px;
    overflow: hidden;
    background: #040916;
    color: #f8fafc;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    position: relative;
  }
  #stage-canvas {
    position: absolute;
    inset: 0;
    width: 1920px;
    height: 1080px;
    display: block;
    z-index: 1;
  }
  .hud-top {
    position: absolute;
    top: 28px;
    left: 44px;
    right: 44px;
    z-index: 10;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 20px;
  }
  .hud-left {
    display: flex;
    align-items: center;
    gap: 16px;
    background: rgba(8, 15, 34, 0.92);
    border: 1px solid rgba(56, 189, 248, 0.38);
    padding: 11px 22px;
    border-radius: 16px;
    box-shadow: 0 10px 28px rgba(0,0,0,0.45);
  }
  .hud-pill {
    background: linear-gradient(135deg, #0284c7, #4f46e5);
    color: #ffffff;
    font-family: 'JetBrains Mono', monospace;
    font-weight: 800;
    font-size: 17px;
    padding: 6px 14px;
    border-radius: 9px;
    letter-spacing: 0.05em;
    white-space: nowrap;
  }
  .hud-title {
    font-size: 27px;
    font-weight: 800;
    color: #ffffff;
    letter-spacing: -0.015em;
  }
  .hud-right {
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .hud-step {
    background: rgba(8, 15, 34, 0.92);
    border: 1px solid rgba(148, 163, 184, 0.35);
    color: #7dd3fc;
    font-family: 'JetBrains Mono', monospace;
    font-weight: 700;
    font-size: 18px;
    padding: 10px 18px;
    border-radius: 999px;
  }
  .hud-bottom {
    position: absolute;
    bottom: 24px;
    left: 460px;
    right: 54px;
    z-index: 10;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 12px;
  }
  .subtitle-box {
    width: 100%;
    background: rgba(5, 11, 26, 0.94);
    border: 1.5px solid rgba(56, 189, 248, 0.35);
    padding: 16px 28px;
    border-radius: 16px;
    font-size: 26px;
    font-weight: 600;
    line-height: 1.38;
    color: #f8fafc;
    text-align: center;
    min-height: 98px;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 12px 35px rgba(0,0,0,0.65);
  }
  .progress-bar {
    width: 100%;
    height: 6px;
    background: rgba(148, 163, 184, 0.22);
    border-radius: 999px;
    overflow: hidden;
  }
  .progress-fill {
    height: 100%;
    width: 0%;
    background: linear-gradient(90deg, #38bdf8, #818cf8, #34d399);
  }
</style>
</head>
<body>
  <canvas id="stage-canvas" width="1920" height="1080"></canvas>

  <div class="hud-top">
    <div class="hud-left">
      <span class="hud-pill">TECNOCORE 2D</span>
      <span class="hud-title" id="hud-title"></span>
    </div>
    <div class="hud-right">
      __LOGO_HTML__
      <span class="hud-step" id="hud-step"></span>
    </div>
  </div>

  <div class="hud-bottom">
    <div class="subtitle-box" id="subtitle-text"></div>
    <div class="progress-bar"><div class="progress-fill" id="progress-fill"></div></div>
  </div>

  <script>
    const SCENE_DATA = __SCENE_DATA_JSON__;

    function roundRectPath(ctx, x, y, w, h, r) {
      const rad = Math.min(r, w / 2, h / 2);
      ctx.beginPath();
      ctx.moveTo(x + rad, y);
      ctx.arcTo(x + w, y, x + w, y + h, rad);
      ctx.arcTo(x + w, y + h, x, y + h, rad);
      ctx.arcTo(x, y + h, x, y, rad);
      ctx.arcTo(x, y, x + w, y, rad);
      ctx.closePath();
    }

    function wrapCanvasText(ctx, text, maxWidth) {
      const words = String(text || "").split(/\s+/).filter(Boolean);
      const lines = [];
      let current = "";
      for (const w of words) {
        const test = current ? current + " " + w : w;
        if (ctx.measureText(test).width <= maxWidth) {
          current = test;
        } else {
          if (current) lines.push(current);
          current = w;
        }
      }
      if (current) lines.push(current);
      return lines;
    }

    window.initScene = async function() {
      document.getElementById("hud-title").textContent = SCENE_DATA.title || "Clase Visual TecnoCore";
      document.getElementById("hud-step").textContent = SCENE_DATA.stepLabel || "ESCENA";

      const subtitleEl = document.getElementById("subtitle-text");
      const progressEl = document.getElementById("progress-fill");
      const canvas = document.getElementById("stage-canvas");
      const ctx = canvas.getContext("2d");

      // Cargar logo real de TecnoCore para estamparlo en la camiseta del muñequito
      let logoImg = null;
      if (SCENE_DATA.logoUri) {
        logoImg = await new Promise((resolve) => {
          const img = new Image();
          img.onload = () => resolve(img);
          img.onerror = () => resolve(null);
          img.src = SCENE_DATA.logoUri;
        });
      }

      const timedSubs = Array.isArray(SCENE_DATA.timedSubtitles) && SCENE_DATA.timedSubtitles.length > 0
        ? SCENE_DATA.timedSubtitles
        : [{ start: 0, end: 9999, text: SCENE_DATA.fallbackSubtitle || "" }];

      const nodos = Array.isArray(SCENE_DATA.nodos) ? SCENE_DATA.nodos.slice(0, 5) : [];
      const conexiones = Array.isArray(SCENE_DATA.conexiones) ? SCENE_DATA.conexiones : [];
      const bullets = Array.isArray(SCENE_DATA.bullets) ? SCENE_DATA.bullets.slice(0, 3) : [];
      const codeSnippet = String(SCENE_DATA.codigo || "").trim();
      const metrica = String(SCENE_DATA.metrica || "").trim();
      const profName = String(SCENE_DATA.profesorNombre || "Profe TecnoCore");
      const gesto = String(SCENE_DATA.gesto || "explicando").toLowerCase();

      // Precalcular posiciones 2D limpias de los nodos dentro de la pizarra (x: 495..1845, y: 145..865)
      const board = { x: 480, y: 125, w: 1385, h: 765 };
      const hasCode = codeSnippet.length > 0;
      const diagramAreaW = hasCode ? 845 : 1315;
      const nodePositions = {};

      nodos.forEach((nd, i) => {
        const count = Math.max(1, nodos.length);
        let nx, ny;
        if (count <= 3) {
          const stepX = diagramAreaW / (count + 1);
          nx = board.x + 35 + stepX * (i + 1);
          ny = board.y + 255 + (i % 2 === 1 ? -48 : 38);
        } else {
          const cols = 2;
          const col = i % cols;
          const row = Math.floor(i / cols);
          const cellW = diagramAreaW / 2;
          nx = board.x + 35 + cellW * (col + 0.5);
          ny = board.y + 185 + row * 195;
        }
        nodePositions[nd.id || ("n" + (i + 1))] = { x: nx, y: ny, idx: i };
      });

      function drawTecnoCoreMascot(t, isSpeaking, activeTargetPt) {
        const baseX = 235;
        const baseY = 735;
        const breathe = Math.sin(t * 2.8) * 4.5;
        const nod = isSpeaking ? Math.sin(t * 7.5) * 2.8 : Math.sin(t * 1.8) * 1.2;

        ctx.save();

        // Sombra suave en el suelo bajo el personaje
        ctx.fillStyle = "rgba(2, 6, 23, 0.75)";
        ctx.beginPath();
        ctx.ellipse(baseX, 1025, 130, 22, 0, 0, Math.PI * 2);
        ctx.fill();

        // Halo tecnológico detrás del personaje
        const aura = ctx.createRadialGradient(baseX, baseY - 40, 20, baseX, baseY - 40, 235);
        aura.addColorStop(0, "rgba(56, 189, 248, 0.22)");
        aura.addColorStop(1, "rgba(56, 189, 248, 0)");
        ctx.fillStyle = aura;
        ctx.beginPath();
        ctx.arc(baseX, baseY - 40, 235, 0, Math.PI * 2);
        ctx.fill();

        // Piernas / Pantalón oscuro estilizado
        ctx.fillStyle = "#0f172a";
        roundRectPath(ctx, baseX - 58, baseY + 135, 48, 145, 20);
        ctx.fill();
        roundRectPath(ctx, baseX + 10, baseY + 135, 48, 145, 20);
        ctx.fill();

        // Zapatillas deportivas cian/blanco
        ctx.fillStyle = "#e2e8f0";
        roundRectPath(ctx, baseX - 66, baseY + 266, 62, 24, 11);
        ctx.fill();
        roundRectPath(ctx, baseX + 6, baseY + 266, 62, 24, 11);
        ctx.fill();
        ctx.fillStyle = "#38bdf8";
        ctx.fillRect(baseX - 62, baseY + 283, 54, 5);
        ctx.fillRect(baseX + 10, baseY + 283, 54, 5);

        // Torso: CAMISETA TECNOCORE (azul marino oscuro con cuello cian)
        const torsoY = baseY - 38 + breathe;
        ctx.fillStyle = "#0b132b";
        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 3;
        roundRectPath(ctx, baseX - 88, torsoY, 176, 195, 36);
        ctx.fill();
        ctx.stroke();

        // Mangas de la camiseta
        ctx.fillStyle = "#0b132b";
        roundRectPath(ctx, baseX - 116, torsoY + 14, 42, 74, 18);
        ctx.fill();
        roundRectPath(ctx, baseX + 74, torsoY + 14, 42, 74, 18);
        ctx.fill();

        // Cuello redondo de la camiseta
        ctx.fillStyle = "#f1c29b";
        ctx.beginPath();
        ctx.ellipse(baseX, torsoY + 6, 30, 14, 0, 0, Math.PI);
        ctx.fill();

        // ESTAMPADO FRONTAL DE LA CAMISETA: LOGO REAL DE TECNOCORE
        const badgeW = 136;
        const badgeH = 66;
        const badgeX = baseX - badgeW / 2;
        const badgeY = torsoY + 46;

        ctx.fillStyle = "rgba(255, 255, 255, 0.96)";
        roundRectPath(ctx, badgeX, badgeY, badgeW, badgeH, 12);
        ctx.fill();

        if (logoImg) {
          const pad = 6;
          const maxW = badgeW - pad * 2;
          const maxH = badgeH - pad * 2;
          const ratio = Math.min(maxW / logoImg.width, maxH / logoImg.height);
          const drawW = logoImg.width * ratio;
          const drawH = logoImg.height * ratio;
          ctx.drawImage(
            logoImg,
            badgeX + (badgeW - drawW) / 2,
            badgeY + (badgeH - drawH) / 2,
            drawW,
            drawH
          );
        } else {
          // Respaldo vectorial limpio si no cargó logo.png
          ctx.fillStyle = "#0284c7";
          ctx.beginPath();
          ctx.arc(badgeX + 24, badgeY + badgeH / 2, 13, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = "#0f172a";
          ctx.font = "900 15px 'Inter', sans-serif";
          ctx.textAlign = "left";
          ctx.fillText("TECNOCORE", badgeX + 43, badgeY + badgeH / 2 + 5);
        }

        // Texto sutil debajo del logo en la camiseta
        ctx.fillStyle = "#7dd3fc";
        ctx.font = "800 11px 'JetBrains Mono', monospace";
        ctx.textAlign = "center";
        ctx.fillText("ACADEMIA", baseX, badgeY + badgeH + 18);

        // Brazo izquierdo (sosteniendo una mini tablet / libreta tech)
        ctx.strokeStyle = "#f1c29b";
        ctx.lineWidth = 22;
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(baseX - 95, torsoY + 75);
        ctx.quadraticCurveTo(baseX - 122, torsoY + 132, baseX - 78, torsoY + 150);
        ctx.stroke();

        // Tablet tech en mano izquierda
        ctx.fillStyle = "#1e293b";
        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 2.5;
        roundRectPath(ctx, baseX - 115, torsoY + 118, 66, 48, 8);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#38bdf8";
        ctx.beginPath();
        ctx.arc(baseX - 82, torsoY + 142, 6, 0, Math.PI * 2);
        ctx.fill();

        // Brazo derecho articulado señalando hacia la pizarra 2D
        const shoulderX = baseX + 95;
        const shoulderY = torsoY + 72;
        const wave = gesto === "saludando"
          ? Math.sin(t * 9) * 28
          : Math.sin(t * 3.5) * 10;
        const handX = baseX + 182;
        const handY = torsoY + 26 + wave;

        ctx.strokeStyle = "#f1c29b";
        ctx.lineWidth = 22;
        ctx.beginPath();
        ctx.moveTo(shoulderX, shoulderY);
        ctx.quadraticCurveTo(baseX + 145, torsoY + 95, handX, handY);
        ctx.stroke();

        // Puntero láser cian en la mano derecha apuntando al nodo activo
        ctx.strokeStyle = "#e2e8f0";
        ctx.lineWidth = 6;
        ctx.beginPath();
        ctx.moveTo(handX - 6, handY + 6);
        ctx.lineTo(handX + 34, handY - 26);
        ctx.stroke();

        ctx.fillStyle = "#38bdf8";
        ctx.beginPath();
        ctx.arc(handX + 36, handY - 28, 6, 0, Math.PI * 2);
        ctx.fill();

        if (activeTargetPt) {
          ctx.save();
          ctx.strokeStyle = "rgba(56, 189, 248, 0.28)";
          ctx.setLineDash([8, 8]);
          ctx.lineWidth = 2.5;
          ctx.beginPath();
          ctx.moveTo(handX + 36, handY - 28);
          ctx.lineTo(activeTargetPt.x - 125, activeTargetPt.y);
          ctx.stroke();
          ctx.restore();
        }

        // Cuello y Cabeza expresiva
        const headX = baseX;
        const headY = torsoY - 76 + nod;

        ctx.fillStyle = "#e5b087";
        roundRectPath(ctx, headX - 18, torsoY - 22, 36, 32, 10);
        ctx.fill();

        // Orejas
        ctx.fillStyle = "#ebb78e";
        ctx.beginPath();
        ctx.arc(headX - 66, headY + 4, 13, 0, Math.PI * 2);
        ctx.arc(headX + 66, headY + 4, 13, 0, Math.PI * 2);
        ctx.fill();

        // Rostro
        ctx.fillStyle = "#f5c7a3";
        roundRectPath(ctx, headX - 64, headY - 68, 128, 136, 56);
        ctx.fill();

        // Pelo castaño moderno con tupé dinámico
        ctx.fillStyle = "#1e1b18";
        ctx.beginPath();
        ctx.moveTo(headX - 66, headY - 12);
        ctx.quadraticCurveTo(headX - 72, headY - 82, headX - 15, headY - 86);
        ctx.quadraticCurveTo(headX + 38, headY - 98, headX + 68, headY - 56);
        ctx.quadraticCurveTo(headX + 74, headY - 28, headX + 64, headY - 12);
        ctx.quadraticCurveTo(headX + 42, headY - 46, headX - 10, headY - 44);
        ctx.quadraticCurveTo(headX - 48, headY - 44, headX - 66, headY - 12);
        ctx.closePath();
        ctx.fill();

        // Cejas expresivas
        const browLift = gesto === "alerta" ? -6 : (isSpeaking ? -2.5 : 0);
        ctx.strokeStyle = "#1e1b18";
        ctx.lineWidth = 4.5;
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(headX - 38, headY - 22 + browLift);
        ctx.lineTo(headX - 14, headY - 25 + browLift);
        ctx.moveTo(headX + 14, headY - 25 + browLift);
        ctx.lineTo(headX + 38, headY - 22 + browLift);
        ctx.stroke();

        // Ojos (con parpadeo natural cada 3.6s y mirada hacia la pizarra)
        const blinkCycle = t % 3.6;
        const isBlinking = blinkCycle > 3.44;
        for (const ex of [headX - 25, headX + 25]) {
          if (isBlinking) {
            ctx.strokeStyle = "#1e1b18";
            ctx.lineWidth = 3.5;
            ctx.beginPath();
            ctx.moveTo(ex - 11, headY - 4);
            ctx.lineTo(ex + 11, headY - 4);
            ctx.stroke();
          } else {
            ctx.fillStyle = "#ffffff";
            ctx.beginPath();
            ctx.ellipse(ex, headY - 4, 13, 14, 0, 0, Math.PI * 2);
            ctx.fill();

            // Iris hazel (miel-oliva) mirando ligeramente hacia la pizarra (derecha)
            ctx.fillStyle = "#5c6b3c";
            ctx.beginPath();
            ctx.arc(ex + 3.5, headY - 4, 7.5, 0, Math.PI * 2);
            ctx.fill();

            ctx.fillStyle = "#0f172a";
            ctx.beginPath();
            ctx.arc(ex + 4, headY - 4, 4, 0, Math.PI * 2);
            ctx.fill();

            ctx.fillStyle = "#ffffff";
            ctx.beginPath();
            ctx.arc(ex + 1.5, headY - 7, 2.3, 0, Math.PI * 2);
            ctx.fill();
          }
        }

        // Nariz sutil
        ctx.strokeStyle = "#d99b6c";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(headX + 2, headY + 2);
        ctx.lineTo(headX + 7, headY + 15);
        ctx.lineTo(headX + 1, headY + 18);
        ctx.stroke();

        // Boca animada (lip-sync mientras habla, sonrisa amigable en pausas)
        const mouthOpen = isSpeaking ? Math.abs(Math.sin(t * 15.5)) * 11 + 3 : 0;
        if (mouthOpen > 2.5) {
          ctx.fillStyle = "#7f1d1d";
          ctx.beginPath();
          ctx.ellipse(headX + 2, headY + 34, 15, mouthOpen, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = "#ffffff";
          ctx.fillRect(headX - 8, headY + 34 - mouthOpen * 0.75, 20, 4);
        } else {
          ctx.strokeStyle = "#7f1d1d";
          ctx.lineWidth = 4;
          ctx.beginPath();
          ctx.arc(headX + 2, headY + 27, 15, 0.18 * Math.PI, 0.82 * Math.PI);
          ctx.stroke();
        }

        // Etiqueta flotante del profesor debajo del muñequito
        ctx.fillStyle = "rgba(8, 15, 34, 0.94)";
        ctx.strokeStyle = "rgba(56, 189, 248, 0.55)";
        ctx.lineWidth = 2;
        roundRectPath(ctx, baseX - 135, 1002, 270, 42, 999);
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = "#f8fafc";
        ctx.font = "700 17px 'Inter', sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("👨‍🏫 " + profName.slice(0, 24), baseX, 1029);

        ctx.restore();
      }

      window.renderAt = function(currentTimeSec, totalDurationSec) {
        const t = Math.max(0, Number(currentTimeSec) || 0);
        const dur = Math.max(1.0, Number(totalDurationSec) || 10.0);
        const p = Math.max(0, Math.min(1, t / dur));

        // 1. Fondo degradado limpio y rejilla técnica suave
        const bgGrad = ctx.createLinearGradient(0, 0, 1920, 1080);
        bgGrad.addColorStop(0, "#030712");
        bgGrad.addColorStop(0.55, "#071024");
        bgGrad.addColorStop(1, "#040918");
        ctx.fillStyle = bgGrad;
        ctx.fillRect(0, 0, 1920, 1080);

        ctx.strokeStyle = "rgba(56, 189, 248, 0.06)";
        ctx.lineWidth = 1;
        for (let gx = 0; gx <= 1920; gx += 48) {
          ctx.beginPath(); ctx.moveTo(gx, 0); ctx.lineTo(gx, 1080); ctx.stroke();
        }
        for (let gy = 0; gy <= 1080; gy += 48) {
          ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(1920, gy); ctx.stroke();
        }

        // 2. Pizarra Digital 2D a la derecha
        ctx.fillStyle = "rgba(9, 17, 38, 0.92)";
        ctx.strokeStyle = "rgba(56, 189, 248, 0.34)";
        ctx.lineWidth = 2.5;
        roundRectPath(ctx, board.x, board.y, board.w, board.h, 24);
        ctx.fill();
        ctx.stroke();

        // Cabecera de la pizarra con subtítulo y métrica clave
        ctx.fillStyle = "#38bdf8";
        ctx.font = "800 20px 'JetBrains Mono', monospace";
        ctx.textAlign = "left";
        ctx.fillText("📌 " + (SCENE_DATA.subtitulo || "Esquema visual paso a paso"), board.x + 32, board.y + 44);

        if (metrica) {
          const badgeText = "💡 " + metrica.slice(0, 46);
          ctx.font = "700 17px 'JetBrains Mono', monospace";
          const tw = ctx.measureText(badgeText).width + 32;
          ctx.fillStyle = "rgba(16, 185, 129, 0.16)";
          ctx.strokeStyle = "rgba(52, 211, 153, 0.55)";
          ctx.lineWidth = 1.5;
          roundRectPath(ctx, board.x + board.w - tw - 28, board.y + 18, tw, 38, 10);
          ctx.fill();
          ctx.stroke();
          ctx.fillStyle = "#6ee7b7";
          ctx.fillText(badgeText, board.x + board.w - tw - 12, board.y + 43);
        }

        // 3. Conexiones animadas con paquetes de datos entre nodos
        for (const conn of conexiones) {
          const p1 = nodePositions[conn.desde];
          const p2 = nodePositions[conn.hasta];
          if (!p1 || !p2) continue;

          ctx.save();
          ctx.strokeStyle = "rgba(56, 189, 248, 0.55)";
          ctx.lineWidth = 4;
          ctx.beginPath();
          ctx.moveTo(p1.x, p1.y);
          ctx.lineTo(p2.x, p2.y);
          ctx.stroke();

          // Punta de flecha
          const angle = Math.atan2(p2.y - p1.y, p2.x - p1.x);
          const midX = (p1.x + p2.x) / 2;
          const midY = (p1.y + p2.y) / 2;
          ctx.fillStyle = "#38bdf8";
          ctx.beginPath();
          ctx.moveTo(midX + Math.cos(angle) * 12, midY + Math.sin(angle) * 12);
          ctx.lineTo(midX + Math.cos(angle + 2.5) * 12, midY + Math.sin(angle + 2.5) * 12);
          ctx.lineTo(midX + Math.cos(angle - 2.5) * 12, midY + Math.sin(angle - 2.5) * 12);
          ctx.closePath();
          ctx.fill();

          // Pulso viajando por la conexión
          const u = (t * 0.65) % 1;
          const px = p1.x + (p2.x - p1.x) * u;
          const py = p1.y + (p2.y - p1.y) * u;
          ctx.fillStyle = "#ffffff";
          ctx.beginPath();
          ctx.arc(px, py, 7, 0, Math.PI * 2);
          ctx.fill();

          if (conn.etiqueta) {
            ctx.fillStyle = "#0b132b";
            roundRectPath(ctx, midX - 75, midY - 34, 150, 24, 6);
            ctx.fill();
            ctx.fillStyle = "#7dd3fc";
            ctx.font = "700 14px 'JetBrains Mono', monospace";
            ctx.textAlign = "center";
            ctx.fillText(String(conn.etiqueta).slice(0, 22), midX, midY - 17);
          }
          ctx.restore();
        }

        // 4. Nodos 2D interactivos (se van iluminando en secuencia conforme avanza el tiempo)
        const activeNodeIdx = nodos.length > 0
          ? Math.min(nodos.length - 1, Math.floor(p * nodos.length))
          : 0;
        let activeTargetPt = null;

        nodos.forEach((nd, i) => {
          const pos = nodePositions[nd.id || ("n" + (i + 1))];
          if (!pos) return;
          const isActive = i === activeNodeIdx;
          if (isActive) activeTargetPt = pos;

          const cardW = nodos.length <= 3 ? 255 : 320;
          const cardH = 142;
          const cx = pos.x - cardW / 2;
          const cy = pos.y - cardH / 2;
          const accent = nd.color || "#38bdf8";

          ctx.save();
          if (isActive) {
            ctx.shadowColor = accent;
            ctx.shadowBlur = 24;
          }

          ctx.fillStyle = isActive ? "#0f1e3d" : "#0b132b";
          ctx.strokeStyle = isActive ? accent : "rgba(148, 163, 184, 0.35)";
          ctx.lineWidth = isActive ? 4 : 2;
          roundRectPath(ctx, cx, cy, cardW, cardH, 18);
          ctx.fill();
          ctx.stroke();
          ctx.shadowBlur = 0;

          // Barra superior de color del nodo
          ctx.fillStyle = accent;
          roundRectPath(ctx, cx + 16, cy + 14, 42, 42, 11);
          ctx.fill();

          ctx.font = "24px sans-serif";
          ctx.textAlign = "center";
          ctx.fillText(nd.icono || "⚙️", cx + 37, cy + 43);

          ctx.fillStyle = "#ffffff";
          ctx.font = "800 20px 'Inter', sans-serif";
          ctx.textAlign = "left";
          ctx.fillText(String(nd.titulo || "Paso " + (i + 1)).slice(0, 22), cx + 70, cy + 42);

          ctx.fillStyle = "#cbd5e1";
          ctx.font = "500 16px 'Inter', sans-serif";
          const descLines = wrapCanvasText(ctx, nd.detalle || "", cardW - 34).slice(0, 3);
          descLines.forEach((ln, li) => {
            ctx.fillText(ln, cx + 18, cy + 78 + li * 22);
          });

          ctx.restore();
        });

        // 5. Bloque de código/terminal lateral (si la escena tiene comando o código)
        if (hasCode) {
          const codeX = board.x + diagramAreaW + 25;
          const codeY = board.y + 82;
          const codeW = board.w - diagramAreaW - 55;
          const codeH = 445;

          ctx.fillStyle = "#020617";
          ctx.strokeStyle = "rgba(52, 211, 153, 0.5)";
          ctx.lineWidth = 2;
          roundRectPath(ctx, codeX, codeY, codeW, codeH, 16);
          ctx.fill();
          ctx.stroke();

          ctx.fillStyle = "#111827";
          roundRectPath(ctx, codeX, codeY, codeW, 38, 16);
          ctx.fill();

          ctx.fillStyle = "#34d399";
          ctx.font = "800 15px 'JetBrains Mono', monospace";
          ctx.textAlign = "left";
          ctx.fillText("TERMINAL / EJEMPLO REAL", codeX + 18, codeY + 25);

          ctx.fillStyle = "#e2e8f0";
          ctx.font = "16px 'JetBrains Mono', monospace";
          const codeLines = codeSnippet.split("\n").slice(0, 16);
          codeLines.forEach((cl, ci) => {
            ctx.fillText(cl.slice(0, 44), codeX + 18, codeY + 68 + ci * 22);
          });
        }

        // 6. Píldoras resumen inferiores dentro de la pizarra
        if (bullets.length > 0) {
          const pillW = (board.w - 90) / bullets.length;
          bullets.forEach((bText, bi) => {
            const bx = board.x + 30 + bi * (pillW + 15);
            const by = board.y + board.h - 115;
            ctx.fillStyle = "rgba(15, 23, 42, 0.95)";
            ctx.strokeStyle = "rgba(56, 189, 248, 0.32)";
            ctx.lineWidth = 1.5;
            roundRectPath(ctx, bx, by, pillW, 86, 14);
            ctx.fill();
            ctx.stroke();

            ctx.fillStyle = "#38bdf8";
            ctx.font = "800 15px 'JetBrains Mono', monospace";
            ctx.textAlign = "left";
            ctx.fillText("CLAVE " + (bi + 1), bx + 16, by + 26);

            ctx.fillStyle = "#f1f5f9";
            ctx.font = "600 16px 'Inter', sans-serif";
            const bLines = wrapCanvasText(ctx, bText, pillW - 32).slice(0, 2);
            bLines.forEach((bl, bli) => {
              ctx.fillText(bl, bx + 16, by + 50 + bli * 21);
            });
          });
        }

        // 7. Sincronización exacta de subtítulos por segundos reales
        let activeSub = timedSubs[timedSubs.length - 1];
        let isSpeaking = false;
        for (const item of timedSubs) {
          if (t >= item.start && t <= item.end + 0.15) {
            activeSub = item;
            isSpeaking = t <= item.end;
            break;
          }
        }
        subtitleEl.textContent = (activeSub && activeSub.text) ? activeSub.text : "";
        progressEl.style.width = (p * 100).toFixed(2) + "%";

        // 8. Dibujar el muñequito con la camiseta de TecnoCore explicando
        drawTecnoCoreMascot(t, isSpeaking, activeTargetPt);
      };

      await window.renderAt(0, 10);
    };
  </script>
</body>
</html>
"""


class SiliconValleyVideoStudio:
    def __init__(self, voice_name: str = "es-ES-AlvaroNeural", cache_dir: Optional[Path] = None):
        self.voice_name = voice_name
        self.fallback_voices = [
            voice_name,
            "es-ES-ElviraNeural",
            "es-MX-JorgeNeural",
        ]
        self.cache_dir = cache_dir or (Path(tempfile.gettempdir()) / "tecnocore_sv_build")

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

    @staticmethod
    def _build_weighted_subtitles(clean_text: str, total_duration: float, max_words: int = 14) -> List[Dict[str, Any]]:
        """
        Genera subtítulos cronometrados ponderando longitud de caracteres y pausas
        de puntuación sobre la duración exacta real del archivo de audio.
        """
        sentences = re.split(r"(?<=[.!?])\s+", clean_text)
        chunks: List[str] = []
        for sent in sentences:
            words = sent.split()
            if len(words) <= max_words:
                if sent.strip():
                    chunks.append(sent.strip())
            else:
                for i in range(0, len(words), max_words):
                    piece = " ".join(words[i : i + max_words]).strip()
                    if piece:
                        chunks.append(piece)

        if not chunks:
            return [{"start": 0.0, "end": total_duration, "text": clean_text[:120]}]

        weights: List[float] = []
        for c in chunks:
            pause_bonus = (c.count(",") * 4.0) + (c.count(".") * 7.0) + (c.count("?") * 7.0) + (c.count("!") * 7.0)
            weights.append(max(6.0, float(len(c)) + pause_bonus))

        total_w = sum(weights)
        cursor = 0.0
        timed: List[Dict[str, Any]] = []
        for idx, (chunk_text, w) in enumerate(zip(chunks, weights)):
            seg_dur = (w / total_w) * total_duration
            end_t = total_duration if idx == len(chunks) - 1 else (cursor + seg_dur)
            timed.append({
                "start": round(cursor, 3),
                "end": round(end_t, 3),
                "text": chunk_text,
            })
            cursor = end_t
        return timed

    @staticmethod
    def _group_word_boundaries(
        word_events: List[Dict[str, Any]],
        fallback_text: str,
        exact_duration: float,
        max_words: int = 14,
    ) -> List[Dict[str, Any]]:
        if not word_events:
            return SiliconValleyVideoStudio._build_weighted_subtitles(fallback_text, exact_duration, max_words=max_words)

        grouped: List[Dict[str, Any]] = []
        buf_words: List[str] = []
        chunk_start = float(word_events[0]["start"])
        chunk_end = float(word_events[0]["end"])

        for ev in word_events:
            w = str(ev.get("text", "")).strip()
            if not w:
                continue
            if not buf_words:
                chunk_start = float(ev["start"])
            buf_words.append(w)
            chunk_end = max(chunk_end, float(ev["end"]))

            ends_sentence = w.endswith((".", "!", "?"))
            if len(buf_words) >= max_words or (ends_sentence and len(buf_words) >= 6):
                grouped.append({
                    "start": round(chunk_start, 3),
                    "end": round(chunk_end, 3),
                    "text": " ".join(buf_words),
                })
                buf_words = []

        if buf_words:
            grouped.append({
                "start": round(chunk_start, 3),
                "end": round(max(chunk_end, exact_duration), 3),
                "text": " ".join(buf_words),
            })

        if grouped:
            grouped[0]["start"] = 0.0
            grouped[-1]["end"] = round(exact_duration, 3)
            return grouped

        return SiliconValleyVideoStudio._build_weighted_subtitles(fallback_text, exact_duration, max_words=max_words)

    def synthesize_speech(self, text: str, out_mp3: Path) -> Tuple[float, List[Dict[str, Any]]]:
        """
        Sintetiza voz natural a velocidad +0% (sin prisas) y devuelve:
        (duración_exacta_en_segundos, lista_de_subtítulos_cronometrados).
        """
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        clean_text = re.sub(r"[`*_#<>]", " ", text or "")
        clean_text = re.sub(r"\s+", " ", clean_text).strip()
        if not clean_text:
            clean_text = "Seguimos viendo el siguiente punto de la clase."

        try:
            import edge_tts

            seen = set()
            for voice in self.fallback_voices:
                if voice in seen:
                    continue
                seen.add(voice)
                try:
                    async def _synth_stream():
                        communicate = edge_tts.Communicate(clean_text, voice, rate="+0%")
                        audio_chunks = bytearray()
                        words: List[Dict[str, Any]] = []
                        async for chunk in communicate.stream():
                            ctype = chunk.get("type")
                            if ctype == "audio":
                                audio_chunks.extend(chunk.get("data", b""))
                            elif ctype == "WordBoundary":
                                off_sec = float(chunk.get("offset", 0)) / 10_000_000.0
                                dur_sec = float(chunk.get("duration", 0)) / 10_000_000.0
                                words.append({
                                    "start": off_sec,
                                    "end": off_sec + max(0.08, dur_sec),
                                    "text": chunk.get("text", ""),
                                })
                        out_mp3.write_bytes(bytes(audio_chunks))
                        return words

                    word_events = run_async_safe(_synth_stream())
                    if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                        exact_dur = self._probe_duration(out_mp3)
                        timed_subs = self._group_word_boundaries(word_events, clean_text, exact_dur)
                        return exact_dur, timed_subs
                except Exception as v_exc:
                    log.debug(f"Voz {voice} falló ({v_exc}), probando siguiente voz...")
        except ImportError:
            log.warning("edge-tts no instalado; pasando directamente a gTTS.")

        try:
            from gtts import gTTS

            tts = gTTS(text=clean_text, lang="es", slow=False)
            tts.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                exact_dur = self._probe_duration(out_mp3)
                return exact_dur, self._build_weighted_subtitles(clean_text, exact_dur)
        except Exception as exc:
            log.warning(f"gTTS falló ({exc}); generando pista silenciosa calibrada por palabras...")

        est_seconds = max(8.0, (len(clean_text.split()) / 140.0) * 60.0)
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
        return est_seconds, self._build_weighted_subtitles(clean_text, est_seconds)

    @staticmethod
    def _infer_2d_board_data(sc: Dict[str, Any], leccion_titulo: str) -> Dict[str, Any]:
        """
        Extrae `escena_2d` del JSON de Gemini o construye un esquema 2D claro
        a partir de los bullets/título de la escena si faltara.
        """
        raw_2d = sc.get("escena_2d")
        if isinstance(raw_2d, dict) and isinstance(raw_2d.get("nodos"), list) and len(raw_2d["nodos"]) > 0:
            return raw_2d

        bullets = [str(b).strip() for b in (sc.get("bullets") or []) if str(b).strip()]
        if len(bullets) >= 2:
            colors = ["#38bdf8", "#818cf8", "#34d399", "#fbbf24"]
            icons = ["🚀", "⚙️", "✅", "💡"]
            nodos = []
            conexiones = []
            for idx, b in enumerate(bullets[:4]):
                nid = f"n{idx + 1}"
                nodos.append({
                    "id": nid,
                    "titulo": f"Paso {idx + 1}",
                    "detalle": b[:52],
                    "icono": icons[idx % len(icons)],
                    "color": colors[idx % len(colors)],
                    "destacado": idx == len(bullets[:4]) - 1,
                })
                if idx > 0:
                    conexiones.append({"desde": f"n{idx}", "hasta": nid, "etiqueta": "Siguiente"})
            return {
                "tipo_esquema": "flujo_pasos",
                "gesto_mascota": "senalando",
                "nodos": nodos,
                "conexiones": conexiones,
            }

        return {
            "tipo_esquema": "flujo_pasos",
            "gesto_mascota": "explicando",
            "nodos": [
                {"id": "n1", "titulo": "Concepto Clave", "detalle": sc.get("titulo_slide", leccion_titulo)[:48], "icono": "🧠", "color": "#38bdf8", "destacado": True},
                {"id": "n2", "titulo": "Cómo funciona", "detalle": "Ejecución paso a paso sin rodeos", "icono": "⚙️", "color": "#818cf8", "destacado": False},
                {"id": "n3", "titulo": "Aplicación Real", "detalle": "Listo para usarlo en tus proyectos", "icono": "✅", "color": "#34d399", "destacado": True},
            ],
            "conexiones": [
                {"desde": "n1", "hasta": "n2", "etiqueta": "Analizamos"},
                {"desde": "n2", "hasta": "n3", "etiqueta": "Dominado"},
            ],
        }

    def render_thumbnail(
        self,
        curso: Dict[str, Any],
        leccion: Dict[str, Any],
        blueprint: Dict[str, Any],
        out_jpg: Path,
        browser_mgr: BrowserManager,
        profesor_nombre: str = "TecnoCore",
    ) -> Path:
        out_jpg.parent.mkdir(parents=True, exist_ok=True)
        seo = blueprint.get("seo_youtube") or {}
        titulo_thumb = leccion["titulo"]
        metrica = ""
        for sc in blueprint.get("escenas_video", []):
            if sc.get("metrica_destacada"):
                metrica = sc["metrica_destacada"]
                break

        tags = seo.get("tags") or [profesor_nombre]
        fallback_tag = tags[0] if tags else profesor_nombre

        logo_uri = SiliconValleyPDFEngine.get_logo_data_uri()
        thumb_logo_html = (
            f'<img src="{logo_uri}" alt="TecnoCore" '
            f'style="height:44px;width:auto;object-fit:contain;background:rgba(255,255,255,0.96);'
            f'padding:4px 10px;border-radius:8px;" />'
            if logo_uri else ""
        )
        shirt_logo_html = (
            f'<img src="{logo_uri}" alt="TecnoCore" style="width:92px;height:auto;object-fit:contain;" />'
            if logo_uri
            else '<span style="font-weight:900;color:#0284c7;font-size:15px;">TECNOCORE</span>'
        )

        thumb_html = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="UTF-8"><style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  width: 1280px;
  height: 720px;
  background: radial-gradient(circle at 82% 24%, #0284c7 0%, #0f172a 48%, #030712 100%);
  color: #ffffff;
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  padding: 48px 56px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  position: relative;
  overflow: hidden;
}}
.badge-row {{ display: flex; justify-content: space-between; align-items: center; z-index: 2; }}
.brand {{
  background: #38bdf8;
  color: #030712;
  font-family: 'JetBrains Mono', monospace;
  font-weight: 900;
  font-size: 23px;
  padding: 10px 20px;
  border-radius: 10px;
  letter-spacing: 0.06em;
}}
.num {{
  background: rgba(15,23,42,0.88);
  border: 2px solid #38bdf8;
  color: #38bdf8;
  font-family: 'JetBrains Mono', monospace;
  font-weight: 900;
  font-size: 26px;
  padding: 10px 22px;
  border-radius: 12px;
}}
.main-area {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  z-index: 2;
}}
.title {{
  font-size: 62px;
  font-weight: 900;
  line-height: 1.08;
  letter-spacing: -0.03em;
  text-shadow: 0 10px 30px rgba(0,0,0,0.65);
  max-width: 860px;
}}
.mascot-card {{
  width: 240px;
  height: 290px;
  background: rgba(8, 15, 34, 0.88);
  border: 2px solid rgba(56, 189, 248, 0.55);
  border-radius: 26px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  padding-top: 16px;
  overflow: hidden;
  box-shadow: 0 18px 40px rgba(0,0,0,0.6);
}}
.mascot-head {{
  width: 96px;
  height: 102px;
  background: #f5c7a3;
  border-radius: 44px;
  position: relative;
  border-top: 24px solid #1e1b18;
  margin-bottom: -6px;
  z-index: 2;
}}
.mascot-eyes {{
  display: flex;
  justify-content: space-around;
  padding: 20px 16px 0 16px;
}}
.eye {{
  width: 14px;
  height: 16px;
  background: #0f172a;
  border-radius: 50%;
  border: 3px solid #ffffff;
}}
.smile {{
  width: 26px;
  height: 12px;
  border-bottom: 4px solid #7f1d1d;
  border-radius: 0 0 20px 20px;
  margin: 10px auto 0 auto;
}}
.mascot-shirt {{
  width: 175px;
  height: 135px;
  background: #0b132b;
  border: 3px solid #38bdf8;
  border-bottom: none;
  border-radius: 34px 34px 0 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
}}
.shirt-logo-box {{
  background: rgba(255,255,255,0.96);
  padding: 6px 10px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
}}
.bottom {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  z-index: 2;
}}
.pill {{
  background: rgba(2, 6, 23, 0.88);
  border: 1px solid rgba(56,189,248,0.5);
  color: #bae6fd;
  font-family: 'JetBrains Mono', monospace;
  font-size: 21px;
  font-weight: 700;
  padding: 12px 22px;
  border-radius: 12px;
}}
</style></head>
<body>
  <div class="badge-row">
    <span class="brand">TECNOCORE ACADEMIA</span>
    {thumb_logo_html}
    <span class="num">TEMA {leccion['numero']:02d}</span>
  </div>
  <div class="main-area">
    <h1 class="title">{esc(titulo_thumb)}</h1>
    <div class="mascot-card">
      <div class="mascot-head">
        <div class="mascot-eyes"><span class="eye"></span><span class="eye"></span></div>
        <div class="smile"></div>
      </div>
      <div class="mascot-shirt">
        <div class="shirt-logo-box">{shirt_logo_html}</div>
        <span style="font-family:'JetBrains Mono',monospace;font-size:11px;color:#7dd3fc;font-weight:800;">TE LO EXPLICO FÁCIL</span>
      </div>
    </div>
  </div>
  <div class="bottom">
    <span class="pill">{esc(curso.get('titulo', 'Curso Práctico'))}</span>
    <span class="pill">💡 {esc(metrica or fallback_tag)}</span>
  </div>
</body></html>"""

        context, page = browser_mgr.new_page(viewport={"width": 1280, "height": 720})
        try:
            page.set_content(thumb_html, wait_until="domcontentloaded")
            page.screenshot(path=str(out_jpg), type="jpeg", quality=92)
        finally:
            context.close()
        return out_jpg

    @staticmethod
    def _run_ffmpeg(cmd: List[str]) -> None:
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg error ({res.returncode}): {res.stderr[-500:]}")

    def _build_2d_scene_document(
        self,
        *,
        scene_index: int,
        total_scenes: int,
        leccion: Dict[str, Any],
        sc: Dict[str, Any],
        timed_subtitles: List[Dict[str, Any]],
        logo_uri: str,
        profesor_nombre: str,
    ) -> str:
        board_data = self._infer_2d_board_data(sc, leccion.get("titulo", ""))
        fallback_sub = timed_subtitles[0]["text"] if timed_subtitles else ""

        scene_payload = {
            "title": sc.get("titulo_slide") or leccion.get("titulo", "Clase Visual"),
            "subtitulo": sc.get("subtitulo_slide") or f"Tema {leccion['numero']:02d} · Explicación paso a paso",
            "stepLabel": f"TEMA {leccion['numero']:02d} · PARTE {scene_index:02d}/{total_scenes:02d}",
            "nodos": board_data.get("nodos", []),
            "conexiones": board_data.get("conexiones", []),
            "gesto": board_data.get("gesto_mascota", "explicando"),
            "bullets": sc.get("bullets") or [],
            "codigo": (sc.get("codigo_o_terminal") or "").strip(),
            "metrica": (sc.get("metrica_destacada") or "").strip(),
            "timedSubtitles": timed_subtitles,
            "fallbackSubtitle": fallback_sub,
            "logoUri": logo_uri,
            "profesorNombre": profesor_nombre,
        }

        logo_html = (
            f'<img src="{logo_uri}" alt="TecnoCore" '
            f'style="height:42px;width:auto;object-fit:contain;background:rgba(255,255,255,0.96);'
            f'padding:4px 10px;border-radius:9px;" />'
            if logo_uri
            else ""
        )

        safe_json = json.dumps(scene_payload, ensure_ascii=False).replace("</", "<\\/")

        return (
            _2D_MASCOT_STUDIO_TEMPLATE
            .replace("__LOGO_HTML__", logo_html)
            .replace("__SCENE_DATA_JSON__", safe_json)
        )

    def _render_2d_segment_clip(
        self,
        *,
        scene_index: int,
        total_scenes: int,
        leccion: Dict[str, Any],
        sc: Dict[str, Any],
        audio_mp3: Path,
        timed_subtitles: List[Dict[str, Any]],
        out_mp4: Path,
        exact_audio_sec: float,
        browser_mgr: BrowserManager,
        logo_uri: str,
        profesor_nombre: str,
        fps: int = 16,
    ) -> float:
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        pad_tail = 0.45
        total_dur = max(2.0, float(exact_audio_sec) + pad_tail)
        frames_dir = out_mp4.parent / f"{out_mp4.stem}_2d_frames"
        frames_dir.mkdir(parents=True, exist_ok=True)

        # Sin tope artificial de 240 frames: cubre el 100% de la duración real del audio
        total_frames = max(24, int(math.ceil(total_dur * fps)))

        scene_html = self._build_2d_scene_document(
            scene_index=scene_index,
            total_scenes=total_scenes,
            leccion=leccion,
            sc=sc,
            timed_subtitles=timed_subtitles,
            logo_uri=logo_uri,
            profesor_nombre=profesor_nombre,
        )

        rendered_count = 0
        context, page = browser_mgr.new_page(viewport={"width": 1920, "height": 1080})
        try:
            page.on("pageerror", lambda err: log.debug(f"[2D JS Error escena {scene_index}] {err}"))
            page.set_content(scene_html, wait_until="domcontentloaded", timeout=45000)
            page.evaluate("() => window.initScene && window.initScene()")
            page.wait_for_function("typeof window.renderAt === 'function'", timeout=10000)

            for idx in range(total_frames):
                current_t = idx / float(fps)
                page.evaluate("([t, d]) => window.renderAt(t, d)", [current_t, total_dur])
                frame_path = frames_dir / f"frame_{idx:05d}.png"
                page.screenshot(path=str(frame_path), type="png")
                rendered_count += 1

            log.info(
                f"   🎬 [Tema {leccion['numero']}] Escena {scene_index}/{total_scenes} "
                f"renderizada en 2D ({rendered_count} frames @ {fps}fps · audio {exact_audio_sec:.1f}s)"
            )
        finally:
            context.close()

        if rendered_count < 10:
            raise RuntimeError(f"Renderizado 2D insuficiente en escena {scene_index} ({rendered_count} frames).")

        # Sincronía perfecta: pad de silencio en audio igual a pad_tail y -t exacto a total_dur
        self._run_ffmpeg(
            [
                "ffmpeg", "-y",
                "-framerate", f"{fps}",
                "-i", str(frames_dir / "frame_%05d.png"),
                "-i", str(audio_mp3),
                "-vf", "fps=24,format=yuv420p",
                "-af", f"apad=pad_dur={pad_tail:.2f},loudnorm=I=-16:TP=-1.5:LRA=11",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                "-t", f"{total_dur:.3f}",
                str(out_mp4),
            ]
        )

        shutil.rmtree(frames_dir, ignore_errors=True)
        return total_dur

    def build_lesson_video(
        self,
        leccion: Dict[str, Any],
        blueprint: Dict[str, Any],
        lesson_dir: Path,
        browser_mgr: BrowserManager,
        profesor_nombre: str = "TecnoCore",
    ) -> Tuple[Path, str]:
        escenas = blueprint.get("escenas_video", [])
        if not escenas:
            raise ValueError("El blueprint no contiene escenas de vídeo.")

        audio_dir = lesson_dir / "audio"
        clips_dir = lesson_dir / "clips"
        clips_dir.mkdir(parents=True, exist_ok=True)
        logo_uri = SiliconValleyPDFEngine.get_logo_data_uri()

        clip_paths: List[Path] = []
        chapters_lines: List[str] = []
        current_time = 0.0
        total_scenes = len(escenas)

        for idx, sc in enumerate(escenas, 1):
            mp3_path = audio_dir / f"voice_{idx:03d}.mp3"
            exact_audio_sec, timed_subtitles = self.synthesize_speech(sc.get("narracion", ""), mp3_path)

            chapters_lines.append(
                f"{format_timestamp(current_time)} - {sc.get('titulo_slide', f'Parte {idx}')}"
            )

            clip_mp4 = clips_dir / f"seg_{idx:03d}.mp4"
            clip_dur = self._render_2d_segment_clip(
                scene_index=idx,
                total_scenes=total_scenes,
                leccion=leccion,
                sc=sc,
                audio_mp3=mp3_path,
                timed_subtitles=timed_subtitles,
                out_mp4=clip_mp4,
                exact_audio_sec=exact_audio_sec,
                browser_mgr=browser_mgr,
                logo_uri=logo_uri,
                profesor_nombre=profesor_nombre,
                fps=16,
            )
            current_time += clip_dur
            clip_paths.append(clip_mp4)

        concat_txt = lesson_dir / "concat.txt"
        with open(concat_txt, "w", encoding="utf-8") as fh:
            for cp in clip_paths:
                escaped_path = str(cp.resolve()).replace("'", "'\\''")
                fh.write(f"file '{escaped_path}'\n")

        final_mp4 = lesson_dir / f"T{leccion['numero']:02d}_{slugify(leccion['titulo'])}.mp4"
        self._run_ffmpeg(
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
            ]
        )

        shutil.rmtree(audio_dir, ignore_errors=True)
        shutil.rmtree(clips_dir, ignore_errors=True)

        return final_mp4, "\n".join(chapters_lines)


# ==============================================================================
# 7. PUBLICADOR BLINDADO DE YOUTUBE DATA API V3 (RESUMABLE + QUOTA SHIELD)
# ==============================================================================

class YouTubePublisher:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._service = None
        self._playlist_id: Optional[str] = None
        self._quota_exhausted: bool = False

    @staticmethod
    def _parse_token_json(raw: str) -> Dict[str, Any]:
        cleaned = raw.strip()
        if cleaned.startswith("{"):
            return json.loads(cleaned)
        decoded = base64.b64decode(cleaned).decode("utf-8")
        return json.loads(decoded)

    def _get_service(self):
        if self._service is not None:
            return self._service

        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        if self.cfg.youtube_token_json:
            info = self._parse_token_json(self.cfg.youtube_token_json)
            info.pop("scopes", None)
            creds = Credentials.from_authorized_user_info(info)
        else:
            creds = Credentials(
                token=None,
                refresh_token=self.cfg.youtube_refresh_token,
                token_uri="https://oauth2.googleapis.com/token",
                client_id=self.cfg.youtube_client_id,
                client_secret=self.cfg.youtube_client_secret,
            )
        if not creds.valid:
            creds.refresh(Request())
        self._service = build("youtube", "v3", credentials=creds, cache_discovery=False)
        return self._service

    def ensure_course_playlist(self, curso_titulo: str, curso_desc: str) -> Optional[str]:
        if self._playlist_id:
            return self._playlist_id
        try:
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
        except Exception as exc:
            log.warning(f"Playlist no disponible (se subirá el vídeo igualmente): {redact_secrets(str(exc))}")
            return None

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
        if self._quota_exhausted:
            return {"status": "quota_exceeded", "video_id": "", "video_url": "", "playlist_url": ""}

        from googleapiclient.http import MediaFileUpload

        try:
            yt = self._get_service()
            playlist_id = self.ensure_course_playlist(
                curso.get("titulo", "Curso TecnoCore"),
                curso.get("descripcion", ""),
            )
            seo = blueprint.get("seo_youtube") or {}
            title = (
                seo.get("titulo_youtube")
                or f"Tema {leccion['numero']:02d}: {leccion['titulo']} | {curso.get('titulo', 'TecnoCore')}"
            )[:98]

            description = (
                f"{seo.get('descripcion_corta', blueprint.get('tldr_ejecutivo', ''))}\n\n"
                f"📚 Curso: {curso.get('titulo', 'TecnoCore Academia')}\n"
                f"🧩 Bloque: {leccion['bloque']} · Tema {leccion['numero']:02d}\n\n"
                f"⏱️ PARTES DE LA CLASE:\n{chapters_text}\n\n"
                f"🚀 Tienes los apuntes en PDF y los 10 retos prácticos listos en TecnoCore Academia.\n"
                f"#TecnoCore #Programacion #Sistemas #AprendePasoAPaso"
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
                _, response = request.next_chunk(num_retries=5)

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

        except Exception as yt_err:
            err_str = redact_secrets(str(yt_err))
            if "quotaExceeded" in err_str or "uploadLimitExceeded" in err_str:
                self._quota_exhausted = True
                log.warning("⚠️ Cuota diaria de YouTube alcanzada. Marcando lecciones restantes como pendientes sin abortar.")
                return {"status": "quota_exceeded", "video_id": "", "video_url": "", "playlist_url": ""}
            log.error(f"⚠️ Error subiendo vídeo a YouTube (se guardan los PDFs igualmente): {err_str}")
            return {"status": "error_youtube", "video_id": "", "video_url": "", "playlist_url": ""}


# ==============================================================================
# 8. NORMALIZADOR DE ENTRADA Y ORQUESTADOR PRINCIPAL DE PRODUCCIÓN
# ==============================================================================

def normalize_lessons(curso_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(curso_data, dict):
        return []

    root = curso_data
    for wrapper in ("curso", "data", "payload"):
        if isinstance(root.get(wrapper), dict) and not any(k in root for k in ("bloques", "lecciones", "temas")):
            root = root[wrapper]

    normalized: List[Dict[str, Any]] = []
    counter = 1

    if isinstance(root.get("bloques"), list):
        for b_idx, bloque in enumerate(root["bloques"], 1):
            if not isinstance(bloque, dict):
                continue
            b_num = int(bloque.get("numero") or bloque.get("orden") or b_idx)
            b_nombre = (
                bloque.get("titulo")
                or bloque.get("nombre")
                or f"Bloque {b_num}"
            )
            items = bloque.get("lecciones") or bloque.get("temas") or []
            for item_idx, item in enumerate(items, 1):
                if isinstance(item, str):
                    normalized.append({
                        "numero": counter,
                        "bloque_numero": b_num,
                        "orden_leccion": item_idx,
                        "bloque": str(b_nombre).strip(),
                        "titulo": item.strip(),
                        "descripcion": "",
                    })
                elif isinstance(item, dict):
                    ord_lec = int(item.get("orden_leccion") or item.get("orden") or item_idx)
                    normalized.append({
                        "numero": int(item.get("numero") or counter),
                        "bloque_numero": int(item.get("bloque_numero") or b_num),
                        "orden_leccion": ord_lec,
                        "bloque": str(b_nombre).strip(),
                        "titulo": (item.get("titulo") or item.get("nombre") or f"Tema {counter}").strip(),
                        "descripcion": (item.get("descripcion") or item.get("resumen") or "").strip(),
                    })
                counter += 1

    elif isinstance(root.get("lecciones"), list) or isinstance(root.get("temas"), list):
        raw_list = root.get("lecciones") or root.get("temas") or []
        block_index_map: Dict[str, int] = {}
        block_lesson_counts: Dict[int, int] = {}

        for item in raw_list:
            if isinstance(item, str):
                b_name = "Bloque General"
                b_num = block_index_map.setdefault(b_name, len(block_index_map) + 1)
                block_lesson_counts[b_num] = block_lesson_counts.get(b_num, 0) + 1
                normalized.append({
                    "numero": counter,
                    "bloque_numero": b_num,
                    "orden_leccion": block_lesson_counts[b_num],
                    "bloque": b_name,
                    "titulo": item.strip(),
                    "descripcion": "",
                })
            elif isinstance(item, dict):
                b_name = (item.get("bloque") or item.get("modulo") or "Bloque General").strip()
                if item.get("bloque_numero") is not None:
                    b_num = int(item["bloque_numero"])
                else:
                    b_num = block_index_map.setdefault(b_name, len(block_index_map) + 1)
                block_lesson_counts[b_num] = block_lesson_counts.get(b_num, 0) + 1
                ord_lec = int(item.get("orden_leccion") or item.get("orden") or block_lesson_counts[b_num])
                normalized.append({
                    "numero": int(item.get("numero") or item.get("orden") or counter),
                    "bloque_numero": b_num,
                    "orden_leccion": ord_lec,
                    "bloque": b_name,
                    "titulo": (item.get("titulo") or item.get("nombre") or f"Tema {counter}").strip(),
                    "descripcion": (item.get("descripcion") or item.get("resumen") or "").strip(),
                })
            counter += 1

    nums = [x["numero"] for x in normalized]
    if len(nums) != len(set(nums)):
        for idx, item in enumerate(normalized, 1):
            item["numero"] = idx
    else:
        normalized.sort(key=lambda x: x["numero"])

    # Garantizar unicidad de pares (bloque_numero, orden_leccion)
    seen_pos = set()
    for item in normalized:
        b_num = int(item.get("bloque_numero") or 1)
        o_lec = int(item.get("orden_leccion") or item["numero"])
        while (b_num, o_lec) in seen_pos:
            o_lec += 1
        seen_pos.add((b_num, o_lec))
        item["bloque_numero"] = b_num
        item["orden_leccion"] = o_lec

    return normalized


class CoursePipelineOrchestrator:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.db = SupabaseShield(cfg) if not cfg.dry_run else None
        self.ai = GeminiArchitect(cfg.gemini_api_key, models=cfg.gemini_models) if not cfg.dry_run else None
        self.studio = SiliconValleyVideoStudio(voice_name=cfg.voice_name, cache_dir=cfg.work_root)
        self.yt = YouTubePublisher(cfg) if cfg.has_youtube and not cfg.dry_run else None
        self.course_dir = cfg.work_root / slugify(cfg.curso_id)

    def _hydrate_course_from_supabase(self) -> Dict[str, Any]:
        curso = dict(self.cfg.curso_data)
        for wrapper in ("curso", "data", "payload"):
            if isinstance(curso.get(wrapper), dict):
                inner = curso.pop(wrapper)
                for k, v in inner.items():
                    curso.setdefault(k, v)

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
            log.warning(f"No se pudo hidratar metadatos extra desde Supabase: {redact_secrets(str(exc))}")
        return curso

    def _resolve_course_profesor(self, curso: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
        if not self.db:
            return None, []

        todos_profesores = self.db.fetch_profesores()
        hint = (
            curso.get("profesor_id")
            or curso.get("docente_id")
            or curso.get("instructor_id")
            or curso.get("profesor")
            or curso.get("docente")
        )
        titular = self.db.resolve_profesor(hint)
        if titular and isinstance(titular.get("id"), int):
            curso["profesor_id"] = titular["id"]
            log.info(
                f"👨‍🏫 Profesor titular asignado desde Supabase: "
                f"ID={titular['id']} ({titular.get('nombre') or titular.get('name')})"
            )
        return titular, todos_profesores

    def _should_skip_lesson(self, leccion: Dict[str, Any]) -> Tuple[bool, Optional[Dict[str, Any]]]:
        if self.cfg.force_regenerate or not self.db:
            return False, None
        row = self.db.find_existing_lesson(
            self.cfg.curso_id,
            leccion["numero"],
            bloque_numero=leccion.get("bloque_numero"),
            orden_leccion=leccion.get("orden_leccion"),
        )
        if not row:
            return False, None
        has_pdfs = bool(row.get("pdf_teoria_url") or row.get("apuntes_url")) and bool(
            row.get("pdf_ejercicios_url") or row.get("boletin_url")
        )
        has_video = bool(row.get("video_url"))
        if self.cfg.retry_videos:
            if has_pdfs and has_video:
                return True, row
            return False, row
        if str(row.get("estado") or "").lower() in ("completado", "publicado", "disponible", "activo", "listo") and has_pdfs:
            if self.cfg.skip_video or has_video:
                return True, row
        return False, row

    def run(self) -> None:
        start_ts = time.time()
        log.info("====================================================================")
        log.info("  TECNOCORE ACADEMIA · GENERADOR DE CURSOS v6.0 (2D + MASCOTA)")
        log.info(f"  Curso ID: {self.cfg.curso_id}")
        log.info("====================================================================")

        self.cfg.preflight_check()

        if self.cfg.dry_run:
            log.info("Modo --dry-run activo: verificando normalizador y dependencias locales...")
            sample = normalize_lessons(
                self.cfg.curso_data
                or {
                    "titulo": "Curso Prueba",
                    "bloques": [{"titulo": "Bloque 1", "temas": ["Primeros pasos"]}],
                }
            )
            log.info(f"Dry-run OK. Lecciones detectadas: {len(sample)}")
            return

        assert self.db and self.ai
        self.course_dir.mkdir(parents=True, exist_ok=True)
        curso = self._hydrate_course_from_supabase()
        profesor_titular, todos_profesores = self._resolve_course_profesor(curso)
        profe_ctx = GeminiArchitect.format_profesor_context(profesor_titular, todos_profesores)
        profesor_nombre = (
            (profesor_titular or {}).get("nombre")
            or (profesor_titular or {}).get("name")
            or "Equipo TecnoCore"
        )
        profesor_id_int = (profesor_titular or {}).get("id")

        lecciones = normalize_lessons(curso)

        if not lecciones:
            raise ValueError("No se encontraron lecciones/temas en curso_json ni en la fila de Supabase.")

        total_lecciones = len(lecciones)
        curso_slug = slugify(curso.get("titulo") or self.cfg.curso_id)

        with BrowserManager() as browser_mgr:
            # ------------------------------------------------------------------
            # FASE 1: HOJA DE RUTA / MAPA DEL TESORO DEL CURSO
            # ------------------------------------------------------------------
            mapa_url = curso.get("mapa_tesoro_url") or curso.get("guia_url") or ""
            if not mapa_url or self.cfg.force_regenerate:
                self.db.report_progress(
                    self.cfg.curso_id,
                    5,
                    "Preparando la hoja de ruta del curso con mucho cariño...",
                )
                mapa_data = self.ai.generar_mapa_tesoro_data(curso, lecciones, profe_ctx)
                mapa_pdf = self.course_dir / f"Mapa_del_Tesoro_{curso_slug}.pdf"
                SiliconValleyPDFEngine.build_mapa_tesoro_pdf(
                    curso, lecciones, mapa_data, mapa_pdf, browser_mgr, profesor_nombre=profesor_nombre
                )
                mapa_url = self.db.upload_file(
                    self.cfg.bucket_apuntes,
                    f"{curso_slug}/00_Mapa_del_Tesoro_{curso_slug}.pdf",
                    mapa_pdf,
                    "application/pdf",
                )
                extra_mapa: Dict[str, Any] = {"mapa_tesoro_url": mapa_url, "guia_url": mapa_url}
                if isinstance(profesor_id_int, int):
                    extra_mapa["profesor_id"] = profesor_id_int
                self.db.report_progress(
                    self.cfg.curso_id,
                    10,
                    "Hoja de ruta lista en la nube. ¡Empezamos con los temas!",
                    extra=extra_mapa,
                )
            else:
                self.db.report_progress(
                    self.cfg.curso_id,
                    10,
                    "Hoja de ruta lista. ¡Empezamos con los temas!",
                )

            # ------------------------------------------------------------------
            # FASE 2: PRODUCCIÓN DE CADA LECCIÓN (TEORÍA + LAB + VÍDEO 2D + YT)
            # ------------------------------------------------------------------
            playlist_url_global = curso.get("playlist_youtube_url") or ""

            for idx, leccion in enumerate(lecciones, 1):
                if _RUNTIME_STATE.get("interrupted"):
                    raise KeyboardInterrupt("Ejecución interrumpida por señal externa.")

                num = leccion["numero"]
                b_num = leccion["bloque_numero"]
                o_lec = leccion["orden_leccion"]

                if self.cfg.only_lesson is not None and num != self.cfg.only_lesson:
                    continue

                base_pct = 10 + int(((idx - 1) / total_lecciones) * 85)
                titulo_lec = leccion["titulo"]
                lec_slug = slugify(titulo_lec)

                skip, existing_row = self._should_skip_lesson(leccion)
                if skip:
                    log.info(f"[SKIP] Lección {num:02d} ('{titulo_lec}') ya completada anteriormente.")
                    continue

                lesson_dir = self.course_dir / f"tema_{num:02d}_{lec_slug}"
                lesson_dir.mkdir(parents=True, exist_ok=True)

                try:
                    # 2.1 Blueprint, Guion cercano y Pizarra 2D
                    self.db.report_progress(
                        self.cfg.curso_id,
                        base_pct + 1,
                        f"[{idx}/{total_lecciones}] Diseñando guion cercano y pizarra 2D de '{titulo_lec}'...",
                    )
                    blueprint = self.ai.generar_blueprint_y_guion_video(
                        curso, leccion, total_lecciones, profe_ctx
                    )

                    existing_teoria = (existing_row or {}).get("pdf_teoria_url") or (existing_row or {}).get("apuntes_url")
                    existing_boletin = (existing_row or {}).get("pdf_ejercicios_url") or (existing_row or {}).get("boletin_url")

                    # 2.2 Apuntes completos
                    if existing_teoria and not self.cfg.force_regenerate:
                        teoria_url = existing_teoria
                    else:
                        self.db.report_progress(
                            self.cfg.curso_id,
                            base_pct + 2,
                            f"[{idx}/{total_lecciones}] Escribiendo apuntes claros y ejemplos de '{titulo_lec}'...",
                        )
                        teoria = self.ai.generar_teoria_profunda(curso, leccion, blueprint, profe_ctx)
                        teoria_pdf = lesson_dir / f"T{num:02d}_Teoria_{lec_slug}.pdf"
                        SiliconValleyPDFEngine.build_teoria_pdf(
                            curso,
                            leccion,
                            blueprint,
                            teoria,
                            teoria_pdf,
                            browser_mgr,
                            profesor_nombre=profesor_nombre,
                        )
                        teoria_url = self.db.upload_file(
                            self.cfg.bucket_apuntes,
                            f"{curso_slug}/T{num:02d}_Teoria_{lec_slug}.pdf",
                            teoria_pdf,
                            "application/pdf",
                        )

                    # 2.3 Boletín de 10 retos + Solucionario
                    if existing_boletin and not self.cfg.force_regenerate:
                        boletin_url = existing_boletin
                    else:
                        self.db.report_progress(
                            self.cfg.curso_id,
                            base_pct + 3,
                            f"[{idx}/{total_lecciones}] Creando los 10 retos prácticos y soluciones de '{titulo_lec}'...",
                        )
                        boletin = self.ai.generar_boletin_laboratorio(curso, leccion, profe_ctx)
                        boletin_pdf = lesson_dir / f"T{num:02d}_Ejercicios_{lec_slug}.pdf"
                        SiliconValleyPDFEngine.build_boletin_pdf(
                            curso,
                            leccion,
                            boletin,
                            boletin_pdf,
                            browser_mgr,
                            profesor_nombre=profesor_nombre,
                        )
                        boletin_url = self.db.upload_file(
                            self.cfg.bucket_boletines,
                            f"{curso_slug}/T{num:02d}_Ejercicios_{lec_slug}.pdf",
                            boletin_pdf,
                            "application/pdf",
                        )

                    # 2.4 Checkpoint de PDFs en Supabase ANTES de subir vídeo a YouTube
                    slug_base = slugify(titulo_lec, max_len=45) or f"leccion-{num}"
                    video_url = "" if self.cfg.force_regenerate else ((existing_row or {}).get("video_url") or "")
                    youtube_id = "" if self.cfg.force_regenerate else ((existing_row or {}).get("youtube_id") or "")
                    youtube_status = "pendiente" if not video_url else ((existing_row or {}).get("youtube_estado") or "uploaded")

                    base_lesson_payload: Dict[str, Any] = {
                        "curso_id": self.cfg.curso_id,
                        "numero": num,
                        "orden": num,
                        "numero_leccion": num,
                        "bloque_numero": b_num,
                        "orden_leccion": o_lec,
                        "bloque": leccion["bloque"],
                        "titulo": titulo_lec,
                        "slug": f"t{num:02d}-{slug_base}",
                        "descripcion": blueprint.get("tldr_ejecutivo", leccion.get("descripcion", "")),
                        "pdf_teoria_url": teoria_url,
                        "apuntes_url": teoria_url,
                        "pdf_ejercicios_url": boletin_url,
                        "boletin_url": boletin_url,
                        "video_url": video_url,
                        "youtube_id": youtube_id,
                        "youtube_estado": youtube_status,
                        "estado": "publicado",
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                    }
                    if isinstance(profesor_id_int, int):
                        base_lesson_payload["profesor_id"] = profesor_id_int

                    self.db.upsert_lesson_safe(
                        self.cfg.curso_id,
                        num,
                        base_lesson_payload,
                        bloque_numero=b_num,
                        orden_leccion=o_lec,
                    )

                    # 2.5 Vídeo 2D Full HD con Mascota TecnoCore + Miniatura + YouTube
                    if not self.cfg.skip_video and not video_url:
                        self.db.report_progress(
                            self.cfg.curso_id,
                            base_pct + 4,
                            f"[{idx}/{total_lecciones}] Renderizando clase 2D con mascota TecnoCore y voz sincronizada de '{titulo_lec}'...",
                        )
                        thumb_jpg = lesson_dir / f"T{num:02d}_Thumb_{lec_slug}.jpg"
                        self.studio.render_thumbnail(
                            curso,
                            leccion,
                            blueprint,
                            thumb_jpg,
                            browser_mgr,
                            profesor_nombre=profesor_nombre,
                        )
                        video_mp4, chapters_text = self.studio.build_lesson_video(
                            leccion,
                            blueprint,
                            lesson_dir,
                            browser_mgr,
                            profesor_nombre=profesor_nombre,
                        )

                        if self.yt:
                            self.db.report_progress(
                                self.cfg.curso_id,
                                base_pct + 5,
                                f"[{idx}/{total_lecciones}] Subiendo clase 2D a YouTube...",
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

                            base_lesson_payload["video_url"] = video_url
                            base_lesson_payload["youtube_id"] = youtube_id
                            base_lesson_payload["youtube_estado"] = youtube_status
                            base_lesson_payload["updated_at"] = datetime.now(timezone.utc).isoformat()

                            self.db.upsert_lesson_safe(
                                self.cfg.curso_id,
                                num,
                                base_lesson_payload,
                                bloque_numero=b_num,
                                orden_leccion=o_lec,
                            )

                    log.info(f"✅ Lección {num:02d} ('{titulo_lec}') lista y publicada.")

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
        if isinstance(profesor_id_int, int):
            final_extra["profesor_id"] = profesor_id_int
        if playlist_url_global:
            final_extra["playlist_youtube_url"] = playlist_url_global

        self.db.report_progress(
            self.cfg.curso_id,
            100,
            f"¡Curso completado al 100% en {format_timestamp(elapsed)}! Ya tienes todos los apuntes, retos y vídeos 2D listos.",
            estado="completado",
            extra=final_extra,
        )
        shutil.rmtree(self.course_dir, ignore_errors=True)
        log.info(f"🎉 PIPELINE FINALIZADO EN {format_timestamp(elapsed)}")


# ==============================================================================
# 9. MANEJO DE SEÑALES Y PUNTO DE ENTRADA PRINCIPAL
# ==============================================================================

def _install_signal_handlers() -> None:
    def _handle_signal(signum, frame):
        sig_name = signal.Signals(signum).name
        log.warning(f"⚠️ Señal {sig_name} recibida. Guardando estado en Supabase antes de salir...")
        _RUNTIME_STATE["interrupted"] = True
        pct = _RUNTIME_STATE.get("last_progress", 0)
        emergency_report_status(
            "interrumpido",
            f"Ejecución detenida ({sig_name}) en progreso {pct}%. Relanza el workflow para continuar desde donde se quedó.",
        )
        sys.exit(143 if signum == signal.SIGTERM else 130)

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)


def main(argv: Optional[List[str]] = None) -> int:
    _install_signal_handlers()
    try:
        cfg = Config.from_cli_and_env(argv)
        orchestrator = CoursePipelineOrchestrator(cfg)
        orchestrator.run()
        return 0
    except KeyboardInterrupt as k_exc:
        log.warning(f"Ejecución interrumpida: {k_exc}")
        return 130
    except Exception as exc:
        safe_err = redact_secrets(str(exc))
        log.critical(f"ERROR FATAL EN GENERADOR DE CURSOS: {safe_err}")
        traceback.print_exc()
        emergency_report_status("error", f"Fallo en pipeline: {safe_err}")
        return 1


if __name__ == "__main__":
    sys.exit(main())