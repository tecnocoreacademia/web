#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE ACADEMIA — GENERADOR AUTÓNOMO DE CURSOS CERCANO Y BLINDADO (v5.0)
  Archivo: scripts/generar_curso_ia.py
  Arquitectura Blindada para Producción y GitHub Actions:
    1. Preflight, Secret Masking & Signal Shield:
       - Enmascaramiento automático de credenciales en logs y tracebacks.
       - Captura de SIGTERM/SIGINT con guardado limpio del estado en Supabase.
    2. SupabaseShield + Resolución Real de Profesores + Upsert Posicional:
       - Resuelve profesores reales de `public.profesores` a su `id` entero.
       - Maneja `(curso_id, bloque_numero, orden_leccion)` con merge-duplicates
         y auto-curación ante errores 23505, 23502 y 23514.
    3. GeminiArchitect (Tono Cercano + Director de Escenas 3D):
       - Contenido natural de tú a tú + guion gráfico 3D literal por escena.
    4. Shared Chromium Pool (WebGL SwiftShader) + VideoStudio 3D Full-Screen + YT.
================================================================================
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import logging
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
        parser = argparse.ArgumentParser(description="TecnoCore Course Generator v5.0")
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
            f"Vídeo: {'OFF' if self.skip_video else 'ON'} | "
            f"YouTube: {'ON' if self.has_youtube else 'OFF'}"
        )


# ==============================================================================
# 2B. GESTOR COMPARTIDO DE CHROMIUM (PLAYWRIGHT POOL CON WEBGL HABILITADO)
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
                "--enable-webgl",
                "--ignore-gpu-blocklist",
                "--use-gl=angle",
                "--use-angle=swiftshader",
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

    def render_html_to_png(self, html_str: str, out_png: Path, width: int = 1920, height: int = 1080) -> Path:
        out_png.parent.mkdir(parents=True, exist_ok=True)
        context, page = self.new_page(viewport={"width": width, "height": height})
        try:
            page.set_content(html_str, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(120)
            page.screenshot(path=str(out_png), type="png")
        finally:
            context.close()
        return out_png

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
# 4. MOTOR PEDAGÓGICO CERCANO CON GEMINI (AMIGO CERCANO + DIRECTOR 3D VISUAL)
# ==============================================================================
class GeminiArchitect:
    """
    Orquestador de generación curricular de TecnoCore Academia con tono súper
    natural, cercano, amigable y de tú a tú, y dirección de arte 3D literal
    sincronizada con la voz en cada escena.
    """

    FRIENDLY_SYSTEM_PROMPT = """
Eres el profesor y director creativo 3D de TecnoCore Academia. Tu forma de comunicar es SÚPER NATURAL, SÚPER CERCANA, AMIGABLE Y DE TÚ A TÚ, como un amigo cercano que domina la informática y se sienta contigo a tomar un café para explicártelo todo claro, sin rodeos y con buen rollo.

REGLAS DE ESTILO Y CERCANÍA (OBLIGATORIAS EN TODO EL TEXTO):
1. HABLA DE TÚ A TÚ COMO UN COLEGA CERCANO: Usa un español natural, cálido, directo y conversacional ("Fíjate en esto...", "Ojo aquí, que este fallo le pasa a todo el mundo al principio...", "Tranquilo, que parece un lío pero en cuanto veas este ejemplo lo vas a pillar volando", "Vamos al lío"). Prohibido sonar robótico, académico distante o corporativo.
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
Genera la **GUÍA VISUAL, EL GUION DE VÍDEO (9-11 MINUTOS) Y LA DIRECCIÓN DE ESCENAS 3D LITERALES** para esta lección de TecnoCore Academia.

PROFESORES REALES EN LA BASE DE DATOS:
{profe_ctx}

CONTEXTO DE LA CLASE:
- Curso: {curso.get('titulo')}
- Bloque: {leccion['bloque']}
- Lección {leccion['numero']} de {total_lecciones}: {leccion['titulo']}
- Descripción: {leccion.get('descripcion', '')}

INSTRUCCIONES CLAVE PARA EL TONO Y EL GUION DE VOZ:
- Todo el texto y la narración deben sonar **100% naturales, cercanos, amigables y de tú a tú**, como un amigo cercano que te explica la clase con ganas y claridad.
- Crea exactamente **13 escenas** diseñadas para durar entre **9 y 11 minutos** en total (cada escena lleva una `narracion` natural y fluida de **95 a 125 palabras**).
- En la escena 1, saluda al alumno de tú a tú con cercanía usando el nombre real del profesor titular de la base de datos.

REGLAS OBLIGATORIAS DE DIRECCIÓN 3D (`escena_3d` EN CADA ESCENA):
- **PROHIBIDO** poner figuras abstractas girando de adorno (nada de cubos, esferas o nudos sin sentido detrás de texto).
- **TODO LO QUE DIGA LA VOZ SE CONSTRUYE EN 3D A PANTALLA COMPLETA:** Diseña una maqueta 3D real en cada escena que represente literalmente lo que explica `narracion`.
  - Ejemplo si hablas del interior de un PC: monta `pc_case`, `motherboard`, `cpu_chip`, `ram_stick`, `gpu_card`, `ssd_drive`, `psu_unit`, `cooling_fan` en sus posiciones reales, con `animacion: "ensamblar"` para que encajen en su sitio y `flujos` de pulsos de luz viajando de la RAM a la CPU.
  - Ejemplo si hablas de redes/servidores/Linux/código: monta `server_rack`, `router_box`, `firewall_wall`, `cloud_node`, `database_cyl`, `memory_cell`, `disk_platter`, `terminal_screen`, `lock_key`, `gear`, `packet_orb` con `flujos` animados entre ellos.
- **MODELOS 3D DISPONIBLES** (usa estos exactos en `objetos[].modelo`):
  `pc_case`, `motherboard`, `cpu_chip`, `ram_stick`, `gpu_card`, `ssd_drive`, `psu_unit`, `cooling_fan`, `server_rack`, `router_box`, `firewall_wall`, `cloud_node`, `database_cyl`, `memory_cell`, `disk_platter`, `terminal_screen`, `lock_key`, `gear`, `packet_orb`, `chip_generic`, `box_plate`.
- **ANIMACIONES DISPONIBLES** (`objetos[].animacion`):
  `ensamblar` (entra y encaja en su posición), `pulsar` (late con brillo), `girar` (gira ventilador/engranaje/plato), `flotar` (levita suavemente), `resaltar` (brillo intenso protagonista), `estatico`.
- **CÁMARA DINÁMICA (`camara`):** Mueve la cámara desde un plano general (`desde: [x, y, z]`) hasta un primer plano de la pieza protagonista (`hasta: [x, y, z]`) mirando hacia `mirar_a: [x, y, z]` (coordenadas típicas entre -5 y +8).
- Incluye un `svg_diagrama` válido (viewBox='0 0 860 320', fondo `#0b1120`, acentos `#38bdf8`, `#818cf8`, `#34d399`, texto blanco claro) para los apuntes PDF.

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
      "layout": "title_hero",
      "titulo_slide": "Título corto de la escena (máx 7 palabras)",
      "subtitulo_slide": "Subtítulo claro",
      "bullets": ["Idea clave 1", "Idea clave 2", "Idea clave 3"],
      "codigo_o_terminal": "# Comando o código corto si aplica o vacío",
      "metrica_destacada": "Dato o truco clave",
      "escena_3d": {{
        "entorno": "hardware_pc | red_servidores | sistema_archivos | memoria_cpu | base_datos | codigo_pipeline | ciberseguridad | nube_cluster",
        "objetos": [
          {{
            "id": "obj_1",
            "modelo": "motherboard",
            "etiqueta": "Placa Base · Autopista de datos",
            "pos": [0, 0.2, 0],
            "escala": [1.0, 1.0, 1.0],
            "rotacion": [0, 0, 0],
            "color": "#10b981",
            "animacion": "ensamblar",
            "destacado": true
          }}
        ],
        "flujos": [
          {{
            "desde": [-1.8, 0.6, 0],
            "hasta": [1.8, 0.6, 0],
            "color": "#38bdf8",
            "etiqueta": "Flujo de datos"
          }}
        ],
        "camara": {{
          "desde": [0.0, 3.6, 7.2],
          "hasta": [1.8, 2.5, 5.4],
          "mirar_a": [0.0, 0.4, 0.0]
        }}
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
# 6. ESTUDIO DE VÍDEO 1080P CON ESCENAS 3D LITERALES + MULTI-TTS + FFMPEG
# ==============================================================================


_THREEJS_SCENE_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8" />
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1920px;
    height: 1080px;
    overflow: hidden;
    background: #030712;
    color: #f8fafc;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    position: relative;
  }
  #webgl-canvas, #fallback-canvas {
    position: absolute;
    inset: 0;
    width: 1920px;
    height: 1080px;
    display: block;
    z-index: 1;
  }
  #fallback-canvas { display: none; }
  .vignette {
    position: absolute;
    inset: 0;
    background: radial-gradient(circle at 50% 45%, rgba(3,7,18,0) 48%, rgba(2,6,23,0.72) 100%);
    pointer-events: none;
    z-index: 2;
  }
  .hud-top {
    position: absolute;
    top: 34px;
    left: 52px;
    right: 52px;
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
    background: rgba(6, 12, 28, 0.82);
    border: 1px solid rgba(56, 189, 248, 0.35);
    padding: 12px 22px;
    border-radius: 16px;
    box-shadow: 0 12px 32px rgba(0,0,0,0.45);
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
    background: rgba(6, 12, 28, 0.82);
    border: 1px solid rgba(148, 163, 184, 0.3);
    color: #7dd3fc;
    font-family: 'JetBrains Mono', monospace;
    font-weight: 700;
    font-size: 18px;
    padding: 10px 18px;
    border-radius: 999px;
  }
  #labels-layer {
    position: absolute;
    inset: 0;
    z-index: 8;
    pointer-events: none;
  }
  .pin-3d {
    position: absolute;
    transform: translate(-50%, -115%);
    display: flex;
    flex-direction: column;
    align-items: center;
  }
  .pin-badge {
    background: rgba(5, 11, 26, 0.9);
    border: 1.5px solid #38bdf8;
    color: #f8fafc;
    font-family: 'JetBrains Mono', monospace;
    font-size: 18px;
    font-weight: 700;
    padding: 7px 15px;
    border-radius: 10px;
    white-space: nowrap;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.65);
  }
  .pin-badge.highlight {
    border-color: #34d399;
    background: rgba(6, 28, 26, 0.94);
    color: #a7f3d0;
    font-size: 20px;
    box-shadow: 0 0 24px rgba(52, 211, 153, 0.45);
  }
  .pin-stem {
    width: 2px;
    height: 22px;
    background: linear-gradient(to bottom, #38bdf8, rgba(56,189,248,0.15));
  }
  .pin-dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: #38bdf8;
    box-shadow: 0 0 12px #38bdf8;
  }
  .code-floating {
    position: absolute;
    top: 122px;
    right: 52px;
    z-index: 9;
    max-width: 620px;
    background: rgba(2, 6, 23, 0.88);
    border: 1px solid rgba(52, 211, 153, 0.45);
    border-radius: 14px;
    padding: 16px 20px;
    box-shadow: 0 16px 40px rgba(0,0,0,0.6);
  }
  .code-floating-head {
    font-family: 'JetBrains Mono', monospace;
    font-size: 13px;
    color: #38bdf8;
    font-weight: 800;
    margin-bottom: 8px;
    letter-spacing: 0.05em;
  }
  .code-floating pre {
    font-family: 'JetBrains Mono', monospace;
    font-size: 17px;
    line-height: 1.42;
    color: #34d399;
    white-space: pre-wrap;
  }
  .hud-bottom {
    position: absolute;
    bottom: 28px;
    left: 110px;
    right: 110px;
    z-index: 10;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 14px;
  }
  .subtitle-box {
    background: rgba(3, 7, 18, 0.88);
    border: 1px solid rgba(148, 163, 184, 0.28);
    padding: 16px 32px;
    border-radius: 16px;
    font-size: 27px;
    font-weight: 600;
    line-height: 1.38;
    color: #f8fafc;
    text-align: center;
    max-width: 1580px;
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
  <canvas id="webgl-canvas" width="1920" height="1080"></canvas>
  <canvas id="fallback-canvas" width="1920" height="1080"></canvas>
  <div class="vignette"></div>

  <div class="hud-top">
    <div class="hud-left">
      <span class="hud-pill">TECNOCORE 3D</span>
      <span class="hud-title" id="hud-title"></span>
    </div>
    <div class="hud-right">
      __LOGO_HTML__
      <span class="hud-step" id="hud-step"></span>
    </div>
  </div>

  __FLOATING_CODE_HTML__

  <div id="labels-layer"></div>

  <div class="hud-bottom">
    <div class="subtitle-box" id="subtitle-text"></div>
    <div class="progress-bar"><div class="progress-fill" id="progress-fill"></div></div>
  </div>

  <script>
    const SCENE_DATA = __SCENE_DATA_JSON__;

    window.initScene = function() {
      document.getElementById("hud-title").textContent = SCENE_DATA.title || "Clase Visual 3D";
      document.getElementById("hud-step").textContent = SCENE_DATA.stepLabel || "ESCENA 3D";

      const subtitleChunks = SCENE_DATA.subtitleChunks || [SCENE_DATA.fallbackSubtitle || ""];
      const subtitleEl = document.getElementById("subtitle-text");
      const progressEl = document.getElementById("progress-fill");
      const labelsLayer = document.getElementById("labels-layer");

      function easeInOutCubic(t) {
        return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      }

      function updateHud(p) {
        const chunkIdx = Math.min(subtitleChunks.length - 1, Math.floor(p * subtitleChunks.length));
        subtitleEl.textContent = subtitleChunks[chunkIdx] || "";
        progressEl.style.width = (p * 100).toFixed(2) + "%";
      }

      function setupFallback2D() {
        const wgl = document.getElementById("webgl-canvas");
        const fb = document.getElementById("fallback-canvas");
        wgl.style.display = "none";
        fb.style.display = "block";
        const ctx = fb.getContext("2d");
        const objs = SCENE_DATA.objetos || [];
        const flows = SCENE_DATA.flujos || [];

        const labelNodes = objs.map((obj) => {
          if (!obj.etiqueta) return null;
          const el = document.createElement("div");
          el.className = "pin-3d";
          el.innerHTML = `<div class="pin-badge ${obj.destacado ? "highlight" : ""}">${obj.etiqueta}</div><div class="pin-stem"></div><div class="pin-dot"></div>`;
          labelsLayer.appendChild(el);
          return el;
        });

        function isoProject(pos, p) {
          const x = Number((pos && pos[0]) || 0);
          const y = Number((pos && pos[1]) || 0);
          const z = Number((pos && pos[2]) || 0);
          const ang = (p - 0.5) * 0.25;
          const rx = x * Math.cos(ang) - z * Math.sin(ang);
          const rz = x * Math.sin(ang) + z * Math.cos(ang);
          const sx = 960 + (rx - rz * 0.55) * 185;
          const sy = 560 + (rz * 0.42 - y * 0.85) * 145;
          return { x: sx, y: sy };
        }

        window.renderAt = function(progress) {
          const p = Math.max(0, Math.min(1, Number(progress) || 0));
          ctx.fillStyle = "#050a18";
          ctx.fillRect(0, 0, 1920, 1080);

          // Rejilla isométrica
          ctx.strokeStyle = "rgba(56, 189, 248, 0.12)";
          ctx.lineWidth = 1.5;
          for (let g = -6; g <= 6; g++) {
            const a1 = isoProject([g, 0, -5], p);
            const b1 = isoProject([g, 0, 5], p);
            ctx.beginPath(); ctx.moveTo(a1.x, a1.y); ctx.lineTo(b1.x, b1.y); ctx.stroke();
            const a2 = isoProject([-5, 0, g], p);
            const b2 = isoProject([5, 0, g], p);
            ctx.beginPath(); ctx.moveTo(a2.x, a2.y); ctx.lineTo(b2.x, b2.y); ctx.stroke();
          }

          // Flujos de datos
          for (const fl of flows) {
            const p1 = isoProject(fl.desde, p);
            const p2 = isoProject(fl.hasta, p);
            ctx.strokeStyle = fl.color || "#38bdf8";
            ctx.lineWidth = 4;
            ctx.beginPath();
            ctx.moveTo(p1.x, p1.y);
            ctx.quadraticCurveTo((p1.x + p2.x) / 2, Math.min(p1.y, p2.y) - 85, p2.x, p2.y);
            ctx.stroke();

            const u = (p * 2.5) % 1;
            const px = (1 - u) * (1 - u) * p1.x + 2 * (1 - u) * u * ((p1.x + p2.x) / 2) + u * u * p2.x;
            const py = (1 - u) * (1 - u) * p1.y + 2 * (1 - u) * u * (Math.min(p1.y, p2.y) - 85) + u * u * p2.y;
            ctx.fillStyle = "#ffffff";
            ctx.beginPath(); ctx.arc(px, py, 8, 0, Math.PI * 2); ctx.fill();
          }

          // Bloques isométricos 3D
          objs.forEach((obj, idx) => {
            const pt = isoProject(obj.pos, p);
            const pulse = 1 + Math.sin(p * Math.PI * 4 + idx) * 0.05;
            const w = 150 * pulse;
            const h = 72 * pulse;
            const col = obj.color || "#38bdf8";

            ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
            ctx.strokeStyle = col;
            ctx.lineWidth = obj.destacado ? 4 : 2.5;
            ctx.beginPath();
            ctx.moveTo(pt.x, pt.y - h);
            ctx.lineTo(pt.x + w, pt.y - h * 0.45);
            ctx.lineTo(pt.x + w, pt.y + h * 0.35);
            ctx.lineTo(pt.x, pt.y + h * 0.9);
            ctx.lineTo(pt.x - w, pt.y + h * 0.35);
            ctx.lineTo(pt.x - w, pt.y - h * 0.45);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();

            const el = labelNodes[idx];
            if (el) {
              el.style.left = Math.max(150, Math.min(1770, pt.x)).toFixed(1) + "px";
              el.style.top = Math.max(150, Math.min(880, pt.y - h * 0.65)).toFixed(1) + "px";
            }
          });

          updateHud(p);
        };

        window.renderAt(0);
      }

      if (typeof THREE === "undefined") {
        setupFallback2D();
        return;
      }

      try {
        const canvas = document.getElementById("webgl-canvas");
        const renderer = new THREE.WebGLRenderer({
          canvas: canvas,
          antialias: false,
          alpha: false,
          preserveDrawingBuffer: true
        });
        renderer.setSize(1920, 1080, false);
        renderer.setPixelRatio(1);

        const scene = new THREE.Scene();
        const bgColors = {
          hardware_pc: 0x050a18,
          red_servidores: 0x040b1a,
          sistema_archivos: 0x060919,
          memoria_cpu: 0x050817,
          base_datos: 0x040d19,
          codigo_pipeline: 0x060a1a,
          ciberseguridad: 0x0d0614,
          nube_cluster: 0x040c1d
        };
        const bgHex = bgColors[SCENE_DATA.entorno] || 0x050a18;
        scene.background = new THREE.Color(bgHex);
        scene.fog = new THREE.FogExp2(bgHex, 0.032);

        const camera = new THREE.PerspectiveCamera(42, 1920 / 1080, 0.1, 120);

        scene.add(new THREE.AmbientLight(0xdbeafe, 0.9));
        scene.add(new THREE.HemisphereLight(0x7dd3fc, 0x0f172a, 0.9));

        const keyLight = new THREE.DirectionalLight(0xffffff, 1.8);
        keyLight.position.set(8, 12, 9);
        scene.add(keyLight);

        const rimCyan = new THREE.PointLight(0x38bdf8, 3.2, 30);
        rimCyan.position.set(-7, 5, 6);
        scene.add(rimCyan);

        const rimPurple = new THREE.PointLight(0x818cf8, 2.8, 30);
        rimPurple.position.set(7, 4, -6);
        scene.add(rimPurple);

        const gridHelper = new THREE.GridHelper(28, 28, 0x1e3a5f, 0x0f1f38);
        gridHelper.position.y = -0.02;
        scene.add(gridHelper);

        const floorMesh = new THREE.Mesh(
          new THREE.PlaneGeometry(36, 36),
          new THREE.MeshStandardMaterial({ color: 0x040814, roughness: 0.75, metalness: 0.25 })
        );
        floorMesh.rotation.x = -Math.PI / 2;
        floorMesh.position.y = -0.03;
        scene.add(floorMesh);

        function makeMat(hexColor, metalness = 0.55, roughness = 0.3, emissiveIntensity = 0.22) {
          const c = new THREE.Color(hexColor || "#38bdf8");
          return new THREE.MeshStandardMaterial({
            color: c,
            metalness: metalness,
            roughness: roughness,
            emissive: c,
            emissiveIntensity: emissiveIntensity
          });
        }

        function addEdges(mesh, colorHex = 0x7dd3fc, opacity = 0.35) {
          const edges = new THREE.EdgesGeometry(mesh.geometry);
          const line = new THREE.LineSegments(
            edges,
            new THREE.LineBasicMaterial({ color: colorHex, transparent: true, opacity: opacity })
          );
          mesh.add(line);
        }

        function createHardwareModel(spec) {
          const g = new THREE.Group();
          const col = spec.color || "#38bdf8";
          const modelo = (spec.modelo || "chip_generic").toLowerCase();
          const rotors = [];
          const glowMeshes = [];

          if (modelo === "pc_case") {
            const frame = new THREE.Mesh(
              new THREE.BoxGeometry(3.4, 3.8, 1.9),
              new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.7, roughness: 0.3, transparent: true, opacity: 0.28 })
            );
            frame.position.y = 1.9;
            addEdges(frame, 0x38bdf8, 0.65);
            g.add(frame);
            const base = new THREE.Mesh(new THREE.BoxGeometry(3.5, 0.16, 2.0), makeMat("#0f172a", 0.8, 0.25, 0.05));
            base.position.y = 0.08;
            g.add(base);
            for (let i = 0; i < 3; i++) {
              const ring = new THREE.Mesh(new THREE.TorusGeometry(0.36, 0.04, 10, 24), makeMat("#38bdf8", 0.3, 0.2, 0.85));
              ring.position.set(1.68, 0.85 + i * 0.95, 0);
              ring.rotation.y = Math.PI / 2;
              g.add(ring);
              glowMeshes.push(ring);
            }
          } else if (modelo === "motherboard") {
            const pcb = new THREE.Mesh(new THREE.BoxGeometry(3.2, 0.12, 2.6), makeMat("#065f46", 0.3, 0.45, 0.15));
            addEdges(pcb, 0x34d399, 0.5);
            g.add(pcb);
            for (let i = -4; i <= 4; i++) {
              const trace = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.02, 0.025), makeMat("#fbbf24", 0.9, 0.2, 0.35));
              trace.position.set(0, 0.07, i * 0.24);
              g.add(trace);
            }
            const socket = new THREE.Mesh(new THREE.BoxGeometry(0.85, 0.08, 0.85), makeMat("#cbd5e1", 0.85, 0.2, 0.1));
            socket.position.set(-0.35, 0.09, -0.2);
            g.add(socket);
            for (let r = 0; r < 4; r++) {
              const slot = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.1, 1.3), makeMat("#0f172a", 0.4, 0.5, 0.05));
              slot.position.set(0.55 + r * 0.16, 0.1, -0.2);
              g.add(slot);
            }
            for (let p = 0; p < 2; p++) {
              const pcie = new THREE.Mesh(new THREE.BoxGeometry(1.8, 0.1, 0.12), makeMat("#38bdf8", 0.6, 0.3, 0.4));
              pcie.position.set(-0.2, 0.1, 0.65 + p * 0.32);
              g.add(pcie);
            }
          } else if (modelo === "cpu_chip") {
            const sub = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.08, 1.1), makeMat("#047857", 0.3, 0.4, 0.2));
            g.add(sub);
            const ihs = new THREE.Mesh(new THREE.BoxGeometry(0.86, 0.1, 0.86), makeMat("#e2e8f0", 0.9, 0.18, 0.12));
            ihs.position.y = 0.09;
            addEdges(ihs, 0x38bdf8, 0.6);
            g.add(ihs);
            const core = new THREE.Mesh(new THREE.BoxGeometry(0.45, 0.03, 0.45), makeMat(col, 0.4, 0.2, 0.9));
            core.position.y = 0.15;
            g.add(core);
            glowMeshes.push(core);
          } else if (modelo === "ram_stick") {
            const stick = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.55, 1.75), makeMat("#0f172a", 0.4, 0.4, 0.15));
            stick.position.y = 0.28;
            g.add(stick);
            const led = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.07, 1.75), makeMat(col, 0.2, 0.2, 0.95));
            led.position.y = 0.57;
            g.add(led);
            glowMeshes.push(led);
            for (let c = -3; c <= 3; c++) {
              const dram = new THREE.Mesh(new THREE.BoxGeometry(0.13, 0.22, 0.16), makeMat("#1e293b", 0.6, 0.3, 0.05));
              dram.position.set(0, 0.28, c * 0.22);
              g.add(dram);
            }
          } else if (modelo === "gpu_card") {
            const shroud = new THREE.Mesh(new THREE.BoxGeometry(2.3, 0.28, 0.95), makeMat("#1e293b", 0.75, 0.25, 0.15));
            addEdges(shroud, 0x818cf8, 0.55);
            g.add(shroud);
            const strip = new THREE.Mesh(new THREE.BoxGeometry(2.2, 0.05, 0.06), makeMat(col, 0.2, 0.2, 0.95));
            strip.position.set(0, 0.15, 0.46);
            g.add(strip);
            glowMeshes.push(strip);
            for (const fx of [-0.55, 0.55]) {
              const fanGroup = new THREE.Group();
              fanGroup.position.set(fx, 0.15, 0);
              for (let b = 0; b < 6; b++) {
                const blade = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.02, 0.09), makeMat("#38bdf8", 0.5, 0.3, 0.5));
                blade.rotation.y = (b / 6) * Math.PI * 2;
                fanGroup.add(blade);
              }
              g.add(fanGroup);
              rotors.push(fanGroup);
            }
          } else if (modelo === "ssd_drive") {
            const board = new THREE.Mesh(new THREE.BoxGeometry(1.35, 0.06, 0.42), makeMat("#0f172a", 0.4, 0.4, 0.15));
            g.add(board);
            const ctrl = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.05, 0.28), makeMat(col, 0.7, 0.25, 0.75));
            ctrl.position.set(-0.35, 0.05, 0);
            g.add(ctrl);
            glowMeshes.push(ctrl);
            const nand = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.05, 0.3), makeMat("#334155", 0.6, 0.3, 0.1));
            nand.position.set(0.22, 0.05, 0);
            g.add(nand);
          } else if (modelo === "psu_unit") {
            const box = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.85, 1.15), makeMat("#1e293b", 0.8, 0.3, 0.1));
            box.position.y = 0.42;
            addEdges(box, 0xfbbf24, 0.45);
            g.add(box);
            const port = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.45, 0.8), makeMat("#fbbf24", 0.5, 0.3, 0.7));
            port.position.set(0.66, 0.42, 0);
            g.add(port);
            glowMeshes.push(port);
          } else if (modelo === "cooling_fan") {
            const ring = new THREE.Mesh(new THREE.TorusGeometry(0.65, 0.07, 12, 28), makeMat("#334155", 0.7, 0.3, 0.2));
            g.add(ring);
            const hub = new THREE.Group();
            for (let b = 0; b < 7; b++) {
              const blade = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.14, 0.03), makeMat(col, 0.4, 0.3, 0.65));
              blade.rotation.z = (b / 7) * Math.PI * 2;
              blade.rotation.x = 0.45;
              hub.add(blade);
            }
            g.add(hub);
            rotors.push(hub);
          } else if (modelo === "server_rack") {
            const cab = new THREE.Mesh(new THREE.BoxGeometry(1.8, 3.2, 1.5), makeMat("#0f172a", 0.75, 0.3, 0.1));
            cab.position.y = 1.6;
            addEdges(cab, 0x38bdf8, 0.55);
            g.add(cab);
            for (let u = 0; u < 6; u++) {
              const blade = new THREE.Mesh(new THREE.BoxGeometry(1.62, 0.34, 1.54), makeMat("#1e293b", 0.7, 0.3, 0.15));
              blade.position.y = 0.42 + u * 0.46;
              g.add(blade);
              const led = new THREE.Mesh(new THREE.SphereGeometry(0.045, 8, 8), makeMat(u % 2 === 0 ? "#34d399" : col, 0.2, 0.2, 1.0));
              led.position.set(-0.62, 0.42 + u * 0.46, 0.79);
              g.add(led);
              glowMeshes.push(led);
            }
          } else if (modelo === "router_box") {
            const body = new THREE.Mesh(new THREE.BoxGeometry(1.6, 0.28, 1.0), makeMat("#1e293b", 0.7, 0.3, 0.15));
            body.position.y = 0.14;
            addEdges(body, 0x38bdf8, 0.5);
            g.add(body);
            for (const ax of [-0.65, -0.22, 0.22, 0.65]) {
              const ant = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.04, 0.9, 8), makeMat("#334155", 0.6, 0.3, 0.2));
              ant.position.set(ax, 0.65, -0.35);
              ant.rotation.x = -0.18;
              g.add(ant);
            }
            const bar = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.05, 0.05), makeMat(col, 0.2, 0.2, 0.95));
            bar.position.set(0, 0.16, 0.51);
            g.add(bar);
            glowMeshes.push(bar);
          } else if (modelo === "firewall_wall") {
            const wall = new THREE.Mesh(
              new THREE.BoxGeometry(0.22, 2.4, 3.0),
              new THREE.MeshStandardMaterial({ color: new THREE.Color(col || "#f43f5e"), transparent: true, opacity: 0.45, emissive: new THREE.Color(col || "#f43f5e"), emissiveIntensity: 0.7 })
            );
            wall.position.y = 1.2;
            addEdges(wall, 0xfda4af, 0.85);
            g.add(wall);
            glowMeshes.push(wall);
          } else if (modelo === "cloud_node") {
            const positions = [[0, 0.4, 0, 0.75], [-0.65, 0.2, 0.1, 0.55], [0.68, 0.22, -0.1, 0.58], [0, 0.25, 0.55, 0.5]];
            for (const [cx, cy, cz, cr] of positions) {
              const puff = new THREE.Mesh(new THREE.SphereGeometry(cr, 20, 16), makeMat(col, 0.25, 0.35, 0.45));
              puff.position.set(cx, cy + 0.6, cz);
              g.add(puff);
              glowMeshes.push(puff);
            }
          } else if (modelo === "database_cyl") {
            for (let d = 0; d < 3; d++) {
              const disc = new THREE.Mesh(new THREE.CylinderGeometry(0.85, 0.85, 0.36, 28), makeMat("#1e293b", 0.75, 0.25, 0.15));
              disc.position.y = 0.25 + d * 0.48;
              g.add(disc);
              const ring = new THREE.Mesh(new THREE.TorusGeometry(0.86, 0.03, 10, 32), makeMat(col, 0.3, 0.2, 0.9));
              ring.rotation.x = Math.PI / 2;
              ring.position.y = 0.42 + d * 0.48;
              g.add(ring);
              glowMeshes.push(ring);
            }
          } else if (modelo === "memory_cell") {
            for (let gx = -1; gx <= 1; gx++) {
              for (let gz = -1; gz <= 1; gz++) {
                const cell = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.35, 0.55), makeMat(col, 0.45, 0.3, 0.5));
                cell.position.set(gx * 0.68, 0.2, gz * 0.68);
                addEdges(cell, 0xe0f2fe, 0.5);
                g.add(cell);
                glowMeshes.push(cell);
              }
            }
          } else if (modelo === "disk_platter") {
            const spindle = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.16, 1.1, 16), makeMat("#94a3b8", 0.9, 0.2, 0.1));
            spindle.position.y = 0.55;
            g.add(spindle);
            const platterGroup = new THREE.Group();
            for (let p = 0; p < 3; p++) {
              const platter = new THREE.Mesh(new THREE.CylinderGeometry(1.05, 1.05, 0.04, 32), makeMat(col, 0.92, 0.12, 0.35));
              platter.position.y = 0.25 + p * 0.32;
              platterGroup.add(platter);
            }
            g.add(platterGroup);
            rotors.push(platterGroup);
          } else if (modelo === "terminal_screen") {
            const stand = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.12, 0.5), makeMat("#334155", 0.8, 0.3, 0.1));
            stand.position.y = 0.06;
            g.add(stand);
            const neck = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.7, 0.14), makeMat("#334155", 0.8, 0.3, 0.1));
            neck.position.set(0, 0.4, -0.1);
            g.add(neck);
            const bezel = new THREE.Mesh(new THREE.BoxGeometry(2.6, 1.55, 0.12), makeMat("#0f172a", 0.7, 0.25, 0.15));
            bezel.position.y = 1.25;
            addEdges(bezel, 0x38bdf8, 0.7);
            g.add(bezel);
            const screen = new THREE.Mesh(new THREE.PlaneGeometry(2.42, 1.38), makeMat(col, 0.1, 0.4, 0.65));
            screen.position.set(0, 1.25, 0.07);
            g.add(screen);
            glowMeshes.push(screen);
          } else if (modelo === "lock_key") {
            const body = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.85, 0.36), makeMat(col, 0.7, 0.25, 0.55));
            body.position.y = 0.45;
            g.add(body);
            const shackle = new THREE.Mesh(new THREE.TorusGeometry(0.32, 0.07, 10, 24, Math.PI), makeMat("#e2e8f0", 0.9, 0.2, 0.2));
            shackle.position.y = 0.88;
            g.add(shackle);
            glowMeshes.push(body);
          } else if (modelo === "gear") {
            const gearGroup = new THREE.Group();
            gearGroup.position.y = 0.8;
            const rim = new THREE.Mesh(new THREE.TorusGeometry(0.65, 0.14, 10, 24), makeMat(col, 0.8, 0.25, 0.45));
            gearGroup.add(rim);
            for (let t = 0; t < 10; t++) {
              const tooth = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.24, 0.2), makeMat(col, 0.8, 0.25, 0.45));
              const ang = (t / 10) * Math.PI * 2;
              tooth.position.set(Math.cos(ang) * 0.82, Math.sin(ang) * 0.82, 0);
              tooth.rotation.z = ang;
              gearGroup.add(tooth);
            }
            g.add(gearGroup);
            rotors.push(gearGroup);
          } else if (modelo === "packet_orb") {
            const orb = new THREE.Mesh(new THREE.SphereGeometry(0.38, 20, 16), makeMat(col, 0.3, 0.2, 0.9));
            orb.position.y = 0.45;
            g.add(orb);
            const halo = new THREE.Mesh(new THREE.TorusGeometry(0.56, 0.03, 8, 24), makeMat("#ffffff", 0.2, 0.2, 0.85));
            halo.position.y = 0.45;
            halo.rotation.x = Math.PI / 3;
            g.add(halo);
            glowMeshes.push(orb);
          } else {
            const plate = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.35, 1.1), makeMat(col, 0.65, 0.28, 0.45));
            plate.position.y = 0.2;
            addEdges(plate, 0x7dd3fc, 0.65);
            g.add(plate);
            glowMeshes.push(plate);
          }

          const pos = Array.isArray(spec.pos) && spec.pos.length === 3 ? spec.pos : [0, 0.2, 0];
          const escArr = Array.isArray(spec.escala) && spec.escala.length === 3 ? spec.escala : [1, 1, 1];
          const rotArr = Array.isArray(spec.rotacion) && spec.rotacion.length === 3 ? spec.rotacion : [0, 0, 0];

          g.position.set(Number(pos[0]) || 0, Number(pos[1]) || 0, Number(pos[2]) || 0);
          g.scale.set(Number(escArr[0]) || 1, Number(escArr[1]) || 1, Number(escArr[2]) || 1);
          g.rotation.set(Number(rotArr[0]) || 0, Number(rotArr[1]) || 0, Number(rotArr[2]) || 0);

          scene.add(g);
          return {
            group: g,
            basePos: g.position.clone(),
            baseScale: g.scale.clone(),
            anim: (spec.animacion || "flotar").toLowerCase(),
            etiqueta: spec.etiqueta || "",
            destacado: Boolean(spec.destacado),
            rotors: rotors,
            glowMeshes: glowMeshes
          };
        }

        const builtObjects = (SCENE_DATA.objetos || []).map((o, idx) => {
          const item = createHardwareModel(o);
          item.index = idx;
          return item;
        });

        const builtFlows = (SCENE_DATA.flujos || []).map((fl) => {
          const p1 = new THREE.Vector3(...(fl.desde || [-1.5, 0.5, 0]));
          const p2 = new THREE.Vector3(...(fl.hasta || [1.5, 0.5, 0]));
          const mid = p1.clone().add(p2).multiplyScalar(0.5);
          mid.y += 0.65;
          const curve = new THREE.QuadraticBezierCurve3(p1, mid, p2);
          const tube = new THREE.Mesh(
            new THREE.TubeGeometry(curve, 28, 0.032, 8, false),
            new THREE.MeshBasicMaterial({ color: new THREE.Color(fl.color || "#38bdf8"), transparent: true, opacity: 0.55 })
          );
          scene.add(tube);

          const pulses = [];
          for (let k = 0; k < 3; k++) {
            const pMesh = new THREE.Mesh(
              new THREE.SphereGeometry(0.095, 12, 12),
              new THREE.MeshBasicMaterial({ color: 0xffffff })
            );
            const halo = new THREE.Mesh(
              new THREE.SphereGeometry(0.18, 12, 12),
              new THREE.MeshBasicMaterial({ color: new THREE.Color(fl.color || "#38bdf8"), transparent: true, opacity: 0.65 })
            );
            pMesh.add(halo);
            scene.add(pMesh);
            pulses.push({ mesh: pMesh, offset: k / 3 });
          }
          return { curve: curve, pulses: pulses };
        });

        const labelNodes = builtObjects.map((obj) => {
          if (!obj.etiqueta) return null;
          const el = document.createElement("div");
          el.className = "pin-3d";
          el.innerHTML = `<div class="pin-badge ${obj.destacado ? "highlight" : ""}">${obj.etiqueta}</div><div class="pin-stem"></div><div class="pin-dot"></div>`;
          labelsLayer.appendChild(el);
          return el;
        });

        const camCfg = SCENE_DATA.camara || {};
        const camFrom = new THREE.Vector3(...(camCfg.desde || [0, 3.6, 7.6]));
        const camTo = new THREE.Vector3(...(camCfg.hasta || [1.8, 2.5, 5.4]));
        const camLook = new THREE.Vector3(...(camCfg.mirar_a || [0, 0.5, 0]));

        window.renderAt = function(progress) {
          const p = Math.max(0, Math.min(1, Number(progress) || 0));
          const eased = easeInOutCubic(p);

          camera.position.lerpVectors(camFrom, camTo, eased);
          camera.lookAt(camLook);

          for (const obj of builtObjects) {
            const phase = p * Math.PI * 4 + obj.index * 0.7;
            for (const rotor of obj.rotors) {
              rotor.rotation.y = p * Math.PI * 14;
            }
            for (const gm of obj.glowMeshes) {
              if (gm.material && typeof gm.material.emissiveIntensity === "number") {
                gm.material.emissiveIntensity = (obj.destacado ? 0.75 : 0.35) + Math.sin(phase) * 0.25;
              }
            }

            if (obj.anim === "ensamblar") {
              const entry = Math.min(1, p * 2.4);
              const eEntry = easeInOutCubic(entry);
              obj.group.position.set(obj.basePos.x, obj.basePos.y + (1 - eEntry) * 2.6, obj.basePos.z);
              obj.group.scale.copy(obj.baseScale).multiplyScalar(0.65 + 0.35 * eEntry);
            } else if (obj.anim === "girar") {
              obj.group.rotation.y = p * Math.PI * 2;
            } else if (obj.anim === "pulsar" || obj.anim === "resaltar") {
              const pulseScale = 1 + Math.sin(phase) * 0.06;
              obj.group.scale.copy(obj.baseScale).multiplyScalar(pulseScale);
            } else if (obj.anim === "flotar") {
              obj.group.position.y = obj.basePos.y + Math.sin(phase * 0.7) * 0.14;
            }
          }

          for (const fl of builtFlows) {
            for (const pulse of fl.pulses) {
              const u = (p * 2.5 + pulse.offset) % 1.0;
              pulse.mesh.position.copy(fl.curve.getPoint(u));
            }
          }

          renderer.render(scene, camera);

          for (let i = 0; i < builtObjects.length; i++) {
            const el = labelNodes[i];
            if (!el) continue;
            const worldPos = builtObjects[i].group.position.clone();
            worldPos.y += 0.65;
            worldPos.project(camera);

            if (worldPos.z > 1) {
              el.style.opacity = "0";
            } else {
              const sx = (worldPos.x * 0.5 + 0.5) * 1920;
              const sy = (-(worldPos.y * 0.5) + 0.5) * 1080;
              el.style.left = Math.max(150, Math.min(1770, sx)).toFixed(1) + "px";
              el.style.top = Math.max(145, Math.min(890, sy)).toFixed(1) + "px";
              el.style.opacity = "1";
            }
          }

          updateHud(p);
        };

        window.renderAt(0);
      } catch (webglErr) {
        console.warn("WebGL no disponible, activando respaldo isométrico 2D:", webglErr);
        setupFallback2D();
      }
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
        self._threejs_local_path: Optional[Path] = None

    def _ensure_threejs_bundle(self) -> Optional[Path]:
        if self._threejs_local_path and self._threejs_local_path.is_file():
            return self._threejs_local_path
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        target = self.cache_dir / "three.min.js"
        if target.is_file() and target.stat().st_size > 100_000:
            self._threejs_local_path = target
            return target
        try:
            resp = requests.get(
                "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js",
                timeout=20,
            )
            if resp.ok and len(resp.content) > 100_000:
                target.write_bytes(resp.content)
                self._threejs_local_path = target
                return target
        except Exception as exc:
            log.debug(f"No se pudo cachear three.min.js localmente ({exc}); se usará CDN.")
        return None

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
                    communicate = edge_tts.Communicate(clean_text, voice, rate="+3%")
                    if hasattr(communicate, "save_sync"):
                        communicate.save_sync(str(out_mp3))
                    else:
                        coro = communicate.save(str(out_mp3))
                        try:
                            run_async_safe(coro)
                        except Exception:
                            coro.close()
                            raise
                    if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                        return self._probe_duration(out_mp3)
                except Exception as v_exc:
                    log.debug(f"Voz {voice} falló ({v_exc}), probando siguiente voz...")
        except ImportError:
            log.warning("edge-tts no instalado; pasando directamente a gTTS.")

        try:
            from gtts import gTTS

            tts = gTTS(text=clean_text, lang="es", slow=False)
            tts.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                return self._probe_duration(out_mp3)
        except Exception as exc:
            log.warning(f"gTTS falló ({exc}); generando pista silenciosa calibrada por palabras...")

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

    @staticmethod
    def _split_subtitle_chunks(narration: str, max_words: int = 16) -> List[str]:
        clean = re.sub(r"\s+", " ", (narration or "")).strip()
        if not clean:
            return ["Observa cómo funciona este componente en 3D."]
        sentences = re.split(r"(?<=[.!?])\s+", clean)
        chunks: List[str] = []
        for sent in sentences:
            words = sent.split()
            if len(words) <= max_words:
                chunks.append(sent)
            else:
                for i in range(0, len(words), max_words):
                    chunks.append(" ".join(words[i : i + max_words]))
        return [c for c in chunks if c.strip()] or [clean[:120]]

    @staticmethod
    def _infer_fallback_3d_scene(sc: Dict[str, Any], leccion_titulo: str) -> Dict[str, Any]:
        """
        Si Gemini no devolvió `escena_3d` o vino vacía, construye una maqueta 3D
        semántica real analizando el título y la narración de la escena.
        """
        raw_3d = sc.get("escena_3d")
        if isinstance(raw_3d, dict) and isinstance(raw_3d.get("objetos"), list) and len(raw_3d["objetos"]) > 0:
            return raw_3d

        text_blob = normalize_plain(
            f"{leccion_titulo} {sc.get('titulo_slide', '')} {sc.get('narracion', '')}"
        )

        if any(w in text_blob for w in ("placa", "caja", "torre", "hardware", "cpu", "procesador", "ram", "gpu", "disco", "fuente", "metal")):
            return {
                "entorno": "hardware_pc",
                "objetos": [
                    {"id": "case", "modelo": "pc_case", "etiqueta": "Chasis · Estructura", "pos": [-2.5, 0.0, -0.5], "escala": [0.85, 0.85, 0.85], "color": "#38bdf8", "animacion": "estatico", "destacado": False},
                    {"id": "mb", "modelo": "motherboard", "etiqueta": "Placa Base · Interconexión", "pos": [0.3, 0.15, 0.0], "escala": [1.05, 1.05, 1.05], "color": "#10b981", "animacion": "estatico", "destacado": False},
                    {"id": "cpu", "modelo": "cpu_chip", "etiqueta": "CPU · El cerebro", "pos": [-0.1, 0.35, -0.2], "escala": [1.0, 1.0, 1.0], "color": "#38bdf8", "animacion": "ensamblar", "destacado": True},
                    {"id": "ram", "modelo": "ram_stick", "etiqueta": "RAM · Memoria rápida", "pos": [1.0, 0.3, -0.2], "escala": [1.0, 1.0, 1.0], "color": "#a78bfa", "animacion": "ensamblar", "destacado": True},
                    {"id": "gpu", "modelo": "gpu_card", "etiqueta": "GPU · Gráficos", "pos": [0.1, 0.35, 0.85], "escala": [0.95, 0.95, 0.95], "color": "#818cf8", "animacion": "ensamblar", "destacado": False},
                ],
                "flujos": [
                    {"desde": [1.0, 0.65, -0.2], "hasta": [-0.1, 0.55, -0.2], "color": "#34d399", "etiqueta": "Bus RAM-CPU"},
                    {"desde": [-0.1, 0.55, -0.2], "hasta": [0.1, 0.55, 0.85], "color": "#38bdf8", "etiqueta": "Bus PCIe"},
                ],
                "camara": {"desde": [-1.2, 4.2, 7.8], "hasta": [1.5, 2.7, 5.2], "mirar_a": [0.1, 0.5, 0.0]},
            }

        if any(w in text_blob for w in ("red", "router", "servidor", "ip", "dns", "firewall", "paquete", "puerto", "ssh")):
            return {
                "entorno": "red_servidores",
                "objetos": [
                    {"id": "router", "modelo": "router_box", "etiqueta": "Router · Puerta de enlace", "pos": [-2.4, 0.1, 0.0], "escala": [1.0, 1.0, 1.0], "color": "#38bdf8", "animacion": "pulsar", "destacado": False},
                    {"id": "fw", "modelo": "firewall_wall", "etiqueta": "Firewall · Filtro de tráfico", "pos": [0.0, 0.0, 0.0], "escala": [0.85, 0.85, 0.85], "color": "#f43f5e", "animacion": "pulsar", "destacado": True},
                    {"id": "srv", "modelo": "server_rack", "etiqueta": "Servidor · Producción", "pos": [2.4, 0.0, 0.0], "escala": [0.9, 0.9, 0.9], "color": "#34d399", "animacion": "estatico", "destacado": True},
                ],
                "flujos": [
                    {"desde": [-2.4, 0.5, 0.0], "hasta": [0.0, 1.1, 0.0], "color": "#38bdf8", "etiqueta": "Petición"},
                    {"desde": [0.0, 1.1, 0.0], "hasta": [2.4, 1.2, 0.0], "color": "#34d399", "etiqueta": "Tráfico validado"},
                ],
                "camara": {"desde": [0.0, 3.8, 8.2], "hasta": [1.8, 2.6, 5.8], "mirar_a": [0.0, 1.0, 0.0]},
            }

        if any(w in text_blob for w in ("base de datos", "sql", "tabla", "consulta", "indice", "mysql", "postgres")):
            return {
                "entorno": "base_datos",
                "objetos": [
                    {"id": "term", "modelo": "terminal_screen", "etiqueta": "Consulta SQL", "pos": [-2.1, 0.0, 0.0], "escala": [0.95, 0.95, 0.95], "color": "#38bdf8", "animacion": "estatico", "destacado": False},
                    {"id": "mem", "modelo": "memory_cell", "etiqueta": "Caché / Buffer Pool", "pos": [0.1, 0.1, 0.2], "escala": [0.9, 0.9, 0.9], "color": "#a78bfa", "animacion": "pulsar", "destacado": True},
                    {"id": "db", "modelo": "database_cyl", "etiqueta": "Motor de Base de Datos", "pos": [2.3, 0.1, 0.0], "escala": [1.05, 1.05, 1.05], "color": "#34d399", "animacion": "ensamblar", "destacado": True},
                ],
                "flujos": [
                    {"desde": [-2.1, 1.2, 0.0], "hasta": [0.1, 0.5, 0.2], "color": "#38bdf8", "etiqueta": "Query"},
                    {"desde": [0.1, 0.5, 0.2], "hasta": [2.3, 0.8, 0.0], "color": "#34d399", "etiqueta": "Lectura/Escritura"},
                ],
                "camara": {"desde": [0.0, 3.6, 7.8], "hasta": [1.6, 2.5, 5.5], "mirar_a": [0.1, 0.8, 0.0]},
            }

        return {
            "entorno": "codigo_pipeline",
            "objetos": [
                {"id": "screen", "modelo": "terminal_screen", "etiqueta": sc.get("titulo_slide", "Ejecución")[:28], "pos": [-1.8, 0.0, 0.0], "escala": [1.0, 1.0, 1.0], "color": "#38bdf8", "animacion": "estatico", "destacado": True},
                {"id": "cpu", "modelo": "cpu_chip", "etiqueta": "Procesamiento", "pos": [0.6, 0.25, 0.3], "escala": [1.1, 1.1, 1.1], "color": "#818cf8", "animacion": "ensamblar", "destacado": True},
                {"id": "mem", "modelo": "memory_cell", "etiqueta": "Estado y Memoria", "pos": [2.5, 0.15, -0.2], "escala": [0.95, 0.95, 0.95], "color": "#34d399", "animacion": "pulsar", "destacado": False},
            ],
            "flujos": [
                {"desde": [-1.8, 1.1, 0.0], "hasta": [0.6, 0.5, 0.3], "color": "#38bdf8", "etiqueta": "Instrucciones"},
                {"desde": [0.6, 0.5, 0.3], "hasta": [2.5, 0.4, -0.2], "color": "#34d399", "etiqueta": "Resultado"},
            ],
            "camara": {"desde": [-0.8, 3.8, 7.6], "hasta": [1.6, 2.4, 5.3], "mirar_a": [0.3, 0.7, 0.0]},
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
  letter-spacing: 0.06em;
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
    {thumb_logo_html}
    <span class="num">TEMA {leccion['numero']:02d}</span>
  </div>
  <h1 class="title">{esc(titulo_thumb)}</h1>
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

    def _build_3d_scene_document(
        self,
        *,
        scene_index: int,
        total_scenes: int,
        leccion: Dict[str, Any],
        sc: Dict[str, Any],
        logo_uri: str,
    ) -> str:
        escena_3d = self._infer_fallback_3d_scene(sc, leccion.get("titulo", ""))
        narration = sc.get("narracion", "")
        subtitle_chunks = self._split_subtitle_chunks(narration, max_words=16)

        scene_payload = {
            "title": sc.get("titulo_slide") or leccion.get("titulo", "Clase 3D"),
            "stepLabel": f"TEMA {leccion['numero']:02d} · ESCENA {scene_index:02d}/{total_scenes:02d}",
            "entorno": escena_3d.get("entorno", "hardware_pc"),
            "objetos": escena_3d.get("objetos", []),
            "flujos": escena_3d.get("flujos", []),
            "camara": escena_3d.get("camara", {}),
            "subtitleChunks": subtitle_chunks,
            "fallbackSubtitle": subtitle_chunks[0] if subtitle_chunks else "",
        }

        logo_html = (
            f'<img src="{logo_uri}" alt="TecnoCore" '
            f'style="height:42px;width:auto;object-fit:contain;background:rgba(255,255,255,0.96);'
            f'padding:4px 10px;border-radius:9px;" />'
            if logo_uri
            else ""
        )

        code_text = (sc.get("codigo_o_terminal") or "").strip()
        if code_text:
            floating_code_html = (
                '<div class="code-floating">'
                '<div class="code-floating-head">TERMINAL / CÓDIGO EN VIVO</div>'
                f"<pre>{esc(code_text[:420])}</pre>"
                "</div>"
            )
        else:
            floating_code_html = ""

        safe_json = json.dumps(scene_payload, ensure_ascii=False).replace("</", "<\\/")

        return (
            _THREEJS_SCENE_TEMPLATE
            .replace("__LOGO_HTML__", logo_html)
            .replace("__FLOATING_CODE_HTML__", floating_code_html)
            .replace("__SCENE_DATA_JSON__", safe_json)
        )

    def _render_3d_segment_clip(
        self,
        *,
        scene_index: int,
        total_scenes: int,
        leccion: Dict[str, Any],
        sc: Dict[str, Any],
        audio_mp3: Path,
        out_mp4: Path,
        duration_sec: float,
        browser_mgr: BrowserManager,
        logo_uri: str,
        fps: int = 10,
    ) -> None:
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        dur = max(1.5, float(duration_sec or 0.0))
        frames_dir = out_mp4.parent / f"{out_mp4.stem}_3d_frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        total_frames = max(20, min(int(round(dur * fps)), 240))
        scene_html = self._build_3d_scene_document(
            scene_index=scene_index,
            total_scenes=total_scenes,
            leccion=leccion,
            sc=sc,
            logo_uri=logo_uri,
        )

        three_local = self._ensure_threejs_bundle()
        rendered_count = 0
        context, page = browser_mgr.new_page(viewport={"width": 1920, "height": 1080})
        try:
            page.on("pageerror", lambda err: log.debug(f"[3D JS Error escena {scene_index}] {err}"))
            page.set_content(scene_html, wait_until="domcontentloaded", timeout=45000)

            try:
                if three_local and three_local.is_file():
                    page.add_script_tag(path=str(three_local.resolve()))
                else:
                    page.add_script_tag(url="https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js")
            except Exception as tag_exc:
                log.warning(f"⚠️ No se pudo inyectar Three.js en escena {scene_index} ({tag_exc}); usando respaldo 2D.")

            page.evaluate("() => window.initScene && window.initScene()")
            page.wait_for_function("typeof window.renderAt === 'function'", timeout=10000)

            for idx in range(total_frames):
                prog = idx / max(1, total_frames - 1)
                page.evaluate("(p) => window.renderAt(p)", prog)
                frame_path = frames_dir / f"frame_{idx:04d}.png"
                page.screenshot(path=str(frame_path), type="png")
                rendered_count += 1

            log.info(
                f"   🎬 [Tema {leccion['numero']}] Escena {scene_index}/{total_scenes} "
                f"renderizada ({rendered_count} frames · {dur:.1f}s)"
            )
        except Exception as exc:
            log.warning(f"⚠️ Aviso en captura 3D escena {scene_index}: {exc}")
        finally:
            context.close()

        if rendered_count < 8:
            raise RuntimeError(f"Renderizado 3D insuficiente en escena {scene_index} ({rendered_count} frames).")

        input_fps = max(8.0, rendered_count / dur)
        self._run_ffmpeg(
            [
                "ffmpeg", "-y",
                "-framerate", f"{input_fps:.4f}",
                "-i", str(frames_dir / "frame_%04d.png"),
                "-i", str(audio_mp3),
                "-t", f"{dur:.3f}",
                "-vf", "fps=24,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                "-shortest", str(out_mp4),
            ]
        )

        shutil.rmtree(frames_dir, ignore_errors=True)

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
        self._ensure_threejs_bundle()

        clip_paths: List[Path] = []
        chapters_lines: List[str] = []
        current_time = 0.0
        total_scenes = len(escenas)

        for idx, sc in enumerate(escenas, 1):
            mp3_path = audio_dir / f"voice_{idx:03d}.mp3"
            duration = self.synthesize_speech(sc.get("narracion", ""), mp3_path)
            padded_duration = duration + 0.45

            chapters_lines.append(
                f"{format_timestamp(current_time)} - {sc.get('titulo_slide', f'Parte {idx}')}"
            )
            current_time += padded_duration

            clip_mp4 = clips_dir / f"seg_{idx:03d}.mp4"
            self._render_3d_segment_clip(
                scene_index=idx,
                total_scenes=total_scenes,
                leccion=leccion,
                sc=sc,
                audio_mp3=mp3_path,
                out_mp4=clip_mp4,
                duration_sec=padded_duration,
                browser_mgr=browser_mgr,
                logo_uri=logo_uri,
                fps=10,
            )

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
        log.info("  TECNOCORE ACADEMIA · GENERADOR DE CURSOS v5.0 (3D REAL)")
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
            # FASE 2: PRODUCCIÓN DE CADA LECCIÓN (TEORÍA + LAB + VÍDEO 3D + YT)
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
                    # 2.1 Blueprint, Guion cercano y Escenas 3D
                    self.db.report_progress(
                        self.cfg.curso_id,
                        base_pct + 1,
                        f"[{idx}/{total_lecciones}] Diseñando guion cercano y escenas 3D de '{titulo_lec}'...",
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

                    # 2.5 Vídeo 3D Full HD + Miniatura + YouTube
                    if not self.cfg.skip_video and not video_url:
                        self.db.report_progress(
                            self.cfg.curso_id,
                            base_pct + 4,
                            f"[{idx}/{total_lecciones}] Renderizando escenas 3D 1080p y voz natural de '{titulo_lec}'...",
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
                                f"[{idx}/{total_lecciones}] Subiendo clase 3D a YouTube...",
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
            f"¡Curso completado al 100% en {format_timestamp(elapsed)}! Ya tienes todos los apuntes, retos y vídeos 3D listos.",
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