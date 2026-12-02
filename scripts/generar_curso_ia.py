#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE ACADEMIA — GENERADOR AUTÓNOMO DE CURSOS BLINDADO (v8.0)
  Archivo: scripts/generar_curso_ia.py
  Arquitectura Ultra-Blindada para Producción y GitHub Actions:
    1. Preflight, Secret Masking & Signal Shield:
       - Enmascaramiento automático de credenciales en logs y tracebacks.
       - Captura de SIGTERM/SIGINT con guardado limpio del estado en Supabase.
    2. SupabaseShield v2 (Anti-RemoteDisconnected + Auto-Curación SQL):
       - Sesión HTTP con pool resiliente, reintentos automáticos y reinicio
         de socket ante cortes keep-alive de Cloudflare/Supabase.
       - Telemetría 100% no-fatal: un microcorte de red jamás tumba un render.
       - Auto-curación ante errores SQL 23505, 23502, 23514, 42703 y 22P02.
    3. GeminiArchitect v2 (Sticky Model + Cooldown + Reparación JSON):
       - Engancha el modelo activo más rápido y aplica cooldown automático ante
         429/503 para no perder tiempo reintentando modelos saturados.
       - Reparación JSON multinivel + sanitización estricta de URLs/HTML.
    4. Estudio Motion Graphics 2D Pro (16:9 HD) + Profe Byte v2:
       - 7 plantillas visuales animadas: impacto_alerta, codigo_terminal, pasos,
         comparativa, arquitectura, concepto_clave y resumen_cierre.
       - 15 dibujos vectoriales animados a medida (cpu, ram, disco, escudo,
         cohete, rayo, terminal, red, engranaje, carpeta, alerta, check,
         lupa, candado, nube) + sintaxis coloreada en terminal + Profe Byte v2
         con visor expresivo, ecualizador de voz y puntero láser holográfico.
       - Subtítulos karaoke adaptativos sin desbordes + miniatura HD 1280x720.
    5. Subida Resiliente a Storage + YouTube (con fallback automático a MP4):
       - Sube MP4 y miniatura HD a Supabase Storage; si YouTube falla o agota
         cuota, conserva el vídeo de Storage sin abortar el curso.
    6. Reanudación Inteligente (Checkpoint):
       - Si el flujo se interrumpe a mitad de un curso, al relanzar retoma
         automáticamente desde la primera lección pendiente.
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
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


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
        "Connection": "close",
    }
    payload = {
        "estado": estado,
        "mensaje_estado": safe_msg,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    for attempt in range(2):
        try:
            resp = requests.patch(
                f"{surl}/rest/v1/cursos",
                params={"id": f"eq.{cid}"},
                headers=headers,
                data=json.dumps(payload, ensure_ascii=False),
                timeout=12,
            )
            if resp.ok:
                return
            if "23514" in resp.text and "estado" in payload:
                payload.pop("estado", None)
                continue
            return
        except Exception:
            if attempt == 0:
                time.sleep(0.5)


def _handle_termination_signal(signum: int, _frame: Any) -> None:
    if not _RUNTIME_STATE["interrupted"]:
        _RUNTIME_STATE["interrupted"] = True
        sig_name = (
            signal.Signals(signum).name
            if signum in signal.Signals._value2member_map_
            else str(signum)
        )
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


def build_resilient_http_session(
    default_headers: Optional[Dict[str, str]] = None,
    pool_size: int = 10,
) -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=3,
        connect=3,
        read=2,
        status=3,
        backoff_factor=0.6,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["HEAD", "GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"]),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=pool_size, pool_maxsize=pool_size)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    if default_headers:
        session.headers.update(default_headers)
    return session


def run_async_safe(coro) -> Any:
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
    bucket_videos: str = "videos"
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
        parser = argparse.ArgumentParser(description="TecnoCore Course Generator v8.0 (Motion Graphics 2D)")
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
            bucket_videos=(
                os.getenv("SUPABASE_BUCKET_VIDEOS")
                or os.getenv("BUCKET_VIDEOS")
                or "videos"
            ).strip() or "videos",
            voice_name=os.getenv("TTS_VOICE", "es-ES-AlvaroNeural").strip() or "es-ES-AlvaroNeural",
            dry_run=args.dry_run,
            skip_video=args.skip_video or env_skip_video,
            skip_youtube=args.skip_youtube or env_skip_yt,
            force_regenerate=args.force or env_force,
            retry_videos=args.retry_videos or env_retry_vid,
            only_lesson=args.only_lesson,
        )

    def preflight_check(self) -> None:
        if self.dry_run:
            log.info(
                f"Preflight Dry-Run OK · Modelos base: {self.gemini_models} | "
                f"Estudio 2D Motion: {'OFF' if self.skip_video else 'ON'} | "
                f"YouTube: {'ON' if self.has_youtube else 'OFF'}"
            )
            return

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
                log.warning(
                    f"⚠️ Faltan dependencias de YouTube API ({exc}); se usará almacenamiento en la nube."
                )
                self.skip_youtube = True

        log.info(
            f"Preflight OK · Modelos base: {self.gemini_models} | "
            f"Estudio 2D Motion: {'OFF' if self.skip_video else 'ON'} | "
            f"YouTube: {'ON' if self.has_youtube else 'OFF'}"
        )


# ==============================================================================
# 2B. GESTOR COMPARTIDO DE CHROMIUM (2D ULTRARRÁPIDO Y AUTORRECUPERABLE)
# ==============================================================================

class BrowserManager:
    def __init__(self):
        self._pw = None
        self._browser = None

    def _ensure_browser(self):
        try:
            if self._browser is not None and self._browser.is_connected():
                return self._browser
        except Exception:
            pass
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
        for attempt in range(2):
            try:
                browser = self._ensure_browser()
                context = browser.new_context(viewport=viewport or {"width": 1280, "height": 720})
                page = context.new_page()
                return context, page
            except Exception as exc:
                log.warning(f"⚠️ Reiniciando navegador Chromium tras fallo ({exc})...")
                self.close()
                if attempt == 1:
                    raise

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
# 3. SUPABASE SHIELD v2 + RESOLUCIÓN DE PROFESORES + AUTO-CURACIÓN SQL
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
        self._default_headers = {
            "apikey": cfg.supabase_key,
            "Authorization": f"Bearer {cfg.supabase_key}",
        }
        self.session = build_resilient_http_session(self._default_headers)
        self._table_schema_cache: Dict[str, Optional[Dict[str, Dict[str, Any]]]] = {}
        self._profesores_cache: Optional[List[Dict[str, Any]]] = None
        self._valid_curso_estados: Dict[str, Optional[str]] = {}
        self._ensured_buckets: set = set()

    def _reset_session(self) -> None:
        try:
            self.session.close()
        except Exception:
            pass
        self.session = build_resilient_http_session(self._default_headers)

    def _http_request(
        self,
        method: str,
        url: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        params: Optional[Dict[str, Any]] = None,
        data: Any = None,
        timeout: int = 20,
        retries: int = 4,
    ) -> requests.Response:
        last_exc: Optional[Exception] = None
        for attempt in range(1, retries + 1):
            try:
                req_headers = dict(headers or {})
                if attempt > 1:
                    # Evita sockets keep-alive zombis cerrados por Cloudflare/Supabase
                    req_headers["Connection"] = "close"
                return self.session.request(
                    method=method,
                    url=url,
                    headers=req_headers,
                    params=params,
                    data=data,
                    timeout=timeout,
                )
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
                last_exc = exc
                if attempt < retries:
                    wait_s = round(0.45 * attempt + random.uniform(0.05, 0.25), 2)
                    log.debug(
                        f"🔄 Reconectando socket Supabase ({method}, intento {attempt}/{retries}) "
                        f"tras corte de red: {exc}"
                    )
                    time.sleep(wait_s)
                    self._reset_session()
                else:
                    raise RuntimeError(
                        f"Corte de red en Supabase {method} {url} tras {retries} intentos: {last_exc}"
                    ) from last_exc
        raise RuntimeError(f"Fallo inesperado en petición HTTP Supabase: {last_exc}")

    def _discover_schema(self, table: str) -> Optional[Dict[str, Dict[str, Any]]]:
        if table in self._table_schema_cache:
            return self._table_schema_cache[table]
        try:
            resp = self._http_request("GET", f"{self.base_rest}/", timeout=15, retries=2)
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
        resp = self._http_request("GET", f"{self.base_rest}/{table}", params=params, timeout=20, retries=4)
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

    def _handle_not_null_23502(self, table: str, data: Dict[str, Any], error_text: str) -> bool:
        if "23502" not in error_text and "violates not-null constraint" not in error_text.lower():
            return False
        m = re.search(r'null value in column "([^"]+)"', error_text)
        if not m:
            return False
        col = m.group(1)
        if col in data and data[col] is not None:
            return False

        title_base = str(data.get("titulo") or "leccion")
        orden_num = int(data.get("orden_leccion") or data.get("numero") or 1)
        if "slug" in col:
            data[col] = f"{slugify(title_base, max_len=48)}-{orden_num:02d}-{random.randint(100, 999)}"
        elif "codigo" in col:
            data[col] = f"TC-LEC-{orden_num:02d}-{random.randint(1000, 9999)}"
        elif "bloque_titulo" in col:
            data[col] = f"Bloque {data.get('bloque_numero') or 1}"
        elif "tipo" in col:
            data[col] = "leccion"
        else:
            data[col] = title_base[:120]

        log.debug(f"🛡️ Autocompletada columna obligatoria '{table}.{col}' tras 23502.")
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
            try:
                resp = self._http_request(
                    "PATCH",
                    f"{self.base_rest}/{table}",
                    params=filters,
                    headers={"Content-Type": "application/json", "Prefer": "return=minimal"},
                    data=json.dumps(data, ensure_ascii=False),
                    timeout=20,
                    retries=4,
                )
            except Exception as net_exc:
                log.warning(f"⚠️ Corte de red temporal en PATCH {table}: {net_exc}")
                return False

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

            if self._handle_not_null_23502(table, data, err):
                continue

            log.warning(f"Supabase PATCH {table} falló ({resp.status_code}): {err[:320]}")
            return False
        return False

    def upsert_leccion_safe(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        data = self._sanitize_payload("lecciones", payload)
        schema = self._discover_schema("lecciones")

        all_targets = [
            ("curso_id,bloque_numero,orden_leccion", ("curso_id", "bloque_numero", "orden_leccion")),
            ("curso_id,numero", ("curso_id", "numero")),
            ("curso_id,orden", ("curso_id", "orden")),
        ]
        conflict_targets = [
            target
            for target, cols in all_targets
            if schema is None or all(c in schema for c in cols)
        ] or ["curso_id,bloque_numero,orden_leccion"]

        for on_conflict in conflict_targets:
            attempt_data = dict(data)
            for _ in range(10):
                try:
                    resp = self._http_request(
                        "POST",
                        f"{self.base_rest}/lecciones",
                        params={"on_conflict": on_conflict},
                        headers={
                            "Content-Type": "application/json",
                            "Prefer": "resolution=merge-duplicates,return=representation",
                        },
                        data=json.dumps(attempt_data, ensure_ascii=False),
                        timeout=25,
                        retries=4,
                    )
                except Exception as net_exc:
                    log.warning(f"⚠️ Corte de red en upsert lecciones ({on_conflict}): {net_exc}")
                    break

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

                if self._handle_not_null_23502("lecciones", attempt_data, err):
                    continue

                if "42P10" in err or "no unique or exclusion constraint matching" in err.lower():
                    break

                log.warning(f"Upsert en lecciones ({on_conflict}) devolvió {resp.status_code}: {err[:280]}")
                break

        cid = str(data.get("curso_id", ""))
        b_num = data.get("bloque_numero")
        o_num = data.get("orden_leccion") or data.get("numero") or data.get("orden")
        existing = []
        if cid and o_num is not None:
            if b_num is not None and (schema is None or "bloque_numero" in schema):
                try:
                    existing = self.select(
                        "lecciones",
                        {
                            "curso_id": f"eq.{cid}",
                            "bloque_numero": f"eq.{b_num}",
                            "orden_leccion": f"eq.{o_num}",
                        },
                    )
                except Exception:
                    pass
            if not existing:
                for col_cand in ("orden_leccion", "numero", "orden"):
                    if schema is not None and col_cand not in schema:
                        continue
                    try:
                        existing = self.select("lecciones", {"curso_id": f"eq.{cid}", col_cand: f"eq.{o_num}"})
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
            resp = self._http_request(
                "POST",
                f"{self.base_rest}/lecciones",
                headers={"Content-Type": "application/json", "Prefer": "return=representation"},
                data=json.dumps(insert_data, ensure_ascii=False),
                timeout=25,
                retries=4,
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
            if self._handle_not_null_23502("lecciones", insert_data, err):
                continue
            raise RuntimeError(f"No se pudo guardar lección en Supabase ({resp.status_code}): {err[:350]}")

        return insert_data

    def ensure_bucket(self, bucket: str) -> None:
        if bucket in self._ensured_buckets:
            return
        try:
            resp = self._http_request("GET", f"{self.base_storage}/bucket/{bucket}", timeout=12, retries=2)
            if resp.ok:
                self._ensured_buckets.add(bucket)
                return
            create_resp = self._http_request(
                "POST",
                f"{self.base_storage}/bucket",
                headers={"Content-Type": "application/json"},
                data=json.dumps({"id": bucket, "name": bucket, "public": True}),
                timeout=12,
                retries=2,
            )
            if create_resp.ok or create_resp.status_code == 409:
                self._ensured_buckets.add(bucket)
        except Exception as exc:
            log.debug(f"Verificación de bucket '{bucket}' omitida: {exc}")

    def upload_file(self, bucket: str, object_path: str, local_path: Path, content_type: str) -> str:
        self.ensure_bucket(bucket)
        clean_path = object_path.lstrip("/")
        file_bytes = local_path.read_bytes()

        def _do_upload() -> str:
            resp = self._http_request(
                "POST",
                f"{self.base_storage}/object/{bucket}/{clean_path}",
                headers={
                    "Content-Type": content_type,
                    "x-upsert": "true",
                },
                data=file_bytes,
                timeout=60,
                retries=3,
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
        # Telemetría 100% blindada: jamás puede abortar la ejecución principal por un microcorte de red
        try:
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
        except Exception as exc:
            log.debug(f"Telemetría omitida por corte puntual de red: {exc}")


# ==============================================================================
# 4. GEMINI ARCHITECT v2: STICKY MODEL, COOLDOWN Y REPARACIÓN JSON MULTINIVEL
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
        self.session = build_resilient_http_session()
        self.models = self._discover_active_models()
        self._preferred_active_model: Optional[str] = None
        self._model_cooldown_until: Dict[str, float] = {}

    def _reset_session(self) -> None:
        try:
            self.session.close()
        except Exception:
            pass
        self.session = build_resilient_http_session()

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

    def _ordered_candidate_models(self) -> List[str]:
        now = time.monotonic()
        available = [m for m in self.models if self._model_cooldown_until.get(m, 0.0) <= now]
        cooling = [m for m in self.models if self._model_cooldown_until.get(m, 0.0) > now]
        ordered = available + sorted(cooling, key=lambda m: self._model_cooldown_until.get(m, 0.0))

        if self._preferred_active_model and self._preferred_active_model in available:
            ordered = [self._preferred_active_model] + [
                m for m in ordered if m != self._preferred_active_model
            ]
        return ordered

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

        # Eliminar caracteres de control crudos no válidos dentro de JSON
        candidate_clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", candidate)

        for raw_try in (candidate, candidate_clean):
            try:
                parsed = json.loads(raw_try)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

        last_brace = candidate_clean.rfind("}")
        if last_brace != -1:
            trimmed = candidate_clean[: last_brace + 1]
            trimmed = re.sub(r",\s*([}\]])", r"\1", trimmed)
            try:
                parsed = json.loads(trimmed)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

        repaired = re.sub(r",\s*$", "", candidate_clean.rstrip())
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

        candidate_models = self._ordered_candidate_models()
        for model in candidate_models:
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
                        self._model_cooldown_until[model] = time.monotonic() + 3600.0
                        last_error = RuntimeError(f"Modelo {model} no disponible (HTTP 404)")
                        log.warning(f"Modelo {model} no disponible (HTTP 404); pasando al siguiente...")
                        break

                    if resp.status_code in (429, 500, 502, 503, 504):
                        cooldown_s = 180.0 if resp.status_code == 429 else 75.0
                        self._model_cooldown_until[model] = time.monotonic() + cooldown_s
                        if self._preferred_active_model == model:
                            self._preferred_active_model = None
                        last_error = RuntimeError(f"Saturación HTTP {resp.status_code} en {model}")
                        log.warning(
                            f"⚠️ HTTP {resp.status_code} en {model} -> rotación inmediata (cooldown {int(cooldown_s)}s)."
                        )
                        break

                    if not resp.ok:
                        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:260]}")

                    body = resp.json()
                    candidates = body.get("candidates") or []
                    if not candidates:
                        raise ValueError("Sin candidatos en respuesta de Gemini.")

                    parts = candidates[0].get("content", {}).get("parts", [])
                    raw_text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
                    parsed = self._parse_json_resilient(raw_text)

                    if self._preferred_active_model != model:
                        self._preferred_active_model = model
                        log.info(f"✅ Modelo activo enganchado sin saturación: {model}")

                    return sanitize_urls_recursive(parsed, allow_html_tags=True)

                except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as net_exc:
                    last_error = net_exc
                    log.warning(f"Corte de red con Gemini en {model} (intento {attempt}/2): {net_exc}")
                    self._reset_session()
                    if attempt < 2:
                        time.sleep(1.5)
                except Exception as exc:
                    last_error = exc
                    log.warning(f"Fallo en {model} (intento {attempt}/2): {redact_secrets(str(exc))}")
                    if attempt < 2:
                        time.sleep(2.0)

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
        if not isinstance(result.get("lecciones"), list) or not result["lecciones"]:
            result["lecciones"] = raw_lessons
        return result

    def generate_lesson_script(self, course_meta: Dict[str, Any], lesson: Dict[str, Any]) -> Dict[str, Any]:
        prompt = f"""
Crea un guion audiovisual súper dinámico, visual y entretenido para una clase de YouTube en pantalla grande (16:9) de TecnoCore Academia.
Tono: cercano, natural, de tú a tú, didáctico, con analogías cotidianas, humor ligero y ejemplos reales.
Duración objetivo del guion completo: entre 320 y 450 palabras repartidas en 6 o 7 escenas muy dinámicas y variadas.

CURSO: {course_meta.get('titulo')}
LECCIÓN {lesson.get('numero')}: {lesson.get('titulo')}
RESUMEN: {lesson.get('resumen_corto', '')}

REGLAS IMPORTANTES PARA QUE EL VÍDEO TENGA MUCHÍSIMO MOVIMIENTO Y VARIEDAD VISUAL:
- En la narración ("narracion"), escribe texto natural hablado en español de España, sin etiquetas HTML, sin asteriscos Markdown, sin corchetes [ ] y sin paréntesis ( ) rodeando URLs.
- Alterna distintos tipos visuales ("tipo_visual") entre escenas para que no haya dos escenas seguidas iguales. Los valores permitidos son:
  * "impacto_alerta": cartel llamativo con insignia/escudo central, dato de impacto y banner de protocolo abajo.
  * "codigo_terminal": ventana estilo terminal/editor con código o ejemplo técnico animado línea a línea + 2 tarjetas explicativas.
  * "pasos": secuencia numerada PASO 01, PASO 02, PASO 03... con etiquetas de acción a la derecha.
  * "comparativa": pantalla dividida Antes / Error (izquierda) VS Buena Práctica / Solución (derecha).
  * "arquitectura": diagrama animado con nodos conectados y paquetes de datos viajando entre ellos.
  * "concepto_clave": tarjetas visuales con ilustraciones vectoriales animadas.
  * "resumen_cierre": escena final con escudo animado TecnoCore y 2 tarjetas de repaso/acción.
- Para cada elemento de "elementos", elige un "dibujo" vectorizado de esta lista para que la pizarra pinte un dibujo animado a medida:
  "cpu", "ram", "disco", "escudo", "cohete", "rayo", "terminal", "red", "engranaje", "carpeta", "alerta", "check", "lupa", "candado", "nube".

Devuelve un JSON exacto:
{{
  "gancho_inicial": "Frase inicial potente para captar atención",
  "escenas": [
    {{
      "numero_escena": 1,
      "etiqueta_superior": "CONCEPTO CLAVE · 01",
      "titulo_pizarra": "Título breve y potente para la pizarra 2D",
      "subtitulo_pizarra": "Subtítulo o idea fuerza",
      "tipo_visual": "impacto_alerta",
      "dato_destacado": "Dato o frase corta de impacto (opcional, ideal en impacto_alerta)",
      "banner_inferior": "Mensaje de regla de oro o protocolo (opcional)",
      "elementos": [
        {{"icono": "🧠", "dibujo": "cpu", "titulo": "Punto clave 1", "detalle": "Explicación visual corta", "etiqueta": "Clave"}},
        {{"icono": "⚡", "dibujo": "rayo", "titulo": "Punto clave 2", "detalle": "Explicación visual corta", "etiqueta": "Rápido"}},
        {{"icono": "🛡️", "dibujo": "escudo", "titulo": "Punto clave 3", "detalle": "Explicación visual corta", "etiqueta": "Seguro"}}
      ],
      "bloque_codigo": "Opcional: comando, pseudocódigo o esquema técnico si tipo_visual es codigo_terminal",
      "narracion": "Texto exacto que leerá el locutor en esta escena de forma natural, cercana y expresiva."
    }}
  ],
  "descripcion_youtube": "Descripción atractiva para YouTube sin URLs entre corchetes ni paréntesis.",
  "etiquetas_youtube": ["TecnoCore", "Informatica", "Educacion"]
}}
"""
        data = self.generate_json(prompt, temperature=0.65)
        if not isinstance(data.get("escenas"), list) or not data["escenas"]:
            data["escenas"] = [{
                "numero_escena": 1,
                "etiqueta_superior": "CLASE · 01",
                "titulo_pizarra": str(lesson.get("titulo") or "Introducción"),
                "subtitulo_pizarra": str(course_meta.get("titulo") or "TecnoCore Academia"),
                "tipo_visual": "concepto_clave",
                "elementos": [
                    {"dibujo": "cohete", "titulo": "Conceptos clave", "detalle": "Explicación paso a paso.", "etiqueta": "Clave"}
                ],
                "narracion": f"Bienvenidos a esta clase sobre {lesson.get('titulo', 'el tema de hoy')}.",
            }]
        return data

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
        data = self.generate_json(prompt, temperature=0.5)
        if not data.get("contenido_html"):
            data["contenido_html"] = f"<h2>{esc(lesson.get('titulo', 'Contenido'))}</h2><p>{esc(lesson.get('resumen_corto', ''))}</p>"
        return data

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
        data = self.generate_json(prompt, temperature=0.55)
        if not isinstance(data.get("ejercicios"), list):
            data["ejercicios"] = []
        return data


# ==============================================================================
# 5. ESTUDIO MOTION GRAPHICS 2D PRO (16:9 HD) + LOGO TECNOCORE + PROFE BYTE v2
# ==============================================================================

_2D_MASCOT_STUDIO_TEMPLATE = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8" />
<title>TecnoCore Motion Graphics 2D Studio Pro</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 1280px;
    height: 720px;
    overflow: hidden;
    background: #040812;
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
    totalScenes: 6,
    topTag: 'CONCEPTO CLAVE',
    boardTitle: 'Conceptos Clave',
    boardSubtitle: '',
    visualType: 'concepto_clave',
    highlightStat: '',
    bottomBanner: '',
    items: [],
    codeBlock: '',
    words: [],
    duration: 10.0,
    thumbnailMode: false
  };

  // Partículas ambientales y pulsos de circuito
  const PARTICLES = [];
  for (let i = 0; i < 52; i++) {
    PARTICLES.push({
      x: (i * 197) % W,
      y: (i * 113) % H,
      r: 1.3 + (i % 3) * 0.9,
      speedY: 7 + (i % 5) * 3.8,
      phase: i * 0.7,
      gold: i % 3 === 0
    });
  }

  window.initScene = function (payload) {
    SCENE = Object.assign({}, SCENE, payload || {});
    if (!Array.isArray(SCENE.items)) SCENE.items = [];
    if (!Array.isArray(SCENE.words)) SCENE.words = [];
    if (!SCENE.duration || SCENE.duration <= 0) SCENE.duration = 10.0;
    return true;
  };

  function clamp(v, a, b) {
    return Math.max(a, Math.min(b, v));
  }

  function easeOutBack(x) {
    const c1 = 1.70158;
    const c3 = c1 + 1;
    const t = clamp(x, 0, 1);
    return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
  }

  function easeOutCubic(x) {
    const t = clamp(x, 0, 1);
    return 1 - Math.pow(1 - t, 3);
  }

  function formatMMSS(sec) {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return (m < 10 ? '0' : '') + m + ':' + (r < 10 ? '0' : '') + r;
  }

  function roundRect(x, y, w, h, r) {
    const radius = Math.max(0, Math.min(r, w / 2, h / 2));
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

  function fitText(text, maxWidth, baseSize, weight, family) {
    let sz = baseSize;
    const w = weight || '700';
    const fam = family || 'Segoe UI, sans-serif';
    while (sz > 11) {
      ctx.font = `${w} ${sz}px ${fam}`;
      if (ctx.measureText(text).width <= maxWidth) break;
      sz -= 1;
    }
    return `${w} ${sz}px ${fam}`;
  }

  // ============================================================================
  // EMBLEMA OFICIAL TECNOCORE ACADEMIA (VECTORIAL EN CANVAS)
  // ============================================================================
  function drawTecnoCoreCrest(cx, cy, radius, t, alpha) {
    ctx.save();
    ctx.globalAlpha = alpha !== undefined ? alpha : 1.0;
    ctx.translate(cx, cy);

    const glow = ctx.createRadialGradient(0, 0, radius * 0.1, 0, 0, radius * 1.45);
    glow.addColorStop(0, 'rgba(56, 189, 248, 0.30)');
    glow.addColorStop(0.55, 'rgba(251, 191, 36, 0.16)');
    glow.addColorStop(1, 'rgba(6, 10, 20, 0)');
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(0, 0, radius * 1.45, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#091224';
    ctx.beginPath();
    ctx.arc(0, 0, radius * 0.92, 0, Math.PI * 2);
    ctx.fill();

    // Anillo exterior giratorio cian + dorado
    ctx.save();
    ctx.rotate(t * 0.5);
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = Math.max(1.5, radius * 0.075);
    ctx.beginPath();
    ctx.arc(0, 0, radius * 0.92, -0.35 * Math.PI, 0.65 * Math.PI);
    ctx.stroke();

    ctx.strokeStyle = '#fbbf24';
    ctx.beginPath();
    ctx.arc(0, 0, radius * 0.92, 0.78 * Math.PI, 1.52 * Math.PI);
    ctx.stroke();
    ctx.restore();

    ctx.fillStyle = '#38bdf8';
    ctx.beginPath();
    ctx.arc(-radius * 0.72, 0, radius * 0.06, 0, Math.PI * 2);
    ctx.arc(radius * 0.72, 0, radius * 0.06, 0, Math.PI * 2);
    ctx.fill();

    // Birrete superior dorado
    ctx.fillStyle = '#fbbf24';
    ctx.beginPath();
    ctx.moveTo(0, -radius * 0.68);
    ctx.lineTo(radius * 0.34, -radius * 0.50);
    ctx.lineTo(0, -radius * 0.34);
    ctx.lineTo(-radius * 0.34, -radius * 0.50);
    ctx.closePath();
    ctx.fill();

    // Terminal central >_
    roundRect(-radius * 0.26, -radius * 0.24, radius * 0.52, radius * 0.44, radius * 0.1);
    ctx.fillStyle = '#0f172a';
    ctx.fill();
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = Math.max(1.2, radius * 0.05);
    ctx.stroke();

    ctx.strokeStyle = '#fbbf24';
    ctx.lineWidth = Math.max(1.6, radius * 0.07);
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(-radius * 0.13, -radius * 0.10);
    ctx.lineTo(-radius * 0.02, -radius * 0.02);
    ctx.lineTo(-radius * 0.13, radius * 0.06);
    ctx.stroke();

    ctx.strokeStyle = '#38bdf8';
    ctx.beginPath();
    ctx.moveTo(radius * 0.03, radius * 0.07);
    ctx.lineTo(radius * 0.15, radius * 0.07);
    ctx.stroke();

    // Libro abierto en la base
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = Math.max(1.5, radius * 0.065);
    ctx.beginPath();
    ctx.moveTo(0, radius * 0.34);
    ctx.quadraticCurveTo(-radius * 0.24, radius * 0.24, -radius * 0.46, radius * 0.36);
    ctx.lineTo(-radius * 0.46, radius * 0.56);
    ctx.quadraticCurveTo(-radius * 0.24, radius * 0.44, 0, radius * 0.54);
    ctx.quadraticCurveTo(radius * 0.24, radius * 0.44, radius * 0.46, radius * 0.56);
    ctx.lineTo(radius * 0.46, radius * 0.36);
    ctx.quadraticCurveTo(radius * 0.24, radius * 0.24, 0, radius * 0.34);
    ctx.stroke();

    ctx.restore();
  }

  // ============================================================================
  // 15 DIBUJOS VECTORIALES ANIMADOS A MEDIDA PARA LAS TARJETAS DE LA PIZARRA
  // ============================================================================
  function drawVectorProp(kind, cx, cy, size, t, accent) {
    ctx.save();
    ctx.translate(cx, cy);
    const pulse = 1 + Math.sin(t * 5) * 0.06;
    ctx.scale(pulse, pulse);
    const k = String(kind || '').toLowerCase();
    const color = accent || '#38bdf8';

    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = 2.4;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    if (k.includes('cpu') || k.includes('chip') || k.includes('procesador')) {
      roundRect(-size * 0.36, -size * 0.36, size * 0.72, size * 0.72, 6);
      ctx.fillStyle = 'rgba(14, 165, 233, 0.22)';
      ctx.fill();
      ctx.stroke();
      for (let i = -1; i <= 1; i++) {
        const off = i * size * 0.2;
        ctx.beginPath();
        ctx.moveTo(off, -size * 0.36); ctx.lineTo(off, -size * 0.52);
        ctx.moveTo(off, size * 0.36);  ctx.lineTo(off, size * 0.52);
        ctx.moveTo(-size * 0.36, off); ctx.lineTo(-size * 0.52, off);
        ctx.moveTo(size * 0.36, off);  ctx.lineTo(size * 0.52, off);
        ctx.stroke();
      }
      ctx.fillStyle = '#fbbf24';
      roundRect(-size * 0.16, -size * 0.16, size * 0.32, size * 0.32, 3);
      ctx.fill();
    } else if (k.includes('ram') || k.includes('memoria')) {
      roundRect(-size * 0.48, -size * 0.24, size * 0.96, size * 0.48, 5);
      ctx.fillStyle = 'rgba(16, 185, 129, 0.22)';
      ctx.fill();
      ctx.strokeStyle = '#10b981';
      ctx.stroke();
      for (let i = 0; i < 3; i++) {
        ctx.fillStyle = (Math.floor(t * 4 + i) % 2 === 0) ? '#fbbf24' : '#38bdf8';
        roundRect(-size * 0.36 + i * size * 0.26, -size * 0.12, size * 0.18, size * 0.24, 2);
        ctx.fill();
      }
    } else if (k.includes('candado') || k.includes('lock') || k.includes('clave')) {
      ctx.beginPath();
      ctx.arc(0, -size * 0.14, size * 0.22, Math.PI, 0, false);
      ctx.strokeStyle = '#fbbf24';
      ctx.stroke();
      roundRect(-size * 0.32, -size * 0.12, size * 0.64, size * 0.52, 8);
      ctx.fillStyle = 'rgba(251, 191, 36, 0.22)';
      ctx.fill();
      ctx.strokeStyle = color;
      ctx.stroke();
      ctx.fillStyle = '#fbbf24';
      ctx.beginPath();
      ctx.arc(0, size * 0.10, size * 0.08, 0, Math.PI * 2);
      ctx.fill();
    } else if (k.includes('escudo') || k.includes('segur')) {
      ctx.beginPath();
      ctx.moveTo(0, -size * 0.46);
      ctx.lineTo(size * 0.38, -size * 0.30);
      ctx.lineTo(size * 0.32, size * 0.14);
      ctx.quadraticCurveTo(0, size * 0.48, 0, size * 0.48);
      ctx.quadraticCurveTo(0, size * 0.48, -size * 0.32, size * 0.14);
      ctx.lineTo(-size * 0.38, -size * 0.30);
      ctx.closePath();
      ctx.fillStyle = 'rgba(56, 189, 248, 0.24)';
      ctx.fill();
      ctx.stroke();
      ctx.strokeStyle = '#fbbf24';
      ctx.beginPath();
      ctx.moveTo(-size * 0.14, 0);
      ctx.lineTo(-size * 0.03, size * 0.12);
      ctx.lineTo(size * 0.16, -size * 0.12);
      ctx.stroke();
    } else if (k.includes('check') || k.includes('ok') || k.includes('listo') || k.includes('exito')) {
      ctx.beginPath();
      ctx.arc(0, 0, size * 0.42, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(16, 185, 129, 0.22)';
      ctx.fill();
      ctx.strokeStyle = '#10b981';
      ctx.stroke();
      ctx.strokeStyle = '#fbbf24';
      ctx.lineWidth = 3.2;
      ctx.beginPath();
      ctx.moveTo(-size * 0.20, 0.02 * size);
      ctx.lineTo(-size * 0.05, size * 0.18);
      ctx.lineTo(size * 0.22, -size * 0.16);
      ctx.stroke();
    } else if (k.includes('terminal') || k.includes('consola') || k.includes('bash') || k.includes('codigo')) {
      roundRect(-size * 0.46, -size * 0.34, size * 0.92, size * 0.68, 7);
      ctx.fillStyle = 'rgba(2, 6, 23, 0.85)';
      ctx.fill();
      ctx.strokeStyle = '#38bdf8';
      ctx.stroke();
      ctx.strokeStyle = '#fbbf24';
      ctx.beginPath();
      ctx.moveTo(-size * 0.26, -size * 0.10);
      ctx.lineTo(-size * 0.08, 0.02 * size);
      ctx.lineTo(-size * 0.26, size * 0.14);
      ctx.stroke();
      ctx.strokeStyle = '#34d399';
      ctx.beginPath();
      ctx.moveTo(0, size * 0.14);
      ctx.lineTo(size * 0.26, size * 0.14);
      ctx.stroke();
    } else if (k.includes('carpeta') || k.includes('archivo') || k.includes('doc')) {
      ctx.beginPath();
      ctx.moveTo(-size * 0.44, -size * 0.28);
      ctx.lineTo(-size * 0.12, -size * 0.28);
      ctx.lineTo(-size * 0.02, -size * 0.16);
      ctx.lineTo(size * 0.44, -size * 0.16);
      ctx.lineTo(size * 0.44, size * 0.34);
      ctx.lineTo(-size * 0.44, size * 0.34);
      ctx.closePath();
      ctx.fillStyle = 'rgba(251, 191, 36, 0.22)';
      ctx.fill();
      ctx.strokeStyle = '#fbbf24';
      ctx.stroke();
    } else if (k.includes('lupa') || k.includes('buscar') || k.includes('auditoria')) {
      ctx.beginPath();
      ctx.arc(-size * 0.08, -size * 0.08, size * 0.28, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(56, 189, 248, 0.20)';
      ctx.fill();
      ctx.strokeStyle = '#38bdf8';
      ctx.stroke();
      ctx.strokeStyle = '#fbbf24';
      ctx.lineWidth = 3.4;
      ctx.beginPath();
      ctx.moveTo(size * 0.13, size * 0.13);
      ctx.lineTo(size * 0.40, size * 0.40);
      ctx.stroke();
    } else if (k.includes('nube') || k.includes('cloud')) {
      ctx.beginPath();
      ctx.arc(-size * 0.18, size * 0.04, size * 0.20, Math.PI * 0.5, Math.PI * 1.5);
      ctx.arc(0, -size * 0.12, size * 0.24, Math.PI, 0);
      ctx.arc(size * 0.22, size * 0.04, size * 0.18, Math.PI * 1.5, Math.PI * 0.5);
      ctx.closePath();
      ctx.fillStyle = 'rgba(56, 189, 248, 0.24)';
      ctx.fill();
      ctx.strokeStyle = '#38bdf8';
      ctx.stroke();
    } else if (k.includes('red') || k.includes('nodo')) {
      const pts = [
        [0, -size * 0.34],
        [-size * 0.34, size * 0.24],
        [size * 0.34, size * 0.24]
      ];
      ctx.strokeStyle = '#38bdf8';
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      ctx.lineTo(pts[1][0], pts[1][1]);
      ctx.lineTo(pts[2][0], pts[2][1]);
      ctx.closePath();
      ctx.stroke();
      for (let i = 0; i < pts.length; i++) {
        ctx.fillStyle = i === 0 ? '#fbbf24' : '#38bdf8';
        ctx.beginPath();
        ctx.arc(pts[i][0], pts[i][1], size * 0.11, 0, Math.PI * 2);
        ctx.fill();
      }
    } else if (k.includes('cohete')) {
      ctx.rotate(-0.35 + Math.sin(t * 6) * 0.08);
      ctx.beginPath();
      ctx.moveTo(0, -size * 0.48);
      ctx.quadraticCurveTo(size * 0.26, -size * 0.15, size * 0.18, size * 0.26);
      ctx.lineTo(-size * 0.18, size * 0.26);
      ctx.quadraticCurveTo(-size * 0.26, -size * 0.15, 0, -size * 0.48);
      ctx.fillStyle = 'rgba(251, 191, 36, 0.25)';
      ctx.fill();
      ctx.strokeStyle = '#fbbf24';
      ctx.stroke();
      ctx.fillStyle = '#ef4444';
      ctx.beginPath();
      ctx.arc(0, size * 0.38 + Math.sin(t * 18) * 3, size * 0.11, 0, Math.PI * 2);
      ctx.fill();
    } else if (k.includes('engranaje') || k.includes('sistema')) {
      ctx.rotate(t * 1.4);
      ctx.beginPath();
      ctx.arc(0, 0, size * 0.26, 0, Math.PI * 2);
      ctx.stroke();
      for (let a = 0; a < 8; a++) {
        const ang = (a * Math.PI) / 4;
        ctx.beginPath();
        ctx.moveTo(Math.cos(ang) * size * 0.26, Math.sin(ang) * size * 0.26);
        ctx.lineTo(Math.cos(ang) * size * 0.42, Math.sin(ang) * size * 0.42);
        ctx.stroke();
      }
    } else if (k.includes('disco') || k.includes('base') || k.includes('db')) {
      ctx.beginPath();
      ctx.ellipse(0, -size * 0.22, size * 0.38, size * 0.14, 0, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(56, 189, 248, 0.25)';
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(-size * 0.38, -size * 0.22);
      ctx.lineTo(-size * 0.38, size * 0.24);
      ctx.ellipse(0, size * 0.24, size * 0.38, size * 0.14, 0, Math.PI, 0, true);
      ctx.lineTo(size * 0.38, -size * 0.22);
      ctx.stroke();
    } else if (k.includes('alerta')) {
      ctx.strokeStyle = '#ef4444';
      ctx.fillStyle = 'rgba(239, 68, 68, 0.24)';
      ctx.beginPath();
      ctx.moveTo(0, -size * 0.44);
      ctx.lineTo(size * 0.44, size * 0.36);
      ctx.lineTo(-size * 0.44, size * 0.36);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#fbbf24';
      ctx.fillRect(-2, -size * 0.14, 4, size * 0.26);
      ctx.fillRect(-2, size * 0.18, 4, 4);
    } else {
      // Rayo / chispa tecnológica por defecto
      ctx.strokeStyle = '#fbbf24';
      ctx.fillStyle = 'rgba(251, 191, 36, 0.26)';
      ctx.beginPath();
      ctx.moveTo(size * 0.08, -size * 0.46);
      ctx.lineTo(-size * 0.24, size * 0.04);
      ctx.lineTo(0, size * 0.04);
      ctx.lineTo(-size * 0.08, size * 0.46);
      ctx.lineTo(size * 0.24, -size * 0.04);
      ctx.lineTo(0, -size * 0.04);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    ctx.restore();
  }

  // ============================================================================
  // 1. FONDO ANIMADO CON REJILLA CIBER, TRAZAS DE CIRCUITO Y PARTÍCULAS
  // ============================================================================
  function drawBackground(t) {
    const grad = ctx.createLinearGradient(0, 0, W, H);
    grad.addColorStop(0, '#040812');
    grad.addColorStop(0.5, '#091328');
    grad.addColorStop(1, '#050b18');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);

    // Rejilla animada sutil
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.048)';
    ctx.lineWidth = 1;
    const step = 48;
    const offset = (t * 14) % step;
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

    // Halos de luz ambiente
    const glow1 = ctx.createRadialGradient(195, 340, 20, 195, 340, 310);
    glow1.addColorStop(0, 'rgba(14, 165, 233, 0.24)');
    glow1.addColorStop(1, 'rgba(14, 165, 233, 0)');
    ctx.fillStyle = glow1;
    ctx.fillRect(0, 0, 540, 660);

    const glow2 = ctx.createRadialGradient(860, 310, 40, 860, 310, 490);
    glow2.addColorStop(0, 'rgba(251, 191, 36, 0.10)');
    glow2.addColorStop(0.5, 'rgba(56, 189, 248, 0.11)');
    glow2.addColorStop(1, 'rgba(6, 10, 20, 0)');
    ctx.fillStyle = glow2;
    ctx.fillRect(360, 0, 920, 660);

    // Partículas flotantes doradas y cian
    for (let i = 0; i < PARTICLES.length; i++) {
      const p = PARTICLES[i];
      const py = (H - ((p.y + t * p.speedY) % H));
      const px = p.x + Math.sin(t * 1.3 + p.phase) * 14;
      const alpha = 0.22 + 0.28 * Math.sin(t * 2.5 + p.phase);
      ctx.fillStyle = p.gold
        ? `rgba(251, 191, 36, ${alpha.toFixed(2)})`
        : `rgba(56, 189, 248, ${alpha.toFixed(2)})`;
      ctx.beginPath();
      ctx.arc(px, py, p.r, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // ============================================================================
  // 2. BARRA SUPERIOR CON LOGO OFICIAL TECNOCORE ACADEMIA Y TIMELINE
  // ============================================================================
  function drawHeader(t) {
    roundRect(28, 16, W - 56, 60, 14);
    ctx.fillStyle = 'rgba(11, 18, 34, 0.92)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(251, 191, 36, 0.32)';
    ctx.lineWidth = 1.5;
    ctx.stroke();

    drawTecnoCoreCrest(62, 46, 22, t, 1.0);

    ctx.font = '800 18px Segoe UI, sans-serif';
    ctx.fillStyle = '#ffffff';
    ctx.fillText('Tecno', 92, 44);
    const tecnoW = ctx.measureText('Tecno').width;
    ctx.fillStyle = '#fbbf24';
    ctx.fillText('Core', 92 + tecnoW, 44);
    const coreW = ctx.measureText('Core').width;
    ctx.fillStyle = '#e2e8f0';
    ctx.font = '600 16px Segoe UI, sans-serif';
    ctx.fillText(' Academia', 92 + tecnoW + coreW, 44);

    ctx.fillStyle = '#94a3b8';
    ctx.font = '500 11.5px Segoe UI, sans-serif';
    ctx.fillText('@tecnocore_academia · Formación Práctica 2D', 92, 62);

    ctx.fillStyle = '#f8fafc';
    ctx.font = '600 15px Segoe UI, sans-serif';
    const lessonHeader = 'Tema ' + SCENE.lessonNumber + ' · ' + String(SCENE.lessonTitle || '');
    ctx.fillText(lessonHeader.slice(0, 50), 375, 44);

    const totalSc = Math.max(1, SCENE.totalScenes || 1);
    const curSc = clamp(SCENE.sceneIndex || 1, 1, totalSc);
    for (let s = 1; s <= totalSc; s++) {
      const dotX = 375 + (s - 1) * 28;
      const dotY = 58;
      roundRect(dotX, dotY, 22, 5, 2.5);
      if (s < curSc) {
        ctx.fillStyle = '#38bdf8';
      } else if (s === curSc) {
        ctx.fillStyle = '#fbbf24';
      } else {
        ctx.fillStyle = 'rgba(148, 163, 184, 0.25)';
      }
      ctx.fill();
    }

    const tagText = String(SCENE.topTag || ('ESCENA ' + curSc + ' / ' + totalSc)).toUpperCase().slice(0, 22);
    roundRect(W - 252, 28, 208, 36, 18);
    ctx.fillStyle = 'rgba(251, 191, 36, 0.14)';
    ctx.fill();
    ctx.strokeStyle = '#fbbf24';
    ctx.lineWidth = 1.4;
    ctx.stroke();

    ctx.fillStyle = '#fbbf24';
    ctx.font = fitText(tagText, 184, 12.5, 'bold');
    ctx.fillText(tagText, W - 238, 50);
  }

  // ============================================================================
  // 3. MASCOTA PROFE BYTE 2D v2 CON LOGO TECNOCORE, CEJAS Y PUNTERO LÁSER
  // ============================================================================
  function drawMascot(t, isSpeaking, activeTargetY) {
    const cx = 188;
    const bob = Math.sin(t * 3.4) * 8;
    const cy = 336 + bob;
    const vType = String(SCENE.visualType || '').toLowerCase();

    ctx.save();

    // Propulsor holográfico inferior con doble anillo
    const thrPulse = 70 - bob * 0.7 + Math.sin(t * 10) * 4;
    const shadowGrad = ctx.createRadialGradient(cx, 536, 6, cx, 536, thrPulse);
    shadowGrad.addColorStop(0, 'rgba(56, 189, 248, 0.48)');
    shadowGrad.addColorStop(0.6, 'rgba(251, 191, 36, 0.18)');
    shadowGrad.addColorStop(1, 'rgba(2, 6, 23, 0)');
    ctx.fillStyle = shadowGrad;
    ctx.beginPath();
    ctx.ellipse(cx, 536, thrPulse, 16, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = 'rgba(56, 189, 248, 0.35)';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.ellipse(cx, 536, thrPulse * 0.72, 10, 0, 0, Math.PI * 2);
    ctx.stroke();

    // Antena animada con baliza
    const antWave = Math.sin(t * 4.8) * 7;
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(cx, cy - 118);
    ctx.lineTo(cx + antWave, cy - 154);
    ctx.stroke();

    if (isSpeaking) {
      ctx.fillStyle = 'rgba(251, 191, 36, 0.25)';
      ctx.beginPath();
      ctx.arc(cx + antWave, cy - 158, 16 + Math.sin(t * 14) * 3, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = isSpeaking ? '#fbbf24' : '#38bdf8';
    ctx.beginPath();
    ctx.arc(cx + antWave, cy - 158, 9.5, 0, Math.PI * 2);
    ctx.fill();

    // Cuerpo del robot
    roundRect(cx - 62, cy + 14, 124, 118, 30);
    const bodyGrad = ctx.createLinearGradient(cx - 62, cy + 14, cx + 62, cy + 132);
    bodyGrad.addColorStop(0, '#1e293b');
    bodyGrad.addColorStop(1, '#0b1222');
    ctx.fillStyle = bodyGrad;
    ctx.fill();
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 2.5;
    ctx.stroke();

    // Logo oficial TecnoCore en el pecho
    drawTecnoCoreCrest(cx, cy + 56, 25, t, 1.0);

    // Ecualizador de espectro de voz de 7 bandas
    for (let b = 0; b < 7; b++) {
      const amp = isSpeaking ? (5 + Math.abs(Math.sin(t * 17 + b * 1.4)) * 13) : 4;
      ctx.fillStyle = b % 2 === 0 ? '#fbbf24' : '#38bdf8';
      roundRect(cx - 29 + b * 9, cy + 115 - amp, 5.5, amp, 2.5);
      ctx.fill();
    }

    // Brazo izquierdo expresivo
    const leftWave = isSpeaking ? Math.sin(t * 4.4) * 14 : Math.sin(t * 2.2) * 5;
    ctx.strokeStyle = '#64748b';
    ctx.lineWidth = 10;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(cx - 64, cy + 36);
    ctx.lineTo(cx - 94, cy + 78 + leftWave);
    ctx.stroke();

    ctx.fillStyle = '#fbbf24';
    ctx.beginPath();
    ctx.arc(cx - 96, cy + 81 + leftWave, 8, 0, Math.PI * 2);
    ctx.fill();

    // Brazo derecho apuntando hacia la pizarra + rayo láser holográfico
    const targetY = clamp(activeTargetY || 280, 170, 480);
    const handX = cx + 108;
    const handY = cy + 6 + Math.sin(t * 5.0) * 8;
    ctx.strokeStyle = '#64748b';
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(cx + 64, cy + 34);
    ctx.lineTo(handX, handY);
    ctx.stroke();

    ctx.fillStyle = '#38bdf8';
    ctx.beginPath();
    ctx.arc(handX + 4, handY, 9.5, 0, Math.PI * 2);
    ctx.fill();

    const laserGrad = ctx.createLinearGradient(handX + 10, handY, 372, targetY);
    laserGrad.addColorStop(0, 'rgba(56, 189, 248, 0.65)');
    laserGrad.addColorStop(1, 'rgba(251, 191, 36, 0.16)');
    ctx.strokeStyle = laserGrad;
    ctx.lineWidth = 2.4;
    ctx.setLineDash([6, 5]);
    ctx.beginPath();
    ctx.moveTo(handX + 10, handY);
    ctx.lineTo(372, targetY);
    ctx.stroke();
    ctx.setLineDash([]);

    // Punto láser brillante en el borde de la pizarra
    ctx.fillStyle = 'rgba(251, 191, 36, 0.85)';
    ctx.beginPath();
    ctx.arc(372, targetY, 4.5 + Math.sin(t * 12) * 1.5, 0, Math.PI * 2);
    ctx.fill();

    // Cabeza del robot
    roundRect(cx - 76, cy - 118, 152, 122, 34);
    const headGrad = ctx.createLinearGradient(cx - 76, cy - 118, cx + 76, cy + 4);
    headGrad.addColorStop(0, '#1e293b');
    headGrad.addColorStop(1, '#0b1222');
    ctx.fillStyle = headGrad;
    ctx.fill();
    ctx.strokeStyle = '#fbbf24';
    ctx.lineWidth = 2.6;
    ctx.stroke();

    // Visor digital con reflejo sutil
    roundRect(cx - 58, cy - 98, 116, 82, 20);
    ctx.fillStyle = '#040812';
    ctx.fill();
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.55)';
    ctx.lineWidth = 1.5;
    ctx.stroke();

    // Cejas digitales expresivas según tipo de escena
    const browTilt = vType === 'impacto_alerta' ? 4 : -2;
    ctx.strokeStyle = '#fbbf24';
    ctx.lineWidth = 2.6;
    ctx.beginPath();
    ctx.moveTo(cx - 38, cy - 83 - browTilt);
    ctx.lineTo(cx - 14, cy - 83 + browTilt);
    ctx.moveTo(cx + 14, cy - 83 + browTilt);
    ctx.lineTo(cx + 38, cy - 83 - browTilt);
    ctx.stroke();

    // Ojos expresivos
    const lookX = 3;
    const blinkCycle = t % 4.0;
    const isBlinking = !SCENE.thumbnailMode && blinkCycle > 3.82;
    ctx.fillStyle = '#38bdf8';
    if (isBlinking) {
      roundRect(cx - 38, cy - 68, 24, 4, 2);
      ctx.fill();
      roundRect(cx + 14, cy - 68, 24, 4, 2);
      ctx.fill();
    } else {
      ctx.beginPath();
      ctx.arc(cx - 26 + lookX, cy - 65, 11.5, 0, Math.PI * 2);
      ctx.arc(cx + 26 + lookX, cy - 65, 11.5, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = '#ffffff';
      ctx.beginPath();
      ctx.arc(cx - 22 + lookX, cy - 68, 4.2, 0, Math.PI * 2);
      ctx.arc(cx + 30 + lookX, cy - 68, 4.2, 0, Math.PI * 2);
      ctx.fill();
    }

    // Boca animada sincronizada con la voz
    if (isSpeaking && !SCENE.thumbnailMode) {
      const mouthH = 6 + Math.abs(Math.sin(t * 20)) * 13;
      ctx.fillStyle = '#fbbf24';
      roundRect(cx - 18, cy - 42, 36, mouthH, 6);
      ctx.fill();
    } else {
      ctx.strokeStyle = '#fbbf24';
      ctx.lineWidth = 3.2;
      ctx.beginPath();
      ctx.arc(cx, cy - 42, 14, 0.15 * Math.PI, 0.85 * Math.PI);
      ctx.stroke();
    }

    // Placa identificativa
    roundRect(cx - 74, 548, 148, 28, 9);
    ctx.fillStyle = 'rgba(11, 18, 34, 0.94)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(251, 191, 36, 0.48)';
    ctx.lineWidth = 1.2;
    ctx.stroke();
    ctx.fillStyle = '#fbbf24';
    ctx.font = 'bold 12.5px Segoe UI, sans-serif';
    ctx.fillText('🤖 PROFE BYTE · 2D', cx - 61, 566);

    ctx.restore();
  }

  // ============================================================================
  // 4. PIZARRA INTERACTIVA 2D CON 7 MODOS DE MOTION GRAPHICS
  // ============================================================================
  function drawBoard(t) {
    const bx = 362;
    const by = 92;
    const bw = 890;
    const bh = 486;

    roundRect(bx, by, bw, bh, 20);
    ctx.fillStyle = 'rgba(11, 18, 34, 0.95)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.36)';
    ctx.lineWidth = 2;
    ctx.stroke();

    // Marca de agua oficial TecnoCore en el centro de la pizarra
    drawTecnoCoreCrest(bx + bw / 2, by + bh / 2 + 20, 155, t * 0.4, 0.08);

    const progress = SCENE.thumbnailMode ? 0.65 : clamp(t / Math.max(0.1, SCENE.duration), 0, 1);
    const vType = String(SCENE.visualType || 'concepto_clave').toLowerCase();
    const items = SCENE.items || [];
    let pointerY = by + 240;

    // --------------------------------------------------------------------------
    // MODO A: IMPACTO / ALERTA
    // --------------------------------------------------------------------------
    if (vType === 'impacto_alerta') {
      const pulseScale = 1 + Math.sin(t * 4) * 0.012;
      ctx.save();
      ctx.translate(bx + bw / 2, by + 210);
      ctx.scale(pulseScale, pulseScale);
      ctx.rotate(Math.sin(t * 1.5) * 0.01);

      roundRect(-370, -145, 740, 290, 22);
      const cardGrad = ctx.createLinearGradient(-370, -145, 370, 145);
      cardGrad.addColorStop(0, 'rgba(30, 41, 59, 0.96)');
      cardGrad.addColorStop(1, 'rgba(15, 23, 42, 0.98)');
      ctx.fillStyle = cardGrad;
      ctx.fill();
      ctx.strokeStyle = '#fbbf24';
      ctx.lineWidth = 2.5;
      ctx.stroke();

      drawVectorProp((items[0] && items[0].dibujo) || 'rayo', 0, -76, 56, t, '#fbbf24');

      ctx.fillStyle = '#ffffff';
      const titleStr = String(SCENE.boardTitle || '').slice(0, 44);
      ctx.font = fitText(titleStr, 680, 32, '800');
      ctx.textAlign = 'center';
      ctx.fillText(titleStr, 0, -8);

      const subLines = wrapLines(SCENE.boardSubtitle || SCENE.highlightStat || '', 660, '600 18px Segoe UI, sans-serif').slice(0, 2);
      ctx.fillStyle = '#38bdf8';
      ctx.font = '600 18px Segoe UI, sans-serif';
      for (let i = 0; i < subLines.length; i++) {
        ctx.fillText(subLines[i], 0, 32 + i * 26);
      }

      if (SCENE.highlightStat) {
        roundRect(-250, 82, 500, 40, 12);
        ctx.fillStyle = 'rgba(251, 191, 36, 0.18)';
        ctx.fill();
        ctx.strokeStyle = 'rgba(251, 191, 36, 0.45)';
        ctx.lineWidth = 1.2;
        ctx.stroke();
        ctx.fillStyle = '#fbbf24';
        const statStr = '⚡ ' + String(SCENE.highlightStat).slice(0, 48);
        ctx.font = fitText(statStr, 468, 17, 'bold');
        ctx.fillText(statStr, 0, 108);
      }
      ctx.textAlign = 'left';
      ctx.restore();

      roundRect(bx + 54, by + 378, bw - 108, 82, 16);
      ctx.fillStyle = 'rgba(15, 23, 42, 0.94)';
      ctx.fill();
      ctx.setLineDash([8, 6]);
      ctx.strokeStyle = '#38bdf8';
      ctx.lineWidth = 1.8;
      ctx.stroke();
      ctx.setLineDash([]);

      drawVectorProp('escudo', bx + 104, by + 419, 36, t, '#38bdf8');
      ctx.fillStyle = '#fbbf24';
      ctx.font = 'bold 14px Segoe UI, sans-serif';
      ctx.fillText('REGLA DE ORO · TECNOCORE', bx + 144, by + 408);
      ctx.fillStyle = '#e2e8f0';
      ctx.font = '600 16px Segoe UI, sans-serif';
      const bannerTxt = SCENE.bottomBanner || (items[0] && items[0].detalle) || SCENE.boardSubtitle || '';
      ctx.fillText(String(bannerTxt).slice(0, 68), bx + 144, by + 436);

      return by + 230;
    }

    // Cabecera común de la pizarra para modos B..G
    roundRect(bx + 22, by + 18, bw - 44, 78, 14);
    const topGrad = ctx.createLinearGradient(bx + 22, by + 18, bx + bw - 22, by + 96);
    topGrad.addColorStop(0, 'rgba(14, 165, 233, 0.20)');
    topGrad.addColorStop(1, 'rgba(251, 191, 36, 0.14)');
    ctx.fillStyle = topGrad;
    ctx.fill();

    ctx.fillStyle = '#f8fafc';
    const bTitle = String(SCENE.boardTitle || '').slice(0, 56);
    ctx.font = fitText(bTitle, bw - 80, 25, '800');
    ctx.fillText(bTitle, bx + 40, by + 54);

    if (SCENE.boardSubtitle) {
      ctx.fillStyle = '#94a3b8';
      ctx.font = '500 15.5px Segoe UI, sans-serif';
      ctx.fillText(String(SCENE.boardSubtitle).slice(0, 86), bx + 40, by + 81);
    }

    // --------------------------------------------------------------------------
    // MODO B: TERMINAL DE CÓDIGO CON NUMERACIÓN DE LÍNEAS Y RESALTADO
    // --------------------------------------------------------------------------
    if (vType === 'codigo_terminal') {
      roundRect(bx + 24, by + 110, bw - 48, 174, 14);
      ctx.fillStyle = '#030712';
      ctx.fill();
      ctx.strokeStyle = 'rgba(251, 191, 36, 0.58)';
      ctx.lineWidth = 1.8;
      ctx.stroke();

      ctx.fillStyle = '#ef4444'; ctx.beginPath(); ctx.arc(bx + 46, by + 130, 5.5, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#fbbf24'; ctx.beginPath(); ctx.arc(bx + 64, by + 130, 5.5, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#22c55e'; ctx.beginPath(); ctx.arc(bx + 82, by + 130, 5.5, 0, Math.PI * 2); ctx.fill();

      ctx.fillStyle = '#94a3b8';
      ctx.font = 'bold 13px Consolas, monospace';
      ctx.fillText('tecnocore@lab:~/practica$', bx + 104, by + 135);

      const rawCode = String(SCENE.codeBlock || 'echo "Hola TecnoCore Academia"');
      const visibleChars = Math.max(1, Math.floor(rawCode.length * clamp(progress * 1.45, 0.15, 1)));
      const typedCode = rawCode.slice(0, visibleChars) + (!SCENE.thumbnailMode && Math.floor(t * 3) % 2 === 0 ? ' █' : '');
      const codeLines = wrapLines(typedCode, bw - 126, '15.5px Consolas, monospace').slice(0, 5);

      for (let i = 0; i < codeLines.length; i++) {
        const lineStr = codeLines[i];
        ctx.fillStyle = '#475569';
        ctx.font = '13px Consolas, monospace';
        ctx.fillText('0' + (i + 1), bx + 40, by + 166 + i * 24);

        const trimmedLine = lineStr.trim();
        if (trimmedLine.startsWith('#') || trimmedLine.startsWith('//')) {
          ctx.fillStyle = '#64748b';
        } else if (i === 0) {
          ctx.fillStyle = '#fbbf24';
        } else if (trimmedLine.includes('echo') || trimmedLine.includes('print') || trimmedLine.includes('return')) {
          ctx.fillStyle = '#34d399';
        } else {
          ctx.fillStyle = '#38bdf8';
        }
        ctx.font = 'bold 15.5px Consolas, monospace';
        ctx.fillText(lineStr, bx + 74, by + 166 + i * 24);
      }

      const subItems = items.slice(0, 2);
      const colW = (bw - 64) / 2;
      for (let i = 0; i < subItems.length; i++) {
        const cx = bx + 24 + i * (colW + 16);
        const cy = by + 300;
        const it = subItems[i] || {};
        roundRect(cx, cy, colW, 166, 14);
        ctx.fillStyle = 'rgba(15, 23, 42, 0.90)';
        ctx.fill();
        ctx.strokeStyle = i === 0 ? '#38bdf8' : '#fbbf24';
        ctx.lineWidth = 1.6;
        ctx.stroke();

        drawVectorProp(it.dibujo || (i === 0 ? 'terminal' : 'check'), cx + 38, cy + 42, 34, t, i === 0 ? '#38bdf8' : '#fbbf24');
        ctx.fillStyle = '#f8fafc';
        ctx.font = 'bold 18px Segoe UI, sans-serif';
        ctx.fillText(String(it.titulo || '').slice(0, 28), cx + 68, cy + 48);

        const dLines = wrapLines(it.detalle || '', colW - 40, '15px Segoe UI, sans-serif').slice(0, 3);
        ctx.fillStyle = '#cbd5e1';
        ctx.font = '15px Segoe UI, sans-serif';
        for (let l = 0; l < dLines.length; l++) {
          ctx.fillText(dLines[l], cx + 22, cy + 84 + l * 22);
        }
      }
      return by + 210;
    }

    // --------------------------------------------------------------------------
    // MODO C: COMPARATIVA VS
    // --------------------------------------------------------------------------
    if (vType === 'comparativa') {
      const colW = (bw - 96) / 2;
      const leftItem = items[0] || { titulo: 'Forma incorrecta', detalle: 'Sin planificación ni control.' };
      const rightItem = items[1] || { titulo: 'Método TecnoCore', detalle: 'Paso a paso, seguro y claro.' };

      roundRect(bx + 24, by + 114, colW, 348, 16);
      ctx.fillStyle = 'rgba(127, 29, 29, 0.24)';
      ctx.fill();
      ctx.strokeStyle = '#ef4444';
      ctx.lineWidth = 2;
      ctx.stroke();

      drawVectorProp(leftItem.dibujo || 'alerta', bx + 24 + colW / 2, by + 178, 52, t, '#ef4444');
      ctx.fillStyle = '#fca5a5';
      ctx.font = 'bold 13px Segoe UI, sans-serif';
      ctx.fillText('❌ EVITA ESTO', bx + 44, by + 138);
      ctx.fillStyle = '#ffffff';
      ctx.font = 'bold 20px Segoe UI, sans-serif';
      ctx.fillText(String(leftItem.titulo || '').slice(0, 28), bx + 44, by + 236);
      const lLines = wrapLines(leftItem.detalle || '', colW - 40, '16px Segoe UI, sans-serif').slice(0, 6);
      ctx.fillStyle = '#e2e8f0';
      ctx.font = '16px Segoe UI, sans-serif';
      for (let i = 0; i < lLines.length; i++) {
        ctx.fillText(lLines[i], bx + 44, by + 270 + i * 24);
      }

      const rx = bx + bw - 24 - colW;
      roundRect(rx, by + 114, colW, 348, 16);
      ctx.fillStyle = 'rgba(6, 78, 59, 0.26)';
      ctx.fill();
      ctx.strokeStyle = '#10b981';
      ctx.lineWidth = 2;
      ctx.stroke();

      drawVectorProp(rightItem.dibujo || 'escudo', rx + colW / 2, by + 178, 52, t, '#10b981');
      ctx.fillStyle = '#6ee7b7';
      ctx.font = 'bold 13px Segoe UI, sans-serif';
      ctx.fillText('✅ BUENA PRÁCTICA', rx + 20, by + 138);
      ctx.fillStyle = '#ffffff';
      ctx.font = 'bold 20px Segoe UI, sans-serif';
      ctx.fillText(String(rightItem.titulo || '').slice(0, 28), rx + 20, by + 236);
      const rLines = wrapLines(rightItem.detalle || '', colW - 40, '16px Segoe UI, sans-serif').slice(0, 6);
      ctx.fillStyle = '#e2e8f0';
      ctx.font = '16px Segoe UI, sans-serif';
      for (let i = 0; i < rLines.length; i++) {
        ctx.fillText(rLines[i], rx + 20, by + 270 + i * 24);
      }

      ctx.save();
      ctx.translate(bx + bw / 2, by + 286);
      ctx.scale(1 + Math.sin(t * 6) * 0.08, 1 + Math.sin(t * 6) * 0.08);
      ctx.strokeStyle = 'rgba(251, 191, 36, 0.45)';
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.arc(0, 0, 34, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = '#fbbf24';
      ctx.beginPath();
      ctx.arc(0, 0, 27, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#060a14';
      ctx.font = '900 18px Segoe UI, sans-serif';
      ctx.fillText('VS', -13, 6);
      ctx.restore();

      return by + 280;
    }

    // --------------------------------------------------------------------------
    // MODO D: ARQUITECTURA CON PAQUETES DE DATOS VIAJANDO ENTRE NODOS
    // --------------------------------------------------------------------------
    if (vType === 'arquitectura') {
      const nodes = items.slice(0, 3);
      while (nodes.length < 3) {
        nodes.push({ titulo: 'Nodo ' + (nodes.length + 1), detalle: 'Procesamiento de datos', dibujo: 'cpu' });
      }
      const nodeW = 246;
      const nodeH = 230;
      const gapX = (bw - 48 - nodeW * 3) / 2;
      const ny = by + 132;

      for (let i = 0; i < 2; i++) {
        const x1 = bx + 24 + i * (nodeW + gapX) + nodeW;
        const x2 = x1 + gapX;
        const midY = ny + nodeH / 2;

        ctx.strokeStyle = 'rgba(56, 189, 248, 0.55)';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(x1, midY);
        ctx.lineTo(x2, midY);
        ctx.stroke();

        const pktRatio = (t * 0.9 + i * 0.4) % 1;
        const pktX = x1 + (x2 - x1) * pktRatio;
        ctx.fillStyle = 'rgba(251, 191, 36, 0.28)';
        ctx.beginPath();
        ctx.arc(pktX, midY, 12, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#fbbf24';
        ctx.beginPath();
        ctx.arc(pktX, midY, 6, 0, Math.PI * 2);
        ctx.fill();
      }

      for (let i = 0; i < 3; i++) {
        const nx = bx + 24 + i * (nodeW + gapX);
        const nd = nodes[i];
        const active = Math.floor(progress * 3) === i;

        roundRect(nx, ny, nodeW, nodeH, 16);
        ctx.fillStyle = active ? 'rgba(14, 165, 233, 0.24)' : 'rgba(15, 23, 42, 0.92)';
        ctx.fill();
        ctx.strokeStyle = active ? '#fbbf24' : '#38bdf8';
        ctx.lineWidth = active ? 2.4 : 1.5;
        ctx.stroke();

        drawVectorProp(nd.dibujo || (i === 0 ? 'cpu' : i === 1 ? 'ram' : 'disco'), nx + nodeW / 2, ny + 54, 48, t, active ? '#fbbf24' : '#38bdf8');

        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 18px Segoe UI, sans-serif';
        ctx.fillText(String(nd.titulo || '').slice(0, 22), nx + 18, ny + 114);

        const dLines = wrapLines(nd.detalle || '', nodeW - 36, '14.5px Segoe UI, sans-serif').slice(0, 4);
        ctx.fillStyle = '#cbd5e1';
        ctx.font = '14.5px Segoe UI, sans-serif';
        for (let l = 0; l < dLines.length; l++) {
          ctx.fillText(dLines[l], nx + 18, ny + 142 + l * 20);
        }
      }

      roundRect(bx + 24, by + 382, bw - 48, 76, 14);
      ctx.fillStyle = 'rgba(251, 191, 36, 0.12)';
      ctx.fill();
      ctx.strokeStyle = 'rgba(251, 191, 36, 0.38)';
      ctx.stroke();
      ctx.fillStyle = '#fbbf24';
      ctx.font = 'bold 15px Segoe UI, sans-serif';
      ctx.fillText('🔄 FLUJO EN TIEMPO REAL:', bx + 42, by + 414);
      ctx.fillStyle = '#e2e8f0';
      ctx.font = '15px Segoe UI, sans-serif';
      ctx.fillText(String(SCENE.bottomBanner || SCENE.boardSubtitle || 'Comunicación sincronizada entre componentes').slice(0, 74), bx + 42, by + 440);

      return ny + 115;
    }

    // --------------------------------------------------------------------------
    // MODO E: RESUMEN / CIERRE CON ESCUDO RADAR TECNOCORE
    // --------------------------------------------------------------------------
    if (vType === 'resumen_cierre') {
      const centerX = bx + bw / 2;
      const centerY = by + 216;

      for (let r = 0; r < 3; r++) {
        const wave = ((t * 0.65 + r * 0.33) % 1);
        const rad = 46 + wave * 68;
        ctx.strokeStyle = `rgba(56, 189, 248, ${(0.48 * (1 - wave)).toFixed(2)})`;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(centerX, centerY, rad, 0, Math.PI * 2);
        ctx.stroke();
      }

      drawTecnoCoreCrest(centerX, centerY, 54, t, 1.0);

      const cards = items.slice(0, 2);
      while (cards.length < 2) {
        cards.push({
          titulo: cards.length === 0 ? '¡Repasa los apuntes PDF!' : '¡Ponlo a prueba con los 10 retos!',
          detalle: cards.length === 0 ? 'Tienes el esquema completo listo para descargar.' : 'Consolida lo aprendido paso a paso.',
          dibujo: cards.length === 0 ? 'carpeta' : 'cohete'
        });
      }

      const cw = (bw - 64) / 2;
      for (let i = 0; i < 2; i++) {
        const cx = bx + 24 + i * (cw + 16);
        const cy = by + 332;
        const it = cards[i];
        roundRect(cx, cy, cw, 130, 14);
        ctx.fillStyle = 'rgba(15, 23, 42, 0.94)';
        ctx.fill();
        ctx.strokeStyle = i === 0 ? '#38bdf8' : '#fbbf24';
        ctx.lineWidth = 1.8;
        ctx.stroke();

        drawVectorProp(it.dibujo || (i === 0 ? 'carpeta' : 'cohete'), cx + 38, cy + 44, 34, t, i === 0 ? '#38bdf8' : '#fbbf24');
        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 17.5px Segoe UI, sans-serif';
        ctx.fillText(String(it.titulo || '').slice(0, 30), cx + 66, cy + 48);

        const dLines = wrapLines(it.detalle || '', cw - 36, '14.5px Segoe UI, sans-serif').slice(0, 2);
        ctx.fillStyle = '#cbd5e1';
        ctx.font = '14.5px Segoe UI, sans-serif';
        for (let l = 0; l < dLines.length; l++) {
          ctx.fillText(dLines[l], cx + 22, cy + 80 + l * 21);
        }
      }

      return centerY;
    }

    // --------------------------------------------------------------------------
    // MODO F y G: PASOS SECUENCIALES / CONCEPTOS CLAVE CON DIBUJOS ANIMADOS
    // --------------------------------------------------------------------------
    const visibleItems = items.slice(0, 4);
    const count = Math.max(1, visibleItems.length);
    const cardH = count <= 2 ? 164 : (count === 3 ? 110 : 82);
    const gap = 12;

    for (let i = 0; i < visibleItems.length; i++) {
      const revealAt = (i / count) * 0.55;
      const localT = clamp((progress - revealAt) / 0.25, 0, 1);
      const slideOffset = (1 - easeOutBack(localT)) * 48;
      const alpha = clamp(0.35 + localT * 0.65, 0.35, 1.0);
      const isHighlighted = Math.floor(progress * count) === i;

      if (isHighlighted) {
        pointerY = by + 114 + i * (cardH + gap) + cardH / 2;
      }

      const cy = by + 114 + i * (cardH + gap);
      const cx = bx + 24 + slideOffset;
      const cw = bw - 48 - slideOffset;

      ctx.save();
      ctx.globalAlpha = alpha;

      roundRect(cx, cy, cw, cardH, 15);
      ctx.fillStyle = isHighlighted ? 'rgba(14, 165, 233, 0.20)' : 'rgba(15, 23, 42, 0.86)';
      ctx.fill();
      ctx.strokeStyle = isHighlighted ? '#fbbf24' : 'rgba(56, 189, 248, 0.30)';
      ctx.lineWidth = isHighlighted ? 2.2 : 1.3;
      ctx.stroke();

      const boxSize = Math.min(54, cardH - 22);
      roundRect(cx + 16, cy + (cardH - boxSize) / 2, boxSize, boxSize, 12);
      ctx.fillStyle = isHighlighted ? 'rgba(251, 191, 36, 0.18)' : 'rgba(56, 189, 248, 0.14)';
      ctx.fill();

      const item = visibleItems[i] || {};
      drawVectorProp(
        item.dibujo || item.titulo || 'rayo',
        cx + 16 + boxSize / 2,
        cy + cardH / 2,
        boxSize * 0.72,
        t + i,
        isHighlighted ? '#fbbf24' : '#38bdf8'
      );

      const textLeft = cx + 28 + boxSize;
      if (vType === 'pasos') {
        ctx.fillStyle = '#38bdf8';
        ctx.font = 'bold 11.5px Segoe UI, sans-serif';
        ctx.fillText('PASO 0' + (i + 1), textLeft, cy + 24);
      }

      ctx.fillStyle = '#ffffff';
      ctx.font = 'bold 18.5px Segoe UI, sans-serif';
      const titleY = vType === 'pasos' ? cy + 46 : cy + 32;
      ctx.fillText(String(item.titulo || '').slice(0, 46), textLeft, titleY);

      const maxLines = count <= 2 ? 3 : (count === 3 ? 2 : 1);
      const dLines = wrapLines(item.detalle || '', cw - boxSize - 185, '14.5px Segoe UI, sans-serif').slice(0, maxLines);
      ctx.fillStyle = '#cbd5e1';
      ctx.font = '14.5px Segoe UI, sans-serif';
      for (let l = 0; l < dLines.length; l++) {
        ctx.fillText(dLines[l], textLeft, titleY + 24 + l * 20);
      }

      const badgeLabel = String(item.etiqueta || ('Clave #' + (i + 1))).slice(0, 18);
      roundRect(cx + cw - 146, cy + 16, 128, 26, 8);
      ctx.fillStyle = isHighlighted ? 'rgba(251, 191, 36, 0.24)' : 'rgba(56, 189, 248, 0.14)';
      ctx.fill();
      ctx.fillStyle = isHighlighted ? '#fbbf24' : '#7dd3fc';
      ctx.font = 'bold 12px Segoe UI, sans-serif';
      ctx.fillText(badgeLabel, cx + cw - 134, cy + 33);

      ctx.restore();
    }

    return pointerY;
  }

  // ============================================================================
  // 5. SUBTÍTULOS KARAOKE ADAPTATIVOS (SIN DESBORDES) + TIMELINE INFERIOR
  // ============================================================================
  function drawSubtitles(t) {
    const words = SCENE.words || [];
    const barX = 28;
    const barY = 594;
    const barW = W - 56;
    const barH = 100;

    roundRect(barX, barY, barW, barH, 16);
    ctx.fillStyle = 'rgba(7, 12, 24, 0.96)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(251, 191, 36, 0.32)';
    ctx.lineWidth = 1.6;
    ctx.stroke();

    // Barra de progreso inferior dorada-cian
    const pct = clamp(t / Math.max(0.1, SCENE.duration), 0, 1);
    const barGrad = ctx.createLinearGradient(barX + 16, 0, barX + barW - 16, 0);
    barGrad.addColorStop(0, '#38bdf8');
    barGrad.addColorStop(1, '#fbbf24');
    roundRect(barX + 16, barY + barH - 10, (barW - 120) * pct, 4.5, 2.2);
    ctx.fillStyle = barGrad;
    ctx.fill();

    // Contador temporal a la derecha de la barra
    ctx.fillStyle = '#94a3b8';
    ctx.font = 'bold 11.5px Consolas, monospace';
    ctx.fillText(formatMMSS(t) + '/' + formatMMSS(SCENE.duration), barX + barW - 96, barY + barH - 4);

    if (SCENE.thumbnailMode) {
      ctx.fillStyle = '#fbbf24';
      ctx.font = '800 22px Segoe UI, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('🎓 CLASE COMPLETA EN HD · APUNTES PDF + BOLETÍN DE 10 RETOS', W / 2, barY + 52);
      ctx.textAlign = 'left';
      return false;
    }

    if (words.length === 0) return false;

    let activeIdx = 0;
    for (let i = 0; i < words.length; i++) {
      if (t >= words[i].start) {
        activeIdx = i;
      } else {
        break;
      }
    }

    const windowSize = 11;
    const pageIdx = Math.floor(activeIdx / windowSize);
    const sliceStart = pageIdx * windowSize;
    const chunk = words.slice(sliceStart, sliceStart + windowSize);

    // Ajuste automático de tamaño de fuente si el bloque de palabras es muy ancho
    let fontSize = 23;
    const spaceGap = 11;
    const maxAvailW = barW - 72;
    let widths = [];
    let totalW = 0;

    while (fontSize >= 15) {
      ctx.font = `700 ${fontSize}px Segoe UI, sans-serif`;
      widths = chunk.map(w => ctx.measureText(w.word).width);
      totalW = widths.reduce((acc, w) => acc + w, 0) + Math.max(0, chunk.length - 1) * spaceGap;
      if (totalW <= maxAvailW) break;
      fontSize -= 1;
    }

    let cursorX = Math.max(barX + 32, (W - totalW) / 2);
    const textY = barY + 52;

    for (let i = 0; i < chunk.length; i++) {
      const globalIdx = sliceStart + i;
      const isCurrent = globalIdx === activeIdx;
      const wObj = chunk[i];
      const wWidth = widths[i];

      if (isCurrent) {
        roundRect(cursorX - 7, textY - fontSize - 2, wWidth + 14, fontSize + 13, 9);
        ctx.fillStyle = 'rgba(251, 191, 36, 0.24)';
        ctx.fill();
        ctx.strokeStyle = 'rgba(251, 191, 36, 0.70)';
        ctx.lineWidth = 1.2;
        ctx.stroke();
        ctx.fillStyle = '#fbbf24';
        ctx.font = `800 ${fontSize}px Segoe UI, sans-serif`;
      } else {
        ctx.fillStyle = globalIdx < activeIdx ? '#f1f5f9' : '#94a3b8';
        ctx.font = `700 ${fontSize}px Segoe UI, sans-serif`;
      }

      ctx.fillText(wObj.word, cursorX, textY);
      cursorX += wWidth + spaceGap;
    }

    const activeWord = words[activeIdx];
    return activeWord ? (t >= activeWord.start && t <= activeWord.end + 0.16) : false;
  }

  window.renderAt = function (t) {
    const timeSec = Number(t) || 0;
    drawBackground(timeSec);
    drawHeader(timeSec);
    const speaking = drawSubtitles(timeSec);
    const targetY = drawBoard(timeSec);
    drawMascot(timeSec, speaking, targetY);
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

    @staticmethod
    def _sanitize_tts_text(raw_text: str) -> str:
        clean = clean_html_and_urls(re.sub(r"<[^>]+>", " ", raw_text or ""), allow_html_tags=False)
        clean = clean.replace("`", "").replace("*", "").replace("#", "")
        clean = re.sub(r"\s+", " ", clean).strip()
        return clean or "Continuamos con el siguiente punto clave de esta lección."

    def synthesize_speech(self, text: str, out_mp3: Path) -> Tuple[float, List[Dict[str, Any]]]:
        clean_text = self._sanitize_tts_text(text)

        voices_to_try = [self.cfg.voice_name] + [
            v for v in self.FALLBACK_VOICES if v != self.cfg.voice_name
        ]

        try:
            import edge_tts

            for voice in voices_to_try:
                for attempt in range(1, 3):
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
                        log.debug(f"Voz {voice} (intento {attempt}/2) falló ({v_exc})...")
                        time.sleep(0.4)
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

    def build_lesson_thumbnail(
        self,
        *,
        course_title: str,
        lesson_num: int,
        lesson_title: str,
        first_scene: Dict[str, Any],
        thumb_out: Path,
        work_dir: Path,
    ) -> Optional[Path]:
        html_path = work_dir / "studio_2d_thumb.html"
        html_path.write_text(_2D_MASCOT_STUDIO_TEMPLATE, encoding="utf-8")
        thumb_payload = {
            "courseTitle": course_title,
            "lessonNumber": lesson_num,
            "lessonTitle": lesson_title,
            "sceneIndex": 1,
            "totalScenes": 1,
            "topTag": f"TEMA {lesson_num:02d} · TECNOCORE",
            "boardTitle": lesson_title,
            "boardSubtitle": course_title,
            "visualType": "impacto_alerta",
            "highlightStat": f"Tema {lesson_num:02d} · Clase Práctica + Apuntes",
            "bottomBanner": first_scene.get("banner_inferior") or "Aprende paso a paso con Profe Byte en TecnoCore Academia",
            "items": first_scene.get("elementos") or [{"dibujo": "cohete"}],
            "words": [],
            "duration": 10.0,
            "thumbnailMode": True,
        }
        try:
            context, page = self.browser_mgr.new_page(viewport={"width": 1280, "height": 720})
            try:
                page.goto(html_path.as_uri(), wait_until="domcontentloaded", timeout=15000)
                page.wait_for_function("typeof window.renderAt === 'function'", timeout=15000)
                page.evaluate("(payload) => window.initScene(payload)", thumb_payload)
                page.evaluate("(t) => window.renderAt(t)", 2.2)
                page.screenshot(path=str(thumb_out), type="png")
                return thumb_out if thumb_out.exists() else None
            finally:
                try:
                    context.close()
                except Exception:
                    pass
        except Exception as exc:
            log.warning(f"⚠️ No se pudo generar miniatura HD (no crítico): {exc}")
            return None

    def _render_2d_segment_clip(
        self,
        *,
        scene_payload: Dict[str, Any],
        audio_path: Path,
        duration: float,
        clip_out: Path,
        html_path: Path,
        scene_label: str = "",
        on_second_tick: Optional[Callable[[int, int, float], None]] = None,
    ) -> float:
        html_path.write_text(_2D_MASCOT_STUDIO_TEMPLATE, encoding="utf-8")

        def _attempt_render() -> float:
            context, page = self.browser_mgr.new_page(viewport={"width": 1280, "height": 720})
            page_errors: List[str] = []

            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "console",
                lambda msg: page_errors.append(msg.text) if msg.type == "error" else None,
            )

            proc = None
            try:
                t_wall_start = time.monotonic()
                page.goto(html_path.as_uri(), wait_until="domcontentloaded", timeout=15000)
                page.wait_for_function("typeof window.renderAt === 'function'", timeout=15000)
                page.evaluate("(payload) => window.initScene(payload)", scene_payload)

                total_frames = max(1, int(math.ceil(duration * self.fps)))
                total_video_secs = max(1, int(math.ceil(duration)))
                log.info(
                    f"   🎞️ {scene_label} Iniciando render 2D ({total_video_secs}s de vídeo · {total_frames} fotogramas a {self.fps} fps)..."
                )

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
                    "21",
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
                last_reported_sec = 0

                for frame_idx in range(total_frames):
                    t_sec = frame_idx / float(self.fps)
                    page.evaluate("(t) => window.renderAt(t)", t_sec)
                    png_bytes = page.screenshot(type="png")
                    try:
                        proc.stdin.write(png_bytes)
                    except BrokenPipeError as bp_err:
                        stderr_tail = (proc.stderr.read() if proc.stderr else b"").decode("utf-8", errors="ignore")[-400:]
                        raise RuntimeError(f"Tubería FFmpeg cerrada prematuramente: {stderr_tail}") from bp_err

                    current_num = frame_idx + 1
                    rendered_video_sec = min(total_video_secs, int(current_num // self.fps))
                    if rendered_video_sec > last_reported_sec or current_num == total_frames:
                        last_reported_sec = max(1, rendered_video_sec)
                        elapsed_wall = max(0.05, time.monotonic() - t_wall_start)
                        real_fps = current_num / elapsed_wall
                        rem_frames = max(0, total_frames - current_num)
                        eta_s = rem_frames / max(0.5, real_fps)
                        pct_scene = int(round((current_num / total_frames) * 100))

                        log.info(
                            f"      ⏱️ {scene_label} Segundo {last_reported_sec:02d}s/{total_video_secs:02d}s "
                            f"({pct_scene:>3}%) · Frame {current_num}/{total_frames} · "
                            f"Vel: {real_fps:.1f} fps · ETA escena: {eta_s:.1f}s"
                        )
                        if callable(on_second_tick):
                            try:
                                on_second_tick(last_reported_sec, total_video_secs, eta_s)
                            except Exception as tick_exc:
                                log.debug(f"Aviso no crítico en callback de progreso 2D: {tick_exc}")

                proc.stdin.close()
                stderr_bytes = proc.stderr.read() if proc.stderr else b""
                ret_code = proc.wait(timeout=120)
                if ret_code != 0:
                    err_tail = stderr_bytes.decode("utf-8", errors="ignore")[-400:]
                    raise RuntimeError(f"FFmpeg falló al codificar clip 2D ({ret_code}): {err_tail}")

                total_wall = time.monotonic() - t_wall_start
                log.info(
                    f"   ✅ {scene_label} Escena completada en {total_wall:.1f}s reales ({total_video_secs}s de vídeo)."
                )
                return duration
            except Exception as exc:
                if proc is not None and proc.poll() is None:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                if page_errors:
                    log.error(f"Errores JS detectados en pizarra 2D: {page_errors}")
                raise exc
            finally:
                try:
                    context.close()
                except Exception:
                    pass

        for render_attempt in range(1, 3):
            try:
                return _attempt_render()
            except Exception as r_exc:
                if render_attempt == 2:
                    raise
                log.warning(
                    f"⚠️ Reiniciando navegador y reintentando render de {scene_label} tras fallo: {r_exc}"
                )
                self.browser_mgr.close()
                time.sleep(1.0)
        return duration

    def build_lesson_video(
        self,
        *,
        course_title: str,
        lesson_num: int,
        lesson_title: str,
        script_data: Dict[str, Any],
        work_dir: Path,
        on_scene_progress: Optional[Callable[[int, int, str, int, int], None]] = None,
    ) -> Tuple[Path, str, Optional[Path]]:
        work_dir.mkdir(parents=True, exist_ok=True)
        escenas = script_data.get("escenas") or []
        if not escenas:
            escenas = [{
                "numero_escena": 1,
                "etiqueta_superior": "RESUMEN · 01",
                "titulo_pizarra": lesson_title,
                "subtitulo_pizarra": course_title,
                "tipo_visual": "concepto_clave",
                "elementos": [
                    {"icono": "💡", "dibujo": "rayo", "titulo": lesson_title, "detalle": "Resumen práctico de la lección."}
                ],
                "narracion": f"Bienvenidos a la lección {lesson_num}: {lesson_title}.",
            }]

        clip_paths: List[Path] = []
        chapters_lines: List[str] = []
        elapsed = 0.0
        total_scenes = len(escenas)
        html_template_path = work_dir / "studio_2d.html"

        log.info(f"🎬 Estudio Motion Graphics 2D iniciado: {total_scenes} escenas en la lección {lesson_num}.")

        for idx, esc_item in enumerate(escenas, start=1):
            seg_audio = work_dir / f"seg_{idx:02d}.mp3"
            seg_clip = work_dir / f"seg_{idx:02d}.mp4"
            board_title = str(esc_item.get("titulo_pizarra") or f"Escena {idx}")
            narracion = str(esc_item.get("narracion") or board_title)
            scene_label = f"[Escena {idx}/{total_scenes}]"

            dur_s, word_timings = self.synthesize_speech(narracion, seg_audio)
            padded_dur = dur_s + 0.35
            log.info(
                f"   🎙️ {scene_label} '{board_title}' ({esc_item.get('tipo_visual', 'concepto_clave')}) -> "
                f"Audio listo ({dur_s:.1f}s · {len(word_timings)} palabras)"
            )

            scene_payload = {
                "courseTitle": course_title,
                "lessonNumber": lesson_num,
                "lessonTitle": lesson_title,
                "sceneIndex": idx,
                "totalScenes": total_scenes,
                "topTag": esc_item.get("etiqueta_superior") or f"PARTE 0{idx} · TECNOCORE",
                "boardTitle": board_title,
                "boardSubtitle": esc_item.get("subtitulo_pizarra") or "",
                "visualType": esc_item.get("tipo_visual") or "concepto_clave",
                "highlightStat": esc_item.get("dato_destacado") or "",
                "bottomBanner": esc_item.get("banner_inferior") or "",
                "items": esc_item.get("elementos") or [],
                "codeBlock": esc_item.get("bloque_codigo") or "",
                "words": word_timings,
                "duration": padded_dur,
                "thumbnailMode": False,
            }

            def _tick(sec_now: int, sec_tot: int, _eta: float, s_i=idx, b_t=board_title) -> None:
                if callable(on_scene_progress):
                    on_scene_progress(s_i, total_scenes, b_t, sec_now, sec_tot)

            clip_dur = self._render_2d_segment_clip(
                scene_payload=scene_payload,
                audio_path=seg_audio,
                duration=padded_dur,
                clip_out=seg_clip,
                html_path=html_template_path,
                scene_label=scene_label,
                on_second_tick=_tick,
            )
            clip_paths.append(seg_clip)
            chapters_lines.append(f"{format_timestamp(elapsed)} {board_title}")
            elapsed += clip_dur

        final_mp4 = work_dir / f"leccion_{lesson_num:02d}.mp4"
        log.info(f"🔗 Ensamblando {len(clip_paths)} escenas en vídeo MP4 final...")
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

        thumb_png = self.build_lesson_thumbnail(
            course_title=course_title,
            lesson_num=lesson_num,
            lesson_title=lesson_title,
            first_scene=escenas[0],
            thumb_out=work_dir / f"miniatura_tema_{lesson_num:02d}.png",
            work_dir=work_dir,
        )

        size_mb = final_mp4.stat().st_size / (1024 * 1024)
        log.info(
            f"📦 Vídeo MP4 final listo: {final_mp4.name} ({size_mb:.1f} MB · duración {format_timestamp(elapsed)})"
        )
        return final_mp4, "\n".join(chapters_lines), thumb_png


# ==============================================================================
# 6. RENDERIZADOR DE DOCUMENTOS PDF CON LOGO TECNOCORE SIEMPRE VISIBLE
# ==============================================================================

_TECNOCORE_LOGO_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 56" width="210" height="45" style="display:inline-block;vertical-align:middle;">
  <defs>
    <linearGradient id="tcGold" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#fbbf24"/>
      <stop offset="100%" stop-color="#f59e0b"/>
    </linearGradient>
    <linearGradient id="tcCyan" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#0284c7"/>
    </linearGradient>
  </defs>
  <circle cx="28" cy="28" r="24" fill="#091224" stroke="url(#tcCyan)" stroke-width="2.5"/>
  <path d="M 10 14 A 24 24 0 0 1 46 14" fill="none" stroke="url(#tcGold)" stroke-width="2.5" stroke-linecap="round"/>
  <polygon points="28,9 39,15 28,20 17,15" fill="url(#tcGold)"/>
  <rect x="20" y="21" width="16" height="12" rx="3" fill="#0f172a" stroke="#38bdf8" stroke-width="1.4"/>
  <polyline points="23,25 27,27 23,29" fill="none" stroke="#fbbf24" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
  <line x1="29" y1="29" x2="33" y2="29" stroke="#38bdf8" stroke-width="1.6" stroke-linecap="round"/>
  <path d="M 28 37 Q 21 34 15 38 L 15 44 Q 21 40 28 43 Q 35 40 41 44 L 41 38 Q 35 34 28 37 Z" fill="none" stroke="#38bdf8" stroke-width="1.6"/>
  <text x="60" y="27" font-family="Segoe UI, Arial, sans-serif" font-weight="800" font-size="18" fill="#ffffff">Tecno<tspan fill="#fbbf24">Core</tspan></text>
  <text x="60" y="43" font-family="Segoe UI, Arial, sans-serif" font-weight="700" font-size="11" letter-spacing="1.4" fill="#7dd3fc">ACADEMIA · MATERIAL OFICIAL</text>
</svg>
"""

_TECNOCORE_WATERMARK_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 220 220" width="340" height="340">
  <circle cx="110" cy="110" r="96" fill="none" stroke="#0284c7" stroke-width="6"/>
  <circle cx="110" cy="110" r="82" fill="none" stroke="#f59e0b" stroke-width="3" stroke-dasharray="14 8"/>
  <polygon points="110,34 154,58 110,78 66,58" fill="#f59e0b"/>
  <rect x="78" y="84" width="64" height="46" rx="10" fill="none" stroke="#0284c7" stroke-width="5"/>
  <polyline points="92,98 106,107 92,116" fill="none" stroke="#f59e0b" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
  <line x1="114" y1="116" x2="130" y2="116" stroke="#0284c7" stroke-width="5" stroke-linecap="round"/>
  <path d="M 110 144 Q 82 132 56 148 L 56 172 Q 82 156 110 168 Q 138 156 164 172 L 164 148 Q 138 132 110 144 Z" fill="none" stroke="#0284c7" stroke-width="5"/>
</svg>
"""


class DocumentPublisher:
    def __init__(self, browser_mgr: BrowserManager):
        self.browser_mgr = browser_mgr

    @staticmethod
    def _build_pdf_running_headers(course_title: str, lesson_num: int) -> Tuple[str, str]:
        header_tpl = f"""
        <div style="width:100%;font-family:'Segoe UI',sans-serif;font-size:8pt;color:#0f172a;
                    border-bottom:1.5px solid #0284c7;padding:0 14mm 4px 14mm;
                    display:flex;justify-content:space-between;align-items:center;">
          <div style="display:flex;align-items:center;gap:6px;">
            <span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:#091224;border:2px solid #fbbf24;"></span>
            <strong style="color:#091224;">Tecno<span style="color:#d97706;">Core</span> Academia</strong>
          </div>
          <div style="color:#475569;font-weight:600;">Tema {lesson_num} · {esc(course_title[:48])}</div>
        </div>
        """
        footer_tpl = """
        <div style="width:100%;font-family:'Segoe UI',sans-serif;font-size:8pt;color:#475569;
                    border-top:1px solid #cbd5e1;padding:4px 14mm 0 14mm;
                    display:flex;justify-content:space-between;align-items:center;">
          <div><strong style="color:#091224;">Tecno<span style="color:#d97706;">Core</span> Academia</strong> · @tecnocore_academia</div>
          <div>Página <span class="pageNumber"></span> de <span class="totalPages"></span></div>
        </div>
        """
        return header_tpl, footer_tpl

    def _html_to_pdf(self, html_doc: str, pdf_out: Path, course_title: str, lesson_num: int) -> Path:
        clean_doc = clean_html_and_urls(html_doc, allow_html_tags=True)
        temp_html = pdf_out.with_suffix(".html")
        temp_html.write_text(clean_doc, encoding="utf-8")
        header_tpl, footer_tpl = self._build_pdf_running_headers(course_title, lesson_num)

        for attempt in range(1, 3):
            context, page = self.browser_mgr.new_page(viewport={"width": 1200, "height": 1600})
            try:
                page.goto(temp_html.as_uri(), wait_until="load", timeout=25000)
                page.pdf(
                    path=str(pdf_out),
                    format="A4",
                    print_background=True,
                    display_header_footer=True,
                    header_template=header_tpl,
                    footer_template=footer_tpl,
                    margin={"top": "20mm", "bottom": "18mm", "left": "14mm", "right": "14mm"},
                )
                return pdf_out
            except Exception as pdf_exc:
                if attempt == 2:
                    raise
                log.warning(f"⚠️ Reintentando exportación PDF tras aviso de Chromium: {pdf_exc}")
                self.browser_mgr.close()
            finally:
                try:
                    context.close()
                except Exception:
                    pass
                if attempt == 2 or pdf_out.exists():
                    try:
                        temp_html.unlink(missing_ok=True)
                    except Exception:
                        pass
        return pdf_out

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
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; color: #1e293b; line-height: 1.62; font-size: 11pt; position: relative; }}
  .watermark {{
    position: fixed;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%) rotate(-12deg);
    opacity: 0.055;
    z-index: -1;
    pointer-events: none;
  }}
  .hero {{ background: linear-gradient(135deg, #060b19, #0f294a); color: #fff; padding: 22px 24px; border-radius: 14px; margin-bottom: 18px; border: 2px solid #f59e0b; }}
  .hero-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; border-bottom: 1px solid rgba(251,191,36,0.3); padding-bottom: 10px; }}
  .hero-pill {{ background: rgba(251,191,36,0.16); border: 1px solid #fbbf24; color: #fbbf24; padding: 4px 12px; border-radius: 999px; font-size: 8.5pt; font-weight: 700; }}
  .hero h1 {{ margin: 4px 0 4px; font-size: 18.5pt; color: #ffffff; }}
  .hero p {{ margin: 0; color: #cbd5e1; font-size: 10pt; }}
  h2 {{ color: #091224; border-bottom: 2px solid #0284c7; padding-bottom: 4px; margin-top: 20px; font-size: 13.5pt; page-break-after: avoid; }}
  h3 {{ color: #0369a1; margin-top: 14px; font-size: 11.5pt; page-break-after: avoid; }}
  pre {{ background: #091224; color: #f8fafc; padding: 12px 14px; border-radius: 8px; overflow-x: auto; font-size: 9.5pt; border-left: 4px solid #fbbf24; page-break-inside: avoid; }}
  code {{ font-family: Consolas, 'Courier New', monospace; }}
  table {{ width: 100%; border-collapse: collapse; margin: 14px 0; page-break-inside: avoid; }}
  th {{ background: #091224; color: #fbbf24; text-align: left; padding: 8px 10px; font-size: 10pt; }}
  td {{ border: 1px solid #cbd5e1; padding: 8px 10px; font-size: 9.8pt; }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  .tip-box {{ background: #ecfeff; border-left: 4px solid #06b6d4; padding: 11px 14px; border-radius: 6px; margin: 12px 0; page-break-inside: avoid; }}
  .warning-box {{ background: #fffbeb; border-left: 4px solid #f59e0b; padding: 11px 14px; border-radius: 6px; margin: 12px 0; page-break-inside: avoid; }}
  .closing-seal {{ margin-top: 26px; background: #091224; color: #fff; padding: 14px 18px; border-radius: 12px; display: flex; justify-content: space-between; align-items: center; border: 1.5px solid #38bdf8; page-break-inside: avoid; }}
  a {{ color: #0284c7; text-decoration: underline; word-break: break-all; }}
</style>
</head>
<body>
  <div class="watermark">{_TECNOCORE_WATERMARK_SVG}</div>
  <div class="hero">
    <div class="hero-top">
      {_TECNOCORE_LOGO_SVG}
      <span class="hero-pill">APUNTES · TEMA {lesson_num:02d}</span>
    </div>
    <h1>Tema {lesson_num}: {esc(lesson_title)}</h1>
    <p>{esc(course_title)}</p>
  </div>
  <div class="tip-box"><strong>💡 Resumen rápido:</strong> {clean_html_and_urls(esc(notes_data.get('resumen_ejecutivo', '')), allow_html_tags=False)}</div>
  {body_html}
  {"<h2>🎯 Ideas clave para recordar</h2><ul>" + puntos_html + "</ul>" if puntos_html else ""}
  {"<h2>📖 Glosario esencial</h2><table><thead><tr><th>Concepto</th><th>Definición</th></tr></thead><tbody>" + glosario_html + "</tbody></table>" if glosario_html else ""}
  <div class="closing-seal">
    {_TECNOCORE_LOGO_SVG}
    <div style="text-align:right;font-size:9pt;color:#cbd5e1;">
      <strong style="color:#fbbf24;">¡Sigue practicando con el boletín de 10 retos!</strong><br/>
      Generado por TecnoCore Academia
    </div>
  </div>
</body>
</html>"""
        return self._html_to_pdf(full_html, pdf_out, course_title, lesson_num)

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
                <span class="diff">{dif} · TecnoCore</span>
              </div>
              <p><strong>Enunciado:</strong> {enun}</p>
              {"<p class='hint'><strong>💡 Pista:</strong> " + pista + "</p>" if pista else ""}
              <div class="sol">
                <p><strong>✅ Solución paso a paso:</strong> {sol}</p>
                <p><strong>🎯 Respuesta final:</strong> {resp}</p>
              </div>
            </div>
            """)

        full_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8" />
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; color: #1e293b; line-height: 1.55; font-size: 10.5pt; position: relative; }}
  .watermark {{
    position: fixed;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%) rotate(-12deg);
    opacity: 0.055;
    z-index: -1;
    pointer-events: none;
  }}
  .hero {{ background: linear-gradient(135deg, #060b19, #064e3b); color: #fff; padding: 20px 24px; border-radius: 14px; margin-bottom: 18px; border: 2px solid #fbbf24; }}
  .hero-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; border-bottom: 1px solid rgba(251,191,36,0.3); padding-bottom: 10px; }}
  .hero-pill {{ background: rgba(251,191,36,0.16); border: 1px solid #fbbf24; color: #fbbf24; padding: 4px 12px; border-radius: 999px; font-size: 8.5pt; font-weight: 700; }}
  .hero h1 {{ margin: 4px 0; font-size: 18pt; }}
  .card {{ border: 1px solid #cbd5e1; border-radius: 10px; padding: 12px 16px; margin-bottom: 12px; page-break-inside: avoid; background: rgba(255,255,255,0.94); }}
  .card-head {{ display: flex; justify-content: space-between; margin-bottom: 6px; }}
  .badge {{ background: #091224; color: #fbbf24; padding: 2px 10px; border-radius: 999px; font-weight: 700; font-size: 9pt; }}
  .diff {{ color: #0284c7; font-weight: 700; font-size: 9pt; }}
  .hint {{ color: #0369a1; font-size: 9.8pt; }}
  .sol {{ background: #f1f5f9; border-left: 3px solid #0284c7; padding: 8px 12px; border-radius: 8px; margin-top: 6px; }}
  .closing-seal {{ margin-top: 22px; background: #091224; color: #fff; padding: 14px 18px; border-radius: 12px; display: flex; justify-content: space-between; align-items: center; border: 1.5px solid #fbbf24; page-break-inside: avoid; }}
</style>
</head>
<body>
  <div class="watermark">{_TECNOCORE_WATERMARK_SVG}</div>
  <div class="hero">
    <div class="hero-top">
      {_TECNOCORE_LOGO_SVG}
      <span class="hero-pill">BOLETÍN 10 RETOS · TEMA {lesson_num:02d}</span>
    </div>
    <h1>Ejercicios Tema {lesson_num}: {esc(lesson_title)}</h1>
    <div style="color:#cbd5e1;">{esc(course_title)}</div>
  </div>
  {"".join(cards_html)}
  <div class="closing-seal">
    {_TECNOCORE_LOGO_SVG}
    <div style="text-align:right;font-size:9pt;color:#cbd5e1;">
      <strong style="color:#fbbf24;">¡Reto superado! Sigue avanzando en el curso.</strong><br/>
      Boletín Oficial · TecnoCore Academia
    </div>
  </div>
</body>
</html>"""
        return self._html_to_pdf(full_html, pdf_out, course_title, lesson_num)


# ==============================================================================
# 7. SUBIDA A YOUTUBE RESILIENTE CON MINIATURA HD Y FALLBACK NO-FATAL
# ==============================================================================

class YouTubeUploader:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._quota_exhausted = False

    def upload_video(
        self,
        *,
        video_path: Path,
        title: str,
        description: str,
        tags: List[str],
        thumbnail_path: Optional[Path] = None,
    ) -> Optional[str]:
        if not self.cfg.has_youtube or self._quota_exhausted:
            return None

        try:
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
                    "privacyStatus": os.getenv("YOUTUBE_PRIVACY_STATUS", "unlisted").strip() or "unlisted",
                    "selfDeclaredMadeForKids": False,
                },
            }

            media = MediaFileUpload(str(video_path), chunksize=4 * 1024 * 1024, resumable=True, mimetype="video/mp4")
            request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

            log.info(f"📤 Subiendo '{video_path.name}' a YouTube...")
            response = None
            last_pct = -1
            while response is None:
                status, response = request.next_chunk()
                if status:
                    pct = int(status.progress() * 100)
                    if pct != last_pct:
                        last_pct = pct
                        log.info(f"   ☁️ Subida YouTube: {pct}%")

            video_id = response.get("id")
            if video_id:
                yt_url = f"https://www.youtube.com/watch?v={video_id}"
                log.info(f"📺 Vídeo publicado en YouTube: {yt_url}")

                if thumbnail_path and thumbnail_path.exists():
                    try:
                        thumb_media = MediaFileUpload(str(thumbnail_path), mimetype="image/png")
                        youtube.thumbnails().set(videoId=video_id, media_body=thumb_media).execute()
                        log.info("🖼️ Miniatura HD personalizada aplicada en YouTube.")
                    except Exception as thumb_exc:
                        log.debug(f"Miniatura personalizada de YouTube omitida (no crítico): {thumb_exc}")

                return yt_url
            return None
        except Exception as yt_exc:
            err_str = redact_secrets(str(yt_exc))
            if "quotaExceeded" in err_str or "uploadLimitExceeded" in err_str:
                self._quota_exhausted = True
                log.warning(
                    "⚠️ Cuota diaria de YouTube alcanzada; se usará el MP4 de Supabase Storage sin detener el curso."
                )
            else:
                log.warning(
                    f"⚠️ Subida a YouTube omitida tras fallo ({err_str[:220]}); se usará el MP4 en Storage."
                )
            return None


# ==============================================================================
# 8. ORQUESTADOR PRINCIPAL DEL CURSO CON REANUDACIÓN INTELIGENTE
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

    def _fetch_existing_lessons_map(self) -> Dict[int, Dict[str, Any]]:
        if self.cfg.dry_run:
            return {}
        try:
            rows = self.db.select("lecciones", {"curso_id": f"eq.{self.cfg.curso_id}"})
            by_num: Dict[int, Dict[str, Any]] = {}
            for r in rows:
                n = r.get("numero") or r.get("orden_leccion") or r.get("orden")
                if n is not None:
                    try:
                        by_num[int(n)] = r
                    except (TypeError, ValueError):
                        pass
            return by_num
        except Exception as exc:
            log.debug(f"No se pudieron consultar lecciones previas para checkpoint: {exc}")
            return {}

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
                {"curso_id": f"eq.{self.cfg.curso_id}", "order": "orden_leccion.asc"},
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

        existing_map = self._fetch_existing_lessons_map()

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
                prev_row = existing_map.get(num, {})

                # Reanudación inteligente: si la lección ya está completa y no se pidió --force, se reutiliza
                already_done = (
                    not self.cfg.force_regenerate
                    and str(prev_row.get("estado", "")).lower() in ("completado", "publicado")
                    and bool(prev_row.get("apuntes_url") or prev_row.get("pdf_url"))
                    and (self.cfg.skip_video or bool(prev_row.get("video_url") or prev_row.get("youtube_url")))
                )
                if already_done:
                    log.info(
                        f"⏭️ [{idx}/{total}] Tema {num} ('{title}') ya estaba completado en Supabase; saltando..."
                    )
                    self.db.report_telemetry(
                        base_pct + 5,
                        f"[{idx}/{total}] Tema {num} ya completado previamente. Continuando...",
                    )
                    continue

                lesson_dir = self.cfg.work_root / f"curso_{self.cfg.curso_id}_lec_{num:02d}"
                lesson_dir.mkdir(parents=True, exist_ok=True)

                self.db.report_telemetry(
                    base_pct + 1,
                    f"[{idx}/{total}] Diseñando guion animado y pizarra Motion 2D de '{title}'...",
                )
                script_data = self.architect.generate_lesson_script(roadmap, lesson)

                self.db.report_telemetry(
                    base_pct + 2,
                    f"[{idx}/{total}] Generando apuntes PDF con logo TecnoCore de '{title}'...",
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
                    f"[{idx}/{total}] Generando boletín de 10 retos PDF con logo TecnoCore de '{title}'...",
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
                youtube_url = None
                thumbnail_url = None

                if not self.cfg.skip_video:
                    self.db.report_telemetry(
                        base_pct + 4,
                        f"[{idx}/{total}] Grabando clase Motion 2D con Profe Byte TecnoCore de '{title}'...",
                    )
                    last_db_ping = [0.0]

                    def _notify_scene(
                        s_idx: int,
                        s_total: int,
                        s_title: str,
                        sec_now: int,
                        sec_tot: int,
                        b_pct=base_pct,
                        l_idx=idx,
                    ) -> None:
                        now_mono = time.monotonic()
                        if sec_now == 1 or sec_now == sec_tot or (now_mono - last_db_ping[0]) >= 8.0:
                            last_db_ping[0] = now_mono
                            self.db.report_telemetry(
                                b_pct + 4,
                                f"[{l_idx}/{total}] Escena {s_idx}/{s_total} ({sec_now}s/{sec_tot}s) · '{s_title[:36]}'...",
                            )

                    video_mp4, chapters_text, thumb_png = self.studio.build_lesson_video(
                        course_title=roadmap.get("titulo") or course_meta["titulo"],
                        lesson_num=num,
                        lesson_title=title,
                        script_data=script_data,
                        work_dir=lesson_dir,
                        on_scene_progress=_notify_scene,
                    )

                    # Subida de respaldo del MP4 y miniatura HD a Supabase Storage
                    try:
                        storage_video_url = self.db.upload_file(
                            self.cfg.bucket_videos,
                            f"curso_{self.cfg.curso_id}/{video_mp4.name}",
                            video_mp4,
                            "video/mp4",
                        )
                        video_url = storage_video_url
                    except Exception as vid_up_exc:
                        log.warning(f"⚠️ Subida de MP4 a Storage omitida: {vid_up_exc}")

                    if thumb_png and thumb_png.exists():
                        try:
                            thumbnail_url = self.db.upload_file(
                                self.cfg.bucket_apuntes,
                                f"curso_{self.cfg.curso_id}/{thumb_png.name}",
                                thumb_png,
                                "image/png",
                            )
                        except Exception as th_up_exc:
                            log.debug(f"Subida de miniatura a Storage omitida: {th_up_exc}")

                    if self.cfg.has_youtube:
                        self.db.report_telemetry(
                            base_pct + 5,
                            f"[{idx}/{total}] Subiendo vídeo HD de '{title}' a YouTube...",
                        )
                        yt_desc = (
                            f"{script_data.get('descripcion_youtube', '')}\n\n"
                            f"Apuntes PDF: {apuntes_url}\n"
                            f"Boletín de ejercicios PDF: {boletin_url}\n\n"
                            f"Capítulos:\n{chapters_text}"
                        )
                        youtube_url = self.yt.upload_video(
                            video_path=video_mp4,
                            title=f"Tema {num}: {title} | {roadmap.get('titulo', 'TecnoCore Academia')}",
                            description=yt_desc,
                            tags=script_data.get("etiquetas_youtube") or ["TecnoCore"],
                            thumbnail_path=thumb_png,
                        )
                        if youtube_url:
                            video_url = youtube_url

                clean_html_notes = clean_html_and_urls(
                    str(notes_data.get("contenido_html") or ""),
                    allow_html_tags=True,
                )
                b_num = int(lesson.get("bloque_numero") or 1)
                o_num = int(lesson.get("orden_leccion") or num)
                leccion_payload: Dict[str, Any] = {
                    "curso_id": self.cfg.curso_id,
                    "numero": num,
                    "orden": num,
                    "bloque_numero": b_num,
                    "bloque_titulo": str(lesson.get("bloque_titulo") or f"Bloque {b_num}"),
                    "orden_leccion": o_num,
                    "tipo": "leccion",
                    "slug": f"{slugify(title, max_len=48)}-{o_num:02d}",
                    "codigo": f"TC-LEC-{self.cfg.curso_id}-{o_num:02d}",
                    "titulo": title,
                    "descripcion": clean_html_and_urls(
                        str(notes_data.get("resumen_ejecutivo") or lesson.get("resumen_corto") or ""),
                        allow_html_tags=False,
                    ),
                    "contenido": clean_html_notes,
                    "contenido_html": clean_html_notes,
                    "apuntes_url": apuntes_url,
                    "apuntes_pdf_url": apuntes_url,
                    "pdf_url": apuntes_url,
                    "boletin_url": boletin_url,
                    "boletin_pdf_url": boletin_url,
                    "ejercicios_json": exercises_data.get("ejercicios") or [],
                    "video_url": video_url,
                    "youtube_url": youtube_url or video_url,
                    "miniatura_url": thumbnail_url,
                    "thumbnail_url": thumbnail_url,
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
        log.info("  TECNOCORE ACADEMIA · GENERADOR DE CURSOS v8.0 (BLINDADO + 2D PRO)")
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
