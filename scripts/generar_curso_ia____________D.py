#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE ACADEMIA — GENERADOR AUTÓNOMO DE CURSOS CERCANO Y BLINDADO (v6.2)
  Archivo: scripts/generar_curso_ia.py
  Arquitectura Blindada para Producción y GitHub Actions:
    1. Preflight, Secret Masking & Signal Shield:
       - Enmascaramiento automático de credenciales en logs y tracebacks.
       - Captura de SIGTERM/SIGINT con guardado limpio del estado en Supabase.
    2. SupabaseShield + Resolución Real de Profesores + Auto-Curación SQL:
       - Resuelve profesores reales de `public.profesores` a su `id` entero.
       - Maneja `(curso_id, bloque_numero, orden_leccion)` con merge-duplicates
         y auto-curación ante errores 23505, 23502, 23514 y columnas dinámicas.
    3. GeminiArchitect (Descubrimiento Verificado + Reparación JSON + URLs limpias):
       - Filtra solo modelos activos reales de generateContent sin modelos image.
       - Sanitización estricta de HTML y URLs sin corchetes [ ] ni paréntesis ( ).
    4. Estudio 2D Ultra Ligero (Sin WebGL) + Mascota TecnoCore + Sync Audio/Subtítulos.
================================================================================
"""

from __future__ import annotations

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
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
    headers = {
        "apikey": skey,
        "Authorization": f"Bearer {skey}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    payload = {
        "estado": estado,
        "mensaje_estado": safe_msg,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        resp = requests.patch(
            f"{surl}/rest/v1/cursos",
            params={"id": f"eq.{cid}"},
            headers=headers,
            data=json.dumps(payload, ensure_ascii=False),
            timeout=12,
        )
        if not resp.ok and "23514" in resp.text:
            payload.pop("estado", None)
            requests.patch(
                f"{surl}/rest/v1/cursos",
                params={"id": f"eq.{cid}"},
                headers=headers,
                data=json.dumps(payload, ensure_ascii=False),
                timeout=12,
            )
    except Exception:
        pass


def _handle_termination_signal(signum: int, _frame: Any) -> None:
    if not _RUNTIME_STATE["interrupted"]:
        _RUNTIME_STATE["interrupted"] = True
        sig_name = signal.Signals(signum).name if signum in signal.Signals._value2member_map_ else str(signum)
        msg = f"Ejecución interrumpida por señal {sig_name} en progreso {_RUNTIME_STATE['last_progress']}%."
        emergency_report_status("error", msg)
    raise SystemExit(128 + signum)


signal.signal(signal.SIGTERM, _handle_termination_signal)
signal.signal(signal.SIGINT, _handle_termination_signal)


# ==============================================================================
# 1. LOGGING ESTRUCTURADO, SANITIZACIÓN DE URLS/HTML Y UTILIDADES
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


def clean_html_and_urls(text: str, *, allow_html_tags: bool = True) -> str:
    """
    Elimina corchetes [ ] y paréntesis ( ) que envuelvan direcciones web o enlaces HTML,
    y convierte enlaces Markdown [etiqueta](url) en enlaces HTML limpios o URLs directas.
    """
    if not text or not isinstance(text, str):
        return text

    out = text

    def _md_link_repl(match: re.Match) -> str:
        label = match.group(1).strip()
        url = match.group(2).strip().strip("[]()")
        if not url.startswith(("http://", "https://")) and url.startswith("www."):
            url = f"https://{url}"
        if allow_html_tags:
            if not label or label == url:
                return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(url)}</a>'
            return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>'
        if not label or label == url:
            return url
        return f"{label}: {url}"

    out = re.sub(
        r"\[([^\[\]\r\n]+?)\]\(\s*((?:https?://|www\.)[^\s()<>]+)\s*\)",
        _md_link_repl,
        out,
        flags=re.IGNORECASE,
    )

    out = re.sub(
        r"[\[\(]\s*(<a\b[^>]*>.*?</a>)\s*[\]\)]",
        r"\1",
        out,
        flags=re.IGNORECASE | re.DOTALL,
    )

    out = re.sub(
        r"""(href\s*=\s*["'])\s*[\[\(]\s*((?:https?://|www\.)[^"'\s\]\)]+)\s*[\]\)]\s*(["'])""",
        r"\1\2\3",
        out,
        flags=re.IGNORECASE,
    )

    out = re.sub(
        r"[\[\(]\s*((?:https?://|www\.)[^\s<>\[\]\(\)\"']+)\s*[\]\)]",
        r"\1",
        out,
        flags=re.IGNORECASE,
    )

    return out


def sanitize_urls_recursive(data: Any, *, allow_html_tags: bool = True) -> Any:
    if isinstance(data, str):
        return clean_html_and_urls(data, allow_html_tags=allow_html_tags)
    if isinstance(data, list):
        return [sanitize_urls_recursive(item, allow_html_tags=allow_html_tags) for item in data]
    if isinstance(data, dict):
        return {
            k: sanitize_urls_recursive(v, allow_html_tags=allow_html_tags)
            for k, v in data.items()
        }
    return data


def run_async_safe(coro) -> Any:
    """
    Ejecuta una corrutina de forma segura incluso cuando Playwright mantiene un
    bucle asyncio activo en el hilo principal.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(asyncio.run, coro)
            return future.result()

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
        default_factory=lambda: ["gemini-3.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite"]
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
        parser = argparse.ArgumentParser(description="TecnoCore Course Generator v6.2 (2D Studio)")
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
            models = ["gemini-3.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite"]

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
            f"Preflight OK · Modelos base: {self.gemini_models} | "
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
        "duracion_segundos",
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
        self._valid_curso_estados: Dict[str, Optional[str]] = {}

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
    def _extract_missing_column(error_text: str) -> Optional[str]:
        patterns = [
            r"Could not find the '([^']+)' column",
            r'column "([^"]+)" of relation "[^"]+" does not exist',
            r"column [a-zA-Z0-9_]+\.([a-zA-Z0-9_]+) does not exist",
        ]
        for pat in patterns:
            m = re.search(pat, error_text)
            if m:
                return m.group(1)
        return None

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

    def _handle_check_constraint_23514(self, table: str, data: Dict[str, Any], error_text: str) -> bool:
        if "23514" not in error_text and "violates check constraint" not in error_text.lower():
            return False
        if "estado" not in data:
            return False

        cur_estado = str(data.get("estado") or "")
        alternatives_map = {
            "generando": ["procesando", "en_progreso", "pendiente", "borrador"],
            "procesando": ["en_progreso", "pendiente", "borrador"],
            "en_progreso": ["pendiente", "borrador"],
            "completado": ["publicado", "activo", "finalizado"],
            "publicado": ["activo", "finalizado"],
            "error": ["fallido", "borrador"],
        }
        candidates = alternatives_map.get(cur_estado, [])
        if candidates:
            next_val = candidates[0]
            log.debug(f"🛡️ Restricción CHECK 23514 en '{table}.estado={cur_estado}'; probando '{next_val}'.")
            data["estado"] = next_val
            return True

        log.debug(f"🛡️ Omitiendo '{table}.estado' por restricción CHECK 23514.")
        data.pop("estado", None)
        return True

    def update_safe(self, table: str, filters: Dict[str, str], payload: Dict[str, Any]) -> bool:
        data = self._sanitize_payload(table, payload)
        if not data:
            return False

        if table == "cursos" and "estado" in data:
            orig_estado = str(data["estado"])
            if orig_estado in self._valid_curso_estados:
                mapped = self._valid_curso_estados[orig_estado]
                if mapped is None:
                    data.pop("estado", None)
                else:
                    data["estado"] = mapped

        requested_estado = str(payload.get("estado")) if "estado" in payload else None

        for _ in range(10):
            if not data:
                return False
            resp = self.session.patch(
                f"{self.base_rest}/{table}",
                params=filters,
                headers={"Content-Type": "application/json", "Prefer": "return=minimal"},
                data=json.dumps(data, ensure_ascii=False),
                timeout=20,
            )
            if resp.ok:
                if table == "cursos" and requested_estado:
                    self._valid_curso_estados[requested_estado] = data.get("estado")
                return True

            err = resp.text
            missing_col = self._extract_missing_column(err)
            if missing_col and missing_col in data:
                log.warning(f"🛡️ Columna '{table}.{missing_col}' inexistente; omitiendo y reintentando PATCH.")
                data.pop(missing_col, None)
                continue

            if self._handle_bad_integer_syntax(data, err):
                continue

            if self._handle_check_constraint_23514(table, data, err):
                continue

            log.warning(f"Supabase PATCH {table} falló ({resp.status_code}): {err[:320]}")
            return False
        return False

    def upsert_leccion_safe(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        data = self._sanitize_payload("lecciones", payload)
        conflict_targets = [
            "curso_id,bloque_numero,orden_leccion",
            "curso_id,numero",
            "curso_id,orden",
        ]

        for on_conflict in conflict_targets:
            attempt_data = dict(data)
            for _ in range(10):
                resp = self.session.post(
                    f"{self.base_rest}/lecciones",
                    params={"on_conflict": on_conflict},
                    headers={
                        "Content-Type": "application/json",
                        "Prefer": "resolution=merge-duplicates,return=representation",
                    },
                    data=json.dumps(attempt_data, ensure_ascii=False),
                    timeout=25,
                )
                if resp.ok:
                    rows = resp.json() if resp.text else []
                    if isinstance(rows, list) and rows:
                        return rows[0]
                    return attempt_data

                err = resp.text
                missing_col = self._extract_missing_column(err)
                if missing_col and missing_col in attempt_data:
                    attempt_data.pop(missing_col, None)
                    continue

                if self._handle_bad_integer_syntax(attempt_data, err):
                    continue

                if self._handle_check_constraint_23514("lecciones", attempt_data, err):
                    continue

                if "42P10" in err or "no unique or exclusion constraint matching" in err.lower():
                    break

                log.warning(f"Upsert en lecciones ({on_conflict}) devolvió {resp.status_code}: {err[:280]}")
                break

        cid = str(data.get("curso_id", ""))
        num = data.get("numero") or data.get("orden_leccion") or data.get("orden")
        existing = []
        if cid and num is not None:
            for col_cand in ("numero", "orden_leccion", "orden"):
                try:
                    existing = self.select("lecciones", {"curso_id": f"eq.{cid}", col_cand: f"eq.{num}"})
                    if existing:
                        break
                except Exception:
                    pass

        if existing and existing[0].get("id") is not None:
            row_id = existing[0]["id"]
            self.update_safe("lecciones", {"id": f"eq.{row_id}"}, data)
            merged = dict(existing[0])
            merged.update(data)
            return merged

        insert_data = dict(data)
        for _ in range(10):
            resp = self.session.post(
                f"{self.base_rest}/lecciones",
                headers={"Content-Type": "application/json", "Prefer": "return=representation"},
                data=json.dumps(insert_data, ensure_ascii=False),
                timeout=25,
            )
            if resp.ok:
                rows = resp.json() if resp.text else []
                return rows[0] if (isinstance(rows, list) and rows) else insert_data

            err = resp.text
            missing_col = self._extract_missing_column(err)
            if missing_col and missing_col in insert_data:
                insert_data.pop(missing_col, None)
                continue
            if self._handle_bad_integer_syntax(insert_data, err):
                continue
            if self._handle_check_constraint_23514("lecciones", insert_data, err):
                continue
            raise RuntimeError(f"No se pudo guardar lección en Supabase ({resp.status_code}): {err[:350]}")

        return insert_data

    def ensure_bucket(self, bucket: str) -> None:
        try:
            resp = self.session.get(f"{self.base_storage}/bucket/{bucket}", timeout=12)
            if resp.ok:
                return
            self.session.post(
                f"{self.base_storage}/bucket",
                headers={"Content-Type": "application/json"},
                data=json.dumps({"id": bucket, "name": bucket, "public": True}),
                timeout=12,
            )
        except Exception as exc:
            log.debug(f"Verificación de bucket '{bucket}' omitida: {exc}")

    def upload_file(self, bucket: str, object_path: str, local_path: Path, content_type: str) -> str:
        self.ensure_bucket(bucket)
        clean_path = object_path.lstrip("/")
        file_bytes = local_path.read_bytes()

        def _do_upload() -> str:
            resp = self.session.post(
                f"{self.base_storage}/object/{bucket}/{clean_path}",
                headers={
                    "Content-Type": content_type,
                    "x-upsert": "true",
                },
                data=file_bytes,
                timeout=45,
            )
            if not resp.ok:
                raise RuntimeError(f"Storage upload falló ({resp.status_code}): {resp.text[:250]}")
            return f"{self.base_storage}/object/public/{bucket}/{clean_path}"

        return retry_call(_do_upload, retries=3, base_delay=2.0, label=f"upload:{bucket}/{clean_path}")

    def report_telemetry(self, progreso: int, mensaje: str, estado: str = "generando") -> None:
        pct = max(0, min(100, int(progreso)))
        _RUNTIME_STATE["last_progress"] = pct
        log.info(f"[TELEMETRÍA {pct:>3}%] {mensaje}")
        if self.cfg.dry_run:
            return
        self.update_safe(
            "cursos",
            {"id": f"eq.{self.cfg.curso_id}"},
            {
                "estado": estado,
                "progreso": pct,
                "porcentaje": pct,
                "mensaje_estado": mensaje[:240],
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )


# ==============================================================================
# 4. GEMINI ARCHITECT: DESCUBRIMIENTO DE MODELOS, REPARACIÓN JSON Y CONTENIDO
# ==============================================================================

class GeminiArchitect:
    EXCLUDED_MODEL_TOKENS = (
        "transcribe",
        "robotics",
        "customtools",
        "tts",
        "imagen",
        "image",
        "veo",
        "embedding",
        "aqa",
        "audio",
        "vision",
        "2.0",
        "2.5",
        "1.5",
        "1.0",
        "exp",
        "learnlm",
        "gemma",
        "nano",
    )

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.api_key = cfg.gemini_api_key
        self.base_url = "https://generativelanguage.googleapis.com/v1beta"
        self.session = requests.Session()
        self.models = self._discover_active_models()

    @classmethod
    def _model_priority(cls, model_name: str) -> Tuple[int, str]:
        m = model_name.lower()
        if m == "gemini-3.5-flash":
            return (0, m)
        if m == "gemini-flash-latest":
            return (1, m)
        if m == "gemini-3-flash-preview":
            return (2, m)
        if "flash" in m and "lite" not in m:
            return (3, m)
        if m in ("gemini-3.1-pro-preview", "gemini-pro-latest", "gemini-3.5-pro"):
            return (4, m)
        if "pro" in m and "lite" not in m:
            return (5, m)
        if m.startswith("gemini-4"):
            return (6, m)
        if m == "gemini-3.5-flash-lite":
            return (7, m)
        if m == "gemini-flash-lite-latest":
            return (8, m)
        if "lite" in m:
            return (9, m)
        return (10, m)

    def _discover_active_models(self) -> List[str]:
        if self.cfg.dry_run:
            return list(self.cfg.gemini_models)

        discovered: List[str] = []
        try:
            resp = self.session.get(
                f"{self.base_url}/models",
                params={"key": self.api_key, "pageSize": 100},
                timeout=15,
            )
            if resp.ok:
                raw_models = resp.json().get("models", [])
                for item in raw_models:
                    methods = item.get("supportedGenerationMethods", [])
                    if "generateContent" not in methods:
                        continue
                    short_name = re.sub(r"^models/", "", item.get("name", "")).strip()
                    lower_name = short_name.lower()
                    if not lower_name.startswith("gemini-"):
                        continue
                    if any(tok in lower_name for tok in self.EXCLUDED_MODEL_TOKENS):
                        continue
                    discovered.append(short_name)
        except Exception as exc:
            log.debug(f"No se pudo listar /v1beta/models ({exc}); usando lista configurada.")

        merged: List[str] = []
        seen = set()

        if discovered:
            # Si la API nos devolvió los modelos reales activos, solo aceptamos los verificados
            discovered_set = set(discovered)
            preferred = [
                re.sub(r"^models/", "", m).strip()
                for m in self.cfg.gemini_models
                if re.sub(r"^models/", "", m).strip() in discovered_set
            ]
            pool = preferred + sorted(discovered, key=self._model_priority)
        else:
            pool = list(self.cfg.gemini_models)

        for clean_m in pool:
            clean_m = re.sub(r"^models/", "", clean_m).strip()
            if not clean_m or clean_m in seen:
                continue
            if any(tok in clean_m.lower() for tok in self.EXCLUDED_MODEL_TOKENS):
                continue
            seen.add(clean_m)
            merged.append(clean_m)

        merged.sort(key=self._model_priority)
        final_models = merged[:16] if merged else list(self.cfg.gemini_models)
        log.info(f"🤖 Modelos Gemini activos verificados: {final_models}")
        return final_models

    @staticmethod
    def _parse_json_resilient(raw_text: str) -> Dict[str, Any]:
        if not raw_text:
            raise ValueError("Respuesta vacía de Gemini.")

        cleaned = raw_text.strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)

        start_idx = cleaned.find("{")
        if start_idx == -1:
            raise ValueError("No se encontró objeto JSON '{' en la respuesta.")
        candidate = cleaned[start_idx:]

        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        last_brace = candidate.rfind("}")
        if last_brace != -1:
            trimmed = candidate[: last_brace + 1]
            trimmed = re.sub(r",\s*([}\]])", r"\1", trimmed)
            try:
                parsed = json.loads(trimmed)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

        repaired = re.sub(r",\s*$", "", candidate.rstrip())
        in_str = False
        escape_next = False
        stack: List[str] = []
        for ch in repaired:
            if escape_next:
                escape_next = False
                continue
            if ch == "\\":
                escape_next = True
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

        if in_str:
            repaired += '"'
        repaired = re.sub(r",\s*$", "", repaired)
        while stack:
            repaired += stack.pop()
        repaired = re.sub(r",\s*([}\]])", r"\1", repaired)

        parsed = json.loads(repaired)
        if not isinstance(parsed, dict):
            raise ValueError("El JSON reparado no es un objeto raíz.")
        return parsed

    def generate_json(
        self,
        prompt: str,
        *,
        system_instruction: str = "",
        temperature: float = 0.55,
    ) -> Dict[str, Any]:
        last_error: Optional[Exception] = None

        sys_text = (
            (system_instruction.strip() + "\n\n") if system_instruction.strip() else ""
        ) + (
            "REGLAS ESTRICTAS DE FORMATO:\n"
            "1. Responde ÚNICAMENTE con un objeto JSON válido, sin texto antes ni después.\n"
            "2. Escapa correctamente todas las comillas dobles internas dentro de strings JSON.\n"
            "3. NUNCA pongas direcciones web ni URLs rodeadas de corchetes [ ] ni de paréntesis ( ). "
            "No uses enlaces Markdown [texto](url). Si incluyes una dirección web o enlace en HTML, "
            "usa directamente <a href=\"https://...\" target=\"_blank\" rel=\"noopener\">texto</a> "
            "o escribe la URL limpia sin [ ] ni ( )."
        )

        payload = {
            "systemInstruction": {"parts": [{"text": sys_text}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": 32768,
                "responseMimeType": "application/json",
            },
        }

        for model in self.models:
            url = f"{self.base_url}/models/{model}:generateContent"
            for attempt in range(1, 3):
                try:
                    resp = self.session.post(
                        url,
                        params={"key": self.api_key},
                        json=payload,
                        timeout=(15, 240),
                    )
                    if resp.status_code == 404:
                        last_error = RuntimeError(f"Modelo {model} no disponible (HTTP 404)")
                        log.warning(f"Modelo {model} no disponible (HTTP 404); pasando al siguiente...")
                        break

                    if resp.status_code in (429, 500, 502, 503, 504):
                        last_error = RuntimeError(f"Saturación HTTP {resp.status_code} en {model}")
                        wait_s = round(3.0 * attempt + random.uniform(0.1, 0.7), 1)
                        log.warning(
                            f"Saturación HTTP {resp.status_code} en {model} (intento {attempt}/2). "
                            f"Esperando {wait_s}s..."
                        )
                        time.sleep(wait_s)
                        continue

                    if not resp.ok:
                        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:260]}")

                    body = resp.json()
                    candidates = body.get("candidates") or []
                    if not candidates:
                        raise ValueError("Sin candidatos en respuesta de Gemini.")

                    parts = candidates[0].get("content", {}).get("parts", [])
                    raw_text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
                    parsed = self._parse_json_resilient(raw_text)
                    return sanitize_urls_recursive(parsed, allow_html_tags=True)

                except Exception as exc:
                    last_error = exc
                    log.warning(f"Fallo en {model} (intento {attempt}/2): {redact_secrets(str(exc))}")
                    if attempt < 2:
                        time.sleep(2.0)

            log.warning(f"Escalando al siguiente modelo tras finalizar intentos en {model}...")

        raise RuntimeError(f"Todos los modelos Gemini fallaron: {last_error}")

    def plan_course_roadmap(self, course_meta: Dict[str, Any], raw_lessons: List[Dict[str, Any]]) -> Dict[str, Any]:
        if self.cfg.dry_run:
            return {
                "titulo": course_meta.get("titulo", "Curso TecnoCore"),
                "descripcion": course_meta.get("descripcion", "Ruta formativa práctica paso a paso."),
                "nivel": course_meta.get("nivel", "Iniciación a Intermedio"),
                "lecciones": raw_lessons,
            }

        prompt = f"""
Diseña la hoja de ruta pedagógica de este curso de TecnoCore Academia con un tono cercano, claro, motivador y de tú a tú (como un profesor joven que explica las cosas fáciles y sin tecnicismos innecesarios).

DATOS DEL CURSO:
{json.dumps(course_meta, ensure_ascii=False, indent=2)}

LECCIONES PROPUESTAS:
{json.dumps(raw_lessons, ensure_ascii=False, indent=2)}

Devuelve un JSON con esta estructura exacta:
{{
  "titulo": "Título atractivo del curso",
  "descripcion": "Descripción cercana y clara del curso en 2-3 frases",
  "nivel": "Nivel del curso",
  "objetivos_generales": ["Objetivo 1", "Objetivo 2", "Objetivo 3"],
  "lecciones": [
    {{
      "numero": 1,
      "bloque_numero": 1,
      "bloque_titulo": "Nombre del bloque",
      "orden_leccion": 1,
      "titulo": "Título de la lección",
      "resumen_corto": "De qué trata esta clase en 1-2 frases cercanas",
      "palabras_clave": ["clave1", "clave2", "clave3"]
    }}
  ]
}}
"""
        result = self.generate_json(prompt, temperature=0.45)
        if not result.get("lecciones"):
            result["lecciones"] = raw_lessons
        return result

    def generate_lesson_script(self, course_meta: Dict[str, Any], lesson: Dict[str, Any]) -> Dict[str, Any]:
        prompt = f"""
Crea el guion audiovisual y las escenas de pizarra 2D interactiva para esta clase de TecnoCore Academia.
Tono: cercano, natural, de tú a tú, didáctico, con analogías cotidianas y ejemplos reales.
Duración objetivo del guion completo: entre 280 y 420 palabras repartidas en 5 o 6 escenas dinámicas.

CURSO: {course_meta.get('titulo')}
LECCIÓN {lesson.get('numero')}: {lesson.get('titulo')}
RESUMEN: {lesson.get('resumen_corto', '')}

REGLAS IMPORTANTES:
- En la narración ("narracion"), escribe texto natural hablado en español de España, sin etiquetas HTML, sin asteriscos Markdown, sin corchetes [ ] y sin paréntesis ( ) rodeando URLs.
- Cada escena controla nuestra pizarra digital 2D junto a la mascota de TecnoCore.
- Tipos visuales permitidos para "tipo_visual": "concepto_clave", "pasos", "comparativa", "codigo_terminal", "arquitectura".

Devuelve un JSON exacto:
{{
  "gancho_inicial": "Frase inicial potente para captar atención",
  "escenas": [
    {{
      "numero_escena": 1,
      "titulo_pizarra": "Título breve para la pizarra 2D",
      "subtitulo_pizarra": "Subtítulo o idea fuerza",
      "tipo_visual": "concepto_clave",
      "elementos": [
        {{"icono": "💡", "titulo": "Punto clave 1", "detalle": "Explicación visual corta"}},
        {{"icono": "⚡", "titulo": "Punto clave 2", "detalle": "Explicación visual corta"}},
        {{"icono": "🎯", "titulo": "Punto clave 3", "detalle": "Explicación visual corta"}}
      ],
      "bloque_codigo": "Opcional: comando o fragmento breve si tipo_visual es codigo_terminal",
      "narracion": "Texto exacto que leerá el locutor en esta escena de forma natural y cercana."
    }}
  ],
  "descripcion_youtube": "Descripción atractiva para YouTube sin URLs entre corchetes ni paréntesis.",
  "etiquetas_youtube": ["TecnoCore", "Informatica", "Educacion"]
}}
"""
        return self.generate_json(prompt, temperature=0.6)

    def generate_lesson_notes(
        self,
        course_meta: Dict[str, Any],
        lesson: Dict[str, Any],
        script_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        prompt = f"""
Redacta los apuntes completos de estudio de esta lección para TecnoCore Academia.
Estilo: súper claro, bien estructurado, visual, cercano (de tú a tú), con ejemplos prácticos paso a paso, tablas comparativas y trucos de examen/vida real.

CURSO: {course_meta.get('titulo')}
LECCIÓN {lesson.get('numero')}: {lesson.get('titulo')}
GUIÓN BASE: {json.dumps(script_data.get('escenas', []), ensure_ascii=False)[:3500]}

REGLAS SOBRE ENLACES Y HTML:
- El campo "contenido_html" debe usar HTML semántico limpio (<h2>, <h3>, <p>, <ul>, <li>, <table>, <thead>, <tbody>, <tr>, <th>, <td>, <pre><code>, <div class="tip-box">, <div class="warning-box">).
- NUNCA pongas direcciones web ni URLs dentro de corchetes [ ] ni dentro de paréntesis ( ).
- Si incluyes alguna referencia web, usa exclusivamente <a href="https://..." target="_blank" rel="noopener">nombre del recurso</a> sin [ ] ni ( ) alrededor.

Devuelve un JSON exacto:
{{
  "resumen_ejecutivo": "Resumen claro en 3-4 líneas",
  "contenido_html": "<h2>1. Introducción cercana</h2><p>...</p>...",
  "glosario": [
    {{"termino": "Término 1", "definicion": "Definición sencilla y directa"}}
  ],
  "puntos_clave": [
    "Idea clave 1",
    "Idea clave 2",
    "Idea clave 3",
    "Idea clave 4"
  ]
}}
"""
        return self.generate_json(prompt, temperature=0.5)

    def generate_lesson_exercises(
        self,
        course_meta: Dict[str, Any],
        lesson: Dict[str, Any],
        notes_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        prompt = f"""
Crea un boletín de 10 retos prácticos (ejercicios) con sus soluciones explicadas paso a paso para consolidar esta lección.
Tono cercano, motivador y muy claro. No uses corchetes [ ] ni paréntesis ( ) rodeando URLs o direcciones HTML.

CURSO: {course_meta.get('titulo')}
LECCIÓN {lesson.get('numero')}: {lesson.get('titulo')}
PUNTOS CLAVE: {json.dumps(notes_data.get('puntos_clave', []), ensure_ascii=False)}

Devuelve un JSON con exactamente 10 ejercicios:
{{
  "introduccion_boletin": "Mensaje breve de ánimo antes de empezar los 10 retos",
  "ejercicios": [
    {{
      "numero": 1,
      "dificultad": "Básico",
      "enunciado": "Planteamiento claro del reto práctico",
      "pista": "Pequeña ayuda para orientar al alumno",
      "solucion_paso_a_paso": "Explicación detallada y cercana de cómo resolverlo",
      "respuesta_final": "Resultado o conclusión concreta"
    }}
  ]
}}
"""
        return self.generate_json(prompt, temperature=0.55)


# ==============================================================================
# 5. ESTUDIO 2D CON MASCOTA TECNOCORE + SÍNTESIS DE VOZ SINCRONIZADA
# ==============================================================================

_2D_MASCOT_STUDIO_TEMPLATE = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8" />
<title>TecnoCore 2D Studio</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 1280px;
    height: 720px;
    overflow: hidden;
    background: #070b14;
    font-family: 'Segoe UI', system-ui, -apple-system, Roboto, sans-serif;
  }
  canvas {
    display: block;
    width: 1280px;
    height: 720px;
  }
</style>
</head>
<body>
<canvas id="stage" width="1280" height="720"></canvas>
<script>
(function () {
  const canvas = document.getElementById('stage');
  const ctx = canvas.getContext('2d');
  const W = 1280;
  const H = 720;

  let SCENE = {
    courseTitle: 'TecnoCore Academia',
    lessonNumber: 1,
    lessonTitle: 'Lección',
    sceneIndex: 1,
    totalScenes: 5,
    boardTitle: 'Conceptos Clave',
    boardSubtitle: '',
    visualType: 'concepto_clave',
    items: [],
    codeBlock: '',
    words: [],
    duration: 10.0
  };

  window.initScene = function (payload) {
    SCENE = Object.assign({}, SCENE, payload || {});
    if (!Array.isArray(SCENE.items)) SCENE.items = [];
    if (!Array.isArray(SCENE.words)) SCENE.words = [];
    if (!SCENE.duration || SCENE.duration <= 0) SCENE.duration = 10.0;
    return true;
  };

  function roundRect(x, y, w, h, r) {
    const radius = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + radius, y);
    ctx.arcTo(x + w, y, x + w, y + h, radius);
    ctx.arcTo(x + w, y + h, x, y + h, radius);
    ctx.arcTo(x, y + h, x, y, radius);
    ctx.arcTo(x, y, x + w, y, radius);
    ctx.closePath();
  }

  function wrapLines(text, maxWidth, font) {
    ctx.font = font;
    const raw = String(text || '').replace(/\r/g, '');
    const paragraphs = raw.split(String.fromCharCode(10));
    const lines = [];
    for (let p = 0; p < paragraphs.length; p++) {
      const words = paragraphs[p].split(/\s+/).filter(Boolean);
      if (words.length === 0) {
        lines.push('');
        continue;
      }
      let current = words[0];
      for (let i = 1; i < words.length; i++) {
        const test = current + ' ' + words[i];
        if (ctx.measureText(test).width <= maxWidth) {
          current = test;
        } else {
          lines.push(current);
          current = words[i];
        }
      }
      lines.push(current);
    }
    return lines;
  }

  function drawBackground(t) {
    const grad = ctx.createLinearGradient(0, 0, W, H);
    grad.addColorStop(0, '#070c18');
    grad.addColorStop(0.55, '#0c1528');
    grad.addColorStop(1, '#08101f');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);

    ctx.strokeStyle = 'rgba(56, 189, 248, 0.05)';
    ctx.lineWidth = 1;
    const step = 48;
    const offset = (t * 10) % step;
    for (let x = -step + offset; x < W; x += step) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, H);
      ctx.stroke();
    }
    for (let y = -step + offset; y < H; y += step) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(W, y);
      ctx.stroke();
    }

    const glow1 = ctx.createRadialGradient(210, 340, 20, 210, 340, 270);
    glow1.addColorStop(0, 'rgba(14, 165, 233, 0.18)');
    glow1.addColorStop(1, 'rgba(14, 165, 233, 0)');
    ctx.fillStyle = glow1;
    ctx.fillRect(0, 0, 520, 650);

    const glow2 = ctx.createRadialGradient(930, 260, 30, 930, 260, 420);
    glow2.addColorStop(0, 'rgba(99, 102, 241, 0.14)');
    glow2.addColorStop(1, 'rgba(99, 102, 241, 0)');
    ctx.fillStyle = glow2;
    ctx.fillRect(420, 0, 860, 620);
  }

  function drawHeader(t) {
    roundRect(32, 20, W - 64, 56, 14);
    ctx.fillStyle = 'rgba(15, 23, 42, 0.85)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.28)';
    ctx.lineWidth = 1.5;
    ctx.stroke();

    roundRect(46, 31, 186, 34, 9);
    const badgeGrad = ctx.createLinearGradient(46, 31, 232, 65);
    badgeGrad.addColorStop(0, '#0284c7');
    badgeGrad.addColorStop(1, '#4f46e5');
    ctx.fillStyle = badgeGrad;
    ctx.fill();

    ctx.fillStyle = '#ffffff';
    ctx.font = 'bold 14px Segoe UI, sans-serif';
    ctx.fillText('⚡ TECNOCORE ACADEMIA', 58, 53);

    ctx.fillStyle = '#e2e8f0';
    ctx.font = '600 16px Segoe UI, sans-serif';
    const titleStr = 'Tema ' + SCENE.lessonNumber + ' · ' + String(SCENE.lessonTitle || '');
    ctx.fillText(titleStr.slice(0, 68), 250, 53);

    const pillText = 'Escena ' + SCENE.sceneIndex + ' / ' + SCENE.totalScenes;
    roundRect(W - 180, 32, 134, 32, 9);
    ctx.fillStyle = 'rgba(56, 189, 248, 0.14)';
    ctx.fill();
    ctx.fillStyle = '#38bdf8';
    ctx.font = 'bold 14px Segoe UI, sans-serif';
    ctx.fillText(pillText, W - 158, 53);
  }

  function drawMascot(t, isSpeaking) {
    const cx = 195;
    const bob = Math.sin(t * 3.1) * 7;
    const cy = 335 + bob;

    ctx.save();

    ctx.fillStyle = 'rgba(2, 6, 23, 0.55)';
    ctx.beginPath();
    ctx.ellipse(cx, 535, 72 - bob * 0.6, 14, 0, 0, Math.PI * 2);
    ctx.fill();

    const antWave = Math.sin(t * 4.5) * 5;
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(cx, cy - 118);
    ctx.lineTo(cx + antWave, cy - 152);
    ctx.stroke();

    ctx.fillStyle = isSpeaking ? '#22d3ee' : '#38bdf8';
    ctx.beginPath();
    ctx.arc(cx + antWave, cy - 156, 9, 0, Math.PI * 2);
    ctx.fill();

    roundRect(cx - 56, cy + 16, 112, 108, 28);
    const bodyGrad = ctx.createLinearGradient(cx - 56, cy + 16, cx + 56, cy + 124);
    bodyGrad.addColorStop(0, '#1e293b');
    bodyGrad.addColorStop(1, '#0f172a');
    ctx.fillStyle = bodyGrad;
    ctx.fill();
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 2.5;
    ctx.stroke();

    roundRect(cx - 28, cy + 44, 56, 40, 12);
    ctx.fillStyle = 'rgba(14, 165, 233, 0.16)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.6)';
    ctx.lineWidth = 1.5;
    ctx.stroke();

    for (let b = 0; b < 4; b++) {
      const amp = isSpeaking ? (8 + Math.abs(Math.sin(t * 14 + b * 1.7)) * 18) : 6;
      ctx.fillStyle = '#38bdf8';
      roundRect(cx - 18 + b * 10, cy + 76 - amp, 6, amp, 3);
      ctx.fill();
    }

    ctx.strokeStyle = '#64748b';
    ctx.lineWidth = 10;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(cx - 60, cy + 38);
    ctx.lineTo(cx - 86, cy + 82 + Math.sin(t * 2.5) * 6);
    ctx.stroke();

    const pointLift = isSpeaking ? Math.sin(t * 5.2) * 10 : 0;
    ctx.beginPath();
    ctx.moveTo(cx + 60, cy + 36);
    ctx.lineTo(cx + 104, cy + 12 + pointLift);
    ctx.stroke();

    ctx.fillStyle = '#38bdf8';
    ctx.beginPath();
    ctx.arc(cx + 108, cy + 10 + pointLift, 9, 0, Math.PI * 2);
    ctx.fill();

    roundRect(cx - 74, cy - 118, 148, 122, 34);
    const headGrad = ctx.createLinearGradient(cx - 74, cy - 118, cx + 74, cy + 4);
    headGrad.addColorStop(0, '#1e293b');
    headGrad.addColorStop(1, '#0f172a');
    ctx.fillStyle = headGrad;
    ctx.fill();
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 3;
    ctx.stroke();

    roundRect(cx - 56, cy - 98, 112, 82, 20);
    ctx.fillStyle = '#040812';
    ctx.fill();
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.45)';
    ctx.lineWidth = 1.5;
    ctx.stroke();

    const blinkCycle = t % 4.2;
    const isBlinking = blinkCycle > 4.02;
    ctx.fillStyle = '#38bdf8';
    if (isBlinking) {
      roundRect(cx - 38, cy - 68, 24, 4, 2);
      ctx.fill();
      roundRect(cx + 14, cy - 68, 24, 4, 2);
      ctx.fill();
    } else {
      ctx.beginPath();
      ctx.arc(cx - 26, cy - 66, 11, 0, Math.PI * 2);
      ctx.arc(cx + 26, cy - 66, 11, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = '#ffffff';
      ctx.beginPath();
      ctx.arc(cx - 23, cy - 69, 4, 0, Math.PI * 2);
      ctx.arc(cx + 29, cy - 69, 4, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.fillStyle = '#22d3ee';
    if (isSpeaking) {
      const mouthH = 6 + Math.abs(Math.sin(t * 18)) * 12;
      roundRect(cx - 16, cy - 42, 32, mouthH, 6);
      ctx.fill();
    } else {
      ctx.strokeStyle = '#38bdf8';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(cx, cy - 42, 13, 0.15 * Math.PI, 0.85 * Math.PI);
      ctx.stroke();
    }

    roundRect(cx - 64, 548, 128, 28, 8);
    ctx.fillStyle = 'rgba(15, 23, 42, 0.9)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.35)';
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = '#7dd3fc';
    ctx.font = 'bold 13px Segoe UI, sans-serif';
    ctx.fillText('🤖 PROFE BYTE 2D', cx - 53, 566);

    ctx.restore();
  }

  function drawBoard(t) {
    const bx = 370;
    const by = 94;
    const bw = 878;
    const bh = 482;

    roundRect(bx, by, bw, bh, 20);
    ctx.fillStyle = 'rgba(13, 21, 38, 0.94)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.34)';
    ctx.lineWidth = 2;
    ctx.stroke();

    roundRect(bx + 24, by + 22, bw - 48, 86, 14);
    const topGrad = ctx.createLinearGradient(bx + 24, by + 22, bx + bw - 24, by + 108);
    topGrad.addColorStop(0, 'rgba(14, 165, 233, 0.16)');
    topGrad.addColorStop(1, 'rgba(99, 102, 241, 0.14)');
    ctx.fillStyle = topGrad;
    ctx.fill();

    ctx.fillStyle = '#f8fafc';
    ctx.font = 'bold 26px Segoe UI, sans-serif';
    ctx.fillText(String(SCENE.boardTitle || '').slice(0, 54), bx + 42, by + 60);

    if (SCENE.boardSubtitle) {
      ctx.fillStyle = '#94a3b8';
      ctx.font = '500 16px Segoe UI, sans-serif';
      ctx.fillText(String(SCENE.boardSubtitle).slice(0, 82), bx + 42, by + 90);
    }

    const items = SCENE.items || [];
    const progressRatio = Math.min(1, Math.max(0, t / Math.max(0.1, SCENE.duration)));

    if (SCENE.visualType === 'codigo_terminal' && SCENE.codeBlock) {
      roundRect(bx + 24, by + 124, bw - 48, 148, 12);
      ctx.fillStyle = '#030712';
      ctx.fill();
      ctx.strokeStyle = 'rgba(34, 197, 94, 0.45)';
      ctx.lineWidth = 1.5;
      ctx.stroke();

      ctx.fillStyle = '#22c55e';
      ctx.font = 'bold 13px Consolas, monospace';
      ctx.fillText('$ terminal@tecnocore:~', bx + 40, by + 148);

      const codeLines = wrapLines(SCENE.codeBlock, bw - 88, '15px Consolas, monospace').slice(0, 5);
      ctx.fillStyle = '#e2e8f0';
      ctx.font = '15px Consolas, monospace';
      for (let i = 0; i < codeLines.length; i++) {
        ctx.fillText(codeLines[i], bx + 40, by + 174 + i * 21);
      }

      const subItems = items.slice(0, 2);
      const colW = (bw - 64) / 2;
      for (let i = 0; i < subItems.length; i++) {
        const cx = bx + 24 + i * (colW + 16);
        const cy = by + 288;
        roundRect(cx, cy, colW, 166, 14);
        ctx.fillStyle = 'rgba(30, 41, 59, 0.72)';
        ctx.fill();
        ctx.strokeStyle = 'rgba(56, 189, 248, 0.25)';
        ctx.stroke();

        const it = subItems[i] || {};
        ctx.fillStyle = '#38bdf8';
        ctx.font = 'bold 18px Segoe UI, sans-serif';
        ctx.fillText((it.icono || '🔹') + ' ' + String(it.titulo || '').slice(0, 30), cx + 18, cy + 36);

        const dLines = wrapLines(it.detalle || '', colW - 36, '15px Segoe UI, sans-serif').slice(0, 4);
        ctx.fillStyle = '#cbd5e1';
        ctx.font = '15px Segoe UI, sans-serif';
        for (let l = 0; l < dLines.length; l++) {
          ctx.fillText(dLines[l], cx + 18, cy + 68 + l * 22);
        }
      }
      return;
    }

    const visibleItems = items.slice(0, 4);
    const count = Math.max(1, visibleItems.length);
    const cardH = count <= 2 ? 156 : (count === 3 ? 104 : 78);
    const gap = 12;

    for (let i = 0; i < visibleItems.length; i++) {
      const revealThreshold = (i / count) * 0.65;
      const alpha = Math.min(1, Math.max(0.22, (progressRatio - revealThreshold + 0.25) * 3.5));
      const isHighlighted = Math.floor(progressRatio * count) === i;

      const cy = by + 126 + i * (cardH + gap);
      const cx = bx + 24;
      const cw = bw - 48;

      ctx.save();
      ctx.globalAlpha = alpha;

      roundRect(cx, cy, cw, cardH, 14);
      ctx.fillStyle = isHighlighted ? 'rgba(14, 165, 233, 0.16)' : 'rgba(30, 41, 59, 0.65)';
      ctx.fill();
      ctx.strokeStyle = isHighlighted ? '#38bdf8' : 'rgba(148, 163, 184, 0.22)';
      ctx.lineWidth = isHighlighted ? 2 : 1.2;
      ctx.stroke();

      const item = visibleItems[i] || {};
      const iconStr = String(item.icono || '💡');
      const titleStr = String(item.titulo || '');
      const detailStr = String(item.detalle || '');

      ctx.fillStyle = '#f8fafc';
      ctx.font = 'bold 19px Segoe UI, sans-serif';
      ctx.fillText(iconStr + '  ' + titleStr.slice(0, 56), cx + 22, cy + 32);

      const maxDetailLines = count <= 2 ? 3 : (count === 3 ? 2 : 1);
      const dLines = wrapLines(detailStr, cw - 44, '15px Segoe UI, sans-serif').slice(0, maxDetailLines);
      ctx.fillStyle = '#cbd5e1';
      ctx.font = '15px Segoe UI, sans-serif';
      for (let l = 0; l < dLines.length; l++) {
        ctx.fillText(dLines[l], cx + 22, cy + 58 + l * 21);
      }

      ctx.restore();
    }
  }

  function drawSubtitles(t) {
    const words = SCENE.words || [];
    const barX = 32;
    const barY = 594;
    const barW = W - 64;
    const barH = 98;

    roundRect(barX, barY, barW, barH, 16);
    ctx.fillStyle = 'rgba(9, 14, 26, 0.94)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.25)';
    ctx.lineWidth = 1.5;
    ctx.stroke();

    const pct = Math.min(1, Math.max(0, t / Math.max(0.1, SCENE.duration)));
    roundRect(barX + 16, barY + barH - 10, (barW - 32) * pct, 4, 2);
    ctx.fillStyle = '#38bdf8';
    ctx.fill();

    if (words.length === 0) return false;

    let activeIdx = 0;
    for (let i = 0; i < words.length; i++) {
      if (t >= words[i].start) {
        activeIdx = i;
      } else {
        break;
      }
    }

    const windowSize = 14;
    const pageIdx = Math.floor(activeIdx / windowSize);
    const sliceStart = pageIdx * windowSize;
    const chunk = words.slice(sliceStart, sliceStart + windowSize);

    ctx.font = '600 22px Segoe UI, sans-serif';
    let totalW = 0;
    const widths = chunk.map(w => {
      const m = ctx.measureText(w.word + ' ').width;
      totalW += m;
      return m;
    });

    let cursorX = Math.max(barX + 28, (W - totalW) / 2);
    const textY = barY + 52;

    for (let i = 0; i < chunk.length; i++) {
      const globalIdx = sliceStart + i;
      const isCurrent = globalIdx === activeIdx;
      const wObj = chunk[i];

      if (isCurrent) {
        roundRect(cursorX - 6, textY - 24, widths[i] + 4, 34, 8);
        ctx.fillStyle = 'rgba(14, 165, 233, 0.28)';
        ctx.fill();
        ctx.fillStyle = '#38bdf8';
        ctx.font = 'bold 23px Segoe UI, sans-serif';
      } else {
        ctx.fillStyle = globalIdx < activeIdx ? '#e2e8f0' : '#94a3b8';
        ctx.font = '600 22px Segoe UI, sans-serif';
      }

      ctx.fillText(wObj.word, cursorX, textY);
      cursorX += widths[i];
    }

    const activeWord = words[activeIdx];
    return activeWord ? (t >= activeWord.start && t <= activeWord.end + 0.15) : false;
  }

  window.renderAt = function (t) {
    const timeSec = Number(t) || 0;
    drawBackground(timeSec);
    drawHeader(timeSec);
    const speaking = drawSubtitles(timeSec);
    drawMascot(timeSec, speaking);
    drawBoard(timeSec);
    return true;
  };
})();
</script>
</body>
</html>
"""


class SiliconValleyVideoStudio:
    FALLBACK_VOICES = [
        "es-ES-AlvaroNeural",
        "es-ES-ElviraNeural",
        "es-MX-JorgeNeural",
        "es-AR-TomasNeural",
    ]

    def __init__(self, cfg: Config, browser_mgr: BrowserManager):
        self.cfg = cfg
        self.browser_mgr = browser_mgr
        self.fps = 24

    def _probe_audio_duration(self, audio_path: Path) -> float:
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        try:
            dur = float((res.stdout or "").strip())
            if dur > 0.2:
                return dur
        except ValueError:
            pass
        return 6.0

    def synthesize_speech(self, text: str, out_mp3: Path) -> Tuple[float, List[Dict[str, Any]]]:
        clean_text = clean_html_and_urls(re.sub(r"<[^>]+>", " ", text or ""), allow_html_tags=False)
        clean_text = re.sub(r"\s+", " ", clean_text).strip()
        if not clean_text:
            clean_text = "Continuamos con el siguiente punto de la lección."

        voices_to_try = [self.cfg.voice_name] + [
            v for v in self.FALLBACK_VOICES if v != self.cfg.voice_name
        ]

        try:
            import edge_tts

            for voice in voices_to_try:
                try:
                    async def _synth_stream(selected_voice: str = voice) -> List[Dict[str, Any]]:
                        communicate = edge_tts.Communicate(clean_text, selected_voice, rate="+4%")
                        boundaries: List[Dict[str, Any]] = []
                        with open(out_mp3, "wb") as audio_fh:
                            async for chunk in communicate.stream():
                                ctype = chunk.get("type")
                                if ctype == "audio":
                                    audio_fh.write(chunk["data"])
                                elif ctype == "WordBoundary":
                                    offset_s = float(chunk.get("offset", 0)) / 10_000_000.0
                                    dur_s = max(0.12, float(chunk.get("duration", 2_000_000)) / 10_000_000.0)
                                    word_txt = str(chunk.get("text", "")).strip()
                                    if word_txt:
                                        boundaries.append({
                                            "word": word_txt,
                                            "start": round(offset_s, 3),
                                            "end": round(offset_s + dur_s, 3),
                                        })
                        return boundaries

                    word_timings = run_async_safe(_synth_stream(voice))
                    if out_mp3.exists() and out_mp3.stat().st_size > 400:
                        duration = self._probe_audio_duration(out_mp3)
                        if not word_timings:
                            word_timings = self._estimate_word_timings(clean_text, duration)
                        return duration, word_timings
                except Exception as v_exc:
                    log.debug(f"Voz {voice} falló ({v_exc}), probando siguiente voz...")
        except ImportError:
            log.warning("edge-tts no está instalado; usando síntesis de respaldo.")

        words = clean_text.split()
        fallback_dur = max(4.0, len(words) * 0.36)
        try:
            from gtts import gTTS
            tts = gTTS(text=clean_text, lang="es")
            tts.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 400:
                fallback_dur = self._probe_audio_duration(out_mp3)
                return fallback_dur, self._estimate_word_timings(clean_text, fallback_dur)
        except Exception:
            pass

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=mono",
                "-t",
                f"{fallback_dur:.2f}",
                "-q:a",
                "9",
                "-acodec",
                "libmp3lame",
                str(out_mp3),
            ],
            capture_output=True,
            check=True,
        )
        return fallback_dur, self._estimate_word_timings(clean_text, fallback_dur)

    @staticmethod
    def _estimate_word_timings(text: str, duration: float) -> List[Dict[str, Any]]:
        words = [w for w in text.split() if w]
        if not words:
            return []
        step = duration / len(words)
        timings = []
        for idx, word in enumerate(words):
            start = idx * step
            end = min(duration, (idx + 1) * step)
            timings.append({
                "word": word,
                "start": round(start, 3),
                "end": round(max(start + 0.1, end), 3),
            })
        return timings

    def _render_2d_segment_clip(
        self,
        *,
        scene_payload: Dict[str, Any],
        audio_path: Path,
        duration: float,
        clip_out: Path,
        html_path: Path,
    ) -> float:
        html_path.write_text(_2D_MASCOT_STUDIO_TEMPLATE, encoding="utf-8")
        context, page = self.browser_mgr.new_page(viewport={"width": 1280, "height": 720})
        page_errors: List[str] = []

        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on(
            "console",
            lambda msg: page_errors.append(msg.text) if msg.type == "error" else None,
        )

        try:
            page.goto(html_path.as_uri(), wait_until="domcontentloaded", timeout=15000)
            page.wait_for_function("typeof window.renderAt === 'function'", timeout=15000)
            page.evaluate("(payload) => window.initScene(payload)", scene_payload)

            total_frames = max(1, int(math.ceil(duration * self.fps)))
            ffmpeg_cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "image2pipe",
                "-vcodec",
                "png",
                "-r",
                str(self.fps),
                "-i",
                "-",
                "-i",
                str(audio_path),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "22",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-shortest",
                str(clip_out),
            ]

            proc = subprocess.Popen(
                ffmpeg_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )

            assert proc.stdin is not None
            for frame_idx in range(total_frames):
                t_sec = frame_idx / float(self.fps)
                page.evaluate("(t) => window.renderAt(t)", t_sec)
                png_bytes = page.screenshot(type="png")
                proc.stdin.write(png_bytes)

            proc.stdin.close()
            stderr_bytes = proc.stderr.read() if proc.stderr else b""
            ret_code = proc.wait(timeout=120)
            if ret_code != 0:
                err_tail = stderr_bytes.decode("utf-8", errors="ignore")[-400:]
                raise RuntimeError(f"FFmpeg falló al codificar clip 2D ({ret_code}): {err_tail}")

            return duration
        except Exception as exc:
            if page_errors:
                log.error(f"Errores JS detectados en pizarra 2D: {page_errors}")
            raise exc
        finally:
            try:
                context.close()
            except Exception:
                pass

    def build_lesson_video(
        self,
        *,
        course_title: str,
        lesson_num: int,
        lesson_title: str,
        script_data: Dict[str, Any],
        work_dir: Path,
    ) -> Tuple[Path, str]:
        work_dir.mkdir(parents=True, exist_ok=True)
        escenas = script_data.get("escenas") or []
        if not escenas:
            escenas = [{
                "numero_escena": 1,
                "titulo_pizarra": lesson_title,
                "subtitulo_pizarra": course_title,
                "tipo_visual": "concepto_clave",
                "elementos": [
                    {"icono": "💡", "titulo": lesson_title, "detalle": "Resumen práctico de la lección."}
                ],
                "narracion": f"Bienvenidos a la lección {lesson_num}: {lesson_title}.",
            }]

        clip_paths: List[Path] = []
        chapters_lines: List[str] = []
        elapsed = 0.0
        total_scenes = len(escenas)
        html_template_path = work_dir / "studio_2d.html"

        for idx, esc_item in enumerate(escenas, start=1):
            seg_audio = work_dir / f"seg_{idx:02d}.mp3"
            seg_clip = work_dir / f"seg_{idx:02d}.mp4"
            narracion = str(esc_item.get("narracion") or esc_item.get("titulo_pizarra") or lesson_title)

            dur_s, word_timings = self.synthesize_speech(narracion, seg_audio)
            padded_dur = dur_s + 0.35

            scene_payload = {
                "courseTitle": course_title,
                "lessonNumber": lesson_num,
                "lessonTitle": lesson_title,
                "sceneIndex": idx,
                "totalScenes": total_scenes,
                "boardTitle": esc_item.get("titulo_pizarra") or lesson_title,
                "boardSubtitle": esc_item.get("subtitulo_pizarra") or "",
                "visualType": esc_item.get("tipo_visual") or "concepto_clave",
                "items": esc_item.get("elementos") or [],
                "codeBlock": esc_item.get("bloque_codigo") or "",
                "words": word_timings,
                "duration": padded_dur,
            }

            clip_dur = self._render_2d_segment_clip(
                scene_payload=scene_payload,
                audio_path=seg_audio,
                duration=padded_dur,
                clip_out=seg_clip,
                html_path=html_template_path,
            )
            clip_paths.append(seg_clip)
            chapters_lines.append(
                f"{format_timestamp(elapsed)} {esc_item.get('titulo_pizarra') or f'Parte {idx}'}"
            )
            elapsed += clip_dur

        final_mp4 = work_dir / f"leccion_{lesson_num:02d}.mp4"
        if len(clip_paths) == 1:
            shutil.copy2(clip_paths[0], final_mp4)
        else:
            concat_file = work_dir / "concat_list.txt"
            concat_file.write_text(
                "\n".join(f"file '{p.as_posix()}'" for p in clip_paths) + "\n",
                encoding="utf-8",
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(concat_file),
                    "-c",
                    "copy",
                    str(final_mp4),
                ],
                capture_output=True,
                check=True,
            )

        return final_mp4, "\n".join(chapters_lines)


# ==============================================================================
# 6. RENDERIZADOR DE DOCUMENTOS PDF (APUNTES Y BOLETÍN DE EJERCICIOS)
# ==============================================================================

class DocumentPublisher:
    def __init__(self, browser_mgr: BrowserManager):
        self.browser_mgr = browser_mgr

    def _html_to_pdf(self, html_doc: str, pdf_out: Path) -> Path:
        clean_doc = clean_html_and_urls(html_doc, allow_html_tags=True)
        temp_html = pdf_out.with_suffix(".html")
        temp_html.write_text(clean_doc, encoding="utf-8")

        context, page = self.browser_mgr.new_page(viewport={"width": 1200, "height": 1600})
        try:
            page.goto(temp_html.as_uri(), wait_until="load", timeout=20000)
            page.pdf(
                path=str(pdf_out),
                format="A4",
                print_background=True,
                margin={"top": "16mm", "bottom": "16mm", "left": "14mm", "right": "14mm"},
            )
            return pdf_out
        finally:
            try:
                context.close()
            except Exception:
                pass
            try:
                temp_html.unlink(missing_ok=True)
            except Exception:
                pass

    def build_notes_pdf(
        self,
        *,
        course_title: str,
        lesson_num: int,
        lesson_title: str,
        notes_data: Dict[str, Any],
        pdf_out: Path,
    ) -> Path:
        body_html = clean_html_and_urls(
            str(notes_data.get("contenido_html") or "<p>Contenido de la lección.</p>"),
            allow_html_tags=True,
        )
        puntos = notes_data.get("puntos_clave") or []
        glosario = notes_data.get("glosario") or []

        puntos_html = "".join(
            f"<li>{clean_html_and_urls(esc(p), allow_html_tags=False)}</li>" for p in puntos
        )
        glosario_html = "".join(
            f"<tr><td><strong>{esc(g.get('termino', ''))}</strong></td>"
            f"<td>{clean_html_and_urls(esc(g.get('definicion', '')), allow_html_tags=False)}</td></tr>"
            for g in glosario
            if isinstance(g, dict)
        )

        full_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8" />
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; color: #1e293b; line-height: 1.6; font-size: 11pt; }}
  .hero {{ background: linear-gradient(135deg, #0f172a, #1e3a8a); color: #fff; padding: 22px 26px; border-radius: 12px; margin-bottom: 20px; }}
  .hero .tag {{ font-size: 9pt; text-transform: uppercase; letter-spacing: 1px; color: #7dd3fc; font-weight: 700; }}
  .hero h1 {{ margin: 6px 0 4px; font-size: 19pt; }}
  .hero p {{ margin: 0; color: #cbd5e1; font-size: 10pt; }}
  h2 {{ color: #0f172a; border-bottom: 2px solid #0284c7; padding-bottom: 4px; margin-top: 20px; font-size: 13.5pt; }}
  h3 {{ color: #0369a1; margin-top: 14px; font-size: 11.5pt; }}
  pre {{ background: #0f172a; color: #f8fafc; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 9.5pt; }}
  table {{ width: 100%; border-collapse: collapse; margin: 14px 0; }}
  th {{ background: #0284c7; color: #fff; text-align: left; padding: 8px 10px; font-size: 10pt; }}
  td {{ border: 1px solid #cbd5e1; padding: 8px 10px; font-size: 9.8pt; }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  .tip-box {{ background: #ecfeff; border-left: 4px solid #06b6d4; padding: 10px 14px; border-radius: 6px; margin: 12px 0; }}
  .warning-box {{ background: #fffbeb; border-left: 4px solid #f59e0b; padding: 10px 14px; border-radius: 6px; margin: 12px 0; }}
  a {{ color: #0284c7; text-decoration: underline; word-break: break-all; }}
</style>
</head>
<body>
  <div class="hero">
    <div class="tag">TecnoCore Academia · Apuntes Oficiales</div>
    <h1>Tema {lesson_num}: {esc(lesson_title)}</h1>
    <p>{esc(course_title)}</p>
  </div>
  <div class="tip-box"><strong>Resumen rápido:</strong> {clean_html_and_urls(esc(notes_data.get('resumen_ejecutivo', '')), allow_html_tags=False)}</div>
  {body_html}
  {"<h2>Ideas clave para recordar</h2><ul>" + puntos_html + "</ul>" if puntos_html else ""}
  {"<h2>Glosario esencial</h2><table><thead><tr><th>Concepto</th><th>Definición</th></tr></thead><tbody>" + glosario_html + "</tbody></table>" if glosario_html else ""}
</body>
</html>"""
        return self._html_to_pdf(full_html, pdf_out)

    def build_exercises_pdf(
        self,
        *,
        course_title: str,
        lesson_num: int,
        lesson_title: str,
        exercises_data: Dict[str, Any],
        pdf_out: Path,
    ) -> Path:
        ejercicios = exercises_data.get("ejercicios") or []
        cards_html = []
        for idx, ej in enumerate(ejercicios, start=1):
            if not isinstance(ej, dict):
                continue
            num = ej.get("numero", idx)
            dif = esc(ej.get("dificultad", "Práctico"))
            enun = clean_html_and_urls(esc(ej.get("enunciado", "")), allow_html_tags=False)
            pista = clean_html_and_urls(esc(ej.get("pista", "")), allow_html_tags=False)
            sol = clean_html_and_urls(esc(ej.get("solucion_paso_a_paso", "")), allow_html_tags=False)
            resp = clean_html_and_urls(esc(ej.get("respuesta_final", "")), allow_html_tags=False)

            cards_html.append(f"""
            <div class="card">
              <div class="card-head">
                <span class="badge">Reto #{num}</span>
                <span class="diff">{dif}</span>
              </div>
              <p><strong>Enunciado:</strong> {enun}</p>
              {"<p class='hint'><strong>Pista:</strong> " + pista + "</p>" if pista else ""}
              <div class="sol">
                <p><strong>Solución paso a paso:</strong> {sol}</p>
                <p><strong>Respuesta final:</strong> {resp}</p>
              </div>
            </div>
            """)

        full_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8" />
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; color: #1e293b; line-height: 1.55; font-size: 10.5pt; }}
  .hero {{ background: linear-gradient(135deg, #064e3b, #0284c7); color: #fff; padding: 20px 24px; border-radius: 12px; margin-bottom: 18px; }}
  .hero h1 {{ margin: 4px 0; font-size: 18pt; }}
  .card {{ border: 1px solid #cbd5e1; border-radius: 10px; padding: 12px 16px; margin-bottom: 12px; page-break-inside: avoid; }}
  .card-head {{ display: flex; justify-content: space-between; margin-bottom: 6px; }}
  .badge {{ background: #0284c7; color: #fff; padding: 2px 10px; border-radius: 999px; font-weight: 700; font-size: 9pt; }}
  .diff {{ color: #475569; font-weight: 600; font-size: 9pt; }}
  .hint {{ color: #0369a1; font-size: 9.8pt; }}
  .sol {{ background: #f1f5f9; padding: 8px 12px; border-radius: 8px; margin-top: 6px; }}
</style>
</head>
<body>
  <div class="hero">
    <div>TecnoCore Academia · Boletín de 10 Retos Prácticos</div>
    <h1>Ejercicios Tema {lesson_num}: {esc(lesson_title)}</h1>
    <div>{esc(course_title)}</div>
  </div>
  {"".join(cards_html)}
</body>
</html>"""
        return self._html_to_pdf(full_html, pdf_out)


# ==============================================================================
# 7. SUBIDA A YOUTUBE (CON CAPÍTULOS Y DESCRIPCIÓN LIMPIA)
# ==============================================================================

class YouTubeUploader:
    def __init__(self, cfg: Config):
        self.cfg = cfg

    def upload_video(
        self,
        *,
        video_path: Path,
        title: str,
        description: str,
        tags: List[str],
    ) -> Optional[str]:
        if not self.cfg.has_youtube:
            return None

        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload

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
            )

        if not creds.valid:
            creds.refresh(Request())

        youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
        clean_desc = clean_html_and_urls(description, allow_html_tags=False)

        body = {
            "snippet": {
                "title": title[:98],
                "description": clean_desc[:4900],
                "tags": [str(t)[:30] for t in (tags or ["TecnoCore"])][:15],
                "categoryId": "27",
                "defaultLanguage": "es",
            },
            "status": {
                "privacyStatus": "unlisted",
                "selfDeclaredMadeForKids": False,
            },
        }

        media = MediaFileUpload(str(video_path), chunksize=4 * 1024 * 1024, resumable=True, mimetype="video/mp4")
        request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

        response = None
        while response is None:
            _, response = request.next_chunk()

        video_id = response.get("id")
        if video_id:
            return f"https://www.youtube.com/watch?v={video_id}"
        return None


# ==============================================================================
# 8. ORQUESTADOR PRINCIPAL DEL CURSO
# ==============================================================================

class CourseOrchestrator:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.db = SupabaseShield(cfg)
        self.architect = GeminiArchitect(cfg)
        self.browser_mgr = BrowserManager()
        self.studio = SiliconValleyVideoStudio(cfg, self.browser_mgr)
        self.publisher = DocumentPublisher(self.browser_mgr)
        self.yt = YouTubeUploader(cfg)

    def _normalize_input_lessons(self) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        raw = dict(self.cfg.curso_data or {})
        course_meta = dict(raw.get("curso") or raw)

        if not course_meta.get("titulo") and not self.cfg.dry_run:
            rows = self.db.select("cursos", {"id": f"eq.{self.cfg.curso_id}"})
            if rows:
                course_meta.update(rows[0])

        course_meta.setdefault("titulo", f"Curso TecnoCore #{self.cfg.curso_id}")
        course_meta.setdefault("descripcion", "Formación práctica paso a paso en TecnoCore Academia.")

        lessons: List[Dict[str, Any]] = []
        if isinstance(raw.get("lecciones"), list):
            for idx, item in enumerate(raw["lecciones"], start=1):
                if isinstance(item, dict):
                    lcopy = dict(item)
                    lcopy.setdefault("numero", idx)
                    lcopy.setdefault("bloque_numero", 1)
                    lcopy.setdefault("orden_leccion", idx)
                    lessons.append(lcopy)
        elif isinstance(raw.get("bloques"), list):
            counter = 1
            for b_idx, bloque in enumerate(raw["bloques"], start=1):
                if not isinstance(bloque, dict):
                    continue
                b_num = int(bloque.get("numero") or b_idx)
                b_title = bloque.get("titulo") or f"Bloque {b_num}"
                for o_idx, item in enumerate(bloque.get("lecciones") or [], start=1):
                    if isinstance(item, dict):
                        lcopy = dict(item)
                        lcopy.setdefault("numero", counter)
                        lcopy.setdefault("bloque_numero", b_num)
                        lcopy.setdefault("bloque_titulo", b_title)
                        lcopy.setdefault("orden_leccion", o_idx)
                        lessons.append(lcopy)
                        counter += 1

        if not lessons and not self.cfg.dry_run:
            db_lessons = self.db.select(
                "lecciones",
                {"curso_id": f"eq.{self.cfg.curso_id}", "order": "numero.asc"},
            )
            for idx, item in enumerate(db_lessons, start=1):
                lcopy = dict(item)
                lcopy.setdefault("numero", idx)
                lcopy.setdefault("bloque_numero", 1)
                lcopy.setdefault("orden_leccion", idx)
                lessons.append(lcopy)

        if not lessons:
            lessons = [{
                "numero": 1,
                "bloque_numero": 1,
                "bloque_titulo": "Fundamentos",
                "orden_leccion": 1,
                "titulo": course_meta.get("titulo", "Introducción"),
                "resumen_corto": course_meta.get("descripcion", ""),
            }]

        return course_meta, lessons

    def run(self) -> None:
        course_meta, raw_lessons = self._normalize_input_lessons()

        if self.cfg.dry_run:
            log.info("Modo --dry-run activo: verificando normalizador y dependencias locales...")
            log.info(f"Dry-run OK. Lecciones detectadas: {len(raw_lessons)}")
            print("✅ CURSO_JSON validado correctamente.")
            return

        profesor_hint = (
            course_meta.get("profesor_id")
            or course_meta.get("profesor")
            or course_meta.get("docente")
        )
        profesor = self.db.resolve_profesor(profesor_hint)
        profesor_id = profesor.get("id") if isinstance(profesor, dict) else None

        self.db.report_telemetry(5, "Preparando la hoja de ruta del curso con mucho cariño...")
        roadmap = self.architect.plan_course_roadmap(course_meta, raw_lessons)
        lessons = roadmap.get("lecciones") or raw_lessons

        self.db.update_safe(
            "cursos",
            {"id": f"eq.{self.cfg.curso_id}"},
            {
                "titulo": roadmap.get("titulo") or course_meta.get("titulo"),
                "descripcion": roadmap.get("descripcion") or course_meta.get("descripcion"),
                "total_lecciones": len(lessons),
                "profesor_id": profesor_id,
            },
        )
        self.db.report_telemetry(10, "Hoja de ruta lista en la nube. ¡Empezamos con los temas!")

        self.cfg.work_root.mkdir(parents=True, exist_ok=True)
        total = len(lessons)

        try:
            for idx, lesson in enumerate(lessons, start=1):
                num = int(lesson.get("numero") or idx)
                if self.cfg.only_lesson is not None and num != self.cfg.only_lesson:
                    continue

                title = str(lesson.get("titulo") or f"Lección {num}")
                base_pct = 10 + int(((idx - 1) / max(1, total)) * 85)
                lesson_dir = self.cfg.work_root / f"curso_{self.cfg.curso_id}_lec_{num:02d}"
                lesson_dir.mkdir(parents=True, exist_ok=True)

                self.db.report_telemetry(
                    base_pct + 1,
                    f"[{idx}/{total}] Diseñando guion cercano y pizarra 2D de '{title}'...",
                )
                script_data = self.architect.generate_lesson_script(roadmap, lesson)

                self.db.report_telemetry(
                    base_pct + 2,
                    f"[{idx}/{total}] Escribiendo apuntes claros y ejemplos de '{title}'...",
                )
                notes_data = self.architect.generate_lesson_notes(roadmap, lesson, script_data)
                notes_pdf = self.publisher.build_notes_pdf(
                    course_title=roadmap.get("titulo") or course_meta["titulo"],
                    lesson_num=num,
                    lesson_title=title,
                    notes_data=notes_data,
                    pdf_out=lesson_dir / f"apuntes_tema_{num:02d}_{slugify(title)}.pdf",
                )
                apuntes_url = self.db.upload_file(
                    self.cfg.bucket_apuntes,
                    f"curso_{self.cfg.curso_id}/{notes_pdf.name}",
                    notes_pdf,
                    "application/pdf",
                )

                self.db.report_telemetry(
                    base_pct + 3,
                    f"[{idx}/{total}] Creando los 10 retos prácticos y soluciones de '{title}'...",
                )
                exercises_data = self.architect.generate_lesson_exercises(roadmap, lesson, notes_data)
                boletin_pdf = self.publisher.build_exercises_pdf(
                    course_title=roadmap.get("titulo") or course_meta["titulo"],
                    lesson_num=num,
                    lesson_title=title,
                    exercises_data=exercises_data,
                    pdf_out=lesson_dir / f"boletin_tema_{num:02d}_{slugify(title)}.pdf",
                )
                boletin_url = self.db.upload_file(
                    self.cfg.bucket_boletines,
                    f"curso_{self.cfg.curso_id}/{boletin_pdf.name}",
                    boletin_pdf,
                    "application/pdf",
                )

                video_url = None
                if not self.cfg.skip_video:
                    self.db.report_telemetry(
                        base_pct + 4,
                        f"[{idx}/{total}] Renderizando clase 2D con mascota TecnoCore y voz sincronizada de '{title}'...",
                    )
                    video_mp4, chapters_text = self.studio.build_lesson_video(
                        course_title=roadmap.get("titulo") or course_meta["titulo"],
                        lesson_num=num,
                        lesson_title=title,
                        script_data=script_data,
                        work_dir=lesson_dir,
                    )

                    if self.cfg.has_youtube:
                        yt_desc = (
                            f"{script_data.get('descripcion_youtube', '')}\n\n"
                            f"Apuntes PDF: {apuntes_url}\n"
                            f"Boletín de ejercicios PDF: {boletin_url}\n\n"
                            f"Capítulos:\n{chapters_text}"
                        )
                        video_url = self.yt.upload_video(
                            video_path=video_mp4,
                            title=f"Tema {num}: {title} | {roadmap.get('titulo', 'TecnoCore Academia')}",
                            description=yt_desc,
                            tags=script_data.get("etiquetas_youtube") or ["TecnoCore"],
                        )

                clean_html_notes = clean_html_and_urls(
                    str(notes_data.get("contenido_html") or ""),
                    allow_html_tags=True,
                )
                leccion_payload: Dict[str, Any] = {
                    "curso_id": self.cfg.curso_id,
                    "numero": num,
                    "orden": num,
                    "bloque_numero": int(lesson.get("bloque_numero") or 1),
                    "orden_leccion": int(lesson.get("orden_leccion") or num),
                    "titulo": title,
                    "descripcion": clean_html_and_urls(
                        str(notes_data.get("resumen_ejecutivo") or lesson.get("resumen_corto") or ""),
                        allow_html_tags=False,
                    ),
                    "contenido": clean_html_notes,
                    "contenido_html": clean_html_notes,
                    "apuntes_url": apuntes_url,
                    "pdf_url": apuntes_url,
                    "boletin_url": boletin_url,
                    "ejercicios_json": exercises_data.get("ejercicios") or [],
                    "video_url": video_url,
                    "youtube_url": video_url,
                    "profesor_id": profesor_id,
                    "estado": "completado",
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                self.db.upsert_leccion_safe(leccion_payload)

            self.db.report_telemetry(100, "¡Curso generado y publicado con éxito en TecnoCore Academia!", estado="completado")
        finally:
            self.browser_mgr.close()


# ==============================================================================
# 9. PUNTO DE ENTRADA PRINCIPAL
# ==============================================================================

def main() -> None:
    try:
        cfg = Config.from_cli_and_env()
        log.info("====================================================================")
        log.info("  TECNOCORE ACADEMIA · GENERADOR DE CURSOS v6.2 (2D + MASCOTA)")
        log.info(f"  Curso ID: {cfg.curso_id}")
        log.info("====================================================================")
        cfg.preflight_check()

        orchestrator = CourseOrchestrator(cfg)
        orchestrator.run()
    except SystemExit:
        raise
    except Exception as exc:
        err_msg = redact_secrets(str(exc))
        log.critical(f"ERROR FATAL EN GENERADOR DE CURSOS: {err_msg}")
        log.critical(redact_secrets(traceback.format_exc()))
        emergency_report_status("error", f"Error fatal: {err_msg}")
        sys.exit(1)


if __name__ == "__main__":
    main()