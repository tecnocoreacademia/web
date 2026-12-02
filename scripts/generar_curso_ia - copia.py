#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE ACADEMIA · GENERADOR DE CURSOS v10.2 (AUTODISCOVERY + YOUTUBE + >4M)
  Autor: Carlos José Prieto Delgado (TecnoCore Academia)
  Motor visual: HTML5 + CSS3 + GSAP + SVG Articulado + Playwright + FFmpeg
================================================================================
Blindajes incluidos en v10.2:
  1. Autodescubrimiento dinámico de modelos Gemini reales (v1beta + v1) mediante
     models.list() sobre tu API Key + rotación inteligente ante 429/503/400.
  2. Inicialización OAuth2 de YouTube sin forzar scopes extra (elimina el error
     'invalid_scope: Bad Request') y con doble fallback (TOKEN_JSON -> REFRESH).
  3. Carga garantizada de 'logo.png' desde la carpeta del script (pecho de Alex,
     cabecera/cierre del vídeo, Apuntes PDF, Boletín 10 Retos PDF y Miniatura).
  4. Vídeos Motion 2D 1080p de MÍNIMO 4 MINUTOS (245s+) con 12 escenas y guardián
     automático de duración.
  5. Subida del MP4 a YouTube y solo PDFs/Miniatura ligera a Supabase Storage.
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

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)-8s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("TecnoCore")


def telemetria(pct: int, mensaje: str) -> None:
    log.info(f"[TELEMETRÍA {pct:3d}%] {mensaje}")


def esc(texto: Any) -> str:
    """Escapa caracteres HTML de forma segura para evitar roturas en plantillas."""
    if texto is None:
        return ""
    return html.escape(str(texto), quote=True)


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
# 2. ROTADOR BLINDADO DE MODELOS GEMINI CON AUTODISCOVERY (v1beta + v1)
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
        "gemini-3.5-flash",
        "gemini-3.6-flash",
        "gemini-3.7-flash",
        "gemini-3.8-flash",
        "gemini-flash-latest",
        "gemini-2.5-flash",
        "gemini-2.5-pro",
        "gemini-pro-latest",
        "gemini-3-flash-preview",
        "gemini-3.1-pro-preview",
        "gemini-2.0-flash",
        "gemini-2.5-flash-lite",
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
        """
        Consulta models.list() en v1beta y v1 para obtener los IDs reales que
        existen en la cuenta del usuario, eliminando los 404 a ciegas.
        """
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

        # Respaldo por si models.list() viniera vacío
        if not encontrados:
            base_fallback = list(dict.fromkeys(env_models + self.PRIORIDAD_MODELOS))
            for ver in ("v1beta", "v1"):
                for m_name in base_fallback:
                    encontrados.append((ver, m_name))

        # Deduplicar manteniendo orden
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
        try:
            return json.loads(limpio)
        except json.JSONDecodeError:
            inicio = limpio.find("{")
            fin = limpio.rfind("}")
            if inicio != -1 and fin != -1 and fin > inicio:
                recorte = limpio[inicio : fin + 1]
                recorte = re.sub(r",\s*([}\]])", r"\1", recorte)
                return json.loads(recorte)
            raise

    def generar_json(self, prompt: str, temperatura: float = 0.65, max_reintentos: int = 30) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("Falta GEMINI_API_KEY en el entorno o archivo .env.")

        ultimo_error = None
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

            except Exception as e:
                ultimo_error = e
                msg = str(e)
                if "API_KEY_INVALID" in msg or "API key not valid" in msg:
                    raise RuntimeError("La GEMINI_API_KEY no es válida. Revisa tus Secrets.") from e

                # Si un modelo no soporta response_mime_type, reintentarlo en texto plano JSON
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
                    time.sleep(1.5)

        raise RuntimeError(f"No se pudo obtener respuesta JSON válida tras {max_reintentos} intentos: {ultimo_error}")


# ==============================================================================
# 3. SUBIDA BLINDADA A YOUTUBE DATA API V3 (SIN INVALID_SCOPE + RESUMABLE)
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

            # Intento 1: YOUTUBE_TOKEN_JSON (sin pasar scopes para no provocar invalid_scope)
            if token_json:
                try:
                    info = json.loads(token_json)
                    c_json = Credentials.from_authorized_user_info(info)
                    if not c_json.valid or c_json.expired or not c_json.token:
                        c_json.refresh(Request())
                    creds_validas = c_json
                except Exception as e:
                    errores_auth.append(f"TOKEN_JSON: {e}")

            # Intento 2: CLIENT_ID + CLIENT_SECRET + REFRESH_TOKEN (sin scopes para heredar los del token)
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
        """Acepta tanto strings puros como el JSON completo descargado de Google Cloud."""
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
    ) -> str:
        """
        Sube el vídeo a YouTube con subida resumable por bloques de 8 MB y
        reintentos ante fallos transitorios. Devuelve la URL de YouTube o la ruta local.
        """
        if not self.enabled or not self.service or not ruta_mp4.exists():
            return str(ruta_mp4)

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
                            f"   ⚠️ Vídeo subido, pero YouTube no permitió miniatura custom "
                            f"(¿cuenta sin verificar teléfono?): {e_thumb}"
                        )

                return url_yt

            except Exception as e:
                log.warning(f"   ⚠️ Error subiendo a YouTube en intento {intento}/3: {e}")
                time.sleep(3 * intento)

        log.warning("   ⚠️ No se pudo completar la subida a YouTube; se guarda ruta local de respaldo.")
        return str(ruta_mp4)


# ==============================================================================
# 4. CONEXIÓN A SUPABASE (SOLO PDFs/MINIATURAS EN STORAGE + PUBLIC.TEMAS)
# ==============================================================================

class SupabaseTecnoCore:
    def __init__(self, url: str, key: str):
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
            log.warning("⚠️ No se encontraron usuarios aprobados con rol profesor/admin en public.usuarios.")
        except Exception as e:
            log.warning(f"⚠️ No se pudo consultar public.usuarios: {e}")
        return None

    def obtener_curso(self, curso_id: int) -> Dict[str, Any]:
        if not self.enabled or not self.client:
            return {
                "id": curso_id,
                "titulo": "Informática Básica desde Cero: Domina tu Ordenador",
                "descripcion": "Curso práctico y visual para entender cómo funciona un ordenador por dentro y por fuera.",
                "nivel": "Iniciación",
                "num_temas": 4,
            }
        res = self.client.table("cursos").select("*").eq("id", curso_id).limit(1).execute()
        if not res.data:
            raise ValueError(f"No existe ningún curso con id={curso_id} en Supabase.")
        return res.data[0]

    def actualizar_profesor_curso(self, curso_id: int, profesor_id: Optional[int]) -> None:
        if not self.enabled or not self.client or profesor_id is None:
            return
        try:
            self.client.table("cursos").update({"profesor_id": profesor_id}).eq("id", curso_id).execute()
        except Exception as e:
            log.warning(f"⚠️ No se pudo actualizar profesor_id en cursos: {e}")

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

    def guardar_tema_bd(
        self,
        curso_id: int,
        numero_tema: int,
        titulo: str,
        resumen: str,
        rutas: Dict[str, str],
    ) -> None:
        if not self.enabled or not self.client:
            return
        payload = {
            "curso_id": curso_id,
            "orden": numero_tema,
            "titulo": titulo,
            "descripcion": resumen,
            "url_video": rutas.get("video", ""),
            "url_apuntes_pdf": rutas.get("apuntes_pdf", ""),
            "url_boletin_pdf": rutas.get("boletin_pdf", ""),
            "url_miniatura": rutas.get("miniatura", ""),
        }
        try:
            self.client.table("temas").upsert(payload, on_conflict="curso_id,orden").execute()
            log.info(f"   🗄️ Tema {numero_tema} sincronizado en public.temas.")
        except Exception as e:
            log.warning(f"   ⚠️ Upsert directo falló ({e}); intentando select + insert/update...")
            try:
                existente = (
                    self.client.table("temas")
                    .select("id")
                    .eq("curso_id", curso_id)
                    .eq("orden", numero_tema)
                    .limit(1)
                    .execute()
                )
                if existente.data:
                    tema_row_id = existente.data[0]["id"]
                    self.client.table("temas").update(payload).eq("id", tema_row_id).execute()
                else:
                    self.client.table("temas").insert(payload).execute()
                log.info(f"   🗄️ Tema {numero_tema} guardado mediante fallback en public.temas.")
            except Exception as e2:
                log.warning(f"   ⚠️ Aviso al sincronizar tema {numero_tema} en Supabase: {e2}")


# ==============================================================================
# 5. SVG DE ALEX (EL PRESENTADOR 2D ARTICULADO CON LOGO OFICIAL EN EL PECHO)
# ==============================================================================

def svg_alex_estatico(
    logo_data_uri: str,
    pose: str = "senalando_derecha",
    expresion: str = "sonrisa",
    uid: str = "a1",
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


# ==============================================================================
# 6. GENERACIÓN DE CONTENIDO PEDAGÓGICO CON GEMINI (GUION >4 MIN + APUNTES + RETOS)
# ==============================================================================

def planificar_temario_curso(rotator: GeminiRotatorBlindado, curso: Dict[str, Any]) -> List[Dict[str, Any]]:
    num_temas = int(curso.get("num_temas") or 4)
    prompt = f"""
Eres el director pedagógico de TecnoCore Academia (fundada por Carlos Prieto).
Diseña una hoja de ruta de {num_temas} temas progresivos, divertidos, claros y muy visuales para el curso:
- Título: {curso.get('titulo')}
- Descripción: {curso.get('descripcion', '')}
- Nivel: {curso.get('nivel', 'Iniciación')}

Devuelve EXCLUSIVAMENTE un JSON con esta estructura:
{{
  "temas": [
    {{
      "numero": 1,
      "titulo": "Título llamativo y claro del tema",
      "subtitulo": "Frase gancho corta de 6-10 palabras",
      "resumen": "Resumen de 2 frases de lo que aprenderá el alumno",
      "apartados_clave": ["Apartado 1", "Apartado 2", "Apartado 3", "Apartado 4"]
    }}
  ]
}}
"""
    data = rotator.generar_json(prompt, temperatura=0.6)
    temas = data.get("temas", [])[:num_temas]
    if not temas:
        raise RuntimeError("Gemini devolvió un temario vacío para el curso.")
    return temas


def _generar_escenas_extra_duracion(
    rotator: GeminiRotatorBlindado,
    tema: Dict[str, Any],
    numero_inicial: int,
    cantidad: int = 2,
) -> List[Dict[str, Any]]:
    prompt = f"""
Eres Profe Alex de TecnoCore Academia. Necesitamos ampliar la clase del tema "{tema['titulo']}"
con {cantidad} escenas extra de profundización práctica y casos reales para que la lección supere los 4 minutos.

Devuelve EXCLUSIVAMENTE un JSON válido con:
{{
  "escenas_extra": [
    {{
      "numero": {numero_inicial},
      "tipo_escena": "terminal_viva",
      "titulo_escena": "Caso práctico en vivo",
      "subtitulo_escena": "Aplicando lo aprendido paso a paso",
      "narracion": "Explicación natural, amena y detallada de entre 85 y 100 palabras en español de España sin emojis ni asteriscos.",
      "pieza_arrastre": "LABORATORIO PRO",
      "etiqueta_izq": "ESCENARIO REAL",
      "detalle_izq": "Situación habitual en el día a día",
      "etiqueta_der": "SOLUCIÓN ÓPTIMA",
      "detalle_der": "Cómo resolverlo con buena práctica",
      "nodos": [
        {{"titulo": "1. Diagnóstico", "desc": "Revisamos el punto de partida"}},
        {{"titulo": "2. Ejecución", "desc": "Aplicamos la técnica clave"}},
        {{"titulo": "3. Verificación", "desc": "Comprobamos que todo responde"}}
      ],
      "lineas_codigo": [
        "# Laboratorio práctico TecnoCore",
        "resultado = verificar_sistema()",
        "print('Estado:', resultado)"
      ]
    }}
  ]
}}
"""
    try:
        res = rotator.generar_json(prompt, temperatura=0.65)
        extras = res.get("escenas_extra", [])
        for idx, esc_item in enumerate(extras):
            esc_item["numero"] = numero_inicial + idx
        return extras
    except Exception as e:
        log.warning(f"⚠️ No se pudieron generar escenas extra vía IA ({e}); usando respaldo pedagógico.")
        fallbacks = []
        for idx in range(cantidad):
            n = numero_inicial + idx
            fallbacks.append({
                "numero": n,
                "tipo_escena": "flujo_conectado" if idx % 2 == 0 else "terminal_viva",
                "titulo_escena": f"Laboratorio práctico #{idx + 1}",
                "subtitulo_escena": tema["titulo"][:42],
                "narracion": (
                    f"Vamos a detenernos un momento en un caso práctico real sobre {tema['titulo']}. "
                    "Cuando te enfrentas a este concepto en un entorno profesional o en un examen, "
                    "el secreto está en dividir el problema en tres fases muy claras: primero analizas "
                    "qué datos o recursos entran en juego, después aplicas el mecanismo principal con orden "
                    "y finalmente verificas el resultado obtenido. Si dominas este flujo de trabajo paso a paso, "
                    "evitarás los errores más habituales y ganarás muchísima seguridad resolviendo cualquier reto."
                ),
                "pieza_arrastre": "CASO REAL",
                "etiqueta_izq": "SIN MÉTODO",
                "detalle_izq": "Pruebas a ciegas y bloqueos",
                "etiqueta_der": "MÉTODO TECNOCORE",
                "detalle_der": "Pasos ordenados y verificables",
                "nodos": [
                    {"titulo": "1. Analizar", "desc": "Identificar entradas"},
                    {"titulo": "2. Aplicar", "desc": "Ejecutar solución"},
                    {"titulo": "3. Validar", "desc": "Comprobar salida"},
                ],
                "lineas_codigo": [
                    "# Verificación paso a paso",
                    "pasos = ['analizar', 'aplicar', 'validar']",
                    "for p in pasos: print('OK ->', p)",
                ],
            })
        return fallbacks


def generar_paquete_leccion(
    rotator: GeminiRotatorBlindado,
    curso: Dict[str, Any],
    tema: Dict[str, Any],
) -> Dict[str, Any]:
    prompt = f"""
Eres Profe Alex, el presentador 2D de TecnoCore Academia. Tu estilo es cercano, claro, visual, con analogías cotidianas inolvidables y rigor técnico impecable.

Genera el material completo para esta lección:
- Curso: {curso.get('titulo')}
- Tema {tema['numero']}: {tema['titulo']}
- Subtítulo: {tema.get('subtitulo', '')}
- Apartados obligatorios a cubrir tanto en los apuntes como en las 12 escenas del vídeo: {json.dumps(tema.get('apartados_clave', []), ensure_ascii=False)}

REGLAS ESTRICTAS PARA LAS 12 ESCENAS DEL VÍDEO MOTION 2D (DURACIÓN MÍNIMA 4 MINUTOS):
- Debe haber EXACTAMENTE 12 escenas numeradas del 1 al 12 para que la clase dure más de 4 minutos completos.
- Usa variedad de 'tipo_escena' en este recorrido didáctico:
  1. "tienda_intro" (Bienvenida en la Tienda TecnoCore y presentación del tema)
  2. "analogia_visual" (Gran analogía cotidiana de 3 bloques para entender la idea base)
  3. "arrastre_componente" (Alex arrastra una pieza o módulo gigante hasta encajarlo)
  4. "comparativa_abierta" (Comparación clara de dos pilares: usa etiquetas positivas/neutras)
  5. "flujo_conectado" (Cómo viaja la información en 3 pasos: Entrada -> Proceso -> Salida)
  6. "terminal_viva" (Primer ejemplo práctico / comandos / código explicado línea a línea)
  7. "comparativa_abierta" (Segundo contraste clave o profundización técnica)
  8. "analogia_visual" (Desglose de arquitectura o funcionamiento interno en 3 capas)
  9. "terminal_viva" (Segundo ejemplo práctico o caso real resuelto paso a paso)
  10. "arrastre_componente" (Optimización o pieza clave de rendimiento/seguridad)
  11. "flujo_conectado" (Repaso visual de los 3 puntos de examen del tema)
  12. "cierre_epico" (Salto triunfal de Alex con el sello oficial de TecnoCore y llamada al boletín de 10 retos)
- REGLA DE LONGITUD OBLIGATORIA: La 'narracion' de CADA UNA de las 12 escenas debe tener entre 78 y 95 palabras naturales en español de España (sin emojis, sin markdown ni asteriscos, porque la lee un sintetizador de voz).

Devuelve EXCLUSIVAMENTE este JSON válido:
{{
  "titulo_corto_miniatura": "Máximo 5 palabras con gancho para la portada",
  "etiqueta_miniatura": "TEMA {tema['numero']} · TECNOCORE",
  "apuntes": {{
    "introduccion": "Párrafo claro y motivador de bienvenida al tema.",
    "analogia_maestra": {{
      "titulo": "Título de la analogía visual",
      "explicacion": "Explicación clara conectando lo cotidiano con la informática",
      "consejo_alex": "Frase corta que dice Alex señalando este cuadro"
    }},
    "secciones": [
      {{
        "titulo": "Título de la sección",
        "contenido": "Explicación clara paso a paso en 2-3 párrafos cortos.",
        "puntos_clave": ["Punto 1", "Punto 2", "Punto 3"],
        "ejemplo_codigo_o_caso": "Ejemplo práctico o pseudocódigo limpio (string vacío si no aplica)"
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
  }},
  "boletin_retos": {{
    "introduccion": "Mensaje motivador de Alex antes de empezar los 10 retos.",
    "retos": [
      {{
        "numero": 1,
        "nivel": "Iniciación",
        "titulo": "Título del reto 1",
        "enunciado": "Descripción clara de lo que debe resolver el alumno.",
        "pista_alex": "Pista breve y simpática de Alex",
        "solucion": "Solución explicada paso a paso"
      }}
    ]
  }},
  "escenas_video": [
    {{
      "numero": 1,
      "tipo_escena": "tienda_intro",
      "titulo_escena": "Título corto (máx 34 caracteres)",
      "subtitulo_escena": "Subtítulo breve de apoyo",
      "narracion": "Texto natural de 80-95 palabras que locutará Alex en esta escena.",
      "pieza_arrastre": "RAM 16GB DDR5",
      "etiqueta_izq": "CONCEPTO A",
      "detalle_izq": "Explicación corta A",
      "etiqueta_der": "CONCEPTO B",
      "detalle_der": "Explicación corta B",
      "nodos": [
        {{"titulo": "Paso 1", "desc": "Detalle breve"}},
        {{"titulo": "Paso 2", "desc": "Detalle breve"}},
        {{"titulo": "Paso 3", "desc": "Detalle breve"}}
      ],
      "lineas_codigo": [
        "# Ejemplo práctico",
        "si entrada == activa:",
        "    ejecutar_accion()"
      ]
    }}
  ]
}}
"""
    data = rotator.generar_json(prompt, temperatura=0.65)

    retos = data.setdefault("boletin_retos", {}).get("retos", [])
    while len(retos) < 10:
        idx = len(retos) + 1
        retos.append({
            "numero": idx,
            "nivel": "Práctica" if idx < 8 else "Jefe Final",
            "titulo": f"Reto práctico #{idx}: Aplica lo aprendido",
            "enunciado": f"Explica con tus propias palabras y un ejemplo real el apartado clave #{(idx % 4) + 1} de este tema.",
            "pista_alex": "Repasa la tabla resumen de tus apuntes, ¡lo tienes chupado!",
            "solucion": "Respuesta abierta guiada basada en los conceptos principales de la lección.",
        })
    data["boletin_retos"]["retos"] = retos[:10]

    escenas = data.get("escenas_video", [])
    tipos_12 = [
        "tienda_intro",
        "analogia_visual",
        "arrastre_componente",
        "comparativa_abierta",
        "flujo_conectado",
        "terminal_viva",
        "comparativa_abierta",
        "analogia_visual",
        "terminal_viva",
        "arrastre_componente",
        "flujo_conectado",
        "cierre_epico",
    ]
    while len(escenas) < 12:
        idx = len(escenas)
        escenas.append({
            "numero": idx + 1,
            "tipo_escena": tipos_12[idx % len(tipos_12)],
            "titulo_escena": f"Clave {idx + 1} del tema",
            "subtitulo_escena": tema["titulo"][:42],
            "narracion": (
                f"Seguimos avanzando en {tema['titulo']}. Fíjate bien en cómo cada pieza encaja dentro "
                "del sistema para que todo funcione con rapidez, orden y precisión. Cuando entiendes la lógica "
                "que hay detrás de este mecanismo, puedes detectar fallos al instante y optimizar cualquier "
                "configuración sin dudar ni un segundo."
            ),
            "pieza_arrastre": "MÓDULO CLAVE",
            "etiqueta_izq": "ENTRADA",
            "detalle_izq": "Datos iniciales",
            "etiqueta_der": "RESULTADO",
            "detalle_der": "Salida procesada",
            "nodos": [
                {"titulo": "1. Inicio", "desc": "Recepción"},
                {"titulo": "2. Proceso", "desc": "Transformación"},
                {"titulo": "3. Salida", "desc": "Resultado final"},
            ],
            "lineas_codigo": ["# TecnoCore Demo", "estado = 'LISTO'", "print(estado)"],
        })

    for i, esc_item in enumerate(escenas[:12], start=1):
        esc_item["numero"] = i
    data["escenas_video"] = escenas[:12]
    return data


# ==============================================================================
# 7. PLANTILLAS HTML NEO-EDITORIAL (APUNTES PDF, BOLETÍN 10 RETOS, MINIATURA)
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
    alex_header = svg_alex_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid="ap-head")
    alex_analogia = svg_alex_estatico(logo_uri, pose="senalando_derecha", expresion="sonrisa", uid="ap-ana")
    alex_cierre = svg_alex_estatico(logo_uri, pose="celebrando", expresion="entusiasta", uid="ap-end")

    secciones_html = ""
    for i, sec in enumerate(ap.get("secciones", []), start=1):
        puntos = "".join(f"<li>{esc(p)}</li>" for p in sec.get("puntos_clave", []))
        codigo = str(sec.get("ejemplo_codigo_o_caso", "")).strip()
        bloque_cod = (
            f'<pre class="code-box mono">{esc(codigo)}</pre>' if codigo else ""
        )
        secciones_html += f"""
        <section class="card section-card">
          <div class="sec-badge mono">APARTADO 0{i}</div>
          <h2>{esc(sec.get('titulo', ''))}</h2>
          <p>{esc(sec.get('contenido', ''))}</p>
          <ul class="key-list">{puntos}</ul>
          {bloque_cod}
        </section>
        """

    tabla = ap.get("tabla_resumen", {})
    ths = "".join(f"<th>{esc(c)}</th>" for c in tabla.get("columnas", []))
    trs = ""
    for fila in tabla.get("filas", []):
        tds = "".join(f"<td>{esc(celda)}</td>" for celda in fila)
        trs += f"<tr>{tds}</tr>"

    chuleta = "".join(
        f'<div class="chuleta-item"><span class="check">✓</span><span>{esc(item)}</span></div>'
        for item in ap.get("chuleta_final", [])
    )

    analogia = ap.get("analogia_maestra", {})

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
{CSS_NEO_EDITORIAL_BASE}
@page {{ size: A4; margin: 14mm 14mm 16mm 14mm; }}
.header-banner {{
  background: var(--bg-card);
  border: 2px solid var(--border);
  border-radius: 22px;
  padding: 20px 24px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 18px;
  box-shadow: 0 8px 24px rgba(20,24,36,0.05);
}}
.brand-row {{
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}}
.brand-row img {{
  width: 44px;
  height: 44px;
  border-radius: 10px;
  object-fit: contain;
  background: #fff;
  border: 1.5px solid var(--border);
  padding: 3px;
}}
.pill {{
  display: inline-block;
  background: var(--blue-soft);
  color: var(--blue);
  font-weight: 700;
  font-size: 11px;
  padding: 4px 10px;
  border-radius: 999px;
  letter-spacing: 0.04em;
}}
h1 {{
  margin: 4px 0 6px;
  font-size: 24px;
  line-height: 1.2;
  font-weight: 800;
}}
.subtitle {{ color: var(--ink-soft); font-size: 13.5px; margin: 0; }}
.alex-box {{ width: 118px; height: 148px; flex-shrink: 0; }}
.analogia-box {{
  background: var(--amber-soft);
  border: 2px solid #FDE68A;
  border-radius: 20px;
  padding: 16px 20px;
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 18px;
  page-break-inside: avoid;
}}
.alex-mini {{ width: 96px; height: 124px; flex-shrink: 0; }}
.analogia-tag {{
  font-size: 11px;
  font-weight: 700;
  color: var(--amber);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}}
.analogia-box h3 {{ margin: 2px 0 6px; font-size: 17px; }}
.speech-bubble {{
  margin-top: 8px;
  background: #FFFFFF;
  border: 1.5px solid #FCD34D;
  border-radius: 12px;
  padding: 8px 12px;
  font-size: 12.5px;
  font-weight: 600;
}}
.card {{
  background: var(--bg-card);
  border: 1.8px solid var(--border);
  border-radius: 18px;
  padding: 16px 20px;
  margin-bottom: 14px;
  page-break-inside: avoid;
}}
.sec-badge {{
  font-size: 10.5px;
  font-weight: 700;
  color: var(--blue);
  margin-bottom: 4px;
}}
.card h2 {{ margin: 0 0 8px; font-size: 17.5px; }}
.card p {{ margin: 0 0 10px; font-size: 13.2px; color: #1E293B; }}
.key-list {{ margin: 0; padding-left: 18px; font-size: 13px; }}
.key-list li {{ margin-bottom: 4px; }}
.code-box {{
  background: #141824;
  color: #E2E8F0;
  padding: 12px 14px;
  border-radius: 12px;
  font-size: 12px;
  margin-top: 10px;
  white-space: pre-wrap;
}}
table {{
  width: 100%;
  border-collapse: collapse;
  margin-top: 8px;
  font-size: 12.8px;
}}
th {{
  background: var(--ink);
  color: #FFFFFF;
  text-align: left;
  padding: 9px 12px;
}}
th:first-child {{ border-radius: 10px 0 0 0; }}
th:last-child {{ border-radius: 0 10px 0 0; }}
td {{
  padding: 9px 12px;
  border-bottom: 1px solid var(--border);
}}
tr:nth-child(even) td {{ background: var(--bg-cream); }}
.chuleta-wrap {{
  background: var(--emerald-soft);
  border: 2px solid #A7F3D0;
  border-radius: 20px;
  padding: 16px 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  page-break-inside: avoid;
}}
.chuleta-grid {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 8px;
}}
.chuleta-item {{
  background: #FFFFFF;
  border: 1px solid #A7F3D0;
  border-radius: 10px;
  padding: 7px 10px;
  font-size: 12.2px;
  font-weight: 600;
  display: flex;
  gap: 7px;
}}
.check {{ color: var(--emerald); font-weight: 800; }}
</style>
</head>
<body>
  <header class="header-banner">
    <div>
      <div class="brand-row">
        <img src="{logo_uri}" alt="TecnoCore Logo">
        <span class="pill mono">TECNOCORE ACADEMIA · TEMA {tema['numero']}</span>
      </div>
      <h1>{esc(tema['titulo'])}</h1>
      <p class="subtitle">{esc(ap.get('introduccion', ''))}</p>
    </div>
    <div class="alex-box">{alex_header}</div>
  </header>

  <div class="analogia-box">
    <div class="alex-mini">{alex_analogia}</div>
    <div>
      <div class="analogia-tag mono">💡 ANALOGÍA VISUAL DE PROFE ALEX</div>
      <h3 class="editorial">{esc(analogia.get('titulo', ''))}</h3>
      <p style="margin:0;font-size:13px;">{esc(analogia.get('explicacion', ''))}</p>
      <div class="speech-bubble">💬 “{esc(analogia.get('consejo_alex', ''))}”</div>
    </div>
  </div>

  {secciones_html}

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
    <div class="alex-mini">{alex_cierre}</div>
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
    alex_intro = svg_alex_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid="bol-head")
    alex_tip = svg_alex_estatico(logo_uri, pose="pensando", expresion="sonrisa", uid="bol-tip")

    retos_html = ""
    soluciones_html = ""
    for r in bol.get("retos", []):
        num = int(r.get("numero", 1))
        nivel = str(r.get("nivel", "Práctica"))
        color_lvl = "#059669" if num <= 3 else ("#2563EB" if num <= 7 else "#D97706")
        retos_html += f"""
        <div class="reto-card">
          <div class="reto-top">
            <span class="reto-num mono">RETO #{num:02d}</span>
            <span class="reto-lvl mono" style="color:{color_lvl};border-color:{color_lvl};">{esc(nivel.upper())}</span>
          </div>
          <h3>{esc(r.get('titulo', ''))}</h3>
          <p>{esc(r.get('enunciado', ''))}</p>
          <div class="pista-row">
            <span class="mono" style="font-weight:700;color:#D97706;">💡 Pista de Alex:</span>
            <span>{esc(r.get('pista_alex', ''))}</span>
          </div>
        </div>
        """
        soluciones_html += f"""
        <div class="sol-item">
          <strong class="mono" style="color:#2563EB;">#{num:02d} · {esc(r.get('titulo', ''))}:</strong>
          <span>{esc(r.get('solucion', ''))}</span>
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
{CSS_NEO_EDITORIAL_BASE}
@page {{ size: A4; margin: 14mm; }}
.top-box {{
  background: var(--bg-card);
  border: 2px solid var(--border);
  border-radius: 22px;
  padding: 18px 22px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}}
.brand {{
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}}
.brand img {{
  width: 42px;
  height: 42px;
  border-radius: 10px;
  object-fit: contain;
  border: 1.5px solid var(--border);
  padding: 3px;
  background: #fff;
}}
.badge {{
  background: var(--amber-soft);
  color: var(--amber);
  font-weight: 700;
  font-size: 11px;
  padding: 4px 10px;
  border-radius: 999px;
}}
h1 {{ margin: 4px 0; font-size: 22px; }}
.reto-card {{
  background: var(--bg-card);
  border: 1.6px solid var(--border);
  border-radius: 16px;
  padding: 13px 16px;
  margin-bottom: 11px;
  page-break-inside: avoid;
}}
.reto-top {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 4px;
}}
.reto-num {{ font-weight: 800; font-size: 12px; color: var(--ink); }}
.reto-lvl {{
  font-size: 10px;
  font-weight: 700;
  border: 1.5px solid;
  padding: 2px 8px;
  border-radius: 999px;
}}
.reto-card h3 {{ margin: 2px 0 5px; font-size: 15px; }}
.reto-card p {{ margin: 0 0 8px; font-size: 12.8px; color: #334155; }}
.pista-row {{
  background: var(--bg-sand);
  border-radius: 10px;
  padding: 6px 10px;
  font-size: 12px;
}}
.sol-section {{
  page-break-before: always;
  background: var(--bg-card);
  border: 2px solid var(--border);
  border-radius: 20px;
  padding: 18px 20px;
}}
.sol-header {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 2px solid var(--bg-sand);
  padding-bottom: 10px;
  margin-bottom: 12px;
}}
.sol-item {{
  font-size: 12.4px;
  padding: 7px 0;
  border-bottom: 1px dashed var(--border);
}}
</style>
</head>
<body>
  <div class="top-box">
    <div>
      <div class="brand">
        <img src="{logo_uri}" alt="TecnoCore">
        <span class="badge mono">BOLETÍN DE 10 RETOS PRÁCTICOS · TEMA {tema['numero']}</span>
      </div>
      <h1>{esc(tema['titulo'])}</h1>
      <p style="margin:0;font-size:13px;color:var(--ink-soft);">{esc(bol.get('introduccion', ''))}</p>
    </div>
    <div style="width:112px;height:142px;flex-shrink:0;">{alex_intro}</div>
  </div>

  {retos_html}

  <div class="sol-section">
    <div class="sol-header">
      <div>
        <div class="mono" style="font-size:11px;font-weight:700;color:var(--emerald);">SOLUCIONARIO OFICIAL TECNOCORE</div>
        <h2 style="margin:2px 0 0;font-size:19px;">Soluciones comentadas por Profe Alex</h2>
      </div>
      <div style="width:86px;height:110px;">{alex_tip}</div>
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
    alex_thumb = svg_alex_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid="thumb")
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
.right-alex {{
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
  <div class="right-alex">{alex_thumb}</div>
</body>
</html>"""


# ==============================================================================
# 8. ESTUDIO MOTION GRAPHICS 2D (HTML5 + CSS3 + GSAP + RIG ARTICULADO ALEX)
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
    titulo_tema_corto = str(tema["titulo"])
    if len(titulo_tema_corto) > 46:
        titulo_tema_corto = titulo_tema_corto[:45].rstrip() + "…"

    escena_json = json.dumps(escena, ensure_ascii=False).replace("</", "<\\/")
    total_frames = max(1, int(math.ceil(duracion_seg * fps)))

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
{CSS_NEO_EDITORIAL_BASE}
html, body {{
  width: 1920px;
  height: 1080px;
  overflow: hidden;
  background: radial-gradient(circle at 50% 35%, #FFFDF9 0%, #FBF9F5 55%, #EFE9DC 100%);
}}
#stage {{
  position: relative;
  width: 1920px;
  height: 1080px;
  overflow: hidden;
}}
.studio-grid {{
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(to right, rgba(20,24,36,0.035) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(20,24,36,0.035) 1px, transparent 1px);
  background-size: 64px 64px;
}}
.studio-floor {{
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 195px;
  background: linear-gradient(180deg, #F2ECE0 0%, #E7DFCE 100%);
  border-top: 2px solid #DFD6C5;
}}
.hud-top {{
  position: absolute;
  top: 34px;
  left: 48px;
  right: 48px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  z-index: 30;
}}
.brand-pill {{
  display: flex;
  align-items: center;
  gap: 16px;
  background: rgba(255,255,255,0.92);
  border: 2px solid var(--border);
  border-radius: 20px;
  padding: 10px 22px;
  box-shadow: 0 8px 24px rgba(20,24,36,0.06);
}}
.brand-pill img {{
  width: 46px;
  height: 46px;
  object-fit: contain;
}}
.hud-title {{
  font-size: 21px;
  font-weight: 800;
  color: var(--ink);
}}
.hud-sub {{
  font-size: 13px;
  font-weight: 700;
  color: var(--blue);
}}
.scene-counter {{
  background: var(--ink);
  color: #FFFFFF;
  font-size: 18px;
  font-weight: 700;
  padding: 12px 22px;
  border-radius: 16px;
}}
.kinetic-header {{
  position: absolute;
  top: 136px;
  left: 84px;
  max-width: 1120px;
  z-index: 15;
}}
.kinetic-kicker {{
  display: inline-block;
  background: var(--blue-soft);
  color: var(--blue);
  border: 1.5px solid #BFDBFE;
  font-size: 16px;
  font-weight: 800;
  padding: 6px 16px;
  border-radius: 999px;
  margin-bottom: 12px;
}}
.kinetic-h1 {{
  margin: 0;
  font-size: 54px;
  line-height: 1.08;
  font-weight: 800;
  letter-spacing: -0.02em;
}}
#props-layer {{
  position: absolute;
  inset: 0;
  z-index: 12;
}}
.open-card {{
  position: absolute;
  background: #FFFFFF;
  border: 2.5px solid var(--border);
  border-radius: 26px;
  padding: 28px 32px;
  box-shadow: 0 18px 40px rgba(20,24,36,0.08);
}}
.storefront {{
  position: absolute;
  left: 90px;
  bottom: 195px;
  width: 560px;
  height: 430px;
  background: #FFFFFF;
  border: 3px solid var(--ink);
  border-radius: 28px 28px 0 0;
  box-shadow: 0 20px 45px rgba(20,24,36,0.1);
  overflow: hidden;
}}
.store-awning {{
  height: 76px;
  background: repeating-linear-gradient(90deg, #2563EB 0 56px, #1D4ED8 56px 112px);
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 14px;
  color: #FFFFFF;
  font-weight: 800;
  font-size: 24px;
  letter-spacing: 0.06em;
}}
.store-window {{
  margin: 28px;
  height: 285px;
  background: linear-gradient(135deg, #EFF6FF 0%, #DBEAFE 100%);
  border: 2.5px solid #93C5FD;
  border-radius: 18px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
}}
.ram-prop {{
  position: absolute;
  left: 260px;
  bottom: 215px;
  width: 340px;
  height: 118px;
  background: linear-gradient(135deg, #059669 0%, #047857 100%);
  border: 3px solid #064E3B;
  border-radius: 18px;
  color: #FFFFFF;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  box-shadow: 0 16px 32px rgba(5,150,105,0.25);
}}
.ram-pins {{
  position: absolute;
  bottom: -10px;
  left: 24px;
  right: 24px;
  height: 12px;
  background: repeating-linear-gradient(90deg, #FBBF24 0 14px, transparent 14px 20px);
}}
.slot-target {{
  position: absolute;
  left: 980px;
  bottom: 205px;
  width: 390px;
  height: 145px;
  border: 3.5px dashed #2563EB;
  background: rgba(37,99,235,0.06);
  border-radius: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 800;
  font-size: 22px;
  color: var(--blue);
}}
.terminal-float {{
  position: absolute;
  left: 110px;
  top: 320px;
  width: 960px;
  background: #141824;
  color: #F8FAFC;
  border-radius: 24px;
  padding: 28px 34px;
  box-shadow: 0 24px 50px rgba(20,24,36,0.22);
}}
.term-dots {{
  display: flex;
  gap: 10px;
  margin-bottom: 18px;
}}
.term-dots span {{
  width: 14px;
  height: 14px;
  border-radius: 50%;
}}
.code-line {{
  font-size: 27px;
  line-height: 1.65;
  padding: 4px 12px;
  border-radius: 10px;
}}
.code-line.active {{
  background: rgba(56,189,248,0.18);
  color: #38BDF8;
}}
#alex-actor {{
  position: absolute;
  left: 1280px;
  bottom: 175px;
  width: 340px;
  height: 450px;
  z-index: 20;
  transform-origin: 50% 95%;
}}
.caption-bar {{
  position: absolute;
  left: 160px;
  right: 160px;
  bottom: 42px;
  background: rgba(20,24,36,0.94);
  color: #FFFFFF;
  border-radius: 22px;
  padding: 20px 36px;
  text-align: center;
  font-size: 30px;
  font-weight: 700;
  line-height: 1.35;
  z-index: 40;
  box-shadow: 0 14px 34px rgba(20,24,36,0.22);
}}
.caption-highlight {{
  color: #FBBF24;
}}
</style>
</head>
<body>
<div id="stage">
  <div class="studio-grid"></div>
  <div class="studio-floor"></div>

  <div class="hud-top">
    <div class="brand-pill">
      <img src="{logo_uri}" alt="TecnoCore Logo">
      <div>
        <div class="hud-sub mono">TECNOCORE ACADEMIA · TEMA {tema['numero']}</div>
        <div class="hud-title">{esc(titulo_tema_corto)}</div>
      </div>
    </div>
    <div class="scene-counter mono">ESCENA {num_escena:02d} / {total_escenas:02d}</div>
  </div>

  <div class="kinetic-header" id="kinetic-header">
    <div class="kinetic-kicker mono">{esc(escena.get('subtitulo_escena', '').upper())}</div>
    <h1 class="kinetic-h1">{esc(escena.get('titulo_escena', ''))}</h1>
  </div>

  <div id="props-layer"></div>

  <div id="alex-actor">
    <svg id="alex-svg" viewBox="0 0 220 290" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <clipPath id="clip-alex-chest">
          <rect x="97" y="143" width="26" height="26" rx="6"/>
        </clipPath>
      </defs>
      <ellipse id="alex-shadow" cx="110" cy="276" rx="52" ry="9" fill="rgba(20,24,36,0.16)"/>

      <g id="leg-l">
        <rect x="88" y="196" width="17" height="58" rx="8.5" fill="#1E293B"/>
        <path d="M82 252 h25 a7 7 0 0 1 7 7 v7 H77 a5 5 0 0 1 -5 -5 a9 9 0 0 1 10 -9 z" fill="#FFFFFF" stroke="#141824" stroke-width="2.5"/>
        <line x1="77" y1="262" x2="112" y2="262" stroke="#2563EB" stroke-width="2.5"/>
      </g>

      <g id="leg-r">
        <rect x="115" y="196" width="17" height="58" rx="8.5" fill="#1E293B"/>
        <path d="M113 252 h25 a9 9 0 0 1 10 9 a5 5 0 0 1 -5 5 h-37 v-7 a7 7 0 0 1 7 -7 z" fill="#FFFFFF" stroke="#141824" stroke-width="2.5"/>
        <line x1="114" y1="262" x2="147" y2="262" stroke="#2563EB" stroke-width="2.5"/>
      </g>

      <g id="alex-torso">
        <g id="arm-l">
          <rect x="65" y="128" width="18" height="40" rx="9" fill="#141824"/>
          <g id="forearm-l">
            <rect x="67" y="160" width="14" height="34" rx="7" fill="#F4C29F"/>
            <circle cx="74" cy="196" r="8" fill="#F4C29F"/>
          </g>
        </g>

        <path d="M76 126 C76 118, 144 118, 144 126 L140 204 C140 209, 80 209, 80 204 Z" fill="#141824"/>
        <path d="M98 120 Q110 131 122 120" stroke="#334155" stroke-width="2.5" fill="none"/>

        <rect x="95" y="141" width="30" height="30" rx="7" fill="#FFFFFF" fill-opacity="0.96"/>
        <image href="{logo_uri}" x="97" y="143" width="26" height="26" preserveAspectRatio="xMidYMid meet" clip-path="url(#clip-alex-chest)"/>

        <g id="arm-r">
          <rect x="137" y="128" width="18" height="40" rx="9" fill="#141824"/>
          <g id="forearm-r">
            <rect x="139" y="160" width="14" height="34" rx="7" fill="#F4C29F"/>
            <circle cx="146" cy="195" r="7.5" fill="#F4C29F"/>
            <rect x="143" y="197" width="6" height="14" rx="3" fill="#F4C29F"/>
          </g>
        </g>

        <g id="alex-head">
          <rect x="102" y="104" width="16" height="18" rx="7" fill="#E5AE86"/>
          <circle cx="81" cy="82" r="7" fill="#E5AE86"/>
          <circle cx="139" cy="82" r="7" fill="#E5AE86"/>
          <rect x="83" y="46" width="54" height="62" rx="26" fill="#F4C29F"/>
          <ellipse cx="92" cy="86" rx="5" ry="3" fill="#FB7185" fill-opacity="0.35"/>
          <ellipse cx="128" cy="86" rx="5" ry="3" fill="#FB7185" fill-opacity="0.35"/>
          <path d="M81 70 C79 42, 102 32, 124 38 C139 42, 143 56, 139 70 C137 56, 128 50, 114 51 C99 52, 87 57, 81 70 Z" fill="#1E1B18"/>
          <path d="M96 39 C106 29, 126 31, 133 43 C121 40, 107 41, 96 39 Z" fill="#292524"/>
          <path id="brow-l" d="M91 69 Q98 66 104 69" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>
          <path id="brow-r" d="M116 69 Q122 66 129 69" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>
          <g id="alex-eyes">
            <rect x="94" y="73" width="7" height="10" rx="3.5" fill="#141824"/>
            <circle cx="96" cy="75.5" r="1.6" fill="#FFFFFF"/>
            <rect x="119" y="73" width="7" height="10" rx="3.5" fill="#141824"/>
            <circle cx="121" cy="75.5" r="1.6" fill="#FFFFFF"/>
          </g>
          <ellipse id="alex-mouth" cx="110" cy="94" rx="7" ry="3" fill="#7F1D1D"/>
          <path id="sweat-drop" d="M146 56 C146 56, 152 65, 146 69 C140 65, 146 56, 146 56 Z" fill="#38BDF8" opacity="0"/>
        </g>
      </g>
    </svg>
  </div>

  <div class="caption-bar" id="caption-bar"></div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js"></script>
<script>
if (typeof gsap === "undefined") {{
  document.write('<script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"><\\/script>');
}}
</script>
<script>
const ESCENA = {escena_json};
const LOGO_URI = "{logo_uri}";
const FPS = {fps};
const TOTAL_FRAMES = {total_frames};
const DURACION = {duracion_seg:.3f};

function escapeHtml(str) {{
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}}

const propsLayer = document.getElementById("props-layer");
const captionBar = document.getElementById("caption-bar");
const palabras = String(ESCENA.narracion || "").split(/\\s+/).filter(Boolean);

function construirEscenario() {{
  const t = ESCENA.tipo_escena;
  if (t === "tienda_intro") {{
    propsLayer.innerHTML = `
      <div class="storefront" id="prop-store">
        <div class="store-awning">
          <img src="${{LOGO_URI}}" style="width:36px;height:36px;background:#fff;border-radius:8px;padding:2px;">
          <span>TIENDA TECNOCORE</span>
        </div>
        <div class="store-window">
          <div style="font-size:28px;font-weight:800;color:#1E3A8A;">¡BIENVENIDO AL TALLER!</div>
          <div style="font-size:19px;color:#3B82F6;font-weight:600;">Aprende viendo, tocando y creando</div>
        </div>
      </div>
    `;
  }} else if (t === "arrastre_componente") {{
    propsLayer.innerHTML = `
      <div class="slot-target" id="prop-slot">⚡ ENCAJA AQUÍ EL MÓDULO</div>
      <div class="ram-prop" id="prop-ram">
        <div style="font-size:26px;font-weight:800;">${{escapeHtml(ESCENA.pieza_arrastre || 'MÓDULO CLAVE')}}</div>
        <div class="mono" style="font-size:15px;opacity:0.9;">ALTA VELOCIDAD · TECNOCORE</div>
        <div class="ram-pins"></div>
      </div>
    `;
  }} else if (t === "comparativa_abierta") {{
    propsLayer.innerHTML = `
      <div class="open-card" id="card-izq" style="left:110px;top:340px;width:500px;border-color:#2563EB;">
        <div class="mono" style="color:#2563EB;font-weight:800;font-size:16px;margin-bottom:8px;">BLOQUE A</div>
        <div style="font-size:32px;font-weight:800;margin-bottom:10px;">${{escapeHtml(ESCENA.etiqueta_izq)}}</div>
        <div style="font-size:21px;color:#475569;">${{escapeHtml(ESCENA.detalle_izq)}}</div>
      </div>
      <div class="open-card" id="card-der" style="left:660px;top:340px;width:500px;border-color:#059669;">
        <div class="mono" style="color:#059669;font-weight:800;font-size:16px;margin-bottom:8px;">BLOQUE B</div>
        <div style="font-size:32px;font-weight:800;margin-bottom:10px;">${{escapeHtml(ESCENA.etiqueta_der)}}</div>
        <div style="font-size:21px;color:#475569;">${{escapeHtml(ESCENA.detalle_der)}}</div>
      </div>
    `;
  }} else if (t === "terminal_viva") {{
    const lineas = (ESCENA.lineas_codigo || ["# TecnoCore", "listo = True"]).map(
      (l, i) => `<div class="code-line mono" id="cline-${{i}}">${{escapeHtml(l)}}</div>`
    ).join("");
    propsLayer.innerHTML = `
      <div class="terminal-float" id="prop-term">
        <div class="term-dots">
          <span style="background:#EF4444;"></span>
          <span style="background:#F59E0B;"></span>
          <span style="background:#10B981;"></span>
        </div>
        ${{lineas}}
      </div>
    `;
  }} else if (t === "cierre_epico") {{
    propsLayer.innerHTML = `
      <div class="open-card" id="prop-seal" style="left:180px;top:325px;width:940px;display:flex;align-items:center;gap:32px;border-color:#059669;background:#ECFDF5;">
        <img src="${{LOGO_URI}}" style="width:130px;height:130px;background:#fff;border-radius:24px;padding:12px;border:2px solid #A7F3D0;">
        <div>
          <div class="mono" style="color:#059669;font-weight:800;font-size:18px;">🏆 ¡LECCIÓN DOMINADA!</div>
          <div style="font-size:36px;font-weight:800;margin:6px 0;">Siguiente paso: Boletín de 10 Retos</div>
          <div style="font-size:21px;color:#065F46;">Pon a prueba lo que acabas de ver con Alex</div>
        </div>
      </div>
    `;
  }} else {{
    const nodos = (ESCENA.nodos || []).slice(0, 3);
    const cards = nodos.map((n, idx) => `
      <div class="open-card" id="nodo-${{idx}}" style="left:${{100 + idx * 385}}px;top:365px;width:345px;">
        <div class="mono" style="color:#2563EB;font-weight:800;font-size:16px;margin-bottom:6px;">PASO 0${{idx + 1}}</div>
        <div style="font-size:26px;font-weight:800;margin-bottom:8px;">${{escapeHtml(n.titulo)}}</div>
        <div style="font-size:19px;color:#475569;">${{escapeHtml(n.desc)}}</div>
      </div>
    `).join("");
    propsLayer.innerHTML = cards;
  }}
}}

construirEscenario();

let tl = null;
if (typeof gsap !== "undefined") {{
  tl = gsap.timeline({{ paused: true }});
  tl.from("#kinetic-header", {{ y: -28, opacity: 0, duration: 0.8, ease: "power3.out" }}, 0);

  if (ESCENA.tipo_escena === "tienda_intro") {{
    gsap.set("#alex-actor", {{ left: 1620 }});
    tl.to("#alex-actor", {{ left: 1180, duration: DURACION * 0.16, ease: "power2.out" }}, 0.2)
      .to("#arm-l", {{ rotation: 115, svgOrigin: "74 134", duration: 0.5 }}, DURACION * 0.17)
      .to("#arm-l", {{ rotation: 85, svgOrigin: "74 134", duration: 0.4, yoyo: true, repeat: 5 }}, DURACION * 0.22)
      .to("#alex-actor", {{ y: -60, duration: 0.35, yoyo: true, repeat: 1, ease: "power2.out" }}, DURACION * 0.52)
      .to("#arm-l", {{ rotation: 58, svgOrigin: "74 134", duration: 0.5 }}, DURACION * 0.65);
  }} else if (ESCENA.tipo_escena === "arrastre_componente") {{
    gsap.set("#alex-actor", {{ left: 580 }});
    tl.to("#arm-l", {{ rotation: 58, svgOrigin: "74 134", duration: 0.5 }}, 0.4)
      .to("#sweat-drop", {{ opacity: 1, y: 12, duration: 0.6, repeat: 10, yoyo: true }}, DURACION * 0.12)
      .to(["#prop-ram", "#alex-actor"], {{ x: 720, duration: DURACION * 0.45, ease: "power1.inOut" }}, DURACION * 0.12)
      .to("#sweat-drop", {{ opacity: 0, duration: 0.2 }}, DURACION * 0.60)
      .to("#prop-slot", {{ borderColor: "#059669", backgroundColor: "#ECFDF5", color: "#059669", duration: 0.4 }}, DURACION * 0.60)
      .to("#alex-actor", {{ y: -68, duration: 0.35, yoyo: true, repeat: 1 }}, DURACION * 0.68);
  }} else if (ESCENA.tipo_escena === "cierre_epico") {{
    gsap.set("#alex-actor", {{ left: 1260 }});
    tl.from("#prop-seal", {{ scale: 0.88, opacity: 0, duration: 0.8, ease: "back.out(1.6)" }}, 0.4)
      .to("#arm-l", {{ rotation: 125, svgOrigin: "74 134", duration: 0.5 }}, DURACION * 0.15)
      .to("#arm-r", {{ rotation: -125, svgOrigin: "146 134", duration: 0.5 }}, DURACION * 0.15)
      .to("#alex-actor", {{ y: -75, duration: 0.4, yoyo: true, repeat: 3, ease: "power2.out" }}, DURACION * 0.35)
      .to("#alex-actor", {{ y: -75, duration: 0.4, yoyo: true, repeat: 3, ease: "power2.out" }}, DURACION * 0.72);
  }} else {{
    gsap.set("#alex-actor", {{ left: 1290 }});
    tl.to("#arm-l", {{ rotation: 62, svgOrigin: "74 134", duration: 0.5 }}, 0.5)
      .to("#alex-eyes", {{ x: -4, duration: 0.3 }}, 0.5)
      .to("#alex-actor", {{ left: 1215, duration: DURACION * 0.18, ease: "sine.inOut" }}, DURACION * 0.35)
      .to("#arm-l", {{ rotation: 46, svgOrigin: "74 134", duration: 0.45, yoyo: true, repeat: 3 }}, DURACION * 0.55)
      .to("#alex-actor", {{ y: -38, duration: 0.3, yoyo: true, repeat: 1 }}, DURACION * 0.78);
  }}

  ["#card-izq", "#card-der", "#nodo-0", "#nodo-1", "#nodo-2", "#prop-term", "#prop-store"].forEach((sel, idx) => {{
    if (document.querySelector(sel)) {{
      tl.from(sel, {{ y: 36, opacity: 0, duration: 0.7, ease: "back.out(1.4)" }}, 0.4 + idx * (DURACION * 0.14));
    }}
  }});
}}

window.seekToFrame = function(frameIdx) {{
  const t = Math.min(DURACION, Math.max(0, frameIdx / FPS));
  if (tl) {{
    tl.seek(t, false);
  }}

  const boca = document.getElementById("alex-mouth");
  if (boca) {{
    const apertura = 2.5 + Math.abs(Math.sin(t * 14.5)) * 5.2;
    boca.setAttribute("ry", apertura.toFixed(2));
  }}

  const ojos = document.getElementById("alex-eyes");
  if (ojos) {{
    const cicloParpadeo = t % 3.6;
    const scaleY = cicloParpadeo > 3.46 ? 0.15 : 1;
    ojos.setAttribute("transform", `translate(-3, 0) scale(1, ${{scaleY}})`);
  }}

  const torso = document.getElementById("alex-torso");
  if (torso) {{
    const dy = Math.sin(t * 3.0) * 2.4;
    torso.setAttribute("transform", `translate(0, ${{dy.toFixed(2)}})`);
  }}

  if (palabras.length > 0) {{
    const prog = Math.min(0.999, t / Math.max(0.1, DURACION));
    const idxPalabra = Math.floor(prog * palabras.length);
    const ventana = 11;
    const bloqueInicio = Math.floor(idxPalabra / ventana) * ventana;
    const trozo = palabras.slice(bloqueInicio, bloqueInicio + ventana);
    const htmlCaps = trozo.map((w, i) => {{
      const globalIdx = bloqueInicio + i;
      return globalIdx === idxPalabra
        ? `<span class="caption-highlight">${{escapeHtml(w)}}</span>`
        : escapeHtml(w);
    }}).join(" ");
    captionBar.innerHTML = htmlCaps;
  }}

  const codeLines = document.querySelectorAll(".code-line");
  if (codeLines.length > 0) {{
    const activeLine = Math.min(codeLines.length - 1, Math.floor((t / Math.max(0.1, DURACION)) * codeLines.length));
    codeLines.forEach((el, i) => el.classList.toggle("active", i === activeLine));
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

def procesar_curso(
    curso_id: int,
    solo_tema: Optional[int] = None,
    solo_pdf: bool = False,
    fps: int = VIDEO_FPS,
    workers: Optional[int] = None,
    min_duracion: float = MIN_VIDEO_SECONDS,
    curso_json_path: Optional[str] = None,
) -> None:
    log.info("====================================================================")
    log.info("  TECNOCORE ACADEMIA · GENERADOR DE CURSOS v10.2 (YOUTUBE + >4 MIN)")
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

    db.actualizar_profesor_curso(curso_id, profesor_id)

    carpeta_curso = OUTPUT_ROOT / f"curso_{curso_id}"
    carpeta_curso.mkdir(parents=True, exist_ok=True)

    telemetria(5, "Preparando la hoja de ruta del curso con mucho cariño...")
    temas = planificar_temario_curso(rotator, curso)
    (carpeta_curso / "hoja_de_ruta.json").write_text(
        json.dumps(temas, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    telemetria(10, f"Hoja de ruta lista ({len(temas)} temas). ¡Empezamos!")

    if solo_tema is not None:
        temas = [t for t in temas if int(t["numero"]) == solo_tema]

    total_temas = len(temas)
    for idx_t, tema in enumerate(temas, start=1):
        num_t = int(tema["numero"])
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", tema["titulo"]).strip("_")[:45]
        carpeta_tema = carpeta_curso / f"Tema_{num_t}_{slug}"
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
        ruta_video = carpeta_tema / f"Tema_{num_t}_{slug}.mp4"

        telemetria(base_pct + 6, f"[{idx_t}/{total_temas}] Generando Apuntes PDF, Boletín 10 Retos y Miniatura...")
        html_ap = html_apuntes_pdf(curso, tema, paquete, logo_uri)
        html_bol = html_boletin_retos_pdf(curso, tema, paquete, logo_uri)
        html_min = html_miniatura_png(curso, tema, paquete, logo_uri)
        renderizar_html_a_pdf_y_png(
            html_ap, ruta_apuntes, html_bol, ruta_boletin, html_min, ruta_miniatura
        )

        duracion_total_video = 0.0
        url_video_final = ""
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
            url_video_final = yt.subir_video(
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
        url_miniatura = db.subir_documento_storage(
            ruta_miniatura, BUCKET_APUNTES, f"{prefix_storage}_miniatura.png", "image/png"
        )

        db.guardar_tema_bd(
            curso_id=curso_id,
            numero_tema=num_t,
            titulo=tema["titulo"],
            resumen=tema.get("resumen", ""),
            rutas={
                "video": url_video_final,
                "apuntes_pdf": url_apuntes,
                "boletin_pdf": url_boletin,
                "miniatura": url_miniatura,
            },
        )
        log.info(f"🎉 Tema {num_t} completado y publicado correctamente.")

    telemetria(100, f"¡Curso ID {curso_id} generado al 100% con el estilo oficial TecnoCore!")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="TecnoCore Academia · Generador de Cursos v10.2 (Autodiscovery + YouTube + >4 min)"
    )
    parser.add_argument("--curso-id", type=int, help="ID del curso en Supabase (o modo local)")
    parser.add_argument("--tema", type=int, default=None, help="Generar solo un número de tema concreto")
    parser.add_argument("--solo-pdf", action="store_true", help="Generar solo Apuntes PDF, Boletín y Miniatura")
    parser.add_argument("--fps", type=int, default=VIDEO_FPS, help="Fotogramas por segundo del vídeo (24 o 30)")
    parser.add_argument("--workers", type=int, default=None, help="Número de procesos paralelos de render")
    parser.add_argument("--min-duracion", type=float, default=MIN_VIDEO_SECONDS, help="Duración mínima del vídeo en segundos (por defecto 245s)")
    parser.add_argument("--curso-json", type=str, default=None, help="Ruta opcional a JSON local del curso")
    parser.add_argument("--dry-run", action="store_true", help="Verifica configuración, dependencias y conexión sin generar")
    args = parser.parse_args()

    if args.dry_run:
        cargar_logo_base64()
        rot = GeminiRotatorBlindado(GEMINI_API_KEY)
        yt_test = YouTubeUploaderBlindado(
            YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN, YOUTUBE_TOKEN_JSON, YOUTUBE_PRIVACY
        )
        log.info(
            f"✅ Dry-run OK | Modelos descubiertos: {len(rot.candidatos)} | "
            f"Supabase: {bool(SUPABASE_URL and SUPABASE_KEY)} | YouTube: {yt_test.enabled}"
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
    )


if __name__ == "__main__":
    main()