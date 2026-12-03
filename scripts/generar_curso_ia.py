#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE ACADEMIA · GENERADOR DE CURSOS v13.0 · SERIE ANIMADA 2D INTERACTIVA
  Autor: Carlos José Prieto Delgado (TecnoCore Academia)
  Esquema BD: public.cursos + public.lecciones + public.usuarios + Storage
  Motor visual: Serie Animada 2D Cinemática (1920x1080) + Actor Interactivo + Playwright + FFmpeg
================================================================================
"""

import argparse
import asyncio
import base64
import html
import json
import logging
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ==============================================================================
# 0. GESTIÓN DE DEPENDENCIAS Y CONFIGURACIÓN GLOBAL
# ==============================================================================

BASE_DIR = Path(__file__).resolve().parent
LOGO_PATH = BASE_DIR / "logo.png"
OUTPUT_ROOT = BASE_DIR / "cursos_generados"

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

BUCKET_APUNTES = _clean_env("SUPABASE_BUCKET_APUNTES", "apuntes") or "apuntes"
BUCKET_BOLETINES = _clean_env("SUPABASE_BUCKET_BOLETINES", "boletines") or "boletines"
BUCKET_MINIATURAS = _clean_env("SUPABASE_BUCKET_MINIATURAS", "miniaturas") or "miniaturas"

YOUTUBE_CLIENT_ID = _clean_env("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = _clean_env("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = _clean_env("YOUTUBE_REFRESH_TOKEN")
YOUTUBE_TOKEN_JSON = _clean_env("YOUTUBE_TOKEN_JSON")
YOUTUBE_PRIVACY = _clean_env("YOUTUBE_PRIVACY", "unlisted") or "unlisted"

TTS_VOICE = (
    _clean_env("TTS_VOICE")
    or _clean_env("TECNOCORE_TTS_VOICE")
    or "es-ES-AlvaroNeural"
)

VIDEO_FPS = int(_clean_env("TECNOCORE_FPS", "24") or "24")
VIDEO_WIDTH = 1920
VIDEO_HEIGHT = 1080
MIN_VIDEO_SECONDS = 245.0  # Mínimo 4 minutos y 5 segundos garantizados
MAX_TEMAS_PERMITIDOS = 12

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)-8s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("TecnoCore")


def telemetria(pct: int, mensaje: str) -> None:
    log.info(f"[TELEMETRÍA {pct:3d}%] {mensaje}")


def esc(texto: Any) -> str:
    if texto is None:
        return ""
    return html.escape(str(texto), quote=True)


def slugify(texto: str, max_len: int = 60) -> str:
    norm = unicodedata.normalize("NFKD", str(texto or ""))
    sin_acentos = "".join(ch for ch in norm if not unicodedata.combining(ch))
    limpio = re.sub(r"[^a-zA-Z0-9]+", "-", sin_acentos.lower()).strip("-")
    return (limpio[:max_len].strip("-") or "leccion")


# ==============================================================================
# 1. CARGA DEL LOGO OFICIAL (logo.png)
# ==============================================================================

def cargar_logo_base64() -> str:
    if LOGO_PATH.exists() and LOGO_PATH.stat().st_size > 0:
        raw = LOGO_PATH.read_bytes()
        b64 = base64.b64encode(raw).decode("ascii")
        log.info(f"✅ Logo oficial cargado correctamente desde: {LOGO_PATH}")
        return f"data:image/png;base64,{b64}"

    log.warning(
        f"⚠️ No se encontró '{LOGO_PATH}'. Se usará un emblema vectorial de respaldo "
        "hasta que coloques tu 'logo.png' oficial en la carpeta."
    )
    svg_fallback = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
        '<rect width="120" height="120" rx="28" fill="#141824"/>'
        '<path d="M32 38h56v12H66v36H54V50H32z" fill="#38BDF8"/>'
        '<circle cx="84" cy="78" r="8" fill="#F59E0B"/>'
        "</svg>"
    )
    b64_svg = base64.b64encode(svg_fallback.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64_svg}"


# ==============================================================================
# 2. ROTADOR BLINDADO DE MODELOS GEMINI CON AUTODISCOVERY + REPARADOR JSON
# ==============================================================================

class GeminiRotatorBlindado:
    EXCLUIR_PATRONES = (
        "embedding",
        "imagen",
        "veo",
        "tts",
        "whisper",
        "lyria",
        "audio",
        "robotics",
        "computer-use",
        "deep-research",
        "aqa",
        "bisociative",
    )

    PRIORIDAD_MODELOS = [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-3.5-flash",
        "gemini-3.6-flash",
        "gemini-3.7-flash",
        "gemini-flash-latest",
        "gemini-pro-latest",
        "gemini-3-flash-preview",
        "gemini-3.1-pro-preview",
        "gemini-2.5-flash",
        "gemini-2.5-pro",
        "gemini-2.0-flash",
    ]

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.clients: Dict[str, Any] = {}
        self.sdk_nuevo = False
        self.genai_legacy = None
        self.cooldowns: Dict[str, float] = {}
        self.deshabilitados: set = set()
        self.sin_json_mime: set = set()
        self.candidatos: List[Tuple[str, str]] = []
        self.actual: Optional[Tuple[str, str]] = None

        if not api_key:
            return

        try:
            from google import genai
            from google.genai import types

            self.clients["v1beta"] = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(api_version="v1beta"),
            )
            self.clients["v1"] = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(api_version="v1"),
            )
            self.sdk_nuevo = True
        except ImportError:
            try:
                import google.generativeai as genai_legacy
                genai_legacy.configure(api_key=api_key)
                self.genai_legacy = genai_legacy
            except ImportError:
                pass

        self.candidatos = self._descubrir_candidatos()

    def _es_modelo_texto_valido(self, nombre: str) -> bool:
        low = nombre.lower()
        if "gemini" not in low:
            return False
        return not any(p in low for p in self.EXCLUIR_PATRONES)

    def _puntuar_modelo(self, nombre: str, env_list: List[str]) -> int:
        if nombre in env_list:
            return -100 + env_list.index(nombre)
        for idx, pref in enumerate(self.PRIORIDAD_MODELOS):
            if nombre == pref or nombre.startswith(pref):
                return idx
        if "flash" in nombre:
            return 50
        if "pro" in nombre:
            return 60
        return 90

    def _descubrir_candidatos(self) -> List[Tuple[str, str]]:
        env_models = [
            m.strip()
            for m in _clean_env("GEMINI_MODELS").split(",")
            if m.strip()
        ]
        encontrados: List[Tuple[str, str]] = []

        if self.sdk_nuevo:
            for ver in ("v1beta", "v1"):
                cli = self.clients.get(ver)
                if not cli:
                    continue
                try:
                    modelos_ver: List[str] = []
                    for m in cli.models.list():
                        raw_name = getattr(m, "name", "") or ""
                        clean_name = raw_name.replace("models/", "").strip()
                        if not clean_name or not self._es_modelo_texto_valido(clean_name):
                            continue
                        acciones = getattr(m, "supported_actions", None) or getattr(
                            m, "supported_generation_methods", None
                        )
                        if acciones and not any("generateContent" in str(a) for a in acciones):
                            continue
                        if clean_name not in modelos_ver:
                            modelos_ver.append(clean_name)

                    modelos_ver.sort(key=lambda x: self._puntuar_modelo(x, env_models))
                    for m_name in modelos_ver:
                        encontrados.append((ver, m_name))
                except Exception as e:
                    log.warning(f"⚠️ No se pudo listar modelos en {ver}: {e}")

        if not encontrados:
            base_fallback = list(dict.fromkeys(env_models + self.PRIORIDAD_MODELOS))
            for ver in ("v1beta", "v1"):
                for m_name in base_fallback:
                    encontrados.append((ver, m_name))

        vistos = set()
        unicos: List[Tuple[str, str]] = []
        for par in encontrados:
            if par not in vistos:
                vistos.add(par)
                unicos.append(par)

        preview_str = ", ".join(f"{m}@{v}" for v, m in unicos[:5])
        log.info(f"🔎 Pool Gemini real descubierto ({len(unicos)} rutas): {preview_str}...")
        return unicos

    def _key_par(self, par: Tuple[str, str]) -> str:
        return f"{par[0]}:{par[1]}"

    def _siguiente_par(self) -> Tuple[str, str]:
        ahora = time.time()
        if self.actual:
            k = self._key_par(self.actual)
            if k not in self.deshabilitados and self.cooldowns.get(k, 0) <= ahora:
                return self.actual

        for par in self.candidatos:
            k = self._key_par(par)
            if k in self.deshabilitados:
                continue
            if self.cooldowns.get(k, 0) <= ahora:
                self.actual = par
                log.info(f"✅ Modelo activo enganchado: {par[1]} ({par[0]})")
                return par

        disponibles = [p for p in self.candidatos if self._key_par(p) not in self.deshabilitados]
        if not disponibles:
            raise RuntimeError(
                "Ningún modelo Gemini aceptó la petición en esta cuenta. "
                "Verifica que tu GEMINI_API_KEY tenga la Generative Language API habilitada."
            )
        proximo = min(disponibles, key=lambda p: self.cooldowns.get(self._key_par(p), 0))
        espera = max(1.0, min(60.0, self.cooldowns.get(self._key_par(proximo), ahora) - ahora))
        log.warning(f"⏳ Todos los modelos en cooldown. Esperando {espera:.1f}s para {proximo[1]}...")
        time.sleep(espera)
        self.actual = proximo
        return proximo

    @staticmethod
    def _extraer_json_limpio(texto: str) -> Dict[str, Any]:
        limpio = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip(), flags=re.IGNORECASE)
        inicio = limpio.find("{")
        fin = limpio.rfind("}")
        if inicio != -1 and fin != -1 and fin > inicio:
            limpio = limpio[inicio : fin + 1]
        try:
            return json.loads(limpio)
        except json.JSONDecodeError:
            reparado = re.sub(r",\s*([}\]])", r"\1", limpio)
            reparado = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", reparado)
            reparado = re.sub(r"([\{\[,]\s*)([A-Za-z_][A-Za-z0-9_]*)(\s*:)", r'\1"\2"\3', reparado)
            return json.loads(reparado)

    def generar_json(self, prompt: str, temperatura: float = 0.6, max_reintentos: int = 36) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("Falta GEMINI_API_KEY en el entorno o archivo .env.")

        ultimo_error = None
        fallos_json_seguidos = 0

        for intento in range(1, max_reintentos + 1):
            par = self._siguiente_par()
            ver, modelo = par
            k = self._key_par(par)

            try:
                if self.sdk_nuevo:
                    from google.genai import types
                    cli = self.clients[ver]
                    cfg_kwargs: Dict[str, Any] = {"temperature": temperatura}
                    if k not in self.sin_json_mime:
                        cfg_kwargs["response_mime_type"] = "application/json"

                    resp = cli.models.generate_content(
                        model=modelo,
                        contents=prompt,
                        config=types.GenerateContentConfig(**cfg_kwargs),
                    )
                    texto = resp.text or ""
                elif self.genai_legacy is not None:
                    gen_cfg: Dict[str, Any] = {"temperature": temperatura}
                    if k not in self.sin_json_mime:
                        gen_cfg["response_mime_type"] = "application/json"
                    m_obj = self.genai_legacy.GenerativeModel(modelo, generation_config=gen_cfg)
                    resp = m_obj.generate_content(prompt)
                    texto = resp.text or ""
                else:
                    raise RuntimeError("No está instalado 'google-genai'. Ejecuta: pip install google-genai")

                if not texto.strip():
                    raise ValueError("Respuesta vacía recibida desde Gemini.")

                return self._extraer_json_limpio(texto)

            except json.JSONDecodeError as je:
                ultimo_error = je
                fallos_json_seguidos += 1
                log.warning(
                    f"⚠️ JSON malformado en {modelo} ({ver}) [reintento {fallos_json_seguidos}/2]: {str(je)[:110]}"
                )
                if fallos_json_seguidos >= 2:
                    fallos_json_seguidos = 0
                    self.cooldowns[k] = time.time() + 10
                    self.actual = None
                time.sleep(0.6)

            except Exception as e:
                ultimo_error = e
                fallos_json_seguidos = 0
                msg = str(e)
                if "API_KEY_INVALID" in msg or "API key not valid" in msg:
                    raise RuntimeError("La GEMINI_API_KEY no es válida. Revisa tus Secrets.") from e

                if ("400" in msg or "INVALID_ARGUMENT" in msg) and k not in self.sin_json_mime:
                    log.warning(f"⚠️ {modelo} ({ver}) rechazó JSON MIME; reintentando sin MIME estricto...")
                    self.sin_json_mime.add(k)
                    continue

                if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
                    log.warning(f"⚠️ HTTP 429 en {modelo} ({ver}) -> rotación inmediata (cooldown 90s).")
                    self.cooldowns[k] = time.time() + 90
                    self.actual = None
                elif "503" in msg or "UNAVAILABLE" in msg or "overloaded" in msg.lower():
                    log.warning(f"⚠️ HTTP 503 en {modelo} ({ver}) -> rotación inmediata (cooldown 45s).")
                    self.cooldowns[k] = time.time() + 45
                    self.actual = None
                elif "404" in msg or "NOT_FOUND" in msg:
                    log.warning(f"Modelo {modelo} ({ver}) no disponible (HTTP 404); deshabilitando ruta...")
                    self.deshabilitados.add(k)
                    self.actual = None
                else:
                    log.warning(f"⚠️ Error transitorio en {modelo} ({ver}) [intento {intento}]: {msg[:150]}")
                    self.cooldowns[k] = time.time() + 10
                    self.actual = None
                    time.sleep(1.2)

        raise RuntimeError(f"No se pudo obtener respuesta JSON válida tras {max_reintentos} intentos: {ultimo_error}")


# ==============================================================================
# 3. SUBIDA BLINDADA A YOUTUBE DATA API V3 + URL DE MINIATURA HD
# ==============================================================================

class YouTubeUploaderBlindado:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        token_json: str,
        privacy_status: str = "unlisted",
    ):
        self.privacy_status = (
            privacy_status if privacy_status in {"public", "unlisted", "private"} else "unlisted"
        )
        self.service = None
        self.enabled = False

        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build

            creds_validas = None
            errores_auth: List[str] = []

            if token_json:
                try:
                    info = json.loads(token_json)
                    c_json = Credentials.from_authorized_user_info(info)
                    if not c_json.valid or c_json.expired or not c_json.token:
                        c_json.refresh(Request())
                    creds_validas = c_json
                except Exception as e:
                    errores_auth.append(f"TOKEN_JSON: {e}")

            if creds_validas is None and refresh_token:
                cid, csec = self._resolver_client_id_secret(client_id, client_secret)
                if cid and csec:
                    try:
                        c_ref = Credentials(
                            token=None,
                            refresh_token=refresh_token,
                            token_uri="https://oauth2.googleapis.com/token",
                            client_id=cid,
                            client_secret=csec,
                        )
                        c_ref.refresh(Request())
                        creds_validas = c_ref
                    except Exception as e:
                        errores_auth.append(f"REFRESH_TOKEN: {e}")
                else:
                    errores_auth.append("Faltan client_id o client_secret válidos.")

            if creds_validas is None:
                detalle = " | ".join(errores_auth) if errores_auth else "Credenciales vacías"
                log.warning(f"⚠️ YouTube no disponible ({detalle}). Se continuará sin subir a YouTube.")
                return

            self.service = build("youtube", "v3", credentials=creds_validas, cache_discovery=False)
            self.enabled = True
            log.info(f"📺 YouTube Data API v3 conectada correctamente (privacidad: {self.privacy_status}).")

        except Exception as e:
            log.warning(f"⚠️ No se pudo inicializar el cliente de YouTube ({e}). Se continuará sin subir a YouTube.")
            self.enabled = False

    @staticmethod
    def _resolver_client_id_secret(raw_id: str, raw_secret: str) -> Tuple[str, str]:
        cid = raw_id.strip()
        csec = raw_secret.strip()
        for blob in (csec, cid):
            if blob.startswith("{"):
                try:
                    data = json.loads(blob)
                    bloque = data.get("installed") or data.get("web") or data
                    cid = bloque.get("client_id", cid).strip()
                    csec = bloque.get("client_secret", csec).strip()
                except Exception:
                    pass
        return cid, csec

    def subir_video(
        self,
        ruta_mp4: Path,
        titulo: str,
        descripcion: str,
        tags: List[str],
        ruta_miniatura: Optional[Path] = None,
    ) -> Tuple[str, str]:
        if not self.enabled or not self.service or not ruta_mp4.exists():
            return str(ruta_mp4), str(ruta_miniatura or "")

        from googleapiclient.http import MediaFileUpload

        titulo_yt = titulo.strip()[:98]
        tags_limpios = [t.strip()[:45] for t in tags if t and t.strip()][:15]

        body = {
            "snippet": {
                "title": titulo_yt,
                "description": descripcion[:4900],
                "tags": tags_limpios,
                "categoryId": "27",
                "defaultLanguage": "es",
                "defaultAudioLanguage": "es",
            },
            "status": {
                "privacyStatus": self.privacy_status,
                "selfDeclaredMadeForKids": False,
            },
        }

        for intento in range(1, 4):
            try:
                log.info(f"   📺 Subiendo '{ruta_mp4.name}' a YouTube (intento {intento}/3)...")
                media = MediaFileUpload(
                    str(ruta_mp4),
                    mimetype="video/mp4",
                    chunksize=8 * 1024 * 1024,
                    resumable=True,
                )
                request = self.service.videos().insert(
                    part="snippet,status",
                    body=body,
                    media_body=media,
                )

                response = None
                ultimo_pct = -1
                while response is None:
                    status, response = request.next_chunk()
                    if status:
                        pct = int(status.progress() * 100)
                        if pct >= ultimo_pct + 20:
                            log.info(f"      ⬆️ Progreso subida YouTube: {pct}%")
                            ultimo_pct = pct

                video_id = response.get("id")
                if not video_id:
                    raise RuntimeError(f"YouTube no devolvió video ID: {response}")

                url_yt = f"https://www.youtube.com/watch?v={video_id}"
                url_thumb_yt = f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg"
                log.info(f"   ✅ Vídeo publicado en YouTube: {url_yt}")

                if ruta_miniatura and ruta_miniatura.exists():
                    try:
                        thumb_media = MediaFileUpload(str(ruta_miniatura), mimetype="image/png")
                        self.service.thumbnails().set(
                            videoId=video_id,
                            media_body=thumb_media,
                        ).execute()
                        log.info("   🖼️ Miniatura oficial aplicada en YouTube.")
                    except Exception as e_thumb:
                        log.warning(
                            f"   ⚠️ Vídeo subido, pero YouTube no permitió miniatura custom: {e_thumb}"
                        )

                return url_yt, url_thumb_yt

            except Exception as e:
                log.warning(f"   ⚠️ Error subiendo a YouTube en intento {intento}/3: {e}")
                time.sleep(3 * intento)

        log.warning("   ⚠️ No se pudo completar la subida a YouTube; se guarda ruta local de respaldo.")
        return str(ruta_mp4), str(ruta_miniatura or "")


# ==============================================================================
# 4. CONEXIÓN A SUPABASE ADAPTADA AL ESQUEMA REAL (public.cursos / public.lecciones)
# ==============================================================================

class SupabaseTecnoCore:
    def __init__(self, url: str, key: str):
        self.url = url.rstrip("/")
        self.key = key
        self.enabled = bool(url and key)
        self.client = None

        if self.enabled:
            try:
                from supabase import create_client
                self.client = create_client(url, key)
            except ImportError:
                log.warning("⚠️ Librería 'supabase' no instalada. Se trabajará en modo local.")
                self.enabled = False

    def obtener_profesor_id(self) -> Optional[int]:
        if not self.enabled or not self.client:
            return None
        try:
            res = (
                self.client.table("usuarios")
                .select("id, nombre_completo, rol")
                .in_("rol", ["profesor", "admin"])
                .eq("estado", "aprobado")
                .order("id", desc=False)
                .limit(1)
                .execute()
            )
            if res.data:
                prof = res.data[0]
                log.info(
                    f"👨‍🏫 Docente asignado desde public.usuarios: {prof['nombre_completo']} "
                    f"(ID: {prof['id']} · Rol: {prof['rol']})"
                )
                return prof["id"]
        except Exception as e:
            log.warning(f"⚠️ No se pudo consultar public.usuarios: {e}")
        return None

    def obtener_curso(self, curso_id: int) -> Dict[str, Any]:
        if not self.enabled or not self.client:
            return {
                "id": curso_id,
                "codigo_curso": f"TC-{curso_id:03d}",
                "titulo": "Informática Básica desde Cero: Domina tu Ordenador",
                "descripcion_corta": "Curso práctico y visual para entender cómo funciona un ordenador por dentro y por fuera.",
                "nivel": "desde_cero",
                "total_temas": 6,
                "total_bloques": 2,
            }
        res = self.client.table("cursos").select("*").eq("id", curso_id).limit(1).execute()
        if not res.data:
            raise ValueError(f"No existe ningún curso con id={curso_id} en public.cursos.")
        return res.data[0]

    def actualizar_curso_metadata(
        self,
        curso_id: int,
        profesor_id: Optional[int],
        total_temas: Optional[int] = None,
        total_bloques: Optional[int] = None,
        portada_url: Optional[str] = None,
    ) -> None:
        if not self.enabled or not self.client:
            return
        cambios: Dict[str, Any] = {}
        if profesor_id is not None:
            cambios["profesor_id"] = profesor_id
        if total_temas is not None and total_temas >= 0:
            cambios["total_temas"] = total_temas
        if total_bloques is not None and total_bloques >= 1:
            cambios["total_bloques"] = total_bloques
        if portada_url:
            cambios["imagen_portada_url"] = portada_url
        if not cambios:
            return
        try:
            self.client.table("cursos").update(cambios).eq("id", curso_id).execute()
        except Exception as e:
            log.warning(f"⚠️ No se pudo actualizar public.cursos: {e}")

    def subir_documento_storage(
        self,
        ruta_local: Path,
        bucket: str,
        ruta_remota: str,
        content_type: str,
    ) -> str:
        if not self.enabled or not self.client or not ruta_local.exists():
            return str(ruta_local)

        try:
            datos = ruta_local.read_bytes()
            self.client.storage.from_(bucket).upload(
                path=ruta_remota,
                file=datos,
                file_options={
                    "content-type": content_type,
                    "upsert": "true",
                },
            )
            url_pub = self.client.storage.from_(bucket).get_public_url(ruta_remota)
            log.info(f"   ☁️ Subido a Supabase Storage [{bucket}/{ruta_remota}]")
            return url_pub
        except Exception as e:
            log.warning(f"   ⚠️ No se pudo subir '{ruta_remota}' al bucket '{bucket}': {e}")
            return str(ruta_local)

    def guardar_miniatura_inteligente(
        self,
        ruta_miniatura: Path,
        prefix_storage: str,
        url_thumb_yt: str,
    ) -> str:
        if self.enabled and self.client and ruta_miniatura.exists():
            for b_img in dict.fromkeys([BUCKET_MINIATURAS, "portadas", "imagenes"]):
                try:
                    datos = ruta_miniatura.read_bytes()
                    self.client.storage.from_(b_img).upload(
                        path=f"{prefix_storage}_miniatura.png",
                        file=datos,
                        file_options={"content-type": "image/png", "upsert": "true"},
                    )
                    return self.client.storage.from_(b_img).get_public_url(f"{prefix_storage}_miniatura.png")
                except Exception:
                    continue
        if url_thumb_yt and url_thumb_yt.startswith("http"):
            return url_thumb_yt
        return str(ruta_miniatura)

    def guardar_leccion_bd(
        self,
        curso_id: int,
        numero_tema: int,
        titulo: str,
        resumen: str,
        teoria_texto: str,
        duracion_minutos: int,
        rutas: Dict[str, str],
        instrucciones_retos: str,
    ) -> None:
        if not self.enabled or not self.client:
            return

        bloque_num = ((numero_tema - 1) // 4) + 1
        slug_leccion = f"tema-{numero_tema}-{slugify(titulo, 45)}"
        payload: Dict[str, Any] = {
            "curso_id": curso_id,
            "bloque_numero": bloque_num,
            "bloque_titulo": f"Bloque {bloque_num}",
            "orden_leccion": numero_tema,
            "tipo_item": "leccion",
            "codigo_tema": f"T{numero_tema:02d}",
            "titulo": titulo[:240],
            "slug": slug_leccion,
            "resumen_corto": resumen[:240] if resumen else titulo[:240],
            "contenido_teoria": teoria_texto,
            "video_url": rutas.get("video", ""),
            "duracion_minutos": max(1, int(round(duracion_minutos))),
            "pdf_apuntes_url": rutas.get("apuntes_pdf", ""),
            "tiene_actividad": True,
            "titulo_actividad": f"Boletín de 10 Retos · Tema {numero_tema}",
            "instrucciones_actividad": instrucciones_retos,
            "pdf_boletin_url": rutas.get("boletin_pdf", ""),
            "mostrar_solucionario": True,
            "recursos_extra": [
                {
                    "tipo": "miniatura",
                    "titulo": f"Portada visual Tema {numero_tema}",
                    "url": rutas.get("miniatura", ""),
                }
            ],
            "estado": "publicado",
        }

        try:
            existente = (
                self.client.table("lecciones")
                .select("id")
                .eq("curso_id", curso_id)
                .eq("orden_leccion", numero_tema)
                .limit(1)
                .execute()
            )
            if existente.data:
                leccion_id = existente.data[0]["id"]
                self.client.table("lecciones").update(payload).eq("id", leccion_id).execute()
            else:
                self.client.table("lecciones").insert(payload).execute()
            log.info(f"   🗄️ Lección {numero_tema} sincronizada en public.lecciones (Bloque {bloque_num}).")
        except Exception as e:
            log.warning(f"   ⚠️ Aviso al guardar lección {numero_tema} en public.lecciones: {e}")


# ==============================================================================
# 5. SVG DE PROFE CARLOS Y ELEMENTOS CARACTERÍSTICOS POR APARTADO
# ==============================================================================

def svg_carlos_estatico(
    logo_data_uri: str,
    pose: str = "senalando_derecha",
    expresion: str = "sonrisa",
    uid: str = "c1",
) -> str:
    if pose == "senalando_izquierda":
        brazo_izq = "rotate(58 78 134)"
        antebrazo_izq = "rotate(22 52 162)"
        brazo_der = "rotate(-14 142 134)"
        antebrazo_der = "rotate(-18 158 168)"
        pupila_dx = -3
    elif pose == "celebrando":
        brazo_izq = "rotate(128 78 134)"
        antebrazo_izq = "rotate(-18 52 162)"
        brazo_der = "rotate(-128 142 134)"
        antebrazo_der = "rotate(18 168 162)"
        pupila_dx = 0
    elif pose == "pensando":
        brazo_izq = "rotate(16 78 134)"
        antebrazo_izq = "rotate(-10 62 168)"
        brazo_der = "rotate(-105 142 134)"
        antebrazo_der = "rotate(-55 168 162)"
        pupila_dx = 2
    else:
        brazo_izq = "rotate(14 78 134)"
        antebrazo_izq = "rotate(16 62 168)"
        brazo_der = "rotate(-62 142 134)"
        antebrazo_der = "rotate(-20 168 162)"
        pupila_dx = 3

    if expresion == "sorpresa":
        boca = '<ellipse cx="110" cy="96" rx="6" ry="7.5" fill="#7F1D1D"/>'
        cejas = (
            '<path d="M91 66 Q98 61 104 65" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
            '<path d="M116 65 Q122 61 129 66" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
        )
    elif expresion == "entusiasta":
        boca = (
            '<path d="M99 91 Q110 105 121 91 Z" fill="#7F1D1D"/>'
            '<path d="M102 92 Q110 95 118 92" stroke="#FFFFFF" stroke-width="2.2" fill="none" stroke-linecap="round"/>'
        )
        cejas = (
            '<path d="M91 67 Q98 63 104 67" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
            '<path d="M116 67 Q122 63 129 67" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
        )
    else:
        boca = '<path d="M101 92 Q110 100 119 92" stroke="#7F1D1D" stroke-width="3.2" fill="none" stroke-linecap="round"/>'
        cejas = (
            '<path d="M91 69 Q98 66 104 69" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
            '<path d="M116 69 Q122 66 129 69" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
        )

    return f"""
    <svg viewBox="0 0 220 290" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <clipPath id="clip-logo-pecho-{uid}">
          <rect x="97" y="143" width="26" height="26" rx="6"/>
        </clipPath>
      </defs>
      <ellipse cx="110" cy="276" rx="48" ry="8" fill="rgba(20,24,36,0.12)"/>

      <g>
        <rect x="88" y="198" width="17" height="58" rx="8.5" fill="#1E293B"/>
        <rect x="115" y="198" width="17" height="58" rx="8.5" fill="#1E293B"/>
        <path d="M82 254 h25 a7 7 0 0 1 7 7 v7 H77 a5 5 0 0 1 -5 -5 a9 9 0 0 1 10 -9 z" fill="#FFFFFF" stroke="#141824" stroke-width="2.5"/>
        <path d="M113 254 h25 a9 9 0 0 1 10 9 a5 5 0 0 1 -5 5 h-37 v-7 a7 7 0 0 1 7 -7 z" fill="#FFFFFF" stroke="#141824" stroke-width="2.5"/>
        <line x1="77" y1="264" x2="112" y2="264" stroke="#2563EB" stroke-width="2.5"/>
        <line x1="114" y1="264" x2="147" y2="264" stroke="#2563EB" stroke-width="2.5"/>
      </g>

      <g transform="{brazo_izq}">
        <rect x="65" y="128" width="18" height="40" rx="9" fill="#141824"/>
        <g transform="{antebrazo_izq}">
          <rect x="67" y="160" width="14" height="34" rx="7" fill="#F4C29F"/>
          <circle cx="74" cy="196" r="8" fill="#F4C29F"/>
        </g>
      </g>

      <path d="M76 126 C76 118, 144 118, 144 126 L140 204 C140 209, 80 209, 80 204 Z" fill="#141824"/>
      <path d="M98 120 Q110 131 122 120" stroke="#334155" stroke-width="2.5" fill="none"/>

      <rect x="95" y="141" width="30" height="30" rx="7" fill="#FFFFFF" fill-opacity="0.96"/>
      <image href="{logo_data_uri}" x="97" y="143" width="26" height="26" preserveAspectRatio="xMidYMid meet" clip-path="url(#clip-logo-pecho-{uid})"/>

      <g transform="{brazo_der}">
        <rect x="137" y="128" width="18" height="40" rx="9" fill="#141824"/>
        <g transform="{antebrazo_der}">
          <rect x="139" y="160" width="14" height="34" rx="7" fill="#F4C29F"/>
          <circle cx="146" cy="195" r="7.5" fill="#F4C29F"/>
          <rect x="143" y="197" width="6" height="14" rx="3" fill="#F4C29F"/>
        </g>
      </g>

      <rect x="102" y="104" width="16" height="18" rx="7" fill="#E5AE86"/>
      <circle cx="81" cy="82" r="7" fill="#E5AE86"/>
      <circle cx="139" cy="82" r="7" fill="#E5AE86"/>
      <rect x="83" y="46" width="54" height="62" rx="26" fill="#F4C29F"/>
      <ellipse cx="92" cy="86" rx="5" ry="3" fill="#FB7185" fill-opacity="0.35"/>
      <ellipse cx="128" cy="86" rx="5" ry="3" fill="#FB7185" fill-opacity="0.35"/>

      <path d="M81 70 C79 42, 102 32, 124 38 C139 42, 143 56, 139 70 C137 56, 128 50, 114 51 C99 52, 87 57, 81 70 Z" fill="#1E1B18"/>
      <path d="M96 39 C106 29, 126 31, 133 43 C121 40, 107 41, 96 39 Z" fill="#292524"/>

      {cejas}
      <g transform="translate({pupila_dx}, 0)">
        <rect x="94" y="73" width="7" height="10" rx="3.5" fill="#141824"/>
        <circle cx="96" cy="75.5" r="1.6" fill="#FFFFFF"/>
        <rect x="119" y="73" width="7" height="10" rx="3.5" fill="#141824"/>
        <circle cx="121" cy="75.5" r="1.6" fill="#FFFFFF"/>
      </g>
      {boca}
    </svg>
    """


def _svg_elemento_apartado(titulo_sec: str, logo_uri: str) -> str:
    t = str(titulo_sec or "").lower()
    if any(k in t for k in ("sql", "dato", "tabla", "bd", "base", "relaci", "join", "clave")):
        return """
        <svg viewBox="0 0 150 130" width="150" height="130" xmlns="http://www.w3.org/2000/svg">
          <ellipse cx="75" cy="28" rx="46" ry="14" fill="#38BDF8" stroke="#141824" stroke-width="3"/>
          <path d="M29 28 v28 c0 8 20.6 14 46 14 s46 -6 46 -14 V28" fill="#0284C7" stroke="#141824" stroke-width="3"/>
          <path d="M29 56 v32 c0 8 20.6 14 46 14 s46 -6 46 -14 V56" fill="#0369A1" stroke="#141824" stroke-width="3"/>
        </svg>"""
    if any(k in t for k in ("red", "servidor", "dns", "dhcp", "ip", "nube", "docker", "linux", "sistema")):
        return """
        <svg viewBox="0 0 150 130" width="150" height="130" xmlns="http://www.w3.org/2000/svg">
          <rect x="30" y="14" width="90" height="102" rx="12" fill="#141824" stroke="#334155" stroke-width="3"/>
          <rect x="40" y="24" width="70" height="22" rx="5" fill="#1E293B"/>
          <circle cx="51" cy="35" r="4" fill="#10B981"/><circle cx="63" cy="35" r="4" fill="#38BDF8"/>
          <rect x="40" y="54" width="70" height="22" rx="5" fill="#1E293B"/>
          <circle cx="51" cy="65" r="4" fill="#10B981"/><circle cx="63" cy="65" r="4" fill="#FBBF24"/>
          <rect x="40" y="84" width="70" height="22" rx="5" fill="#1E293B"/>
          <circle cx="51" cy="95" r="4" fill="#38BDF8"/><circle cx="63" cy="95" r="4" fill="#10B981"/>
        </svg>"""
    if any(k in t for k in ("segur", "ciber", "permiso", "cifr", "acceso", "cortafuegos")):
        return """
        <svg viewBox="0 0 150 130" width="150" height="130" xmlns="http://www.w3.org/2000/svg">
          <path d="M75 14 L118 33 V70 C118 99 99 116 75 124 C51 116 32 99 32 70 V33 Z" fill="#10B981" stroke="#141824" stroke-width="3.5"/>
          <path d="M56 67 L70 81 L96 53" stroke="#FFFFFF" stroke-width="6.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>"""
    if any(k in t for k in ("código", "codigo", "script", "bash", "python", "php", "program", "reto")):
        return """
        <svg viewBox="0 0 150 130" width="150" height="130" xmlns="http://www.w3.org/2000/svg">
          <rect x="18" y="18" width="114" height="94" rx="14" fill="#141824" stroke="#2563EB" stroke-width="3"/>
          <circle cx="34" cy="32" r="4.5" fill="#EF4444"/><circle cx="48" cy="32" r="4.5" fill="#F59E0B"/><circle cx="62" cy="32" r="4.5" fill="#10B981"/>
          <text x="32" y="64" fill="#38BDF8" font-size="20" font-weight="800" font-family="monospace">&gt;_</text>
          <rect x="64" y="54" width="52" height="8" rx="4" fill="#94A3B8"/>
          <rect x="32" y="76" width="76" height="8" rx="4" fill="#10B981"/>
        </svg>"""
    return f"""
    <svg viewBox="0 0 150 130" width="150" height="130" xmlns="http://www.w3.org/2000/svg">
      <rect x="24" y="16" width="102" height="98" rx="22" fill="#EFF6FF" stroke="#2563EB" stroke-width="3.5"/>
      <image href="{logo_uri}" x="43" y="33" width="64" height="64" preserveAspectRatio="xMidYMid meet"/>
    </svg>"""


# ==============================================================================
# 6. DETECCIÓN DE CANTIDAD REAL DE TEMAS (HASTA 12) Y GUIONISTA SERIE 2D v13.0
# ==============================================================================

ARQUETIPOS_2D_VALIDOS = (
    "hero_despiece",
    "diagrama_flujo",
    "consola_rib",
    "radar_incidencia",
    "auditoria_checklist",
    "cierre_epico",
)

PROPS_ACTOR_VALIDOS = (
    "none",
    "bloque_extraido",
    "capsula_dato",
    "parche_verde",
    "trofeo_xp",
)


def resolver_cantidad_temas(curso: Dict[str, Any], override_temas: Optional[int] = None) -> int:
    if override_temas is not None and override_temas > 0:
        return min(MAX_TEMAS_PERMITIDOS, max(1, int(override_temas)))

    for k in ("total_temas", "num_temas", "numero_temas", "cantidad_temas", "temas_count"):
        val = curso.get(k)
        if isinstance(val, int) and val > 0:
            return min(MAX_TEMAS_PERMITIDOS, val)
        if isinstance(val, str) and val.strip().isdigit() and int(val.strip()) > 0:
            return min(MAX_TEMAS_PERMITIDOS, int(val.strip()))

    return 4


def planificar_temario_curso(
    rotator: GeminiRotatorBlindado,
    curso: Dict[str, Any],
    num_temas: int,
) -> List[Dict[str, Any]]:
    num_temas = min(MAX_TEMAS_PERMITIDOS, max(1, num_temas))
    log.info(f"📚 Planificando temario completo de EXACTAMENTE {num_temas} temas (máx permitido: {MAX_TEMAS_PERMITIDOS})...")

    desc_curso = curso.get("descripcion_larga") or curso.get("descripcion_corta") or ""
    prompt = f"""
Eres Profe Carlos, director pedagógico y creador de la serie animada 2D de TecnoCore Academia.
Diseña una hoja de ruta de EXACTAMENTE {num_temas} temas progresivos, visuales, prácticos y claros para el curso:
- Título: {curso.get('titulo')}
- Subtítulo: {curso.get('subtitulo', '')}
- Categoría: {curso.get('categoria', 'Tecnología')}
- Nivel: {curso.get('nivel', 'desde_cero')}
- Descripción: {desc_curso}

REGLA CRÍTICA: La lista "temas" DEBE contener EXACTAMENTE {num_temas} objetos numerados del 1 al {num_temas}, ni uno menos.
Para cada tema define un "concepto_objeto" descriptivo y 4 "apartados_clave" concretos que luego se convertirán en escenas 2D interactivas.

Devuelve EXCLUSIVAMENTE un JSON válido con comillas dobles estándar:
{{
  "temas": [
    {{
      "numero": 1,
      "titulo": "Título llamativo y claro del tema",
      "subtitulo": "Frase gancho corta de 6-10 palabras",
      "resumen": "Resumen de 2 frases de lo que aprenderá el alumno",
      "concepto_objeto": "arquitectura_modular_2d",
      "apartados_clave": ["Apartado 1", "Apartado 2", "Apartado 3", "Apartado 4"]
    }}
  ]
}}
"""
    data = rotator.generar_json(prompt, temperatura=0.55)
    temas = list(data.get("temas", []))

    intentos_completar = 0
    while len(temas) < num_temas and intentos_completar < 3:
        intentos_completar += 1
        faltan = num_temas - len(temas)
        inicio_n = len(temas) + 1
        titulos_previos = [t.get("titulo", "") for t in temas]
        prompt_extra = f"""
Continúa la hoja de ruta del curso "{curso.get('titulo')}".
Ya tenemos los temas 1 a {len(temas)}: {json.dumps(titulos_previos, ensure_ascii=False)}.
Genera EXACTAMENTE los {faltan} temas siguientes numerados del {inicio_n} al {num_temas}.

Devuelve EXCLUSIVAMENTE un JSON válido:
{{
  "temas": [
    {{
      "numero": {inicio_n},
      "titulo": "Título del tema {inicio_n}",
      "subtitulo": "Frase gancho corta",
      "resumen": "Resumen de 2 frases",
      "concepto_objeto": "motor_procesador",
      "apartados_clave": ["Apartado 1", "Apartado 2", "Apartado 3", "Apartado 4"]
    }}
  ]
}}
"""
        try:
            extra_data = rotator.generar_json(prompt_extra, temperatura=0.6)
            nuevos = extra_data.get("temas", [])
            if not nuevos:
                break
            temas.extend(nuevos)
        except Exception as e:
            log.warning(f"⚠️ No se pudieron completar temas extra vía IA ({e}); rellenando progresión...")
            break

    objetos_pool = [
        "arquitectura_sistema_2d",
        "flujo_paquetes_2d",
        "consola_interactiva_2d",
        "radar_diagnostico_2d",
        "auditoria_produccion_2d",
        "emblema_maestria_2d",
    ]
    while len(temas) < num_temas:
        n = len(temas) + 1
        temas.append({
            "numero": n,
            "titulo": f"Módulo {n}: Profundización Práctica en {curso.get('titulo', 'Tecnología')[:32]}",
            "subtitulo": "Aplicación real, arquitectura y casos avanzados paso a paso",
            "resumen": f"En este tema {n} dominaremos técnicas prácticas, arquitectura real y resolución de problemas avanzados.",
            "concepto_objeto": objetos_pool[(n - 1) % len(objetos_pool)],
            "apartados_clave": [
                "Arquitectura y fundamentos",
                "Flujo interno paso a paso",
                "Consola y configuración real",
                "Diagnóstico y auditoría final",
            ],
        })

    temas = temas[:num_temas]
    for i, t in enumerate(temas, start=1):
        t["numero"] = i
        t.setdefault("concepto_objeto", objetos_pool[(i - 1) % len(objetos_pool)])

    return temas


def _default_choreography_for_archetype(
    arquetipo: str,
    prop_titulo: str = "PIEZA CLAVE",
    prop_subtitulo: str = "TecnoCore 2D",
) -> List[Dict[str, Any]]:
    if arquetipo == "hero_despiece":
        return [
            {"t": 0.00, "x": 84, "y": 0, "jump": 0, "facing": -1, "mode": "walk", "armAngle": 0, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "🏃 CORRIENDO AL BLOQUE...", "evento_escena": "ninguno"},
            {"t": 0.24, "x": 24, "y": 0, "jump": 0, "facing": -1, "mode": "point", "armAngle": -32, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👆 ¡ESTE BLOQUE CLAVE!", "evento_escena": "ninguno"},
            {"t": 0.36, "x": 20, "y": 44, "jump": 58, "facing": -1, "mode": "carry", "armAngle": -18, "prop": "bloque_extraido", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "✊ ¡BLOQUE COGIDO!", "evento_escena": "robar_bloque_0"},
            {"t": 0.58, "x": 56, "y": 0, "jump": 20, "facing": 1, "mode": "carry", "armAngle": -10, "prop": "bloque_extraido", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "🧊 EXPLICANDO PIEZA", "evento_escena": "robar_bloque_0"},
            {"t": 1.00, "x": 64, "y": 0, "jump": 0, "facing": -1, "mode": "carry", "armAngle": -14, "prop": "bloque_extraido", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "🧊 DESGLOSE EN VIVO", "evento_escena": "robar_bloque_0"},
        ]
    if arquetipo == "diagrama_flujo":
        return [
            {"t": 0.00, "x": 20, "y": 0, "jump": 0, "facing": 1, "mode": "walk", "armAngle": 0, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "🏃 ENTRANDO AL DIAGRAMA...", "evento_escena": "ninguno"},
            {"t": 0.26, "x": 48, "y": 95, "jump": 68, "facing": 1, "mode": "carry", "armAngle": -28, "prop": "capsula_dato", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "⚡ ¡DATO ATRAPADO!", "evento_escena": "ninguno"},
            {"t": 0.52, "x": 42, "y": 0, "jump": 0, "facing": 1, "mode": "carry", "armAngle": -12, "prop": "capsula_dato", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "📦 ANALIZANDO ESTRUCTURA", "evento_escena": "ninguno"},
            {"t": 0.72, "x": 64, "y": 24, "jump": 32, "facing": 1, "mode": "point", "armAngle": -38, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👉 SEÑALANDO NODO DESTINO", "evento_escena": "ninguno"},
            {"t": 1.00, "x": 66, "y": 24, "jump": 0, "facing": 1, "mode": "point", "armAngle": -35, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👉 FLUJO VERIFICADO", "evento_escena": "ninguno"},
        ]
    if arquetipo == "consola_rib":
        return [
            {"t": 0.00, "x": 78, "y": 0, "jump": 0, "facing": -1, "mode": "walk", "armAngle": 0, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "🏃 A LA TERMINAL EN VIVO...", "evento_escena": "ninguno"},
            {"t": 0.22, "x": 55, "y": 38, "jump": 36, "facing": -1, "mode": "point", "armAngle": -25, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👆 EJECUTANDO COMANDOS", "evento_escena": "ninguno"},
            {"t": 0.48, "x": 55, "y": 14, "jump": 16, "facing": -1, "mode": "point", "armAngle": -12, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👆 APLICANDO PARÁMETROS", "evento_escena": "ninguno"},
            {"t": 0.70, "x": 61, "y": 46, "jump": 38, "facing": 1, "mode": "point", "armAngle": -32, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👉 ¡MIRA EL REGISTRO 1!", "evento_escena": "ninguno"},
            {"t": 1.00, "x": 61, "y": 14, "jump": 0, "facing": 1, "mode": "point", "armAngle": -15, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👉 ¡ESTADO ACTIVO!", "evento_escena": "ninguno"},
        ]
    if arquetipo == "radar_incidencia":
        return [
            {"t": 0.00, "x": 14, "y": 0, "jump": 0, "facing": 1, "mode": "walk", "armAngle": 0, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "🔍 BUSCANDO EL FALLO...", "evento_escena": "ninguno"},
            {"t": 0.24, "x": 25, "y": 36, "jump": 32, "facing": 1, "mode": "point", "armAngle": -26, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👉 ¡AQUÍ ESTÁ EL CORTE!", "evento_escena": "ninguno"},
            {"t": 0.48, "x": 50, "y": 115, "jump": 75, "facing": 1, "mode": "carry", "armAngle": -35, "prop": "parche_verde", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "🦘 ¡SALTO AL PARCHE!", "evento_escena": "ninguno"},
            {"t": 0.74, "x": 76, "y": 36, "jump": 0, "facing": 1, "mode": "carry", "armAngle": -16, "prop": "parche_verde", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "✅ APLICANDO SOLUCIÓN", "evento_escena": "ninguno"},
            {"t": 1.00, "x": 82, "y": 20, "jump": 24, "facing": -1, "mode": "point", "armAngle": -24, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👉 ¡SISTEMA RECUPERADO!", "evento_escena": "ninguno"},
        ]
    if arquetipo == "auditoria_checklist":
        return [
            {"t": 0.00, "x": 46, "y": 86, "jump": 45, "facing": 1, "mode": "point", "armAngle": -18, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👆 CHECK 1: VERIFICADO", "evento_escena": "activar_check_0"},
            {"t": 0.34, "x": 46, "y": 44, "jump": 18, "facing": 1, "mode": "point", "armAngle": -16, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👆 CHECK 2: VERIFICADO", "evento_escena": "activar_check_1"},
            {"t": 0.66, "x": 46, "y": 4, "jump": 18, "facing": 1, "mode": "point", "armAngle": -14, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👆 CHECK 3: GUARDADO", "evento_escena": "activar_check_2"},
            {"t": 1.00, "x": 82, "y": 26, "jump": 42, "facing": -1, "mode": "point", "armAngle": -34, "prop": "none", "prop_titulo": prop_titulo, "prop_subtitulo": prop_subtitulo, "tag": "👉 ¡100% COMPLETADO!", "evento_escena": "activar_check_2"},
        ]
    return [
        {"t": 0.00, "x": 92, "y": 0, "jump": 0, "facing": -1, "mode": "walk", "armAngle": 0, "prop": "none", "prop_titulo": "+500 XP", "prop_subtitulo": "TecnoCore", "tag": "🏃 ¡ALLÁ VAMOS!", "evento_escena": "ninguno"},
        {"t": 0.32, "x": 76, "y": 65, "jump": 70, "facing": -1, "mode": "carry", "armAngle": -28, "prop": "trofeo_xp", "prop_titulo": "+500 XP", "prop_subtitulo": "Logro", "tag": "🏆 ¡LOGRO DESBLOQUEADO!", "evento_escena": "ninguno"},
        {"t": 0.65, "x": 76, "y": 0, "jump": 28, "facing": -1, "mode": "carry", "armAngle": -18, "prop": "trofeo_xp", "prop_titulo": "+500 XP", "prop_subtitulo": "Logro", "tag": "🎉 ¡ENHORABUENA!", "evento_escena": "ninguno"},
        {"t": 1.00, "x": 76, "y": 0, "jump": 0, "facing": -1, "mode": "celebrate", "armAngle": -48, "prop": "trofeo_xp", "prop_titulo": "+500 XP", "prop_subtitulo": "Logro", "tag": "👋 ¡HASTA LA PRÓXIMA!", "evento_escena": "ninguno"},
    ]


def normalizar_escena_serie_animada(
    escena_raw: Dict[str, Any],
    idx_escena: int,
    total_escenas: int,
    tema: Dict[str, Any],
) -> Dict[str, Any]:
    esc_out = dict(escena_raw or {})
    esc_out["numero"] = idx_escena

    apartados = [str(a) for a in (tema.get("apartados_clave") or []) if str(a).strip()]
    while len(apartados) < 4:
        apartados.append(f"Fase {len(apartados) + 1} · {tema.get('titulo', 'Práctica')[:24]}")

    arq = str(esc_out.get("arquetipo_2d", "")).strip().lower()
    if arq not in ARQUETIPOS_2D_VALIDOS:
        if idx_escena == total_escenas:
            arq = "cierre_epico"
        elif idx_escena == 1:
            arq = "hero_despiece"
        else:
            ciclo_central = [
                "diagrama_flujo",
                "consola_rib",
                "radar_incidencia",
                "auditoria_checklist",
                "hero_despiece",
            ]
            arq = ciclo_central[(idx_escena - 2) % len(ciclo_central)]
    esc_out["arquetipo_2d"] = arq

    chap = esc_out.get("capitulo_idx")
    if not isinstance(chap, int) or not (0 <= chap <= 3):
        chap = min(3, int(((idx_escena - 1) / max(1, total_escenas)) * 4))
    esc_out["capitulo_idx"] = chap

    esc_out["kicker_badge"] = str(esc_out.get("kicker_badge") or f"⚡ TEMA {tema.get('numero', 1):02d} · ESCENA {idx_escena:02d}").strip()
    esc_out["titulo_escena"] = str(esc_out.get("titulo_escena") or tema.get("titulo", "Lección Interactiva")).strip()
    esc_out["subtitulo_escena"] = str(esc_out.get("subtitulo_escena") or tema.get("subtitulo", "Explicación visual paso a paso")).strip()

    narr = str(esc_out.get("narracion") or "").strip()
    if not narr:
        narr = (
            f"Fíjate bien en esta parte de {tema.get('titulo', 'la lección')}. "
            "Voy recorriendo cada componente en pantalla para que veas exactamente cómo se conectan "
            "y cómo puedes aplicar este concepto en un entorno real sin cometer errores."
        )
    esc_out["narracion"] = narr

    bloques = esc_out.get("bloques_despiece")
    if not isinstance(bloques, list) or len(bloques) < 3:
        bloques = [
            {"etiqueta": apartados[0][:22], "subdato": "Bloque 1", "ancho_pct": 34, "gradiente": "linear-gradient(90deg,#0284C7,#2563EB)"},
            {"etiqueta": apartados[1][:22], "subdato": "Bloque 2", "ancho_pct": 34, "gradiente": "linear-gradient(90deg,#6366F1,#7C3AED)"},
            {"etiqueta": apartados[2][:16], "subdato": "Core", "ancho_pct": 18, "gradiente": "linear-gradient(90deg,#059669,#10B981)"},
            {"etiqueta": "Reserva", "subdato": "Libre", "ancho_pct": 14, "gradiente": "rgba(148,163,184,0.22)"},
        ]
    esc_out["bloques_despiece"] = bloques[:4]
    esc_out["barra_titulo"] = str(esc_out.get("barra_titulo") or f"ARQUITECTURA MODULAR · {tema.get('titulo', 'SISTEMA')[:34].upper()}")
    esc_out["barra_subtitulo"] = str(esc_out.get("barra_subtitulo") or "Desglose por bloques")

    misiones = esc_out.get("tarjetas_mision")
    if not isinstance(misiones, list) or len(misiones) < 4:
        misiones = apartados[:4]
    esc_out["tarjetas_mision"] = [str(m)[:42] for m in misiones[:4]]

    telemetria_rows = esc_out.get("telemetria_lateral")
    if not isinstance(telemetria_rows, list) or len(telemetria_rows) < 4:
        telemetria_rows = [
            {"clave": "Módulo", "valor": f"Tema {tema.get('numero', 1):02d}"},
            {"clave": "Enfoque", "valor": apartados[0][:22]},
            {"clave": "Práctica", "valor": apartados[1][:22]},
            {"clave": "Nivel", "valor": "100% Aplicado"},
            {"clave": "Validación", "valor": "Verificado ✓"},
        ]
    esc_out["telemetria_lateral"] = telemetria_rows[:5]

    diag = esc_out.get("diagrama_2d")
    if not isinstance(diag, dict):
        diag = {}
    nodos = diag.get("nodos")
    if not isinstance(nodos, list) or len(nodos) < 3:
        nodos = [
            {"id": "n1", "titulo": f"💻 {apartados[0][:16]}", "subtitulo": "Origen / Entrada", "color": "#38BDF8"},
            {"id": "n2", "titulo": f"🎓 {apartados[1][:16]}", "subtitulo": "Secundario / Canal", "color": "#818CF8"},
            {"id": "n3", "titulo": apartados[2][:16].upper(), "subtitulo": "Nodo Procesador", "color": "#38BDF8"},
            {"id": "n4", "titulo": apartados[3][:16].upper(), "subtitulo": "Destino / Núcleo", "color": "#10B981"},
        ]
    diag["nodos"] = nodos[:4]
    diag["etiqueta_enlace"] = str(diag.get("etiqueta_enlace") or "FLUJO ACTIVO 2D")[:22]
    campos = diag.get("campos_paquete")
    if not isinstance(campos, list) or len(campos) < 4:
        campos = [
            {"nombre": "Cabecera", "bytes": "Origen", "destacado": False},
            {"nombre": "Control", "bytes": "Tipo", "destacado": False},
            {"nombre": f"CLAVE · {apartados[0][:14].upper()}", "bytes": "Activo", "destacado": True},
            {"nombre": "Carga Útil", "bytes": "Datos", "destacado": False},
            {"nombre": "Integridad", "bytes": "CRC OK", "destacado": False},
        ]
    diag["campos_paquete"] = campos[:5]
    diag["titulo_paquete"] = str(diag.get("titulo_paquete") or "ESTRUCTURA:")[:18]
    diag["subtitulo_paquete"] = str(diag.get("subtitulo_paquete") or "En tiempo real")[:18]
    esc_out["diagrama_2d"] = diag

    cons = esc_out.get("consola_2d")
    if not isinstance(cons, dict):
        cons = {}
    cons["titulo_ventana"] = str(cons.get("titulo_ventana") or f"TecnoCore-Shell · Tema {tema.get('numero', 1):02d} (En Vivo)")
    lineas_cli = cons.get("lineas")
    if not isinstance(lineas_cli, list) or len(lineas_cli) < 4:
        lineas_cli = [
            {"prompt": "tecnocore@lab:~$", "comando": "iniciar_modulo --verbose", "es_salida": False},
            {"prompt": "", "comando": f"[OK] Cargando {apartados[0][:28]}", "es_salida": True},
            {"prompt": "tecnocore@lab:~$", "comando": "ejecutar_practica --validar", "es_salida": False},
            {"prompt": "", "comando": f"[OK] {apartados[1][:28]} activo", "es_salida": True},
            {"prompt": "tecnocore@lab:~$", "comando": "verificar_estado --all", "es_salida": False},
            {"prompt": "", "comando": "SUCCESS: 100% operativo sin errores", "es_salida": True},
        ]
    cons["lineas"] = lineas_cli[:10]
    registros = cons.get("registros_panel")
    if not isinstance(registros, list) or len(registros) < 3:
        registros = [
            {"titulo": f"01 · {apartados[0][:26]}", "detalle": "Inicializado y verificado", "color": "#38BDF8"},
            {"titulo": f"02 · {apartados[1][:26]}", "detalle": "Enlazado en tiempo real", "color": "#818CF8"},
            {"titulo": f"03 · {apartados[2][:26]}", "detalle": "Validado con éxito (OK)", "color": "#34D399"},
        ]
    cons["registros_panel"] = registros[:3]
    cons["titulo_panel"] = str(cons.get("titulo_panel") or "Estado en vivo del sistema")
    cons["pie_panel"] = str(cons.get("pie_panel") or "Latencia: 2 ms · Estado: ÓPTIMO")
    esc_out["consola_2d"] = cons

    rad = esc_out.get("radar_2d")
    if not isinstance(rad, dict):
        rad = {}
    rad.setdefault("titulo_malo", "Error de configuración habitual")
    rad.setdefault("desc_malo", f"Fallo típico al aplicar {apartados[0][:30]} sin validar parámetros previos.")
    rad.setdefault("kpi_malo_1_lbl", "PÉRDIDA / ERROR")
    rad.setdefault("kpi_malo_1_val", "100%")
    rad.setdefault("kpi_malo_2_lbl", "ESTADO")
    rad.setdefault("kpi_malo_2_val", "BLOQUEADO")
    rad.setdefault("titulo_bueno", "Parche aplicado y validado")
    rad.setdefault("desc_bueno", f"Solución limpia sobre {apartados[1][:30]} con verificación completa.")
    rad.setdefault("kpi_bueno_1_lbl", "RENDIMIENTO")
    rad.setdefault("kpi_bueno_1_val", "100% OK")
    rad.setdefault("kpi_bueno_2_lbl", "ESTADO")
    rad.setdefault("kpi_bueno_2_val", "ACTIVO")
    esc_out["radar_2d"] = rad

    aud = esc_out.get("auditoria_2d")
    if not isinstance(aud, dict):
        aud = {}
    checks = aud.get("checks")
    if not isinstance(checks, list) or len(checks) < 3:
        checks = [
            {"titulo": f"1. Validación de {apartados[0][:32]}", "detalle": "Comprobación funcional extremo a extremo sin errores."},
            {"titulo": f"2. Optimización de {apartados[1][:32]}", "detalle": "Parámetros limpios, estructurados y sin conflictos."},
            {"titulo": f"3. Consolidación de {apartados[2][:32]}", "detalle": "Cambios guardados y listos para entorno real."},
        ]
    aud["checks"] = checks[:3]
    aud["badge_estado"] = str(aud.get("badge_estado") or "SISTEMA: [OK] 100%")
    aud["pie_estado"] = str(aud.get("pie_estado") or "Listo para producción")
    esc_out["auditoria_2d"] = aud

    cierre = esc_out.get("cierre_2d")
    if not isinstance(cierre, dict):
        cierre = {}
    cierre["badge_xp"] = str(cierre.get("badge_xp") or f"🎉 TEMA {tema.get('numero', 1):02d} COMPLETADO · +500 XP")
    cierre["mensaje_final"] = str(
        cierre.get("mensaje_final")
        or f"¡Gran trabajo hoy! Ya dominas {tema.get('titulo', 'este módulo')} con ejemplos reales y resolución práctica."
    )
    tarjetas_cierre = cierre.get("tarjetas")
    if not isinstance(tarjetas_cierre, list) or len(tarjetas_cierre) < 3:
        tarjetas_cierre = [
            {"kicker": "🔁 IDEA CLAVE 01", "titulo": apartados[0][:28], "color": "#38BDF8"},
            {"kicker": "🧪 PRÁCTICA 02", "titulo": apartados[1][:28], "color": "#818CF8"},
            {"kicker": "🚀 SIGUIENTE PASO", "titulo": "Boletín de 10 Retos", "color": "#34D399"},
        ]
    cierre["tarjetas"] = tarjetas_cierre[:3]
    esc_out["cierre_2d"] = cierre

    prop_titulo_def = str(bloques[0].get("etiqueta", apartados[0]))[:16]
    prop_sub_def = str(bloques[0].get("subdato", "Clave 2D"))[:16]
    if arq == "diagrama_flujo":
        prop_titulo_def = str(diag["etiqueta_enlace"])[:14]
        prop_sub_def = str(nodos[0].get("subtitulo", "Flujo 2D"))[:16]
    elif arq == "radar_incidencia":
        prop_titulo_def = "PARCHE OK"
        prop_sub_def = str(rad["kpi_bueno_2_val"])[:15]

    raw_keys = esc_out.get("coreografia_dinamica")
    valid_keys: List[Dict[str, Any]] = []
    if isinstance(raw_keys, list) and len(raw_keys) >= 2:
        for k in raw_keys:
            if not isinstance(k, dict):
                continue
            try:
                t_val = max(0.0, min(1.0, float(k.get("t", 0.0))))
                x_val = max(6.0, min(92.0, float(k.get("x", 75.0))))
                y_val = max(0.0, min(165.0, float(k.get("y", 0.0))))
                jump_val = max(0.0, min(95.0, float(k.get("jump", 0.0))))
                facing_val = 1 if int(k.get("facing", -1)) >= 0 else -1
                mode_val = str(k.get("mode", "point")).strip().lower()
                if mode_val not in ("walk", "point", "carry", "celebrate"):
                    mode_val = "point"
                arm_val = max(-70.0, min(50.0, float(k.get("armAngle", -18.0))))
                prop_val = str(k.get("prop", "none")).strip().lower()
                if prop_val not in PROPS_ACTOR_VALIDOS:
                    prop_val = "none"
                valid_keys.append({
                    "t": round(t_val, 3),
                    "x": round(x_val, 1),
                    "y": round(y_val, 1),
                    "jump": round(jump_val, 1),
                    "facing": facing_val,
                    "mode": mode_val,
                    "armAngle": round(arm_val, 1),
                    "prop": prop_val,
                    "prop_titulo": str(k.get("prop_titulo") or prop_titulo_def)[:16],
                    "prop_subtitulo": str(k.get("prop_subtitulo") or prop_sub_def)[:16],
                    "tag": str(k.get("tag") or "👉 EXPLICANDO EN VIVO")[:28],
                    "evento_escena": str(k.get("evento_escena") or "ninguno")[:28],
                })
            except (TypeError, ValueError):
                continue

    if len(valid_keys) >= 2:
        valid_keys.sort(key=lambda item: item["t"])
        valid_keys[0]["t"] = 0.0
        valid_keys[-1]["t"] = 1.0
        esc_out["coreografia_dinamica"] = valid_keys
    else:
        esc_out["coreografia_dinamica"] = _default_choreography_for_archetype(
            arq, prop_titulo=prop_titulo_def, prop_subtitulo=prop_sub_def
        )

    return esc_out


def _generar_guion_12_escenas(
    rotator: GeminiRotatorBlindado,
    curso: Dict[str, Any],
    tema: Dict[str, Any],
) -> List[Dict[str, Any]]:
    apartados = tema.get("apartados_clave") or ["Fundamentos", "Flujo", "Práctica", "Auditoría"]
    prompt = f"""
Eres el Director Creativo y Guionista de la Serie Animada 2D de TecnoCore Academia, protagonizada por Profe Carlos.
Diseña el guion de 12 escenas animadas (> 4 minutos totales) para:
- Curso: {curso.get('titulo')}
- Tema {tema['numero']}: {tema['titulo']}
- Subtítulo: {tema.get('subtitulo', '')}
- Apartados clave: {json.dumps(apartados, ensure_ascii=False)}

REGLAS DE DIRECCIÓN ARTÍSTICA Y COREOGRAFÍA INTERACTIVA (OBLIGATORIAS):
1. TODA LA LECCIÓN DEBE SER EN 2D INTERACTIVO: cada escena usa uno de estos 6 arquetipos visuales 2D cargados con datos reales de ESTE tema (nunca genéricos):
   - "hero_despiece": Portada + barra de despiece modular ("bloques_despiece", 4 bloques con ancho_pct que sumen 100) + 4 tarjetas de misión + 5 filas de telemetría lateral. Carlos corre hacia la barra, salta y COGE físicamente el bloque 0 (evento_escena="robar_bloque_0", prop="bloque_extraido") para enseñarlo en sus manos.
   - "diagrama_flujo": Topología / flujo de datos 2D ("diagrama_2d" con 4 nodos conectados y paquetes luminosos viajando + inspector inferior de 5 campos donde 1 es destacado:true). Carlos salta, atrapa una cápsula de datos (prop="capsula_dato") y señala el nodo destino con su dedo índice (mode="point").
   - "consola_rib": Terminal en vivo ("consola_2d" con 6-8 líneas de comandos/salidas reales del tema que se escriben solas) + panel lateral con 3 registros que se iluminan en verde mientras Carlos los señala con su dedo.
   - "radar_incidencia": Comparativa dual izquierda (Fallo/Error rojo con KPIs malos) vs derecha (Solución verde con flujo limpio y KPIs buenos). Carlos señala el fallo a la izquierda (x~25) y da un SALTO GIGANTE al centro cogiendo el parche verde (prop="parche_verde") hasta aterrizar a la derecha (x~76).
   - "auditoria_checklist": Checklist de 3 verificaciones clave ("auditoria_2d") con medidor 0%->100%. Carlos sube y baja tocando con su dedo índice cada check ("activar_check_0", "activar_check_1", "activar_check_2").
   - "cierre_epico": Obligatorio en la escena 12: pantalla celebratoria con logo gigante orbital, insignia +500 XP, 3 tarjetas resumen y Carlos saltando al centro con el trofeo (prop="trofeo_xp") y saludando (mode="celebrate").

2. COREOGRAFÍA DINÁMICA POR ESCENA ("coreografia_dinamica"):
   - El muñeco NO hace movimientos fijos: diseña entre 4 y 5 keyframes (t de 0.0 a 1.0) sincronizados con lo que Carlos dice en "narracion" y con la posición real en pantalla (x entre 10 y 90, y entre 0 y 120, jump entre 0 y 80, facing -1 izquierda o 1 derecha, mode "walk" | "point" | "carry" | "celebrate", armAngle entre -55 y 15, prop "none" | "bloque_extraido" | "capsula_dato" | "parche_verde" | "trofeo_xp", tag corto con emoji, evento_escena).

3. LOCUCIÓN NATURAL: Cada "narracion" debe tener entre 78 y 92 palabras en español de España cercano y energético, sin emojis, sin asteriscos y sin comillas dobles internas. La escena 1 debe usar "hero_despiece" y la escena 12 debe usar "cierre_epico".

Devuelve EXCLUSIVAMENTE un JSON válido con las 12 escenas:
{{
  "escenas_video": [
    {{
      "numero": 1,
      "arquetipo_2d": "hero_despiece",
      "capitulo_idx": 0,
      "kicker_badge": "⚡ TEMA {tema['numero']:02d} · LABORATORIO 2D",
      "titulo_escena": "Título visual de la escena",
      "subtitulo_escena": "Subtítulo explicativo breve",
      "narracion": "Texto natural de 80-92 palabras que locutará Profe Carlos.",
      "barra_titulo": "ESTRUCTURA PRINCIPAL DEL TEMA",
      "barra_subtitulo": "4 bloques clave",
      "bloques_despiece": [
        {{"etiqueta": "Bloque 1", "subdato": "Detalle 1", "ancho_pct": 34, "gradiente": "linear-gradient(90deg,#0284C7,#2563EB)"}},
        {{"etiqueta": "Bloque 2", "subdato": "Detalle 2", "ancho_pct": 34, "gradiente": "linear-gradient(90deg,#6366F1,#7C3AED)"}},
        {{"etiqueta": "Bloque 3", "subdato": "Detalle 3", "ancho_pct": 18, "gradiente": "linear-gradient(90deg,#059669,#10B981)"}},
        {{"etiqueta": "Extra", "subdato": "Libre", "ancho_pct": 14, "gradiente": "rgba(148,163,184,0.22)"}}
      ],
      "tarjetas_mision": ["Objetivo 1", "Objetivo 2", "Objetivo 3", "Objetivo 4"],
      "telemetria_lateral": [
        {{"clave": "Módulo", "valor": "Tema {tema['numero']:02d}"}},
        {{"clave": "Bloque 1", "valor": "Valor 1"}},
        {{"clave": "Bloque 2", "valor": "Valor 2"}},
        {{"clave": "Práctica", "valor": "100% Real"}},
        {{"clave": "Estado", "valor": "Activo ✓"}}
      ],
      "diagrama_2d": {{
        "etiqueta_enlace": "FLUJO 2D",
        "titulo_paquete": "ESTRUCTURA:",
        "subtitulo_paquete": "En vivo",
        "nodos": [
          {{"id": "n1", "titulo": "💻 NODO A", "subtitulo": "Entrada", "color": "#38BDF8"}},
          {{"id": "n2", "titulo": "🎓 NODO B", "subtitulo": "Apoyo", "color": "#818CF8"}},
          {{"id": "n3", "titulo": "CORE", "subtitulo": "Procesa", "color": "#38BDF8"}},
          {{"id": "n4", "titulo": "DESTINO", "subtitulo": "Salida", "color": "#10B981"}}
        ],
        "campos_paquete": [
          {{"nombre": "Campo 1", "bytes": "Info", "destacado": false}},
          {{"nombre": "Campo 2", "bytes": "Info", "destacado": false}},
          {{"nombre": "CLAVE ACTIVA", "bytes": "Core", "destacado": true}},
          {{"nombre": "Datos", "bytes": "Carga", "destacado": false}},
          {{"nombre": "Control", "bytes": "OK", "destacado": false}}
        ]
      }},
      "consola_2d": {{
        "titulo_ventana": "TecnoCore Terminal · En Vivo",
        "titulo_panel": "Registros activos",
        "pie_panel": "Estado: ÓPTIMO",
        "lineas": [
          {{"prompt": "tecnocore@lab:~$", "comando": "comando_ejemplo --run", "es_salida": false}},
          {{"prompt": "", "comando": "[OK] Resultado verificado", "es_salida": true}}
        ],
        "registros_panel": [
          {{"titulo": "Registro 1", "detalle": "Activo en memoria", "color": "#38BDF8"}},
          {{"titulo": "Registro 2", "detalle": "Enlazado correctamente", "color": "#818CF8"}},
          {{"titulo": "Registro 3", "detalle": "Validado 100%", "color": "#34D399"}}
        ]
      }},
      "radar_2d": {{
        "titulo_malo": "Error frecuente",
        "desc_malo": "Explicación corta del problema.",
        "kpi_malo_1_lbl": "FALLO",
        "kpi_malo_1_val": "100%",
        "kpi_malo_2_lbl": "ESTADO",
        "kpi_malo_2_val": "ERROR",
        "titulo_bueno": "Solución aplicada",
        "desc_bueno": "Explicación corta de la solución.",
        "kpi_bueno_1_lbl": "ÉXITO",
        "kpi_bueno_1_val": "100%",
        "kpi_bueno_2_lbl": "ESTADO",
        "kpi_bueno_2_val": "OK"
      }},
      "auditoria_2d": {{
        "badge_estado": "AUDITORÍA: [OK]",
        "pie_estado": "Listo para producción",
        "checks": [
          {{"titulo": "1. Primer control", "detalle": "Verificación práctica."}},
          {{"titulo": "2. Segundo control", "detalle": "Verificación de estructura."}},
          {{"titulo": "3. Tercer control", "detalle": "Guardado final."}}
        ]
      }},
      "cierre_2d": {{
        "badge_xp": "🎉 TEMA {tema['numero']:02d} COMPLETADO · +500 XP",
        "mensaje_final": "Mensaje de cierre motivador.",
        "tarjetas": [
          {{"kicker": "🔁 REPASO", "titulo": "Concepto clave", "color": "#38BDF8"}},
          {{"kicker": "🧪 PRÁCTICA", "titulo": "Laboratorio", "color": "#818CF8"}},
          {{"kicker": "🚀 SIGUIENTE", "titulo": "10 Retos", "color": "#34D399"}}
        ]
      }},
      "coreografia_dinamica": [
        {{"t": 0.0, "x": 84, "y": 0, "jump": 0, "facing": -1, "mode": "walk", "armAngle": 0, "prop": "none", "prop_titulo": "Bloque 1", "prop_subtitulo": "Clave", "tag": "🏃 CORRIENDO...", "evento_escena": "ninguno"}},
        {{"t": 0.35, "x": 22, "y": 42, "jump": 55, "facing": -1, "mode": "carry", "armAngle": -18, "prop": "bloque_extraido", "prop_titulo": "Bloque 1", "prop_subtitulo": "Clave", "tag": "✊ ¡COGIDO!", "evento_escena": "robar_bloque_0"}},
        {{"t": 1.0, "x": 64, "y": 0, "jump": 0, "facing": -1, "mode": "carry", "armAngle": -14, "prop": "bloque_extraido", "prop_titulo": "Bloque 1", "prop_subtitulo": "Clave", "tag": "🧊 EXPLICANDO", "evento_escena": "robar_bloque_0"}}
      ]
    }}
  ]
}}
"""
    data = rotator.generar_json(prompt, temperatura=0.68)
    escenas_raw = list(data.get("escenas_video", []))

    arquetipos_12 = [
        "hero_despiece",
        "diagrama_flujo",
        "consola_rib",
        "radar_incidencia",
        "diagrama_flujo",
        "consola_rib",
        "radar_incidencia",
        "auditoria_checklist",
        "diagrama_flujo",
        "consola_rib",
        "auditoria_checklist",
        "cierre_epico",
    ]

    while len(escenas_raw) < 12:
        idx = len(escenas_raw)
        arq_fb = arquetipos_12[idx % len(arquetipos_12)]
        ap_actual = str(apartados[idx % len(apartados)])
        escenas_raw.append({
            "numero": idx + 1,
            "arquetipo_2d": arq_fb,
            "capitulo_idx": min(3, idx // 3),
            "titulo_escena": f"{ap_actual[:34]}",
            "subtitulo_escena": f"Laboratorio 2D · {tema['titulo'][:36]}",
            "narracion": (
                f"Seguimos avanzando en {tema['titulo']} centrándonos ahora en {ap_actual}. "
                "Fíjate bien en cómo interactúan cada una de las piezas en pantalla para que el flujo sea "
                "rápido, limpio y completamente predecible. Cuando dominas esta mecánica paso a paso, "
                "puedes detectar cualquier incidencia en segundos y construir soluciones profesionales "
                "con total seguridad en cualquier entorno real."
            ),
        })

    escenas_normalizadas: List[Dict[str, Any]] = []
    for i, raw_item in enumerate(escenas_raw[:12], start=1):
        if i == 1:
            raw_item["arquetipo_2d"] = "hero_despiece"
        elif i == 12:
            raw_item["arquetipo_2d"] = "cierre_epico"
        escenas_normalizadas.append(
            normalizar_escena_serie_animada(raw_item, idx_escena=i, total_escenas=12, tema=tema)
        )
    return escenas_normalizadas


def _generar_escenas_extra_duracion(
    rotator: GeminiRotatorBlindado,
    tema: Dict[str, Any],
    numero_inicial: int,
    cantidad: int = 2,
) -> List[Dict[str, Any]]:
    apartados = tema.get("apartados_clave") or ["Diagnóstico", "Ejecución", "Verificación", "Producción"]
    prompt = f"""
Eres el Director Creativo de la Serie Animada 2D de TecnoCore Academia.
Amplía la clase del tema "{tema['titulo']}" con {cantidad} escenas extra de laboratorio práctico 2D
para superar los 4 minutos totales. Usa arquetipos variados ("diagrama_flujo", "consola_rib", "radar_incidencia", "auditoria_checklist")
y diseña una "coreografia_dinamica" de 4 keyframes donde Profe Carlos se mueva, salte, coja bloques o señale con el dedo.

Devuelve EXCLUSIVAMENTE un JSON válido:
{{
  "escenas_extra": [
    {{
      "numero": {numero_inicial},
      "arquetipo_2d": "radar_incidencia",
      "capitulo_idx": 2,
      "titulo_escena": "Caso práctico en vivo",
      "subtitulo_escena": "Resolviendo un reto real paso a paso",
      "narracion": "Explicación natural y detallada de entre 85 y 100 palabras en español de España sin emojis ni asteriscos."
    }}
  ]
}}
"""
    extras_raw: List[Dict[str, Any]] = []
    try:
        res = rotator.generar_json(prompt, temperatura=0.65)
        extras_raw = list(res.get("escenas_extra", []))
    except Exception as e:
        log.warning(f"⚠️ No se pudieron generar escenas extra vía IA ({e}); usando respaldo pedagógico 2D.")

    arqs_extra = ["radar_incidencia", "consola_rib", "diagrama_flujo", "auditoria_checklist"]
    while len(extras_raw) < cantidad:
        idx = len(extras_raw)
        n = numero_inicial + idx
        ap = str(apartados[idx % len(apartados)])
        extras_raw.append({
            "numero": n,
            "arquetipo_2d": arqs_extra[idx % len(arqs_extra)],
            "capitulo_idx": 2,
            "titulo_escena": f"Laboratorio práctico #{idx + 1}: {ap[:24]}",
            "subtitulo_escena": tema["titulo"][:42],
            "narracion": (
                f"Vamos a detenernos un momento en un laboratorio práctico sobre {tema['titulo']}, "
                f"aplicando directamente {ap}. Cuando te enfrentas a un caso real o a una prueba técnica, "
                "la clave está en observar el flujo completo: primero detectas dónde se produce el cuello de botella, "
                "después aplicas el ajuste exacto sobre la configuración y finalmente validas que todos los indicadores "
                "pasen a verde al cien por cien. Con este método tendrás control total sobre el sistema."
            ),
        })

    total_est = numero_inicial + cantidad - 1
    out_extras: List[Dict[str, Any]] = []
    for idx, item in enumerate(extras_raw[:cantidad]):
        n = numero_inicial + idx
        out_extras.append(
            normalizar_escena_serie_animada(item, idx_escena=n, total_escenas=total_est, tema=tema)
        )
    return out_extras


def _generar_apuntes_y_portada(
    rotator: GeminiRotatorBlindado,
    curso: Dict[str, Any],
    tema: Dict[str, Any],
) -> Dict[str, Any]:
    prompt = f"""
Eres Profe Carlos de TecnoCore Academia. Redacta los apuntes oficiales (estilo visual, claro y cercano) para:
- Curso: {curso.get('titulo')}
- Tema {tema['numero']}: {tema['titulo']}
- Apartados clave: {json.dumps(tema.get('apartados_clave', []), ensure_ascii=False)}

Devuelve EXCLUSIVAMENTE un JSON válido (todas las claves entre comillas dobles):
{{
  "titulo_corto_miniatura": "Máximo 5 palabras con gancho para la portada",
  "etiqueta_miniatura": "TEMA {tema['numero']} · TECNOCORE",
  "apuntes": {{
    "introduccion": "Párrafo claro y motivador de bienvenida de Profe Carlos al tema.",
    "analogia_maestra": {{
      "titulo": "Título de la analogía visual",
      "explicacion": "Explicación clara conectando lo cotidiano con la informática",
      "consejo_carlos": "Frase corta y cercana que dice Profe Carlos señalando este cuadro"
    }},
    "secciones": [
      {{
        "titulo": "Título de la sección",
        "contenido": "Explicación clara paso a paso en 2 párrafos cortos.",
        "puntos_clave": ["Punto 1", "Punto 2", "Punto 3"],
        "ejemplo_codigo_o_caso": "Ejemplo práctico corto (o cadena vacía)"
      }}
    ],
    "tabla_resumen": {{
      "columnas": ["Concepto", "Qué hace", "Ejemplo real"],
      "filas": [
        ["Fila 1 col 1", "Fila 1 col 2", "Fila 1 col 3"],
        ["Fila 2 col 1", "Fila 2 col 2", "Fila 2 col 3"],
        ["Fila 3 col 1", "Fila 3 col 2", "Fila 3 col 3"],
        ["Fila 4 col 1", "Fila 4 col 2", "Fila 4 col 3"]
      ]
    }},
    "chuleta_final": ["Idea clave 1", "Idea clave 2", "Idea clave 3", "Idea clave 4"]
  }}
}}
"""
    return rotator.generar_json(prompt, temperatura=0.55)


def _generar_boletin_10_retos(
    rotator: GeminiRotatorBlindado,
    curso: Dict[str, Any],
    tema: Dict[str, Any],
) -> Dict[str, Any]:
    prompt = f"""
Eres Profe Carlos de TecnoCore Academia. Crea un boletín de 10 retos prácticos graduados con sus soluciones para:
- Curso: {curso.get('titulo')}
- Tema {tema['numero']}: {tema['titulo']}
- Apartados clave: {json.dumps(tema.get('apartados_clave', []), ensure_ascii=False)}

Devuelve EXCLUSIVAMENTE un JSON válido (todas las claves entre comillas dobles) con exactamente 10 retos:
{{
  "boletin_retos": {{
    "introduccion": "Mensaje motivador de Profe Carlos antes de empezar los 10 retos.",
    "retos": [
      {{
        "numero": 1,
        "nivel": "Iniciación",
        "titulo": "Título del reto 1",
        "enunciado": "Descripción clara de lo que debe resolver el alumno.",
        "pista_carlos": "Pista breve y simpática de Profe Carlos",
        "solucion": "Solución explicada paso a paso"
      }}
    ]
  }}
}}
"""
    data = rotator.generar_json(prompt, temperatura=0.6)
    retos = data.setdefault("boletin_retos", {}).get("retos", [])
    while len(retos) < 10:
        idx = len(retos) + 1
        retos.append({
            "numero": idx,
            "nivel": "Práctica" if idx < 8 else "Jefe Final",
            "titulo": f"Reto práctico #{idx}: Aplica lo aprendido",
            "enunciado": f"Explica con tus propias palabras y un ejemplo real el apartado clave #{(idx % 4) + 1} de este tema.",
            "pista_carlos": "Repasa la tabla resumen de tus apuntes, ¡lo tienes chupado!",
            "solucion": "Respuesta abierta guiada basada en los conceptos principales de la lección.",
        })
    data["boletin_retos"]["retos"] = retos[:10]
    return data


def generar_paquete_leccion(
    rotator: GeminiRotatorBlindado,
    curso: Dict[str, Any],
    tema: Dict[str, Any],
) -> Dict[str, Any]:
    bloque_ap = _generar_apuntes_y_portada(rotator, curso, tema)
    bloque_bol = _generar_boletin_10_retos(rotator, curso, tema)
    escenas = _generar_guion_12_escenas(rotator, curso, tema)

    return {
        "titulo_corto_miniatura": bloque_ap.get("titulo_corto_miniatura") or tema["titulo"],
        "etiqueta_miniatura": bloque_ap.get("etiqueta_miniatura") or f"TEMA {tema['numero']} · TECNOCORE",
        "apuntes": bloque_ap.get("apuntes", {}),
        "boletin_retos": bloque_bol.get("boletin_retos", {}),
        "escenas_video": escenas,
    }

# ==============================================================================
# 7. PLANTILLAS HTML NEO-EDITORIAL (PORTADA + ÍNDICE + PORTADAS POR APARTADO)
# ==============================================================================

CSS_NEO_EDITORIAL_BASE = """
@import url('https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,600;0,9..144,700;1,9..144,600&family=JetBrains+Mono:wght@500;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

:root {
  --bg-cream: #FBF9F5;
  --bg-card: #FFFFFF;
  --bg-sand: #F3EFE6;
  --ink: #141824;
  --ink-soft: #475569;
  --border: #E6DFD3;
  --blue: #2563EB;
  --blue-soft: #EFF6FF;
  --emerald: #059669;
  --emerald-soft: #ECFDF5;
  --amber: #D97706;
  --amber-soft: #FFFBEB;
}

* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 0;
  font-family: 'Plus Jakarta Sans', 'DejaVu Sans', 'Liberation Sans', -apple-system, sans-serif;
  background: var(--bg-cream);
  color: var(--ink);
  line-height: 1.55;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.mono { font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace; }
.editorial { font-family: 'Fraunces', Georgia, serif; }
"""


def html_apuntes_pdf(
    curso: Dict[str, Any],
    tema: Dict[str, Any],
    paquete: Dict[str, Any],
    logo_uri: str,
) -> str:
    ap = paquete["apuntes"]
    secciones = ap.get("secciones", [])
    carlos_portada = svg_carlos_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid="ap-port")
    elem_portada = _svg_elemento_apartado(tema.get("titulo", ""), logo_uri)
    carlos_cierre = svg_carlos_estatico(logo_uri, pose="celebrando", expresion="entusiasta", uid="ap-end")
    analogia = ap.get("analogia_maestra", {})
    consejo = analogia.get("consejo_carlos") or analogia.get("consejo_alex") or ""

    filas_indice = ""
    for i, sec in enumerate(secciones, start=1):
        filas_indice += f"""
        <div class="idx-row">
          <span class="idx-num mono">0{i}</span>
          <div class="idx-body">
            <strong>{esc(sec.get('titulo', ''))}</strong>
            <span>{esc(sec.get('contenido', '')[:115])}…</span>
          </div>
          <span class="idx-tag mono">PORTADA + CONTENIDO</span>
        </div>"""
    filas_indice += """
    <div class="idx-row">
      <span class="idx-num mono">★</span>
      <div class="idx-body">
        <strong>Analogía Visual, Tabla Comparativa y Chuleta Express</strong>
        <span>Repaso rápido, analogía de Profe Carlos y puntos clave para examen</span>
      </div>
      <span class="idx-tag mono">CIERRE DEL TEMA</span>
    </div>"""

    bloques_apartados = ""
    for i, sec in enumerate(secciones, start=1):
        tit_sec = sec.get("titulo", f"Apartado {i}")
        puntos = "".join(f"<li>{esc(p)}</li>" for p in sec.get("puntos_clave", []))
        codigo = str(sec.get("ejemplo_codigo_o_caso", "")).strip()
        bloque_cod = f'<pre class="code-box mono">{esc(codigo)}</pre>' if codigo else ""
        carlos_ap = svg_carlos_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid=f"ap-s{i}")
        elem_ap = _svg_elemento_apartado(tit_sec, logo_uri)

        bloques_apartados += f"""
        <div class="apartado-portada">
          <div class="mini-top-bar">
            <img src="{logo_uri}" alt="TecnoCore">
            <span class="mono">TECNOCORE ACADEMIA · TEMA {tema['numero']} · APARTADO 0{i}</span>
          </div>
          <div class="ap-hero-kicker mono">PORTADA DE APARTADO · 0{i}</div>
          <h2 class="ap-hero-title">{esc(tit_sec)}</h2>
          <p class="ap-hero-sub">{esc(sec.get('contenido', '')[:180])}</p>
          <div class="interaccion-stage">
            <div class="carlos-interactor">{carlos_ap}</div>
            <div class="conector-flecha">⚡</div>
            <div class="elemento-caracteristico">
              {elem_ap}
              <div class="elem-caption mono">{esc(tit_sec[:32])}</div>
            </div>
          </div>
        </div>

        <section class="card section-card">
          <div class="sec-badge mono">DESARROLLO · APARTADO 0{i}</div>
          <h2>{esc(tit_sec)}</h2>
          <p>{esc(sec.get('contenido', ''))}</p>
          <ul class="key-list">{puntos}</ul>
          {bloque_cod}
        </section>
        """

    tabla = ap.get("tabla_resumen", {})
    ths = "".join(f"<th>{esc(c)}</th>" for c in tabla.get("columnas", []))
    trs = "".join(
        "<tr>" + "".join(f"<td>{esc(celda)}</td>" for celda in fila) + "</tr>"
        for fila in tabla.get("filas", [])
    )
    chuleta = "".join(
        f'<div class="chuleta-item"><span class="check">✓</span><span>{esc(item)}</span></div>'
        for item in ap.get("chuleta_final", [])
    )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
{CSS_NEO_EDITORIAL_BASE}
@page {{
  size: A4;
  margin: 14mm 14mm 16mm 14mm;
  @top-left {{
    content: "TECNOCORE ACADEMIA · TEMA {tema['numero']}";
    font-family: 'JetBrains Mono', monospace;
    font-size: 8.5pt;
    color: #475569;
  }}
  @bottom-right {{
    content: "Pág. " counter(page) " de " counter(pages);
    font-family: 'JetBrains Mono', monospace;
    font-size: 8.5pt;
    color: #475569;
  }}
}}
.cover-page {{
  page-break-after: always;
  min-height: 255mm;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  background: var(--bg-card);
  border: 2.5px solid var(--border);
  border-radius: 26px;
  padding: 28px;
}}
.cover-brand {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 2px solid var(--bg-sand);
  padding-bottom: 16px;
}}
.cover-brand-left {{ display: flex; align-items: center; gap: 14px; }}
.cover-brand-left img {{
  width: 58px; height: 58px; object-fit: contain; border-radius: 14px;
  border: 1.5px solid var(--border); padding: 4px; background: #fff;
}}
.cover-title {{ font-size: 34px; line-height: 1.15; font-weight: 800; margin: 14px 0 12px; }}
.cover-desc {{ font-size: 15px; color: var(--ink-soft); margin: 0 0 20px; }}
.interaccion-stage {{
  background: var(--bg-cream); border: 2px solid var(--border); border-radius: 22px;
  padding: 20px; display: flex; align-items: center; justify-content: space-around; gap: 12px;
}}
.carlos-interactor {{ width: 145px; height: 185px; flex-shrink: 0; }}
.conector-flecha {{ font-size: 28px; color: var(--blue); font-weight: 800; }}
.elemento-caracteristico {{
  display: flex; flex-direction: column; align-items: center;
  background: #FFFFFF; border: 2px solid #BFDBFE; border-radius: 18px; padding: 12px 16px;
}}
.elem-caption {{ font-size: 11px; font-weight: 700; color: var(--blue); margin-top: 4px; text-align: center; }}
.cover-footer {{
  border-top: 2px solid var(--bg-sand); padding-top: 14px;
  display: flex; justify-content: space-between; font-size: 12.5px; font-weight: 700; color: var(--ink-soft);
}}
.index-page {{
  page-break-after: always; background: var(--bg-card); border: 2px solid var(--border);
  border-radius: 24px; padding: 24px 26px;
}}
.mini-top-bar {{
  display: flex; align-items: center; gap: 10px; font-size: 11px;
  font-weight: 700; color: var(--blue); margin-bottom: 14px;
}}
.mini-top-bar img {{ width: 28px; height: 28px; object-fit: contain; border-radius: 6px; }}
.idx-row {{
  display: flex; align-items: center; gap: 14px; padding: 12px 14px;
  border-bottom: 1.5px solid var(--bg-sand);
}}
.idx-num {{
  width: 34px; height: 34px; border-radius: 10px; background: var(--blue-soft);
  color: var(--blue); display: flex; align-items: center; justify-content: center;
  font-weight: 800; flex-shrink: 0;
}}
.idx-body {{ flex: 1; }}
.idx-body strong {{ display: block; font-size: 14px; }}
.idx-body span {{ font-size: 12px; color: var(--ink-soft); }}
.idx-tag {{
  font-size: 10px; font-weight: 700; background: var(--bg-sand);
  padding: 4px 9px; border-radius: 999px; color: var(--ink);
}}
.apartado-portada {{
  page-break-before: always; page-break-after: always; min-height: 240mm;
  display: flex; flex-direction: column; justify-content: center;
  background: var(--bg-card); border: 2px solid var(--border); border-radius: 24px; padding: 28px;
}}
.ap-hero-kicker {{ font-size: 12px; font-weight: 800; color: var(--blue); letter-spacing: 0.08em; }}
.ap-hero-title {{ font-size: 30px; line-height: 1.18; font-weight: 800; margin: 8px 0 12px; }}
.ap-hero-sub {{ font-size: 14px; color: var(--ink-soft); margin: 0 0 24px; }}
.card {{
  background: var(--bg-card); border: 1.8px solid var(--border); border-radius: 18px;
  padding: 18px 22px; margin-bottom: 16px; page-break-inside: avoid;
}}
.sec-badge {{ font-size: 10.5px; font-weight: 700; color: var(--blue); margin-bottom: 4px; }}
.card h2 {{ margin: 0 0 8px; font-size: 18px; }}
.card p {{ margin: 0 0 10px; font-size: 13.5px; color: #1E293B; }}
.key-list {{ margin: 0; padding-left: 18px; font-size: 13px; }}
.key-list li {{ margin-bottom: 5px; }}
.code-box {{
  background: #141824; color: #E2E8F0; padding: 12px 14px;
  border-radius: 12px; font-size: 12px; margin-top: 10px; white-space: pre-wrap;
}}
.analogia-box {{
  background: var(--amber-soft); border: 2px solid #FDE68A; border-radius: 20px;
  padding: 18px 22px; margin-bottom: 16px; page-break-inside: avoid;
}}
.speech-bubble {{
  margin-top: 8px; background: #FFFFFF; border: 1.5px solid #FCD34D;
  border-radius: 12px; padding: 8px 12px; font-size: 12.5px; font-weight: 600;
}}
table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 12.8px; }}
th {{ background: var(--ink); color: #FFFFFF; text-align: left; padding: 9px 12px; }}
td {{ padding: 9px 12px; border-bottom: 1px solid var(--border); }}
tr:nth-child(even) td {{ background: var(--bg-cream); }}
.chuleta-wrap {{
  background: var(--emerald-soft); border: 2px solid #A7F3D0; border-radius: 20px;
  padding: 18px 22px; display: flex; align-items: center; justify-content: space-between;
  gap: 14px; page-break-inside: avoid;
}}
.chuleta-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 8px; }}
.chuleta-item {{
  background: #FFFFFF; border: 1px solid #A7F3D0; border-radius: 10px;
  padding: 7px 10px; font-size: 12.2px; font-weight: 600; display: flex; gap: 7px;
}}
.check {{ color: var(--emerald); font-weight: 800; }}
</style>
</head>
<body>
  <div class="cover-page">
    <div>
      <div class="cover-brand">
        <div class="cover-brand-left">
          <img src="{logo_uri}" alt="Logo TecnoCore">
          <div>
            <div class="mono" style="font-size:12px;font-weight:800;color:var(--blue);">TECNOCORE ACADEMIA</div>
            <div style="font-size:13px;color:var(--ink-soft);font-weight:600;">{esc(curso.get('titulo', ''))}</div>
          </div>
        </div>
        <span class="mono" style="background:var(--blue-soft);color:var(--blue);padding:6px 12px;border-radius:999px;font-size:12px;font-weight:800;">
          TEMA {tema['numero']} · APUNTES OFICIALES
        </span>
      </div>

      <h1 class="cover-title">{esc(tema['titulo'])}</h1>
      <p class="cover-desc">{esc(ap.get('introduccion', tema.get('resumen', '')))}</p>

      <div class="interaccion-stage">
        <div class="carlos-interactor">{carlos_portada}</div>
        <div class="conector-flecha">⚡</div>
        <div class="elemento-caracteristico">
          {elem_portada}
          <div class="elem-caption mono">{esc(tema.get('concepto_objeto', 'NÚCLEO DEL TEMA'))}</div>
        </div>
      </div>
    </div>

    <div class="cover-footer mono">
      <span>DOCENTE: PROFE CARLOS · TECNOCORE</span>
      <span>GUÍA VISUAL DE ESTUDIO</span>
    </div>
  </div>

  <div class="index-page">
    <div class="mini-top-bar">
      <img src="{logo_uri}" alt="Logo TecnoCore">
      <span>TECNOCORE ACADEMIA · ÍNDICE DEL TEMA {tema['numero']}</span>
    </div>
    <h2 style="margin:0 0 6px;font-size:24px;">Índice de Contenidos</h2>
    <p style="margin:0 0 16px;font-size:13px;color:var(--ink-soft);">
      Estructura completa de <strong>{esc(tema['titulo'])}</strong>. Cada apartado cuenta con su portada dedicada.
    </p>
    {filas_indice}
  </div>

  {bloques_apartados}

  <div class="analogia-box">
    <div class="mono" style="font-size:11px;font-weight:800;color:var(--amber);">💡 ANALOGÍA VISUAL DE PROFE CARLOS</div>
    <h3 class="editorial" style="margin:4px 0 6px;font-size:18px;">{esc(analogia.get('titulo', ''))}</h3>
    <p style="margin:0;font-size:13px;">{esc(analogia.get('explicacion', ''))}</p>
    <div class="speech-bubble">💬 “{esc(consejo)}”</div>
  </div>

  <div class="card">
    <div class="sec-badge mono">ESQUEMA RÁPIDO DE REPASO</div>
    <h2>Tabla Comparativa Clave</h2>
    <table>
      <thead><tr>{ths}</tr></thead>
      <tbody>{trs}</tbody>
    </table>
  </div>

  <div class="chuleta-wrap">
    <div style="flex:1;">
      <div class="mono" style="font-size:11px;font-weight:700;color:var(--emerald);">🏆 CHULETA EXPRESS DE EXAMEN</div>
      <h3 style="margin:2px 0 4px;font-size:17px;">Lo que nunca se te puede olvidar</h3>
      <div class="chuleta-grid">{chuleta}</div>
    </div>
    <div style="width:105px;height:135px;flex-shrink:0;">{carlos_cierre}</div>
  </div>
</body>
</html>"""


def html_boletin_retos_pdf(
    curso: Dict[str, Any],
    tema: Dict[str, Any],
    paquete: Dict[str, Any],
    logo_uri: str,
) -> str:
    bol = paquete["boletin_retos"]
    retos = bol.get("retos", [])
    carlos_portada = svg_carlos_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid="bol-port")
    elem_portada = _svg_elemento_apartado("retos código práctica", logo_uri)
    carlos_tip = svg_carlos_estatico(logo_uri, pose="pensando", expresion="sonrisa", uid="bol-tip")

    bloques_retos_por_apartado = [
        ("Bloque 01 · Retos de Iniciación (01–03)", retos[0:3], "reto iniciación"),
        ("Bloque 02 · Retos de Práctica Aplicada (04–07)", retos[3:7], "reto práctica"),
        ("Bloque 03 · Desafíos Avanzados y Jefe Final (08–10)", retos[7:10], "reto código avanzado"),
    ]

    indice_retos = """
    <div class="idx-row">
      <span class="idx-num mono">01</span>
      <div class="idx-body"><strong>Bloque 01 · Retos de Iniciación (#01–#03)</strong><span>Primeros pasos y comprensión directa</span></div>
      <span class="idx-tag mono">PORTADA + RETOS</span>
    </div>
    <div class="idx-row">
      <span class="idx-num mono">02</span>
      <div class="idx-body"><strong>Bloque 02 · Retos de Práctica Aplicada (#04–#07)</strong><span>Resolución guiada con casos prácticos</span></div>
      <span class="idx-tag mono">PORTADA + RETOS</span>
    </div>
    <div class="idx-row">
      <span class="idx-num mono">03</span>
      <div class="idx-body"><strong>Bloque 03 · Desafíos Avanzados y Jefe Final (#08–#10)</strong><span>Dominio completo del tema</span></div>
      <span class="idx-tag mono">PORTADA + RETOS</span>
    </div>
    <div class="idx-row">
      <span class="idx-num mono">✓</span>
      <div class="idx-body"><strong>Solucionario Oficial de Profe Carlos</strong><span>Comprobación paso a paso de los 10 retos</span></div>
      <span class="idx-tag mono">SOLUCIONES</span>
    </div>"""

    cuerpo_bloques = ""
    soluciones_html = ""
    for b_idx, (nombre_bloque, lista_r, tipo_elem) in enumerate(bloques_retos_por_apartado, start=1):
        carlos_b = svg_carlos_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid=f"bol-b{b_idx}")
        elem_b = _svg_elemento_apartado(tipo_elem, logo_uri)
        tarjetas_r = ""
        for r in lista_r:
            num = int(r.get("numero", 1))
            nivel = str(r.get("nivel", "Práctica"))
            color_lvl = "#059669" if num <= 3 else ("#2563EB" if num <= 7 else "#D97706")
            pista = r.get("pista_carlos") or r.get("pista_alex") or ""
            tarjetas_r += f"""
            <div class="reto-card">
              <div class="reto-top">
                <span class="reto-num mono">RETO #{num:02d}</span>
                <span class="reto-lvl mono" style="color:{color_lvl};border-color:{color_lvl};">{esc(nivel.upper())}</span>
              </div>
              <h3>{esc(r.get('titulo', ''))}</h3>
              <p>{esc(r.get('enunciado', ''))}</p>
              <div class="pista-row">
                <span class="mono" style="font-weight:700;color:#D97706;">💡 Pista de Carlos:</span>
                <span>{esc(pista)}</span>
              </div>
            </div>"""
            soluciones_html += f"""
            <div class="sol-item">
              <strong class="mono" style="color:#2563EB;">#{num:02d} · {esc(r.get('titulo', ''))}:</strong>
              <span>{esc(r.get('solucion', ''))}</span>
            </div>"""

        cuerpo_bloques += f"""
        <div class="apartado-portada">
          <div class="mini-top-bar">
            <img src="{logo_uri}" alt="Logo TecnoCore">
            <span class="mono">TECNOCORE ACADEMIA · TEMA {tema['numero']} · BOLETÍN</span>
          </div>
          <div class="ap-hero-kicker mono">APARTADO DE RETOS · 0{b_idx}</div>
          <h2 class="ap-hero-title">{esc(nombre_bloque)}</h2>
          <div class="interaccion-stage">
            <div class="carlos-interactor">{carlos_b}</div>
            <div class="conector-flecha">⚡</div>
            <div class="elemento-caracteristico">
              {elem_b}
              <div class="elem-caption mono">ENTRENAMIENTO PRÁCTICO</div>
            </div>
          </div>
        </div>
        {tarjetas_r}"""

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
{CSS_NEO_EDITORIAL_BASE}
@page {{
  size: A4;
  margin: 14mm 14mm 16mm 14mm;
  @top-left {{
    content: "TECNOCORE ACADEMIA · BOLETÍN TEMA {tema['numero']}";
    font-family: 'JetBrains Mono', monospace;
    font-size: 8.5pt;
    color: #475569;
  }}
  @bottom-right {{
    content: "Pág. " counter(page) " de " counter(pages);
    font-family: 'JetBrains Mono', monospace;
    font-size: 8.5pt;
    color: #475569;
  }}
}}
.cover-page {{
  page-break-after: always; min-height: 255mm; display: flex; flex-direction: column;
  justify-content: space-between; background: var(--bg-card); border: 2.5px solid var(--border);
  border-radius: 26px; padding: 28px;
}}
.cover-brand {{
  display: flex; align-items: center; justify-content: space-between;
  border-bottom: 2px solid var(--bg-sand); padding-bottom: 16px;
}}
.cover-brand-left {{ display: flex; align-items: center; gap: 14px; }}
.cover-brand-left img {{
  width: 58px; height: 58px; object-fit: contain; border-radius: 14px;
  border: 1.5px solid var(--border); padding: 4px; background: #fff;
}}
.cover-title {{ font-size: 32px; line-height: 1.15; font-weight: 800; margin: 14px 0 12px; }}
.interaccion-stage {{
  background: var(--bg-cream); border: 2px solid var(--border); border-radius: 22px;
  padding: 20px; display: flex; align-items: center; justify-content: space-around; gap: 12px;
}}
.carlos-interactor {{ width: 145px; height: 185px; flex-shrink: 0; }}
.conector-flecha {{ font-size: 28px; color: var(--amber); font-weight: 800; }}
.elemento-caracteristico {{
  display: flex; flex-direction: column; align-items: center;
  background: #FFFFFF; border: 2px solid #FDE68A; border-radius: 18px; padding: 12px 16px;
}}
.elem-caption {{ font-size: 11px; font-weight: 700; color: var(--amber); margin-top: 4px; text-align: center; }}
.index-page {{
  page-break-after: always; background: var(--bg-card); border: 2px solid var(--border);
  border-radius: 24px; padding: 24px 26px;
}}
.mini-top-bar {{
  display: flex; align-items: center; gap: 10px; font-size: 11px;
  font-weight: 700; color: var(--amber); margin-bottom: 14px;
}}
.mini-top-bar img {{ width: 28px; height: 28px; object-fit: contain; border-radius: 6px; }}
.idx-row {{
  display: flex; align-items: center; gap: 14px; padding: 12px 14px;
  border-bottom: 1.5px solid var(--bg-sand);
}}
.idx-num {{
  width: 34px; height: 34px; border-radius: 10px; background: var(--amber-soft);
  color: var(--amber); display: flex; align-items: center; justify-content: center;
  font-weight: 800; flex-shrink: 0;
}}
.idx-body {{ flex: 1; }}
.idx-body strong {{ display: block; font-size: 14px; }}
.idx-body span {{ font-size: 12px; color: var(--ink-soft); }}
.idx-tag {{
  font-size: 10px; font-weight: 700; background: var(--bg-sand);
  padding: 4px 9px; border-radius: 999px; color: var(--ink);
}}
.apartado-portada {{
  page-break-before: always; page-break-after: always; min-height: 240mm;
  display: flex; flex-direction: column; justify-content: center;
  background: var(--bg-card); border: 2px solid var(--border); border-radius: 24px; padding: 28px;
}}
.ap-hero-kicker {{ font-size: 12px; font-weight: 800; color: var(--amber); letter-spacing: 0.08em; }}
.ap-hero-title {{ font-size: 28px; line-height: 1.18; font-weight: 800; margin: 8px 0 20px; }}
.reto-card {{
  background: var(--bg-card); border: 1.6px solid var(--border); border-radius: 16px;
  padding: 13px 16px; margin-bottom: 11px; page-break-inside: avoid;
}}
.reto-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; }}
.reto-num {{ font-weight: 800; font-size: 12px; color: var(--ink); }}
.reto-lvl {{ font-size: 10px; font-weight: 700; border: 1.5px solid; padding: 2px 8px; border-radius: 999px; }}
.reto-card h3 {{ margin: 2px 0 5px; font-size: 15px; }}
.reto-card p {{ margin: 0 0 8px; font-size: 12.8px; color: #334155; }}
.pista-row {{ background: var(--bg-sand); border-radius: 10px; padding: 6px 10px; font-size: 12px; }}
.sol-section {{
  page-break-before: always; background: var(--bg-card); border: 2px solid var(--border);
  border-radius: 20px; padding: 18px 20px;
}}
.sol-header {{
  display: flex; align-items: center; justify-content: space-between;
  border-bottom: 2px solid var(--bg-sand); padding-bottom: 10px; margin-bottom: 12px;
}}
.sol-item {{ font-size: 12.4px; padding: 7px 0; border-bottom: 1px dashed var(--border); }}
</style>
</head>
<body>
  <div class="cover-page">
    <div>
      <div class="cover-brand">
        <div class="cover-brand-left">
          <img src="{logo_uri}" alt="Logo TecnoCore">
          <div>
            <div class="mono" style="font-size:12px;font-weight:800;color:var(--amber);">TECNOCORE ACADEMIA</div>
            <div style="font-size:13px;color:var(--ink-soft);font-weight:600;">{esc(curso.get('titulo', ''))}</div>
          </div>
        </div>
        <span class="mono" style="background:var(--amber-soft);color:var(--amber);padding:6px 12px;border-radius:999px;font-size:12px;font-weight:800;">
          TEMA {tema['numero']} · 10 RETOS PRÁCTICOS
        </span>
      </div>

      <h1 class="cover-title">{esc(tema['titulo'])}</h1>
      <p style="font-size:14.5px;color:var(--ink-soft);margin:0 0 20px;">{esc(bol.get('introduccion', ''))}</p>

      <div class="interaccion-stage">
        <div class="carlos-interactor">{carlos_portada}</div>
        <div class="conector-flecha">⚡</div>
        <div class="elemento-caracteristico">
          {elem_portada}
          <div class="elem-caption mono">LABORATORIO DE RETOS</div>
        </div>
      </div>
    </div>

    <div class="mono" style="border-top:2px solid var(--bg-sand);padding-top:14px;display:flex;justify-content:space-between;font-size:12.5px;font-weight:700;color:var(--ink-soft);">
      <span>PROFE CARLOS · TECNOCORE</span>
      <span>10 RETOS + SOLUCIONARIO</span>
    </div>
  </div>

  <div class="index-page">
    <div class="mini-top-bar">
      <img src="{logo_uri}" alt="Logo TecnoCore">
      <span>TECNOCORE ACADEMIA · ÍNDICE DEL BOLETÍN · TEMA {tema['numero']}</span>
    </div>
    <h2 style="margin:0 0 6px;font-size:24px;">Índice del Boletín de Retos</h2>
    <p style="margin:0 0 16px;font-size:13px;color:var(--ink-soft);">
      Avanza por bloques con su portada dedicada y comprueba tus respuestas al final.
    </p>
    {indice_retos}
  </div>

  {cuerpo_bloques}

  <div class="sol-section">
    <div class="sol-header">
      <div>
        <div class="mono" style="font-size:11px;font-weight:700;color:var(--emerald);">SOLUCIONARIO OFICIAL TECNOCORE</div>
        <h2 style="margin:2px 0 0;font-size:19px;">Soluciones comentadas por Profe Carlos</h2>
      </div>
      <div style="width:86px;height:110px;">{carlos_tip}</div>
    </div>
    {soluciones_html}
  </div>
</body>
</html>"""


def html_miniatura_png(
    curso: Dict[str, Any],
    tema: Dict[str, Any],
    paquete: Dict[str, Any],
    logo_uri: str,
) -> str:
    carlos_thumb = svg_carlos_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid="thumb")
    titulo_corto = paquete.get("titulo_corto_miniatura") or tema["titulo"]
    etiqueta = paquete.get("etiqueta_miniatura") or f"TEMA {tema['numero']} · TECNOCORE"
    apartados = tema.get("apartados_clave", [])[:3]
    pills = "".join(f'<span class="topic-pill">{esc(a)}</span>' for a in apartados)

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
{CSS_NEO_EDITORIAL_BASE}
body {{
  width: 1280px;
  height: 720px;
  overflow: hidden;
  background: radial-gradient(circle at 78% 45%, #FFFDF9 0%, #FBF9F5 48%, #EFE9DC 100%);
  position: relative;
  display: flex;
  align-items: center;
  padding: 54px 64px;
}}
.grid-bg {{
  position: absolute;
  inset: 0;
  background-image: linear-gradient(to right, rgba(20,24,36,0.04) 1px, transparent 1px),
                    linear-gradient(to bottom, rgba(20,24,36,0.04) 1px, transparent 1px);
  background-size: 48px 48px;
}}
.left-col {{
  position: relative;
  z-index: 2;
  width: 740px;
}}
.brand-chip {{
  display: inline-flex;
  align-items: center;
  gap: 14px;
  background: #FFFFFF;
  border: 2.5px solid var(--border);
  border-radius: 18px;
  padding: 10px 20px;
  box-shadow: 0 10px 25px rgba(20,24,36,0.07);
  margin-bottom: 24px;
}}
.brand-chip img {{
  width: 48px;
  height: 48px;
  object-fit: contain;
}}
.brand-chip span {{
  font-weight: 800;
  font-size: 18px;
  letter-spacing: 0.04em;
  color: var(--blue);
}}
h1 {{
  font-size: 64px;
  line-height: 1.06;
  font-weight: 800;
  margin: 0 0 18px;
  letter-spacing: -0.02em;
}}
.sub {{
  font-size: 24px;
  color: var(--ink-soft);
  font-weight: 600;
  margin: 0 0 26px;
}}
.pills-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}}
.topic-pill {{
  background: var(--ink);
  color: #FFFFFF;
  font-size: 17px;
  font-weight: 700;
  padding: 10px 18px;
  border-radius: 12px;
}}
.right-carlos {{
  position: absolute;
  right: 36px;
  bottom: -18px;
  width: 460px;
  height: 600px;
  z-index: 3;
  filter: drop-shadow(0 20px 32px rgba(20,24,36,0.14));
}}
</style>
</head>
<body>
  <div class="grid-bg"></div>
  <div class="left-col">
    <div class="brand-chip">
      <img src="{logo_uri}" alt="TecnoCore">
      <span class="mono">{esc(etiqueta)}</span>
    </div>
    <h1>{esc(titulo_corto)}</h1>
    <p class="sub">{esc(tema.get('subtitulo', curso.get('titulo', '')))}</p>
    <div class="pills-row">{pills}</div>
  </div>
  <div class="right-carlos">{carlos_thumb}</div>
</body>
</html>"""


# ==============================================================================
# 8. ESTUDIO SERIE ANIMADA 2D v13 (1920x1080 · PROFE CARLOS INTERACTIVO)
# ==============================================================================

def html_escena_video_2d(
    tema: Dict[str, Any],
    escena: Dict[str, Any],
    total_escenas: int,
    duracion_seg: float,
    fps: int,
    logo_uri: str,
) -> str:
    num_escena = int(escena.get("numero", 1))
    escena_norm = normalizar_escena_serie_animada(escena, num_escena, total_escenas, tema)
    arq = escena_norm["arquetipo_2d"]
    is_outro = arq == "cierre_epico" or num_escena == total_escenas

    titulo_tema_corto = str(tema.get("titulo", "Lección TecnoCore"))
    if len(titulo_tema_corto) > 42:
        titulo_tema_corto = titulo_tema_corto[:41].rstrip() + "…"

    apartados_hud = [str(a)[:24] for a in (tema.get("apartados_clave") or ["1. Arquitectura", "2. Flujo 2D", "3. Práctica", "4. Auditoría"])[:4]]
    while len(apartados_hud) < 4:
        apartados_hud.append(f"Fase {len(apartados_hud) + 1}")

    chap_idx = int(escena_norm.get("capitulo_idx", 0))
    chap_pills_html = []
    for idx_c, label_c in enumerate(apartados_hud):
        cls_c = "chap-pill"
        if is_outro or idx_c < chap_idx:
            cls_c += " done"
        elif idx_c == chap_idx:
            cls_c += " active"
        chap_pills_html.append(f'<span class="{cls_c}">{idx_c + 1}. {esc(label_c)}</span>')
    chap_rail_str = "\n        ".join(chap_pills_html)

    hud_counter_txt = "✨ CIERRE FINAL" if is_outro else f"ESCENA {num_escena:02d} / {total_escenas:02d}"
    stage_cls = "cinema-stage outro-mode" if is_outro else "cinema-stage"

    if arq == "hero_despiece":
        bloques = escena_norm["bloques_despiece"]
        segs_html = []
        for idx_b, b in enumerate(bloques):
            w_pct = max(10, min(60, int(b.get("ancho_pct", 25))))
            grad = str(b.get("gradiente") or "linear-gradient(90deg,#0284C7,#2563EB)")
            txt_col = "#94A3B8" if "rgba(" in grad else "#FFFFFF"
            etq = esc(f"{b.get('etiqueta', 'Bloque')} · {b.get('subdato', '')}".strip(" ·"))
            seg_id = ' id="vlsm-target-seg"' if idx_b == 0 else ""
            segs_html.append(
                f'<div class="vlsm-seg"{seg_id} data-orig="{etq}" style="width:{w_pct}%;background:{grad};color:{txt_col};">{etq}</div>'
            )
        misiones_html = "".join(
            f'<div class="m-chip"><span class="m-idx mono">0{i+1}</span>{esc(m)}</div>'
            for i, m in enumerate(escena_norm["tarjetas_mision"])
        )
        tele_html = "".join(
            f'<div class="spec-row"><span style="color:var(--ink-dim);">{esc(r.get("clave",""))}</span><strong class="mono">{esc(r.get("valor",""))}</strong></div>'
            for r in escena_norm["telemetria_lateral"]
        )
        stage_body_html = f"""
        <div class="hero-bento">
          <div>
            <div class="neon-kicker mono">{esc(escena_norm["kicker_badge"])}</div>
            <h1 class="hero-h1 display">{esc(escena_norm["titulo_escena"])}</h1>
            <p class="hero-lead">{esc(escena_norm["subtitulo_escena"])}</p>
            <div class="bento-card vlsm-visualizer">
              <div style="display:flex;justify-content:space-between;font-size:15px;" class="mono">
                <span style="color:var(--cyan);font-weight:800;">{esc(escena_norm["barra_titulo"])}</span>
                <span style="color:var(--ink-dim);">{esc(escena_norm["barra_subtitulo"])}</span>
              </div>
              <div class="vlsm-bar mono">
                {''.join(segs_html)}
              </div>
            </div>
            <div class="mission-grid">
              {misiones_html}
            </div>
          </div>
          <div class="bento-card spec-tower">
            <div class="mono" style="font-size:15px;color:var(--cyan);font-weight:800;">🛰️ TELEMETRÍA DE LECCIÓN</div>
            {tele_html}
          </div>
        </div>"""

    elif arq == "diagrama_flujo":
        diag = escena_norm["diagrama_2d"]
        nodos = diag["nodos"]
        n0, n1, n2, n3 = nodos[0], nodos[1], nodos[2], nodos[3]
        campos_html = []
        for c in diag["campos_paquete"]:
            cls_bit = "f-bit vlan-tag" if c.get("destacado") else "f-bit"
            campos_html.append(
                f'<div class="{cls_bit}">{esc(c.get("nombre",""))}<br><span style="opacity:0.78;font-size:12px;">{esc(c.get("bytes",""))}</span></div>'
            )
        stage_body_html = f"""
        <div class="topo-wrap">
          <div class="bento-card topo-stage-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
              <div>
                <span class="mono" style="font-size:14px;color:var(--cyan);font-weight:800;">{esc(escena_norm["kicker_badge"])}</span>
                <h2 class="display" style="margin:3px 0 0;font-size:28px;">{esc(escena_norm["titulo_escena"])}</h2>
              </div>
              <span class="mono" style="background:rgba(16,185,129,0.14);color:#34D399;border:1px solid rgba(16,185,129,0.4);padding:6px 15px;border-radius:999px;font-size:14px;font-weight:800;">● FLUJO ACTIVO</span>
            </div>
            <svg viewBox="0 0 1160 285" width="100%" height="285">
              <defs>
                <filter id="neonGlow" x="-40%" y="-40%" width="180%" height="180%">
                  <feGaussianBlur stdDeviation="4" result="blur"/>
                  <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
                </filter>
              </defs>
              <line x1="250" y1="68" x2="520" y2="142" stroke="rgba(56,189,248,0.48)" stroke-width="4.5" stroke-dasharray="8 5"/>
              <line x1="250" y1="216" x2="520" y2="142" stroke="rgba(129,140,248,0.48)" stroke-width="4.5" stroke-dasharray="8 5"/>
              <line x1="620" y1="142" x2="915" y2="142" stroke="#38BDF8" stroke-width="7"/>

              <rect x="675" y="98" width="185" height="30" rx="8" fill="#0B1328" stroke="#38BDF8" stroke-width="1.6"/>
              <text x="767" y="118" text-anchor="middle" fill="#38BDF8" font-family="JetBrains Mono" font-size="14" font-weight="bold">{esc(diag["etiqueta_enlace"])}</text>

              <circle id="pkt-flow-0" cx="250" cy="68" r="10" fill="#38BDF8" filter="url(#neonGlow)"/>
              <circle id="pkt-flow-1" cx="250" cy="216" r="10" fill="#818CF8" filter="url(#neonGlow)"/>
              <circle id="pkt-flow-2" cx="915" cy="142" r="9" fill="#34D399" filter="url(#neonGlow)"/>

              <rect x="30" y="24" width="220" height="86" rx="16" fill="rgba(14,165,233,0.15)" stroke="{esc(n0.get('color','#38BDF8'))}" stroke-width="2.5"/>
              <text x="140" y="60" text-anchor="middle" fill="#F8FAFC" font-weight="800" font-size="17">{esc(n0.get("titulo",""))}</text>
              <text x="140" y="85" text-anchor="middle" fill="#7DD3FC" font-family="JetBrains Mono" font-size="14">{esc(n0.get("subtitulo",""))}</text>

              <rect x="30" y="172" width="220" height="86" rx="16" fill="rgba(99,102,241,0.16)" stroke="{esc(n1.get('color','#818CF8'))}" stroke-width="2.5"/>
              <text x="140" y="208" text-anchor="middle" fill="#F8FAFC" font-weight="800" font-size="17">{esc(n1.get("titulo",""))}</text>
              <text x="140" y="233" text-anchor="middle" fill="#C7D2FE" font-family="JetBrains Mono" font-size="14">{esc(n1.get("subtitulo",""))}</text>

              <rect x="470" y="92" width="180" height="100" rx="18" fill="#0B1328" stroke="{esc(n2.get('color','#38BDF8'))}" stroke-width="2.8"/>
              <text x="560" y="134" text-anchor="middle" fill="#FFFFFF" font-weight="800" font-size="17">{esc(n2.get("titulo",""))}</text>
              <text x="560" y="158" text-anchor="middle" fill="#94A3B8" font-family="JetBrains Mono" font-size="13.5">{esc(n2.get("subtitulo",""))}</text>
              <circle cx="526" cy="175" r="4" fill="#34D399"/>
              <circle cx="542" cy="175" r="4" fill="#34D399"/>
              <circle cx="558" cy="175" r="4" fill="#38BDF8"/>

              <circle cx="995" cy="142" r="74" fill="rgba(16,185,129,0.15)" stroke="{esc(n3.get('color','#10B981'))}" stroke-width="3"/>
              <text x="995" y="132" text-anchor="middle" fill="#F8FAFC" font-weight="800" font-size="18">{esc(n3.get("titulo",""))}</text>
              <text x="995" y="156" text-anchor="middle" fill="#34D399" font-family="JetBrains Mono" font-size="14">{esc(n3.get("subtitulo",""))}</text>
              <text x="995" y="178" text-anchor="middle" fill="#6EE7B7" font-family="JetBrains Mono" font-size="12.5">ACTIVO 2D</text>
            </svg>
          </div>
          <div class="bento-card frame-bar">
            <div class="mono" style="font-size:14.5px;color:var(--ink-dim);white-space:nowrap;">
              <strong style="color:#fff;">{esc(diag["titulo_paquete"])}</strong><br>{esc(diag["subtitulo_paquete"])}
            </div>
            <div class="frame-fields mono">
              {''.join(campos_html)}
            </div>
          </div>
        </div>"""

    elif arq == "consola_rib":
        cons = escena_norm["consola_2d"]
        regs_html = "".join(
            f"""<div class="route-entry mono" id="rt-{i}">
                  <strong style="color:{esc(r.get('color','#38BDF8'))};">{esc(r.get('titulo',''))}</strong><br>
                  <span style="color:#94A3B8;font-size:14px;">{esc(r.get('detalle',''))}</span>
                </div>"""
            for i, r in enumerate(cons["registros_panel"])
        )
        stage_body_html = f"""
        <div class="cli-split">
          <div class="ios-box">
            <div class="ios-top">
              <div class="mac-dots">
                <span style="background:#F43F5E;"></span>
                <span style="background:#F59E0B;"></span>
                <span style="background:#10B981;"></span>
              </div>
              <span class="mono" style="font-size:15px;color:#94A3B8;">{esc(cons["titulo_ventana"])}</span>
              <span class="mono" style="font-size:14px;color:#38BDF8;font-weight:800;">● CLI EN VIVO</span>
            </div>
            <div class="ios-screen" id="cli-screen"></div>
          </div>
          <div class="bento-card rib-panel">
            <div>
              <span class="mono" style="font-size:14px;color:var(--cyan);font-weight:800;">📊 PANEL DE ESTADO EN VIVO</span>
              <h3 class="display" style="margin:5px 0 8px;font-size:24px;">{esc(cons["titulo_panel"])}</h3>
            </div>
            {regs_html}
            <div class="mono" style="font-size:14.5px;color:var(--ink-dim);border-top:1px solid var(--border-glass);padding-top:10px;">
              {esc(cons["pie_panel"])}
            </div>
          </div>
        </div>"""

    elif arq == "radar_incidencia":
        rad = escena_norm["radar_2d"]
        stage_body_html = f"""
        <div style="margin-bottom:14px;">
          <span class="neon-kicker mono" style="margin-bottom:6px;">{esc(escena_norm["kicker_badge"])}</span>
          <h2 class="display" style="margin:0;font-size:31px;">{esc(escena_norm["titulo_escena"])}</h2>
        </div>
        <div class="radar-split">
          <div class="radar-card radar-bad">
            <div>
              <span class="mono" style="background:rgba(244,63,94,0.2);color:#FDA4AF;border:1px solid rgba(244,63,94,0.45);font-size:14px;font-weight:800;padding:5px 14px;border-radius:999px;">❌ INCIDENCIA DETECTADA</span>
              <h3 class="display" style="margin:14px 0 8px;font-size:24px;color:#FFE4E6;">{esc(rad["titulo_malo"])}</h3>
              <p style="margin:0;font-size:17px;color:#CBD5E1;line-height:1.45;">{esc(rad["desc_malo"])}</p>
            </div>
            <div class="pipe-box">
              <svg viewBox="0 0 420 40" width="100%" height="36">
                <line x1="24" y1="20" x2="198" y2="20" stroke="#F43F5E" stroke-width="4" stroke-dasharray="7 4"/>
                <line x1="222" y1="20" x2="396" y2="20" stroke="#334155" stroke-width="4"/>
                <circle cx="24" cy="20" r="8.5" fill="#F43F5E"/>
                <circle cx="210" cy="20" r="13" fill="rgba(244,63,94,0.25)" stroke="#F43F5E" stroke-width="2.5"/>
                <text x="210" y="25" text-anchor="middle" fill="#FDA4AF" font-weight="bold" font-size="15">✕</text>
                <circle cx="396" cy="20" r="8.5" fill="#475569"/>
              </svg>
            </div>
            <div class="kpi-pair">
              <div class="kpi-mini">
                <div class="mono" style="font-size:13px;color:var(--ink-dim);">{esc(rad["kpi_malo_1_lbl"])}</div>
                <div class="mono" style="font-size:25px;font-weight:800;color:#FB7185;">{esc(rad["kpi_malo_1_val"])}</div>
              </div>
              <div class="kpi-mini">
                <div class="mono" style="font-size:13px;color:var(--ink-dim);">{esc(rad["kpi_malo_2_lbl"])}</div>
                <div class="mono" style="font-size:25px;font-weight:800;color:#FB7185;">{esc(rad["kpi_malo_2_val"])}</div>
              </div>
            </div>
          </div>

          <div class="radar-card radar-good">
            <div>
              <span class="mono" style="background:rgba(16,185,129,0.2);color:#6EE7B7;border:1px solid rgba(16,185,129,0.45);font-size:14px;font-weight:800;padding:5px 14px;border-radius:999px;">✅ SOLUCIÓN APLICADA</span>
              <h3 class="display" style="margin:14px 0 8px;font-size:24px;color:#ECFDF5;">{esc(rad["titulo_bueno"])}</h3>
              <p style="margin:0;font-size:17px;color:#CBD5E1;line-height:1.45;">{esc(rad["desc_bueno"])}</p>
            </div>
            <div class="pipe-box">
              <svg viewBox="0 0 420 40" width="100%" height="36">
                <line x1="24" y1="20" x2="396" y2="20" stroke="#10B981" stroke-width="4.5"/>
                <circle cx="24" cy="20" r="8.5" fill="#10B981"/>
                <circle cx="396" cy="20" r="8.5" fill="#10B981"/>
                <circle id="radar-good-dot" cx="24" cy="20" r="7.5" fill="#6EE7B7"/>
              </svg>
            </div>
            <div class="kpi-pair">
              <div class="kpi-mini">
                <div class="mono" style="font-size:13px;color:var(--ink-dim);">{esc(rad["kpi_bueno_1_lbl"])}</div>
                <div class="mono" style="font-size:25px;font-weight:800;color:#34D399;">{esc(rad["kpi_bueno_1_val"])}</div>
              </div>
              <div class="kpi-mini">
                <div class="mono" style="font-size:13px;color:var(--ink-dim);">{esc(rad["kpi_bueno_2_lbl"])}</div>
                <div class="mono" style="font-size:25px;font-weight:800;color:#34D399;">{esc(rad["kpi_bueno_2_val"])}</div>
              </div>
            </div>
          </div>
        </div>"""

    elif arq == "auditoria_checklist":
        aud = escena_norm["auditoria_2d"]
        gates_html = "".join(
            f"""<div class="gate-row" id="gate-{i}">
                  <div>
                    <strong style="font-size:20px;">{esc(chk.get("titulo",""))}</strong>
                    <div style="font-size:16px;color:var(--ink-dim);margin-top:3px;">{esc(chk.get("detalle",""))}</div>
                  </div>
                  <div class="gate-check">✓</div>
                </div>"""
            for i, chk in enumerate(aud["checks"])
        )
        stage_body_html = f"""
        <div class="signoff-grid">
          <div class="gate-list">
            <div>
              <span class="neon-kicker mono" style="margin-bottom:5px;">{esc(escena_norm["kicker_badge"])}</span>
              <h2 class="display" style="margin:0;font-size:31px;">{esc(escena_norm["titulo_escena"])}</h2>
            </div>
            {gates_html}
          </div>
          <div class="bento-card score-card">
            <div class="mono" style="font-size:14.5px;color:#34D399;font-weight:800;">ESTADO DE VALIDACIÓN</div>
            <div class="display mono" id="score-pct" style="font-size:64px;font-weight:700;color:#fff;">0%</div>
            <div class="mono" style="font-size:15px;color:var(--cyan);background:rgba(56,189,248,0.12);padding:8px 16px;border-radius:10px;border:1px solid rgba(56,189,248,0.3);">
              {esc(aud["badge_estado"])}
            </div>
            <div style="font-size:16px;color:var(--ink-dim);">{esc(aud["pie_estado"])}</div>
          </div>
        </div>"""

    else:
        cierre = escena_norm["cierre_2d"]
        cards_outro = "".join(
            f"""<div class="outro-action-card" id="outro-card-{i}">
                  <div class="mono" style="font-size:14px;color:{esc(tc.get('color','#38BDF8'))};font-weight:800;">{esc(tc.get('kicker',''))}</div>
                  <div style="font-size:18px;font-weight:700;margin-top:5px;">{esc(tc.get('titulo',''))}</div>
                </div>"""
            for i, tc in enumerate(cierre["tarjetas"])
        )
        stage_body_html = f"""
        <div class="outro-stage">
          <div class="logo-showcase">
            <svg viewBox="0 0 128 128" width="156" height="156" style="flex-shrink:0;" class="logo-pulse-core">
              <defs>
                <linearGradient id="tcCoreGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stop-color="#38BDF8"/>
                  <stop offset="55%" stop-color="#6366F1"/>
                  <stop offset="100%" stop-color="#10B981"/>
                </linearGradient>
                <clipPath id="clipOutroLogo">
                  <circle cx="64" cy="64" r="30"/>
                </clipPath>
              </defs>
              <g id="logo-orbit-1">
                <circle cx="64" cy="64" r="56" fill="none" stroke="rgba(56,189,248,0.42)" stroke-width="2.4" stroke-dasharray="14 8"/>
              </g>
              <g id="logo-orbit-2">
                <circle cx="64" cy="64" r="45" fill="none" stroke="rgba(52,211,153,0.52)" stroke-width="2.2" stroke-dasharray="8 6"/>
              </g>
              <polygon points="64,22 100,43 100,85 64,106 28,85 28,43" fill="#081024" stroke="url(#tcCoreGrad)" stroke-width="3.4"/>
              <image href="{logo_uri}" x="36" y="36" width="56" height="56" preserveAspectRatio="xMidYMid meet" clip-path="url(#clipOutroLogo)"/>
            </svg>
            <div style="flex:1;position:relative;z-index:2;">
              <div style="display:flex;align-items:center;gap:10px;margin-bottom:8px;">
                <span class="mono" style="background:rgba(16,185,129,0.2);color:#6EE7B7;border:1px solid rgba(16,185,129,0.45);font-size:14.5px;font-weight:800;padding:5px 14px;border-radius:999px;">
                  {esc(cierre["badge_xp"])}
                </span>
              </div>
              <h2 class="display" style="margin:0;font-size:48px;line-height:1.06;letter-spacing:-0.02em;">
                TECNOCORE <span class="grad-text">ACADEMIA</span>
              </h2>
              <p style="margin:10px 0 0;font-size:19px;color:#CBD5E1;line-height:1.45;">
                {esc(cierre["mensaje_final"])}
              </p>
            </div>
          </div>
          <div class="outro-cards-row">
            {cards_outro}
          </div>
        </div>"""

    choreo_json = json.dumps(escena_norm["coreografia_dinamica"], ensure_ascii=False).replace("</", "<\/")
    subtitulo_narr_json = json.dumps(escena_norm["narracion"], ensure_ascii=False).replace("</", "<\/")

    cli_lines_formatted = []
    for ln in escena_norm["consola_2d"]["lineas"]:
        pr = esc(ln.get("prompt", ""))
        cmd = esc(ln.get("comando", ""))
        if ln.get("es_salida"):
            cli_lines_formatted.append(f'<span class="t-ok">{cmd}</span>')
        else:
            cli_lines_formatted.append(f'<span class="t-pr">{pr}</span> <span class="t-vl">{cmd}</span>')
    cli_html_json = json.dumps("\n".join(cli_lines_formatted), ensure_ascii=False).replace("</", "<\/")

    total_frames = max(1, int(math.ceil(duracion_seg * fps)))

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <title>TecnoCore Serie Animada 2D · Escena {num_escena:02d}</title>
  <style>
    :root {{
      --bg-void: #040710;
      --bg-panel: rgba(12, 18, 34, 0.86);
      --border-glass: rgba(148, 163, 184, 0.20);
      --ink: #F8FAFC;
      --ink-dim: #94A3B8;
      --cyan: #38BDF8;
      --blue: #3B82F6;
      --indigo: #6366F1;
      --emerald: #10B981;
      --amber: #F59E0B;
      --rose: #F43F5E;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0;
      width: 1920px;
      height: 1080px;
      overflow: hidden;
      background: #040710;
      color: var(--ink);
      font-family: 'Segoe UI', system-ui, -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
    }}
    .mono {{ font-family: 'Consolas', 'DejaVu Sans Mono', 'Liberation Mono', monospace; }}
    .display {{ font-family: 'Segoe UI', system-ui, -apple-system, sans-serif; }}

    .cinema-stage {{
      position: relative;
      width: 1920px;
      height: 1080px;
      background:
        radial-gradient(circle at 14% 18%, rgba(14, 165, 233, 0.18) 0%, transparent 44%),
        radial-gradient(circle at 86% 78%, rgba(99, 102, 241, 0.20) 0%, transparent 48%),
        radial-gradient(circle at 50% 50%, #0B1124 0%, #040710 100%);
      overflow: hidden;
      display: flex;
      flex-direction: column;
    }}
    .cinema-stage.outro-mode {{
      background:
        radial-gradient(circle at 32% 45%, rgba(14, 165, 233, 0.24) 0%, transparent 50%),
        radial-gradient(circle at 75% 55%, rgba(16, 185, 129, 0.24) 0%, transparent 52%),
        radial-gradient(circle at 50% 50%, #0A1328 0%, #040710 100%);
    }}
    .dot-matrix {{
      position: absolute;
      inset: 0;
      background-image: radial-gradient(rgba(148, 163, 184, 0.16) 1.4px, transparent 1.4px);
      background-size: 36px 36px;
      pointer-events: none;
    }}
    .stage-floor-line {{
      position: absolute;
      left: 3%;
      right: 3%;
      bottom: 112px;
      height: 3px;
      background: linear-gradient(90deg, transparent, rgba(56, 189, 248, 0.42), rgba(99, 102, 241, 0.42), transparent);
      z-index: 4;
    }}

    .hud-top {{
      position: relative;
      z-index: 15;
      padding: 18px 38px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      border-bottom: 1.5px solid var(--border-glass);
      background: rgba(6, 10, 20, 0.78);
    }}
    .brand-chip {{
      display: flex;
      align-items: center;
      gap: 14px;
      font-weight: 800;
      font-size: 16px;
      letter-spacing: 0.04em;
    }}
    .brand-tri {{
      width: 36px;
      height: 36px;
      border-radius: 10px;
      background: rgba(56, 189, 248, 0.14);
      border: 1.5px solid rgba(56, 189, 248, 0.45);
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }}
    .brand-tri img {{
      width: 28px;
      height: 28px;
      object-fit: contain;
    }}
    .chapter-rail {{
      display: flex;
      align-items: center;
      gap: 10px;
    }}
    .chap-pill {{
      font-size: 14.5px;
      font-weight: 700;
      padding: 6px 15px;
      border-radius: 999px;
      border: 1.5px solid rgba(148, 163, 184, 0.22);
      background: rgba(15, 23, 42, 0.68);
      color: #64748B;
    }}
    .chap-pill.done {{
      border-color: rgba(16, 185, 129, 0.5);
      background: rgba(16, 185, 129, 0.16);
      color: #34D399;
    }}
    .chap-pill.active {{
      border-color: var(--cyan);
      background: rgba(56, 189, 248, 0.22);
      color: #FFFFFF;
      box-shadow: 0 0 20px rgba(56, 189, 248, 0.30);
    }}
    .hud-counter {{
      font-size: 15px;
      font-weight: 800;
      color: var(--cyan);
      background: rgba(56, 189, 248, 0.14);
      border: 1.5px solid rgba(56, 189, 248, 0.38);
      padding: 6px 15px;
      border-radius: 10px;
    }}

    .stage-main {{
      position: relative;
      z-index: 6;
      flex: 1;
      padding: 24px 48px 132px 48px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      overflow: hidden;
    }}
    .bento-card {{
      background: var(--bg-panel);
      border: 1.5px solid var(--border-glass);
      border-radius: 24px;
      box-shadow: 0 22px 52px rgba(0, 0, 0, 0.45);
    }}

    .hero-bento {{
      display: grid;
      grid-template-columns: 1.35fr 0.65fr;
      gap: 26px;
      height: 100%;
      align-items: center;
    }}
    .neon-kicker {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      background: rgba(56, 189, 248, 0.14);
      border: 1.5px solid rgba(56, 189, 248, 0.42);
      color: var(--cyan);
      font-size: 15px;
      font-weight: 800;
      padding: 6px 16px;
      border-radius: 999px;
      margin-bottom: 14px;
    }}
    .hero-h1 {{
      margin: 0 0 14px;
      font-size: 48px;
      line-height: 1.1;
      font-weight: 800;
      letter-spacing: -0.02em;
    }}
    .grad-text {{
      background: linear-gradient(90deg, #38BDF8, #818CF8, #34D399);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }}
    .hero-lead {{
      margin: 0 0 20px;
      font-size: 19px;
      line-height: 1.5;
      color: var(--ink-dim);
      max-width: 920px;
    }}
    .vlsm-visualizer {{
      padding: 18px 22px;
      margin-bottom: 18px;
      border-color: rgba(56, 189, 248, 0.36);
      max-width: 960px;
    }}
    .vlsm-bar {{
      display: flex;
      height: 48px;
      border-radius: 12px;
      overflow: hidden;
      gap: 7px;
      margin-top: 10px;
      background: rgba(15, 23, 42, 0.94);
      padding: 4px;
      border: 1.5px solid rgba(148, 163, 184, 0.22);
    }}
    .vlsm-seg {{
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 14.5px;
      font-weight: 800;
      border-radius: 8px;
      color: #fff;
      padding: 0 8px;
      text-align: center;
    }}
    .vlsm-seg.stolen {{
      background: rgba(56, 189, 248, 0.08) !important;
      border: 2px dashed rgba(56, 189, 248, 0.65);
      color: rgba(125, 211, 252, 0.72);
    }}
    .mission-grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 13px;
      max-width: 960px;
    }}
    .m-chip {{
      background: rgba(15, 23, 42, 0.78);
      border: 1.5px solid var(--border-glass);
      border-radius: 15px;
      padding: 13px 16px;
      display: flex;
      align-items: center;
      gap: 12px;
      font-size: 16.5px;
      font-weight: 700;
    }}
    .m-idx {{
      width: 32px;
      height: 32px;
      border-radius: 9px;
      background: rgba(56, 189, 248, 0.18);
      color: var(--cyan);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 14px;
      font-weight: 800;
      flex-shrink: 0;
    }}
    .spec-tower {{
      padding: 24px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 14px;
      border-color: rgba(56, 189, 248, 0.30);
    }}
    .spec-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding-bottom: 12px;
      border-bottom: 1px solid rgba(148, 163, 184, 0.15);
      font-size: 16.5px;
    }}
    .spec-row:last-child {{ border-bottom: none; padding-bottom: 0; }}

    .topo-wrap {{
      display: flex;
      flex-direction: column;
      gap: 16px;
      height: 100%;
      justify-content: center;
    }}
    .topo-stage-card {{
      padding: 18px 26px;
      border-color: rgba(56, 189, 248, 0.28);
    }}
    .frame-bar {{
      padding: 14px 22px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      background: rgba(8, 13, 26, 0.94);
    }}
    .frame-fields {{
      display: flex;
      gap: 9px;
      flex: 1;
    }}
    .f-bit {{
      flex: 1;
      background: rgba(30, 41, 59, 0.70);
      border: 1.5px solid rgba(148, 163, 184, 0.22);
      border-radius: 11px;
      padding: 9px 8px;
      text-align: center;
      font-size: 14.5px;
      font-weight: 700;
    }}
    .f-bit.vlan-tag {{
      background: rgba(14, 165, 233, 0.26);
      border: 2px solid var(--cyan);
      color: #7DD3FC;
      box-shadow: 0 0 22px rgba(56, 189, 248, 0.40);
    }}

    .cli-split {{
      display: grid;
      grid-template-columns: 1.22fr 0.78fr;
      gap: 24px;
      height: 100%;
      align-items: stretch;
    }}
    .ios-box {{
      background: #060A14;
      border: 2px solid rgba(56, 189, 248, 0.38);
      border-radius: 24px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
      box-shadow: 0 24px 56px rgba(0, 0, 0, 0.58);
    }}
    .ios-top {{
      background: #0F172A;
      padding: 13px 22px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      border-bottom: 1.5px solid rgba(148, 163, 184, 0.18);
    }}
    .mac-dots {{ display: flex; gap: 8px; }}
    .mac-dots span {{ width: 14px; height: 14px; border-radius: 50%; }}
    .ios-screen {{
      padding: 20px 24px;
      font-family: 'Consolas', 'DejaVu Sans Mono', monospace;
      font-size: 17px;
      line-height: 1.65;
      color: #E2E8F0;
      white-space: pre-wrap;
      overflow: hidden;
    }}
    .t-pr {{ color: #38BDF8; font-weight: 700; }}
    .t-vl {{ color: #34D399; }}
    .t-ok {{ color: #4ADE80; font-weight: 700; }}
    .caret {{
      display: inline-block;
      width: 11px;
      height: 19px;
      background: var(--cyan);
      vertical-align: middle;
    }}
    .rib-panel {{
      padding: 20px 24px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 12px;
    }}
    .route-entry {{
      background: rgba(15, 23, 42, 0.88);
      border: 1.5px solid rgba(148, 163, 184, 0.18);
      border-left: 6px solid #334155;
      border-radius: 14px;
      padding: 13px 16px;
      font-size: 16px;
      opacity: 0.35;
      transform: translateX(10px);
    }}
    .route-entry.learned {{
      opacity: 1;
      transform: translateX(0);
      border-left-color: var(--emerald);
      background: rgba(16, 185, 129, 0.14);
    }}

    .radar-split {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 24px;
      height: 100%;
      align-items: stretch;
    }}
    .radar-card {{
      border-radius: 24px;
      padding: 22px 26px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }}
    .radar-bad {{
      background: rgba(45, 12, 22, 0.72);
      border: 2px solid rgba(244, 63, 94, 0.48);
    }}
    .radar-good {{
      background: rgba(10, 38, 30, 0.72);
      border: 2px solid rgba(16, 185, 129, 0.48);
    }}
    .pipe-box {{
      background: rgba(6, 10, 20, 0.82);
      border: 1.5px solid rgba(148, 163, 184, 0.18);
      border-radius: 16px;
      padding: 12px 18px;
    }}
    .kpi-pair {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
    }}
    .kpi-mini {{
      background: rgba(6, 10, 20, 0.78);
      border: 1.5px solid rgba(148, 163, 184, 0.18);
      border-radius: 15px;
      padding: 12px;
      text-align: center;
    }}

    .signoff-grid {{
      display: grid;
      grid-template-columns: 1.35fr 0.65fr;
      gap: 26px;
      height: 100%;
      align-items: center;
    }}
    .gate-list {{
      display: flex;
      flex-direction: column;
      gap: 15px;
    }}
    .gate-row {{
      background: var(--bg-panel);
      border: 1.5px solid var(--border-glass);
      border-radius: 18px;
      padding: 16px 22px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }}
    .gate-row.verified {{
      border-color: rgba(16, 185, 129, 0.60);
      background: rgba(16, 185, 129, 0.15);
      transform: translateX(6px);
    }}
    .gate-check {{
      width: 38px;
      height: 38px;
      border-radius: 11px;
      border: 2px solid #475569;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 800;
      font-size: 20px;
      color: transparent;
      flex-shrink: 0;
    }}
    .gate-row.verified .gate-check {{
      background: var(--emerald);
      border-color: var(--emerald);
      color: #fff;
      box-shadow: 0 0 18px rgba(16, 185, 129, 0.55);
    }}
    .score-card {{
      padding: 26px;
      text-align: center;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 14px;
      border-color: rgba(16, 185, 129, 0.45);
    }}

    .outro-stage {{
      height: 100%;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 22px;
      max-width: 1180px;
    }}
    .logo-showcase {{
      background: linear-gradient(135deg, rgba(14, 23, 45, 0.92), rgba(10, 16, 32, 0.96));
      border: 2px solid rgba(56, 189, 248, 0.46);
      border-radius: 30px;
      padding: 28px 36px;
      display: flex;
      align-items: center;
      gap: 30px;
      box-shadow: 0 28px 72px rgba(0, 0, 0, 0.58), 0 0 48px rgba(56, 189, 248, 0.16);
    }}
    .outro-cards-row {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 16px;
    }}
    .outro-action-card {{
      background: rgba(13, 20, 38, 0.88);
      border: 1.5px solid rgba(148, 163, 184, 0.24);
      border-radius: 20px;
      padding: 18px 20px;
    }}
    .outro-action-card.lit {{
      border-color: #34D399;
      background: rgba(16, 185, 129, 0.16);
      transform: translateY(-4px);
      box-shadow: 0 12px 28px rgba(16, 185, 129, 0.22);
    }}
    .spark {{
      position: absolute;
      width: 9px;
      height: 9px;
      border-radius: 50%;
      pointer-events: none;
    }}

    .cartoon-actor {{
      position: absolute;
      left: 75%;
      bottom: 112px;
      width: 310px;
      height: 360px;
      transform: translate(-50%, 0px);
      z-index: 20;
    }}
    .actor-ground-shadow {{
      position: absolute;
      left: 75%;
      bottom: 100px;
      width: 156px;
      height: 24px;
      transform: translateX(-50%);
      border-radius: 50%;
      background: radial-gradient(circle, rgba(56, 189, 248, 0.58) 0%, rgba(14, 165, 233, 0.20) 55%, transparent 75%);
      z-index: 18;
    }}
    .actor-action-tag {{
      position: absolute;
      top: -16px;
      left: 50%;
      transform: translateX(-50%);
      background: rgba(8, 13, 26, 0.95);
      border: 1.5px solid rgba(56, 189, 248, 0.62);
      color: #7DD3FC;
      font-size: 14px;
      font-weight: 800;
      padding: 5px 14px;
      border-radius: 999px;
      white-space: nowrap;
      box-shadow: 0 0 20px rgba(56, 189, 248, 0.38);
    }}

    .subtitle-bar {{
      position: absolute;
      left: 50%;
      bottom: 22px;
      transform: translateX(-50%);
      z-index: 25;
      width: 1280px;
      background: rgba(6, 10, 20, 0.94);
      border: 1.5px solid rgba(56, 189, 248, 0.40);
      border-radius: 18px;
      padding: 13px 28px;
      text-align: center;
      font-size: 23px;
      font-weight: 700;
      line-height: 1.38;
      box-shadow: 0 18px 44px rgba(0, 0, 0, 0.72);
    }}
    .w-tok {{ color: #94A3B8; }}
    .w-tok.on {{
      color: #FFFFFF;
      text-shadow: 0 0 16px rgba(56, 189, 248, 0.65);
    }}
    .w-tok.now {{ color: #38BDF8; }}

    .progress-rail {{
      position: absolute;
      left: 0;
      right: 0;
      bottom: 0;
      height: 6px;
      background: rgba(255, 255, 255, 0.08);
      z-index: 30;
    }}
    .progress-fill {{
      height: 100%;
      width: 0%;
      background: linear-gradient(90deg, #38BDF8, #818CF8, #10B981);
    }}
  </style>
</head>
<body>
  <div class="{stage_cls}" id="cinema-stage">
    <div class="dot-matrix"></div>
    <div class="stage-floor-line"></div>

    <span class="spark" id="spark-0" style="left:16%;bottom:24%;background:#38BDF8;"></span>
    <span class="spark" id="spark-1" style="left:32%;bottom:18%;background:#34D399;"></span>
    <span class="spark" id="spark-2" style="left:52%;bottom:22%;background:#818CF8;"></span>
    <span class="spark" id="spark-3" style="left:70%;bottom:20%;background:#38BDF8;"></span>
    <span class="spark" id="spark-4" style="left:84%;bottom:26%;background:#34D399;"></span>

    <header class="hud-top">
      <div class="brand-chip mono">
        <span class="brand-tri">
          <img src="{logo_uri}" alt="TC">
        </span>
        <span>TECNOCORE ACADEMIA · {esc(titulo_tema_corto.upper())}</span>
      </div>

      <div class="chapter-rail">
        {chap_rail_str}
      </div>

      <span class="hud-counter mono">{hud_counter_txt}</span>
    </header>

    <div class="stage-main">
      {stage_body_html}
    </div>

    <div class="actor-ground-shadow" id="actor-shadow"></div>

    <div class="cartoon-actor" id="cartoon-actor">
      <div class="actor-action-tag mono" id="actor-tag">🏃 EN ESCENA</div>
      <svg viewBox="0 0 220 265" width="310" height="360" id="actor-svg">
        <defs>
          <linearGradient id="propBlue" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="#0284C7"/>
            <stop offset="100%" stop-color="#2563EB"/>
          </linearGradient>
          <linearGradient id="propGreen" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="#10B981"/>
            <stop offset="100%" stop-color="#059669"/>
          </linearGradient>
          <clipPath id="clipChestLogo">
            <rect x="112" y="121" width="12" height="12" rx="3"/>
          </clipPath>
        </defs>

        <g id="actor-flip-group" transform="translate(110, 0) scale(1, 1) translate(-110, 0)">
          <g id="actor-squash-group" transform="translate(110, 255) scale(1, 1) translate(-110, -255)">

            <g id="back-arm" transform="rotate(0, 96, 108)">
              <path d="M96 108 L76 132 L86 140 L104 118 Z" fill="#0B0F19" stroke="#1E293B" stroke-width="1.2"/>
              <circle cx="80" cy="137" r="7.5" fill="#E5B089"/>
            </g>

            <g id="back-leg" transform="rotate(0, 102, 178)">
              <path d="M94 176 L92 242 L108 242 L110 176 Z" fill="#111827"/>
              <path d="M89 242 C89 235, 114 235, 116 242 L118 251 L88 251 Z" fill="#E2E8F0"/>
              <rect x="88" y="249" width="30" height="4.2" rx="2" fill="#334155"/>
            </g>

            <g id="front-leg" transform="rotate(0, 116, 178)">
              <path d="M108 176 L108 242 L124 242 L124 176 Z" fill="#1E293B"/>
              <path d="M105 242 C105 235, 130 235, 132 242 L134 251 L104 251 Z" fill="#FFFFFF"/>
              <rect x="104" y="249" width="30" height="4.2" rx="2" fill="#334155"/>
            </g>

            <g id="torso-group">
              <rect x="86" y="102" width="48" height="78" rx="15" fill="#0F141F" stroke="#263147" stroke-width="1.3"/>
              <path d="M106 102 L126 102 L124 180 L106 180 Z" fill="#F8FAFC"/>
              <image href="{logo_uri}" x="112" y="121" width="12" height="12" preserveAspectRatio="xMidYMid meet" clip-path="url(#clipChestLogo)"/>
            </g>

            <g id="head-group" transform="rotate(0, 110, 94)">
              <rect x="103" y="88" width="14" height="15" rx="5" fill="#EDB78E"/>
              <circle cx="88" cy="65" r="7" fill="#EDB78E"/>
              <rect x="87" y="33" width="54" height="58" rx="26" fill="#F7C59F"/>
              <path d="M85 56 C83 34, 97 22, 116 24 C124 18, 136 20, 138 28 C144 31, 145 41, 141 51 C136 42, 126 39, 112 40 C98 41, 90 45, 85 56 Z" fill="#181512"/>
              <g id="orig-eyes">
                <circle cx="114" cy="65" r="4" fill="#141824"/>
                <circle cx="132" cy="65" r="4" fill="#141824"/>
              </g>
              <g id="orig-mouth">
                <path d="M116 77 Q123 83 130 77" fill="none" stroke="#141824" stroke-width="2.5" stroke-linecap="round"/>
              </g>
            </g>

            <g id="front-arm" transform="rotate(0, 112, 110)">
              <path d="M108 106 L146 112 L144 124 L106 120 Z" fill="#0F141F" stroke="#263147" stroke-width="1.2"/>
              <g id="hand-normal">
                <circle cx="150" cy="118" r="8" fill="#F7C59F"/>
              </g>
              <g id="hand-point" style="display:none;">
                <circle cx="149" cy="118" r="7.5" fill="#F7C59F"/>
                <rect x="152" y="113" width="16" height="5.5" rx="2.7" fill="#F7C59F"/>
                <circle id="finger-ring" cx="172" cy="115.5" r="6" fill="none" stroke="#38BDF8" stroke-width="2"/>
                <circle cx="172" cy="115.5" r="2.8" fill="#FFFFFF"/>
              </g>
            </g>

            <g id="carried-item" style="display:none;"></g>
          </g>
        </g>
      </svg>
    </div>

    <div class="subtitle-bar" id="sub-bar"></div>

    <div class="progress-rail">
      <div class="progress-fill" id="prog-fill"></div>
    </div>
  </div>

<script>
  const ARQUETIPO = "{arq}";
  const IS_OUTRO = {str(is_outro).lower()};
  const FPS = {fps};
  const TOTAL_FRAMES = {total_frames};
  const DURACION = {duracion_seg:.3f};
  const NARRACION = {subtitulo_narr_json};
  const CLI_FULL = {cli_html_json};
  const KEYS = {choreo_json};

  function escHtml(s) {{
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }}

  function buildPropSvg(propType, titulo, subtitulo) {{
    const t = escHtml(titulo || "PIEZA 2D");
    const sub = escHtml(subtitulo || "TecnoCore");
    if (propType === "bloque_extraido") {{
      return `
        <g transform="translate(132, 88)">
          <rect x="0" y="0" width="88" height="44" rx="10" fill="url(#propBlue)" stroke="#FFFFFF" stroke-width="2"/>
          <text x="44" y="18" text-anchor="middle" fill="#FFFFFF" font-family="monospace" font-size="9" font-weight="800">${{t}}</text>
          <text x="44" y="33" text-anchor="middle" fill="#E0F2FE" font-family="monospace" font-size="8" font-weight="700">${{sub}}</text>
        </g>`;
    }}
    if (propType === "capsula_dato") {{
      return `
        <g transform="translate(134, 90)">
          <rect x="0" y="0" width="86" height="38" rx="19" fill="#081226" stroke="#38BDF8" stroke-width="2.2"/>
          <circle cx="19" cy="19" r="9" fill="#38BDF8"/>
          <text x="19" y="22" text-anchor="middle" fill="#040710" font-family="monospace" font-size="8.5" font-weight="800">2D</text>
          <text x="55" y="17" text-anchor="middle" fill="#FFFFFF" font-family="monospace" font-size="8" font-weight="800">${{t}}</text>
          <text x="55" y="28" text-anchor="middle" fill="#34D399" font-family="monospace" font-size="7.5">${{sub}}</text>
        </g>`;
    }}
    if (propType === "parche_verde") {{
      return `
        <g transform="translate(136, 86)">
          <rect x="0" y="0" width="84" height="40" rx="10" fill="url(#propGreen)" stroke="#FFFFFF" stroke-width="1.8"/>
          <text x="42" y="17" text-anchor="middle" fill="#FFFFFF" font-family="monospace" font-size="8.5" font-weight="800">${{t}}</text>
          <text x="42" y="30" text-anchor="middle" fill="#ECFDF5" font-family="monospace" font-size="8">${{sub}}</text>
        </g>`;
    }}
    if (propType === "trofeo_xp") {{
      return `
        <g transform="translate(138, 76)">
          <polygon points="36,0 66,17 66,50 36,67 6,50 6,17" fill="#081024" stroke="#34D399" stroke-width="2.5"/>
          <polygon points="28,19 50,33 28,47" fill="url(#propGreen)"/>
          <text x="36" y="60" text-anchor="middle" fill="#6EE7B7" font-family="monospace" font-size="8" font-weight="800">${{t}}</text>
        </g>`;
    }}
    return "";
  }}

  const MOUTHS = [
    `<path d="M116 77 Q123 83 130 77" fill="none" stroke="#141824" stroke-width="2.5" stroke-linecap="round"/>`,
    `<ellipse cx="123" cy="78" rx="5.5" ry="3.8" fill="#991B1B" stroke="#141824" stroke-width="1.6"/>`,
    `<path d="M115 76 Q123 85 131 76 Z" fill="#991B1B" stroke="#141824" stroke-width="1.6"/>`,
    `<ellipse cx="123" cy="78" rx="4" ry="4.6" fill="#991B1B" stroke="#141824" stroke-width="1.6"/>`
  ];
  const SMILE_OUTRO = `<path d="M114 75 Q123 86 132 75 Z" fill="#FFFFFF" stroke="#141824" stroke-width="2" stroke-linejoin="round"/>`;

  function sliceHtml(htmlStr, ratio) {{
    const tokens = htmlStr.match(/(<[^>]+>|[^<])/g) || [];
    const totalChars = tokens.filter(t => !t.startsWith("<")).length;
    const limit = Math.max(1, Math.floor(totalChars * ratio));
    let count = 0;
    let out = "";
    for (const tk of tokens) {{
      if (tk.startsWith("<")) {{
        out += tk;
      }} else if (count < limit) {{
        out += tk;
        count++;
      }}
    }}
    return out;
  }}

  function evalActorState(p) {{
    let k0 = KEYS[0];
    let k1 = KEYS[KEYS.length - 1];
    for (let i = 0; i < KEYS.length - 1; i++) {{
      if (p >= KEYS[i].t && p <= KEYS[i + 1].t) {{
        k0 = KEYS[i];
        k1 = KEYS[i + 1];
        break;
      }}
    }}
    const span = Math.max(0.0001, k1.t - k0.t);
    const localT = Math.max(0, Math.min(1, (p - k0.t) / span));
    const ease = localT * localT * (3 - 2 * localT);
    const jumpArc = Math.sin(Math.PI * localT) * (k1.jump || 0);
    const useNext = localT >= 0.25;
    const activeK = useNext ? k1 : k0;

    return {{
      x: k0.x + (k1.x - k0.x) * ease,
      y: k0.y + (k1.y - k0.y) * ease + jumpArc,
      facing: localT < 0.15 ? k0.facing : k1.facing,
      mode: activeK.mode,
      armAngle: k0.armAngle + (k1.armAngle - k0.armAngle) * ease,
      prop: activeK.prop,
      prop_titulo: activeK.prop_titulo,
      prop_subtitulo: activeK.prop_subtitulo,
      tag: activeK.tag,
      evento: activeK.evento_escena,
      vx: Math.abs(k1.x - k0.x) / span
    }};
  }}

  const WORDS = NARRACION.split(/\s+/).filter(Boolean);

  window.seekToFrame = function(frameIdx) {{
    const clampedFrame = Math.max(0, Math.min(TOTAL_FRAMES - 1, frameIdx));
    const t = clampedFrame / Math.max(1, FPS);
    const p = Math.min(0.9999, t / Math.max(0.1, DURACION));

    if (WORDS.length > 0) {{
      const curWord = Math.min(WORDS.length - 1, Math.floor(p * WORDS.length));
      const ventana = 15;
      const startW = Math.floor(curWord / ventana) * ventana;
      const sliceW = WORDS.slice(startW, startW + ventana);
      document.getElementById("sub-bar").innerHTML = sliceW.map((w, idx) => {{
        const gIdx = startW + idx;
        const cls = gIdx === curWord ? "w-tok now" : (gIdx < curWord ? "w-tok on" : "w-tok");
        return `<span class="${{cls}}">${{escHtml(w)}}</span>`;
      }}).join(" ");
    }}

    document.getElementById("prog-fill").style.width = `${{(p * 100).toFixed(2)}}%`;

    const mouthEl = document.getElementById("orig-mouth");
    if (mouthEl) {{
      if (IS_OUTRO && p > 0.78) {{
        mouthEl.innerHTML = SMILE_OUTRO;
      }} else {{
        const mIdx = Math.floor(t * 8.5) % MOUTHS.length;
        mouthEl.innerHTML = MOUTHS[mIdx];
      }}
    }}
    const eyesEl = document.getElementById("orig-eyes");
    if (eyesEl) {{
      const blinkCycle = t % 3.8;
      const syEye = blinkCycle > 3.65 ? 0.12 : 1.0;
      eyesEl.setAttribute("transform", `translate(0, 65) scale(1, ${{syEye}}) translate(0, -65)`);
    }}

    const st = evalActorState(p);
    const actorEl = document.getElementById("cartoon-actor");
    const shadowEl = document.getElementById("actor-shadow");
    const bottomPx = 112 + st.y * 1.45;

    actorEl.style.left = `${{st.x.toFixed(2)}}%`;
    actorEl.style.bottom = `${{bottomPx.toFixed(1)}}px`;

    const shadowScale = Math.max(0.35, 1 - (st.y * 1.45) / 340);
    shadowEl.style.left = `${{st.x.toFixed(2)}}%`;
    shadowEl.style.transform = `translateX(-50%) scale(${{shadowScale.toFixed(3)}})`;
    shadowEl.style.opacity = `${{shadowScale.toFixed(3)}}`;

    document.getElementById("actor-tag").textContent = st.tag;
    document.getElementById("actor-flip-group").setAttribute(
      "transform",
      `translate(110, 0) scale(${{st.facing}}, 1) translate(-110, 0)`
    );

    const isAirborne = st.y > 12;
    const isMoving = st.vx > 14 && !isAirborne && st.mode === "walk";
    let sx = 1, sy = 1;
    if (isAirborne) {{
      sx = 0.94; sy = 1.07;
    }} else if (isMoving) {{
      const bounce = Math.abs(Math.sin(t * 14));
      sx = 1 + bounce * 0.04; sy = 1 - bounce * 0.04;
    }} else {{
      const idleBreathe = Math.sin(t * 4.5) * 0.02;
      sx = 1 - idleBreathe; sy = 1 + idleBreathe;
    }}
    document.getElementById("actor-squash-group").setAttribute(
      "transform",
      `translate(110, 255) scale(${{sx.toFixed(3)}}, ${{sy.toFixed(3)}}) translate(-110, -255)`
    );

    const frontLeg = document.getElementById("front-leg");
    const backLeg = document.getElementById("back-leg");
    if (isAirborne) {{
      frontLeg.setAttribute("transform", "rotate(-26, 116, 178)");
      backLeg.setAttribute("transform", "rotate(24, 102, 178)");
    }} else if (isMoving) {{
      const stride = Math.sin(t * 15) * 32;
      frontLeg.setAttribute("transform", `rotate(${{stride.toFixed(1)}}, 116, 178)`);
      backLeg.setAttribute("transform", `rotate(${{(-stride).toFixed(1)}}, 102, 178)`);
    }} else {{
      frontLeg.setAttribute("transform", "rotate(0, 116, 178)");
      backLeg.setAttribute("transform", "rotate(0, 102, 178)");
    }}

    const frontArm = document.getElementById("front-arm");
    const backArm = document.getElementById("back-arm");
    const handNormal = document.getElementById("hand-normal");
    const handPoint = document.getElementById("hand-point");
    const carriedBox = document.getElementById("carried-item");
    const gestureWave = Math.sin(t * 6.5) * 6;

    if (st.mode === "point") {{
      handNormal.style.display = "none";
      handPoint.style.display = "block";
      const ringR = 5 + Math.abs(Math.sin(t * 8)) * 5;
      document.getElementById("finger-ring").setAttribute("r", ringR.toFixed(1));
      frontArm.setAttribute("transform", `rotate(${{(st.armAngle + gestureWave * 0.6).toFixed(1)}}, 112, 110)`);
      backArm.setAttribute("transform", `rotate(${{(12 - gestureWave).toFixed(1)}}, 96, 108)`);
    }} else if (st.mode === "carry" || st.mode === "celebrate") {{
      handNormal.style.display = "block";
      handPoint.style.display = "none";
      const celebWave = st.mode === "celebrate" ? Math.sin(t * 10) * 14 : gestureWave * 0.5;
      frontArm.setAttribute("transform", `rotate(${{(st.armAngle + celebWave).toFixed(1)}}, 112, 110)`);
      backArm.setAttribute("transform", `rotate(${{(-22 - celebWave).toFixed(1)}}, 96, 108)`);
    }} else {{
      handNormal.style.display = "block";
      handPoint.style.display = "none";
      const walkSwing = isMoving ? -Math.sin(t * 15) * 28 : gestureWave;
      frontArm.setAttribute("transform", `rotate(${{walkSwing.toFixed(1)}}, 112, 110)`);
      backArm.setAttribute("transform", `rotate(${{(-walkSwing).toFixed(1)}}, 96, 108)`);
    }}

    if (st.prop && st.prop !== "none") {{
      const propKey = `${{st.prop}}|${{st.prop_titulo}}|${{st.prop_subtitulo}}`;
      if (carriedBox.dataset.key !== propKey) {{
        carriedBox.innerHTML = buildPropSvg(st.prop, st.prop_titulo, st.prop_subtitulo);
        carriedBox.dataset.key = propKey;
      }}
      carriedBox.style.display = "block";
      const bobY = Math.sin(t * 7) * 3;
      carriedBox.setAttribute("transform", `translate(0, ${{bobY.toFixed(1)}})`);
    }} else {{
      carriedBox.style.display = "none";
    }}

    const vlsmSeg = document.getElementById("vlsm-target-seg");
    if (vlsmSeg) {{
      const stolen = (st.evento === "robar_bloque_0") || (st.prop === "bloque_extraido");
      vlsmSeg.classList.toggle("stolen", stolen);
      vlsmSeg.textContent = stolen ? "[ En mano de Carlos ]" : (vlsmSeg.dataset.orig || "Bloque 1");
    }}

    if (ARQUETIPO === "diagrama_flujo") {{
      const u0 = (t * 0.52) % 1.0;
      const u1 = ((t + 0.7) * 0.44) % 1.0;
      const u2 = ((t + 1.1) * 0.48) % 1.0;
      const interp3 = (u, pts) => u < 0.45
        ? [pts[0][0] + (pts[1][0]-pts[0][0])*(u/0.45), pts[0][1] + (pts[1][1]-pts[0][1])*(u/0.45)]
        : [pts[1][0] + (pts[2][0]-pts[1][0])*((u-0.45)/0.55), pts[1][1] + (pts[2][1]-pts[1][1])*((u-0.45)/0.55)];
      const [x0, y0] = interp3(u0, [[250,68],[560,142],[915,142]]);
      const [x1, y1] = interp3(u1, [[250,216],[560,142],[915,142]]);
      const [x2, y2] = interp3(u2, [[915,142],[560,142],[250,68]]);
      document.getElementById("pkt-flow-0").setAttribute("cx", x0.toFixed(1));
      document.getElementById("pkt-flow-0").setAttribute("cy", y0.toFixed(1));
      document.getElementById("pkt-flow-1").setAttribute("cx", x1.toFixed(1));
      document.getElementById("pkt-flow-1").setAttribute("cy", y1.toFixed(1));
      document.getElementById("pkt-flow-2").setAttribute("cx", x2.toFixed(1));
      document.getElementById("pkt-flow-2").setAttribute("cy", y2.toFixed(1));
    }}

    if (ARQUETIPO === "consola_rib") {{
      const caret = (Math.floor(t * 2.5) % 2 === 0) ? '<span class="caret"></span>' : '';
      document.getElementById("cli-screen").innerHTML = sliceHtml(CLI_FULL, Math.min(1, p * 1.15)) + " " + caret;
      [0, 1, 2].forEach(r => {{
        const elRt = document.getElementById(`rt-${{r}}`);
        if (elRt) elRt.classList.toggle("learned", p >= (r + 0.65) / 3.5);
      }});
    }}

    if (ARQUETIPO === "radar_incidencia") {{
      const dotGood = document.getElementById("radar-good-dot");
      if (dotGood) {{
        const ug = (t * 0.72) % 1.0;
        dotGood.setAttribute("cx", (24 + (396 - 24) * ug).toFixed(1));
      }}
    }}

    if (ARQUETIPO === "auditoria_checklist") {{
      let okCount = 0;
      [0, 1, 2].forEach(g => {{
        const active = p >= g * 0.30 + 0.08;
        if (active) okCount++;
        const elG = document.getElementById(`gate-${{g}}`);
        if (elG) elG.classList.toggle("verified", active);
      }});
      const pct = Math.min(100, Math.round((okCount / 3) * 100));
      const scEl = document.getElementById("score-pct");
      if (scEl) scEl.textContent = `${{pct}}%`;
    }}

    if (IS_OUTRO) {{
      [0, 1, 2].forEach(c => {{
        const cardEl = document.getElementById(`outro-card-${{c}}`);
        if (cardEl) cardEl.classList.toggle("lit", p >= (c + 0.25) / 3.2);
      }});
      const orb1 = document.getElementById("logo-orbit-1");
      const orb2 = document.getElementById("logo-orbit-2");
      if (orb1) orb1.setAttribute("transform", `rotate(${{(t * 26).toFixed(1)}} 64 64)`);
      if (orb2) orb2.setAttribute("transform", `rotate(${{(-t * 38).toFixed(1)}} 64 64)`);
      [0, 1, 2, 3, 4].forEach(s => {{
        const sp = document.getElementById(`spark-${{s}}`);
        if (sp) {{
          const ph = ((t * 0.32) + s * 0.21) % 1.0;
          sp.style.opacity = (Math.sin(Math.PI * ph) * 0.9).toFixed(2);
          sp.style.transform = `translateY(${{(-ph * 130).toFixed(1)}}px) scale(${{(0.6 + ph * 0.7).toFixed(2)}})`;
        }}
      }});
    }}
  }};

  window.seekToFrame(0);
</script>
</body>
</html>"""

# ==============================================================================
# 9. MOTOR DE AUDIO (EDGE-TTS + FALLBACK GTTS) Y RENDERIZADO PLAYWRIGHT + FFMPEG
# ==============================================================================

async def _sintetizar_audio_async(texto: str, ruta_mp3: Path, voz: str) -> None:
    import edge_tts
    communicate = edge_tts.Communicate(texto, voz)
    await communicate.save(str(ruta_mp3))


def _obtener_duracion_ffprobe(ruta_mp3: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(ruta_mp3),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    dur = float(res.stdout.strip())
    if dur <= 0.1:
        raise ValueError(f"Duración inválida detectada en {ruta_mp3}: {dur}")
    return dur


def generar_audio_escena(texto: str, ruta_mp3: Path, voz: str = TTS_VOICE) -> float:
    texto_limpio = re.sub(r"[*_`#]+", "", str(texto)).strip()
    if not texto_limpio:
        texto_limpio = "Continuamos explicando paso a paso los conceptos clave de esta lección en TecnoCore Academia."

    ultimo_err = None
    for intento in range(1, 5):
        try:
            asyncio.run(_sintetizar_audio_async(texto_limpio, ruta_mp3, voz))
            if ruta_mp3.exists() and ruta_mp3.stat().st_size > 512:
                return _obtener_duracion_ffprobe(ruta_mp3)
        except Exception as e:
            ultimo_err = e
            log.warning(f"   ⚠️ Reintento {intento}/4 en edge-tts: {e}")
            time.sleep(1.5 * intento)

    try:
        from gtts import gTTS
        log.warning("   🔄 Activando voz de respaldo gTTS (es) para esta escena...")
        tts = gTTS(text=texto_limpio, lang="es", slow=False)
        tts.save(str(ruta_mp3))
        if ruta_mp3.exists() and ruta_mp3.stat().st_size > 512:
            return _obtener_duracion_ffprobe(ruta_mp3)
    except Exception as e_gtts:
        raise RuntimeError(f"Fallaron tanto edge-tts ({ultimo_err}) como gTTS ({e_gtts}).") from e_gtts

    raise RuntimeError(f"No se pudo generar el audio MP3: {ultimo_err}")


def detectar_codec_video() -> str:
    try:
        res = subprocess.run(["ffmpeg", "-encoders"], capture_output=True, text=True)
        if "h264_amf" in res.stdout:
            return "h264_amf"
    except Exception:
        pass
    return "libx264"


def renderizar_escena_worker(args: Tuple[int, str, str, str, float, int]) -> Tuple[int, str]:
    idx, html_str, ruta_mp3_str, ruta_mp4_escena_str, duracion, fps = args
    from playwright.sync_api import sync_playwright

    total_frames = max(1, int(math.ceil(duracion * fps)))
    codec = detectar_codec_video()

    with tempfile.TemporaryDirectory(prefix=f"tc_escena_{idx}_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        html_file = tmp_path / "escena.html"
        html_file.write_text(html_str, encoding="utf-8")

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--disable-dev-shm-usage", "--no-sandbox"],
            )
            page = browser.new_page(viewport={"width": VIDEO_WIDTH, "height": VIDEO_HEIGHT})
            page.goto(html_file.as_uri(), wait_until="load", timeout=60000)
            page.wait_for_timeout(250)

            for f in range(total_frames):
                page.evaluate(f"window.seekToFrame({f})")
                frame_file = tmp_path / f"frame_{f:05d}.jpg"
                page.screenshot(path=str(frame_file), type="jpeg", quality=92)

            browser.close()

        encode_args = (
            ["-c:v", "h264_amf", "-quality", "quality"]
            if codec == "h264_amf"
            else ["-c:v", "libx264", "-preset", "medium", "-crf", "22"]
        )

        cmd_ffmpeg = [
            "ffmpeg",
            "-y",
            "-framerate",
            str(fps),
            "-i",
            str(tmp_path / "frame_%05d.jpg"),
            "-i",
            ruta_mp3_str,
            *encode_args,
            "-pix_fmt",
            "yuv420p",
            "-af",
            "apad",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-t",
            f"{duracion:.3f}",
            ruta_mp4_escena_str,
        ]
        subprocess.run(cmd_ffmpeg, capture_output=True, check=True)

    return idx, ruta_mp4_escena_str


def renderizar_html_a_pdf_y_png(
    html_apuntes: str,
    ruta_apuntes_pdf: Path,
    html_boletin: str,
    ruta_boletin_pdf: Path,
    html_miniatura: str,
    ruta_miniatura_png: Path,
) -> None:
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="tc_docs_") as tmp_dir:
        tmp = Path(tmp_dir)
        f_ap = tmp / "apuntes.html"
        f_bol = tmp / "boletin.html"
        f_min = tmp / "miniatura.html"
        f_ap.write_text(html_apuntes, encoding="utf-8")
        f_bol.write_text(html_boletin, encoding="utf-8")
        f_min.write_text(html_miniatura, encoding="utf-8")

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--disable-dev-shm-usage", "--no-sandbox"],
            )

            page = browser.new_page()
            page.goto(f_ap.as_uri(), wait_until="load", timeout=60000)
            page.wait_for_timeout(300)
            page.pdf(path=str(ruta_apuntes_pdf), format="A4", print_background=True)

            page.goto(f_bol.as_uri(), wait_until="load", timeout=60000)
            page.wait_for_timeout(300)
            page.pdf(path=str(ruta_boletin_pdf), format="A4", print_background=True)

            page.set_viewport_size({"width": 1280, "height": 720})
            page.goto(f_min.as_uri(), wait_until="load", timeout=60000)
            page.wait_for_timeout(300)
            page.screenshot(path=str(ruta_miniatura_png), type="png")

            browser.close()


def concatenar_escenas_mp4(rutas_escenas: List[str], ruta_final_mp4: Path) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f_list:
        for r in rutas_escenas:
            ruta_escapada = str(Path(r).resolve()).replace("\\", "/")
            f_list.write(f"file '{ruta_escapada}'\n")
        list_path = f_list.name

    try:
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            list_path,
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(ruta_final_mp4),
        ]
        subprocess.run(cmd, capture_output=True, check=True)
    finally:
        if os.path.exists(list_path):
            os.remove(list_path)


# ==============================================================================
# 10. PIPELINE PRINCIPAL DE GENERACIÓN DEL CURSO
# ==============================================================================

def _construir_teoria_y_retos_texto(paquete: Dict[str, Any]) -> Tuple[str, str]:
    ap = paquete.get("apuntes") or {}
    partes_teoria: List[str] = []
    if ap.get("introduccion"):
        partes_teoria.append(str(ap["introduccion"]))
    ana = ap.get("analogia_maestra") or {}
    if ana.get("titulo") or ana.get("explicacion"):
        partes_teoria.append(f"Analogía: {ana.get('titulo', '')} — {ana.get('explicacion', '')}".strip(" —"))
    for sec in ap.get("secciones", []):
        cab = f"### {sec.get('titulo', '')}\n{sec.get('contenido', '')}".strip()
        pts = "\n".join(f"- {p}" for p in sec.get("puntos_clave", []))
        partes_teoria.append(f"{cab}\n{pts}".strip())
    teoria_str = "\n\n".join(p for p in partes_teoria if p)

    bol = paquete.get("boletin_retos") or {}
    lineas_retos: List[str] = []
    if bol.get("introduccion"):
        lineas_retos.append(str(bol["introduccion"]))
    for r in bol.get("retos", []):
        lineas_retos.append(f"Reto {r.get('numero', '')} ({r.get('nivel', '')}): {r.get('titulo', '')} — {r.get('enunciado', '')}")
    retos_str = "\n".join(lineas_retos)
    return teoria_str, retos_str


def procesar_curso(
    curso_id: int,
    solo_tema: Optional[int] = None,
    solo_pdf: bool = False,
    fps: int = VIDEO_FPS,
    workers: Optional[int] = None,
    min_duracion: float = MIN_VIDEO_SECONDS,
    curso_json_path: Optional[str] = None,
    override_num_temas: Optional[int] = None,
) -> None:
    log.info("====================================================================")
    log.info("  TECNOCORE ACADEMIA · GENERADOR DE CURSOS v13.0 · SERIE ANIMADA 2D INTERACTIVA")
    log.info(f"  Curso ID: {curso_id} | Duración mínima vídeo: {min_duracion:.0f}s")
    log.info("====================================================================")

    logo_uri = cargar_logo_base64()
    es_ci = os.getenv("GITHUB_ACTIONS", "").lower() == "true"
    default_workers = 2 if es_ci else min(4, max(1, (os.cpu_count() or 4) // 2))
    max_workers = workers or default_workers

    rotator = GeminiRotatorBlindado(GEMINI_API_KEY)
    log.info(
        f"Preflight OK · Modelos activos: {len(rotator.candidatos)} | "
        f"Estudio 2D: ON | FPS: {fps} | Workers: {max_workers}"
    )

    db = SupabaseTecnoCore(SUPABASE_URL, SUPABASE_KEY)
    yt = YouTubeUploaderBlindado(
        client_id=YOUTUBE_CLIENT_ID,
        client_secret=YOUTUBE_CLIENT_SECRET,
        refresh_token=YOUTUBE_REFRESH_TOKEN,
        token_json=YOUTUBE_TOKEN_JSON,
        privacy_status=YOUTUBE_PRIVACY,
    )

    profesor_id = db.obtener_profesor_id()
    if curso_json_path and Path(curso_json_path).exists():
        curso = json.loads(Path(curso_json_path).read_text(encoding="utf-8"))
        curso.setdefault("id", curso_id)
    else:
        curso = db.obtener_curso(curso_id)

    num_temas_objetivo = resolver_cantidad_temas(curso, override_num_temas)
    total_bloques_calc = max(1, math.ceil(num_temas_objetivo / 4))
    db.actualizar_curso_metadata(
        curso_id=curso_id,
        profesor_id=profesor_id,
        total_temas=num_temas_objetivo,
        total_bloques=total_bloques_calc,
    )

    carpeta_curso = OUTPUT_ROOT / f"curso_{curso_id}"
    carpeta_curso.mkdir(parents=True, exist_ok=True)

    telemetria(5, f"Preparando la hoja de ruta ({num_temas_objetivo} temas) con mucho cariño...")
    temas = planificar_temario_curso(rotator, curso, num_temas=num_temas_objetivo)
    (carpeta_curso / "hoja_de_ruta.json").write_text(
        json.dumps(temas, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    telemetria(10, f"Hoja de ruta lista ({len(temas)} temas). ¡Empezamos!")

    if solo_tema is not None:
        temas = [t for t in temas if int(t["numero"]) == solo_tema]

    total_temas = len(temas)
    for idx_t, tema in enumerate(temas, start=1):
        num_t = int(tema["numero"])
        slug_carpeta = re.sub(r"[^a-zA-Z0-9_-]+", "_", tema["titulo"]).strip("_")[:45]
        carpeta_tema = carpeta_curso / f"Tema_{num_t}_{slug_carpeta}"
        carpeta_tema.mkdir(parents=True, exist_ok=True)

        base_pct = 10 + int(((idx_t - 1) / max(1, total_temas)) * 85)
        telemetria(base_pct + 2, f"[{idx_t}/{total_temas}] Diseñando apuntes, 10 retos y guion 2D (>4 min) de '{tema['titulo']}'...")
        paquete = generar_paquete_leccion(rotator, curso, tema)
        (carpeta_tema / "contenido_generado.json").write_text(
            json.dumps(paquete, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        ruta_apuntes = carpeta_tema / f"Tema_{num_t}_Apuntes_TecnoCore.pdf"
        ruta_boletin = carpeta_tema / f"Tema_{num_t}_Boletin_10_Retos.pdf"
        ruta_miniatura = carpeta_tema / f"Tema_{num_t}_Miniatura.png"
        ruta_video = carpeta_tema / f"Tema_{num_t}_{slug_carpeta}.mp4"

        telemetria(base_pct + 6, f"[{idx_t}/{total_temas}] Generando Apuntes PDF, Boletín 10 Retos y Miniatura...")
        html_ap = html_apuntes_pdf(curso, tema, paquete, logo_uri)
        html_bol = html_boletin_retos_pdf(curso, tema, paquete, logo_uri)
        html_min = html_miniatura_png(curso, tema, paquete, logo_uri)
        renderizar_html_a_pdf_y_png(
            html_ap, ruta_apuntes, html_bol, ruta_boletin, html_min, ruta_miniatura
        )

        duracion_total_video = 0.0
        url_video_final = ""
        url_thumb_yt = ""
        if not solo_pdf:
            telemetria(base_pct + 10, f"[{idx_t}/{total_temas}] Sintetizando voces y validando duración mínima (>= {min_duracion:.0f}s)...")
            escenas = list(paquete["escenas_video"])

            with tempfile.TemporaryDirectory(prefix=f"tc_audio_t{num_t}_") as tmp_audio_dir:
                tmp_aud = Path(tmp_audio_dir)
                audios_escenas: List[Tuple[Dict[str, Any], Path, float]] = []

                def _procesar_lista_escenas(lista_esc: List[Dict[str, Any]]) -> None:
                    nonlocal duracion_total_video
                    for esc_item in lista_esc:
                        n_esc = int(esc_item["numero"])
                        mp3_file = tmp_aud / f"escena_{n_esc:02d}.mp3"
                        dur_audio = generar_audio_escena(esc_item["narracion"], mp3_file)
                        dur_escena = dur_audio + 0.8
                        duracion_total_video += dur_escena
                        audios_escenas.append((esc_item, mp3_file, dur_escena))
                        log.info(
                            f"   🎙️ [Escena {n_esc:02d}] '{esc_item['titulo_escena']}' -> "
                            f"{dur_escena:.1f}s (Acumulado: {duracion_total_video:.1f}s)"
                        )

                _procesar_lista_escenas(escenas)

                rondas_extra = 0
                while duracion_total_video < min_duracion and rondas_extra < 3:
                    rondas_extra += 1
                    deficit = min_duracion - duracion_total_video
                    extra_needed = max(1, math.ceil(deficit / 22.0))
                    log.info(
                        f"   ⏱️ Duración actual {duracion_total_video:.1f}s < {min_duracion:.0f}s. "
                        f"Generando {extra_needed} escena(s) extra de laboratorio..."
                    )
                    extras = _generar_escenas_extra_duracion(
                        rotator, tema, numero_inicial=len(audios_escenas) + 1, cantidad=extra_needed
                    )
                    _procesar_lista_escenas(extras)

                total_esc_final = len(audios_escenas)
                log.info(
                    f"   ✅ Duración total confirmada del vídeo: {duracion_total_video:.1f}s "
                    f"({duracion_total_video / 60.0:.2f} minutos) en {total_esc_final} escenas."
                )

                tareas_render = []
                for esc_item, mp3_file, dur_escena in audios_escenas:
                    n_esc = int(esc_item["numero"])
                    mp4_esc_file = tmp_aud / f"escena_{n_esc:02d}.mp4"
                    html_esc = html_escena_video_2d(
                        tema=tema,
                        escena=esc_item,
                        total_escenas=total_esc_final,
                        duracion_seg=dur_escena,
                        fps=fps,
                        logo_uri=logo_uri,
                    )
                    tareas_render.append(
                        (n_esc, html_esc, str(mp3_file), str(mp4_esc_file), dur_escena, fps)
                    )

                log.info(f"   🎞️ Renderizando {len(tareas_render)} escenas en paralelo ({max_workers} workers)...")
                escenas_listas: Dict[int, str] = {}
                with ProcessPoolExecutor(max_workers=max_workers) as pool:
                    futuros = {pool.submit(renderizar_escena_worker, t): t[0] for t in tareas_render}
                    for fut in as_completed(futuros):
                        n_ok, path_ok = fut.result()
                        escenas_listas[n_ok] = path_ok
                        log.info(f"   ✅ [Escena {n_ok:02d}/{len(tareas_render)}] Renderizada y sincronizada.")

                rutas_ordenadas = [escenas_listas[i] for i in sorted(escenas_listas.keys())]
                concatenar_escenas_mp4(rutas_ordenadas, ruta_video)
                peso_mb = ruta_video.stat().st_size / (1024 * 1024)
                log.info(f"   🎬 Vídeo final montado: {ruta_video.name} ({peso_mb:.1f} MB · {duracion_total_video / 60:.2f} min)")

            apartados_str = "\n".join(f"• {a}" for a in tema.get("apartados_clave", []))
            desc_youtube = (
                f"{tema.get('resumen', '')}\n\n"
                f"📚 Curso: {curso.get('titulo', 'TecnoCore Academia')}\n"
                f"📌 Contenidos de esta clase:\n{apartados_str}\n\n"
                "🚀 Descarga los Apuntes PDF y el Boletín de 10 Retos Prácticos dentro de la plataforma TecnoCore Academia."
            )
            url_video_final, url_thumb_yt = yt.subir_video(
                ruta_mp4=ruta_video,
                titulo=f"Tema {num_t}: {tema['titulo']} | TecnoCore Academia",
                descripcion=desc_youtube,
                tags=["TecnoCore Academia", "Informática", "Programación", "Tutorial", tema["titulo"]],
                ruta_miniatura=ruta_miniatura,
            )

        prefix_storage = f"curso_{curso_id}/tema_{num_t}"
        url_apuntes = db.subir_documento_storage(
            ruta_apuntes, BUCKET_APUNTES, f"{prefix_storage}_apuntes.pdf", "application/pdf"
        )
        url_boletin = db.subir_documento_storage(
            ruta_boletin, BUCKET_BOLETINES, f"{prefix_storage}_boletin_10_retos.pdf", "application/pdf"
        )
        url_miniatura = db.guardar_miniatura_inteligente(
            ruta_miniatura=ruta_miniatura,
            prefix_storage=prefix_storage,
            url_thumb_yt=url_thumb_yt,
        )

        if num_t == 1 and url_miniatura.startswith("http"):
            db.actualizar_curso_metadata(curso_id=curso_id, profesor_id=None, portada_url=url_miniatura)

        teoria_str, retos_str = _construir_teoria_y_retos_texto(paquete)
        db.guardar_leccion_bd(
            curso_id=curso_id,
            numero_tema=num_t,
            titulo=tema["titulo"],
            resumen=tema.get("resumen", ""),
            teoria_texto=teoria_str,
            duracion_minutos=max(1, int(round(duracion_total_video / 60.0))) if duracion_total_video > 0 else 5,
            rutas={
                "video": url_video_final,
                "apuntes_pdf": url_apuntes,
                "boletin_pdf": url_boletin,
                "miniatura": url_miniatura,
            },
            instrucciones_retos=retos_str,
        )
        log.info(f"🎉 Tema {num_t} completado y publicado correctamente.")

    telemetria(100, f"¡Curso ID {curso_id} generado al 100% con el estilo oficial TecnoCore!")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="TecnoCore Academia · Generador de Cursos v13.0 (Serie Animada 2D Interactiva + Supabase)"
    )
    parser.add_argument("--curso-id", type=int, help="ID del curso en Supabase (o modo local)")
    parser.add_argument("--tema", type=int, default=None, help="Generar solo un número de tema concreto")
    parser.add_argument("--num-temas", type=int, default=None, help="Forzar número de temas (máx 12)")
    parser.add_argument("--solo-pdf", action="store_true", help="Generar solo Apuntes PDF, Boletín y Miniatura")
    parser.add_argument("--fps", type=int, default=VIDEO_FPS, help="Fotogramas por segundo del vídeo (24 o 30)")
    parser.add_argument("--workers", type=int, default=None, help="Número de procesos paralelos de render")
    parser.add_argument("--min-duracion", type=float, default=MIN_VIDEO_SECONDS, help="Duración mínima del vídeo en segundos (por defecto 245s)")
    parser.add_argument("--curso-json", type=str, default=None, help="Ruta opcional a JSON local del curso")
    parser.add_argument("--dry-run", action="store_true", help="Verifica configuración, dependencias y conexión sin generar")
    args = parser.parse_args()

    if args.dry_run:
        logo_test = cargar_logo_base64()
        rot = GeminiRotatorBlindado(GEMINI_API_KEY)
        yt_test = YouTubeUploaderBlindado(
            YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN, YOUTUBE_TOKEN_JSON, YOUTUBE_PRIVACY
        )
        tema_demo = {
            "numero": 1,
            "titulo": "Verificación del Estudio 2D Interactivo",
            "apartados_clave": ["Arquitectura", "Flujo", "Consola", "Auditoría"],
        }
        escena_demo = normalizar_escena_serie_animada(
            {"numero": 1, "arquetipo_2d": "hero_despiece", "titulo_escena": "Test Studio 2D"},
            idx_escena=1,
            total_escenas=6,
            tema=tema_demo,
        )
        html_test = html_escena_video_2d(tema_demo, escena_demo, 6, 8.0, 24, logo_test)
        assert "window.seekToFrame" in html_test and "cartoon-actor" in html_test
        log.info(
            f"✅ Dry-run OK (v13 Serie Animada 2D) | Modelos: {len(rot.candidatos)} | "
            f"Supabase: {bool(SUPABASE_URL and SUPABASE_KEY)} | YouTube: {yt_test.enabled} | "
            f"HTML 2D: {len(html_test)} bytes"
        )
        sys.exit(0)

    curso_id = args.curso_id
    if curso_id is None:
        raw = input("Introduce el ID del curso a generar: ").strip()
        curso_id = int(raw)

    procesar_curso(
        curso_id=curso_id,
        solo_tema=args.tema,
        solo_pdf=args.solo_pdf,
        fps=args.fps,
        workers=args.workers,
        min_duracion=args.min_duracion,
        curso_json_path=args.curso_json,
        override_num_temas=args.num_temas,
    )


if __name__ == "__main__":
    main()
