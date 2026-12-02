import base64
import html
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from urllib.parse import quote

import requests
from playwright.sync_api import sync_playwright
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def obtener_env_obligatoria(nombre: str) -> str:
    valor = os.environ.get(nombre, "").strip()
    if not valor:
        raise RuntimeError(f"Falta la variable de entorno obligatoria: {nombre}")
    return valor


SUPABASE_URL = obtener_env_obligatoria("SUPABASE_URL").rstrip("/")
SUPABASE_SERVICE_KEY = obtener_env_obligatoria("SUPABASE_SERVICE_ROLE_KEY")
GEMINI_API_KEY = obtener_env_obligatoria("GEMINI_API_KEY")

YT_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
YT_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
YT_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()

BUCKET_APUNTES = os.environ.get("BUCKET_APUNTES", "apuntes").strip() or "apuntes"
BUCKET_BOLETINES = os.environ.get("BUCKET_BOLETINES", "boletines").strip() or "boletines"

CHROMIUM_ARGS = [
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
]

TTS_CUOTA_AGOTADA = False


def crear_sesion_http() -> requests.Session:
    sesion = requests.Session()
    retry = Retry(
        total=3,
        connect=3,
        read=3,
        backoff_factor=1.5,
        status_forcelist=(500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    sesion.mount("https://", adapter)
    sesion.mount("http://", adapter)
    return sesion


HTTP = crear_sesion_http()


def sb_headers(prefer: str = "return=representation") -> dict[str, str]:
    return {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        "Prefer": prefer,
    }


def esc(texto: object) -> str:
    return html.escape(str(texto or ""), quote=True)


def formatear_texto_rico(texto: object) -> str:
    """Escapa HTML de forma segura y convierte saltos de línea y código inline (`cmd`)."""
    seguro = esc(texto)
    seguro = re.sub(
        r"`([^`\n]+)`",
        r"<code style='background:#e2e8f0;padding:1px 6px;border-radius:5px;font-family:monospace;font-size:0.93em'>\1</code>",
        seguro,
    )
    return seguro.replace("\n", "<br>")


def actualizar_progreso_tiempo_real(estado_job: dict) -> None:
    """Actualiza (o crea si no existe) curso_job_actual en public.configuracion sin provocar 409."""
    url_patch = f"{SUPABASE_URL}/rest/v1/configuracion?clave=eq.curso_job_actual"
    try:
        r = HTTP.patch(url_patch, headers=sb_headers("return=representation"), json={"valor": estado_job}, timeout=20)
        if r.ok:
            filas = r.json() if r.text else []
            if isinstance(filas, list) and len(filas) > 0:
                return
            url_upsert = f"{SUPABASE_URL}/rest/v1/configuracion?on_conflict=clave"
            r_ins = HTTP.post(
                url_upsert,
                headers=sb_headers("resolution=merge-duplicates,return=minimal"),
                json=[{"clave": "curso_job_actual", "valor": estado_job}],
                timeout=20,
            )
            if not r_ins.ok:
                print(f"⚠️ Aviso insertando progreso en Supabase ({r_ins.status_code}): {r_ins.text[:200]}")
        else:
            print(f"⚠️ Aviso actualizando progreso en Supabase ({r.status_code}): {r.text[:200]}")
    except requests.RequestException as exc:
        print(f"⚠️ Error de red actualizando progreso en Supabase: {exc}")


def actualizar_leccion_db(curso_id: int, orden_leccion: int, datos: dict) -> None:
    url = f"{SUPABASE_URL}/rest/v1/lecciones?curso_id=eq.{curso_id}&orden_leccion=eq.{orden_leccion}"
    try:
        r = HTTP.patch(url, headers=sb_headers(), json=datos, timeout=20)
        if not r.ok:
            print(f"⚠️ Aviso actualizando lección {orden_leccion} ({r.status_code}): {r.text[:200]}")
        else:
            filas = r.json() if r.text else []
            if isinstance(filas, list) and len(filas) == 0:
                print(f"⚠️ Aviso: ninguna fila actualizada en lecciones para curso={curso_id}, orden={orden_leccion}")
    except requests.RequestException as exc:
        print(f"⚠️ Error de red actualizando lección {orden_leccion}: {exc}")


def actualizar_curso_db(curso_id: int, datos: dict) -> None:
    url = f"{SUPABASE_URL}/rest/v1/cursos?id=eq.{curso_id}"
    try:
        r = HTTP.patch(url, headers=sb_headers(), json=datos, timeout=20)
        if not r.ok:
            print(f"⚠️ Aviso actualizando curso {curso_id} ({r.status_code}): {r.text[:200]}")
    except requests.RequestException as exc:
        print(f"⚠️ Error de red actualizando curso {curso_id}: {exc}")


def subir_archivo_storage(bucket: str, ruta_remota: str, ruta_local: Path, content_type: str) -> str:
    ruta_sanitizada = re.sub(r"[^a-zA-Z0-9._/-]", "-", ruta_remota.lstrip("/"))
    limpia = quote(ruta_sanitizada, safe="/")
    url = f"{SUPABASE_URL}/storage/v1/object/{bucket}/{limpia}"
    headers = {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": content_type,
        "x-upsert": "true",
    }
    datos = ruta_local.read_bytes()
    ultimo_error = ""
    for intento in range(1, 4):
        try:
            r = HTTP.post(url, headers=headers, data=datos, timeout=120)
            if r.ok:
                return f"{SUPABASE_URL}/storage/v1/object/public/{bucket}/{limpia}"
            ultimo_error = f"{r.status_code} {r.text[:250]}"
        except requests.RequestException as exc:
            ultimo_error = str(exc)
        if intento < 3:
            time.sleep(2 * intento)

    raise RuntimeError(f"Error subiendo {ruta_remota} a {bucket} tras 3 intentos: {ultimo_error}")


def obtener_token_youtube() -> str | None:
    if not (YT_CLIENT_ID and YT_CLIENT_SECRET and YT_REFRESH_TOKEN):
        print("ℹ️ Credenciales de YouTube no configuradas; se omitirá la subida de vídeos.")
        return None
    try:
        r = HTTP.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": YT_CLIENT_ID,
                "client_secret": YT_CLIENT_SECRET,
                "refresh_token": YT_REFRESH_TOKEN,
                "grant_type": "refresh_token",
            },
            timeout=30,
        )
        if not r.ok:
            print(f"⚠️ No se pudo refrescar el token de YouTube ({r.status_code}): {r.text[:250]}")
            return None
        token = r.json().get("access_token")
        if not token:
            print("⚠️ Respuesta OAuth de YouTube sin access_token.")
            return None
        return token
    except requests.RequestException as exc:
        print(f"⚠️ Error de red obteniendo token de YouTube: {exc}")
        return None


def sanitizar_texto_youtube(texto: str, max_len: int, permitir_saltos: bool = False) -> str:
    """Limpia caracteres prohibidos por YouTube Data API v3 (<, >, control) y recorta sin cortar palabras."""
    limpio = str(texto or "")
    limpio = limpio.replace("<", "‹").replace(">", "›")
    if permitir_saltos:
        limpio = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", limpio).strip()
    else:
        limpio = re.sub(r"[\x00-\x1f\x7f]+", " ", limpio)
        limpio = re.sub(r"\s+", " ", limpio).strip()

    if len(limpio) <= max_len:
        return limpio
    recortado = limpio[:max_len].rsplit(" ", 1)[0].strip()
    return recortado if len(recortado) >= max_len // 2 else limpio[:max_len].strip()


def sanitizar_tags_youtube(tags: list[str]) -> list[str]:
    """Valida etiquetas para que nunca superen los 500 chars totales ni lleven símbolos inválidos."""
    resultado: list[str] = []
    vistas: set[str] = set()
    total_chars = 0
    for raw in tags or []:
        t = re.sub(r'[<>"#&\\/\x00-\x1f\x7f]', " ", str(raw or ""))
        t = re.sub(r"\s+", " ", t).strip()[:30]
        if len(t) < 2:
            continue
        clave = t.lower()
        if clave in vistas:
            continue
        costo = len(t) + 3
        if total_chars + costo > 420:
            break
        vistas.add(clave)
        resultado.append(t)
        total_chars += costo
    return resultado


def crear_playlist_youtube(token: str, titulo_curso: str, descripcion: str, es_gratis: bool) -> str | None:
    privacidad = "public" if es_gratis else "unlisted"
    titulo_limpio = sanitizar_texto_youtube(f"{titulo_curso} · TecnoCore Academia", 145) or "Curso TecnoCore Academia"
    desc_limpia = sanitizar_texto_youtube(descripcion, 4800, permitir_saltos=True)
    try:
        r = HTTP.post(
            "https://www.googleapis.com/youtube/v3/playlists?part=snippet,status",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json; charset=UTF-8",
            },
            json={
                "snippet": {
                    "title": titulo_limpio,
                    "description": desc_limpia,
                },
                "status": {"privacyStatus": privacidad},
            },
            timeout=30,
        )
        if not r.ok:
            print(f"⚠️ No se pudo crear la playlist ({r.status_code}): {r.text[:350]}")
            return None
        return r.json().get("id")
    except requests.RequestException as exc:
        print(f"⚠️ Error de red creando la playlist de YouTube: {exc}")
        return None


def anadir_video_a_playlist(token: str, playlist_id: str, video_id: str) -> None:
    try:
        pl_resp = HTTP.post(
            "https://www.googleapis.com/youtube/v3/playlistItems?part=snippet",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json; charset=UTF-8",
            },
            json={
                "snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video", "videoId": video_id},
                }
            },
            timeout=30,
        )
        if not pl_resp.ok:
            print(f"   ⚠️ No se pudo añadir vídeo {video_id} a playlist ({pl_resp.status_code}): {pl_resp.text[:220]}")
    except requests.RequestException as exc:
        print(f"   ⚠️ Error de red añadiendo vídeo {video_id} a playlist: {exc}")


def subir_video_youtube(
    token: str,
    ruta_mp4: Path,
    ruta_miniatura: Path | None,
    playlist_id: str | None,
    titulo: str,
    descripcion: str,
    tags: list[str],
    es_gratis: bool,
) -> str | None:
    if not ruta_mp4.exists() or ruta_mp4.stat().st_size == 0:
        print(f"⚠️ Vídeo no encontrado o vacío: {ruta_mp4}")
        return None

    privacidad = "public" if es_gratis else "unlisted"
    titulo_limpio = sanitizar_texto_youtube(titulo, 95) or "Clase TecnoCore Academia"
    desc_limpia = sanitizar_texto_youtube(descripcion, 4800, permitir_saltos=True)
    tags_limpios = sanitizar_tags_youtube(tags)

    snippet: dict = {
        "title": titulo_limpio,
        "description": desc_limpia,
        "categoryId": "27",
    }
    if tags_limpios:
        snippet["tags"] = tags_limpios

    metadata = {
        "snippet": snippet,
        "status": {
            "privacyStatus": privacidad,
            "selfDeclaredMadeForKids": False,
        },
    }

    try:
        # OJO: El endpoint de subida resumable en YouTube Data API v3 lleva /upload/ en la ruta
        init_resp = HTTP.post(
            "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": "video/mp4",
                "X-Upload-Content-Length": str(ruta_mp4.stat().st_size),
            },
            json=metadata,
            timeout=30,
        )
        if not init_resp.ok:
            print(
                f"⚠️ Error iniciando subida a YouTube ({init_resp.status_code}) "
                f"[título='{titulo_limpio}']: {init_resp.text[:300]}"
            )
            return None

        upload_uri = init_resp.headers.get("Location")
        if not upload_uri:
            print("⚠️ YouTube no devolvió cabecera Location para la subida resumable.")
            return None

        video_bytes = ruta_mp4.read_bytes()
        up_resp = None
        for intento in range(1, 3):
            up_resp = HTTP.put(
                upload_uri,
                headers={"Content-Type": "video/mp4"},
                data=video_bytes,
                timeout=300,
            )
            if up_resp.ok:
                break
            time.sleep(3 * intento)

        if up_resp is None or not up_resp.ok:
            codigo = up_resp.status_code if up_resp is not None else "sin_respuesta"
            detalle = up_resp.text[:300] if up_resp is not None else ""
            print(f"⚠️ Error subiendo binario MP4 a YouTube ({codigo}): {detalle}")
            return None

        video_id = up_resp.json().get("id")
        if not video_id:
            print("⚠️ YouTube completó la subida pero no devolvió video_id.")
            return None

        if ruta_miniatura and ruta_miniatura.exists():
            try:
                th_resp = HTTP.post(
                    f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}&uploadType=media",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "image/png",
                    },
                    data=ruta_miniatura.read_bytes(),
                    timeout=60,
                )
                if not th_resp.ok:
                    print(f"   ⚠️ Miniatura no aplicada ({th_resp.status_code}): {th_resp.text[:200]}")
            except requests.RequestException as exc:
                print(f"   ⚠️ Error de red aplicando miniatura: {exc}")

        if playlist_id:
            anadir_video_a_playlist(token, playlist_id, video_id)

        return f"https://www.youtube.com/watch?v={video_id}"

    except requests.RequestException as exc:
        print(f"⚠️ Error de red durante subida a YouTube: {exc}")
        return None


def svg_ilustracion(tipo: str) -> str:
    """Dibujitos vectoriales amigables para portadas y miniaturas."""
    if tipo == "mapa_tesoro":
        return """
        <svg viewBox="0 0 320 180" width="320" height="180" xmlns="http://www.w3.org/2000/svg">
          <rect x="18" y="18" width="284" height="144" rx="22" fill="#fef3c7" stroke="#d97706" stroke-width="4"/>
          <path d="M52 122 C95 65, 135 145, 180 85 C215 42, 245 70, 268 52" stroke="#dc2626" stroke-width="5" stroke-dasharray="9 7" fill="none" stroke-linecap="round"/>
          <circle cx="52" cy="122" r="12" fill="#16a34a"/>
          <text x="52" y="126" text-anchor="middle" fill="#fff" font-size="11" font-weight="bold">INICIO</text>
          <circle cx="176" cy="90" r="10" fill="#2563eb"/>
          <rect x="252" y="34" width="28" height="24" rx="5" fill="#f59e0b" stroke="#78350f" stroke-width="3"/>
          <text x="266" y="50" text-anchor="middle" fill="#78350f" font-size="11" font-weight="bold">★</text>
        </svg>"""
    if tipo == "escudo":
        return """
        <svg viewBox="0 0 280 170" width="280" height="170" xmlns="http://www.w3.org/2000/svg">
          <path d="M140 20 L215 48 V98 C215 134 182 152 140 162 C98 152 65 134 65 98 V48 Z" fill="#1d4ed8" stroke="#38bdf8" stroke-width="5"/>
          <circle cx="122" cy="84" r="7" fill="#fff"/>
          <circle cx="158" cy="84" r="7" fill="#fff"/>
          <path d="M125 104 Q140 116 155 104" stroke="#fbbf24" stroke-width="5" fill="none" stroke-linecap="round"/>
        </svg>"""
    return """
    <svg viewBox="0 0 280 170" width="280" height="170" xmlns="http://www.w3.org/2000/svg">
      <rect x="55" y="22" width="170" height="106" rx="18" fill="#0f172a" stroke="#38bdf8" stroke-width="5"/>
      <circle cx="115" cy="70" r="7" fill="#38bdf8"/>
      <circle cx="165" cy="70" r="7" fill="#38bdf8"/>
      <path d="M122 92 Q140 106 158 92" stroke="#fbbf24" stroke-width="5" fill="none" stroke-linecap="round"/>
      <path d="M35 134 H245 L228 150 H52 Z" fill="#2563eb"/>
    </svg>"""


def cargar_html_en_pagina(page, contenido_html: str) -> None:
    page.set_content(contenido_html, wait_until="load", timeout=30000)
    try:
        page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
    except Exception:
        pass


def render_pdf_con_portada(browser, html_completo: str, pdf_salida: Path) -> None:
    context = browser.new_context(viewport={"width": 1240, "height": 1754})
    try:
        page = context.new_page()
        cargar_html_en_pagina(page, html_completo)
        page.pdf(
            path=str(pdf_salida),
            format="A4",
            print_background=True,
            margin={"top": "0mm", "right": "0mm", "bottom": "0mm", "left": "0mm"},
        )
    finally:
        context.close()


def render_miniatura_1280x720(
    browser,
    badge: str,
    titular: str,
    sub: str,
    tipo_svg: str,
    logo_data_uri: str,
    png_salida: Path,
) -> None:
    html_card = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@700;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{
    width:1280px; height:720px; overflow:hidden;
    font-family:'Poppins',sans-serif;
    background:linear-gradient(135deg,#050d1f 0%,#0b2149 60%,#1d4ed8 100%);
    color:#fff; padding:42px 52px; display:flex; flex-direction:column; justify-content:space-between;
  }}
  .top {{ display:flex; justify-content:space-between; align-items:center; }}
  .badge {{ background:#fbbf24; color:#0f172a; font-weight:900; font-size:22px; padding:8px 22px; border-radius:999px; }}
  .logo {{ width:92px; height:92px; border-radius:20px; background:#071226; padding:8px; object-fit:contain; border:2px solid rgba(255,255,255,0.25); }}
  .mid {{ display:flex; align-items:center; justify-content:space-between; gap:30px; }}
  h1 {{ font-size:54px; font-weight:900; line-height:1.1; max-width:740px; text-shadow:0 6px 24px rgba(0,0,0,0.45); }}
  p.sub {{ font-size:23px; color:#bae6fd; margin-top:14px; font-weight:700; max-width:700px; }}
  .bot {{ font-size:20px; font-weight:700; color:#fde68a; }}
</style></head><body>
  <div class="top">
    <span class="badge">{esc(badge)}</span>
    {f'<img class="logo" src="{logo_data_uri}"/>' if logo_data_uri else '<div style="font-weight:900;font-size:24px">TECNOCORE</div>'}
  </div>
  <div class="mid">
    <div>
      <h1>{esc(titular)}</h1>
      <p class="sub">{esc(sub)}</p>
    </div>
    <div>{svg_ilustracion(tipo_svg)}</div>
  </div>
  <div class="bot">TecnoCore Academia · Aprende sin complicaciones</div>
</body></html>"""
    context = browser.new_context(viewport={"width": 1280, "height": 720})
    try:
        page = context.new_page()
        cargar_html_en_pagina(page, html_card)
        page.screenshot(path=str(png_salida), full_page=False)
    finally:
        context.close()


def preparar_texto_locucion(texto: str, max_chars: int = 2600) -> str:
    """Limpia el guion y corta por frase completa para enviarlo en una sola llamada TTS."""
    limpio = re.sub(r"[#*_`]+", "", texto or "")
    limpio = limpio.replace("€", " euros").replace("%", " por ciento")
    limpio = re.sub(r"\s+", " ", limpio).strip()
    if len(limpio) <= max_chars:
        return limpio

    frases = re.split(r"(?<=[.!?])\s+", limpio)
    acumulado = ""
    for frase in frases:
        if len(acumulado) + len(frase) + 1 <= max_chars:
            acumulado = f"{acumulado} {frase}".strip()
        else:
            break
    return acumulado or limpio[:max_chars]


def extraer_pcm_de_audio_gemini(raw_bytes: bytes) -> bytes:
    """Si Gemini devuelve WAV con cabecera RIFF, extrae los frames PCM; si es PCM crudo, lo devuelve tal cual."""
    if raw_bytes.startswith(b"RIFF"):
        with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
            return wf.readframes(wf.getnframes())
    return raw_bytes


def sintetizar_audio_respaldo_local(guion_limpio: str, wav_salida: Path) -> bool:
    """Respaldo gratuito con edge-tts o espeak-ng si la cuota diaria de Gemini TTS se agota."""
    if shutil.which("edge-tts"):
        mp3_tmp = wav_salida.with_suffix(".mp3")
        res = subprocess.run(
            ["edge-tts", "--voice", "es-ES-AlvaroNeural", "--text", guion_limpio, "--write-media", str(mp3_tmp)],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and mp3_tmp.exists() and mp3_tmp.stat().st_size > 2000:
            conv = subprocess.run(
                ["ffmpeg", "-y", "-i", str(mp3_tmp), "-ar", "24000", "-ac", "1", str(wav_salida)],
                capture_output=True,
                text=True,
            )
            mp3_tmp.unlink(missing_ok=True)
            if conv.returncode == 0 and wav_salida.exists() and wav_salida.stat().st_size > 2000:
                return True

    if shutil.which("espeak-ng"):
        res = subprocess.run(
            ["espeak-ng", "-v", "es", "-s", "155", "-w", str(wav_salida), guion_limpio],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and wav_salida.exists() and wav_salida.stat().st_size > 2000:
            return True

    return False


def sintetizar_wav_gemini(texto: str, voz: str, wav_salida: Path) -> bool:
    global TTS_CUOTA_AGOTADA
    guion_limpio = preparar_texto_locucion(texto)
    if not guion_limpio:
        return False

    if not TTS_CUOTA_AGOTADA:
        for intento in range(1, 3):
            try:
                r = HTTP.post(
                    "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent",
                    params={"key": GEMINI_API_KEY},
                    json={
                        "contents": [
                            {
                                "parts": [
                                    {
                                        "text": (
                                            "Habla en español de España con tono cercano, didáctico, "
                                            f"amigable y natural: {guion_limpio}"
                                        )
                                    }
                                ]
                            }
                        ],
                        "generationConfig": {
                            "responseModalities": ["AUDIO"],
                            "speechConfig": {
                                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz or "Aoede"}}
                            },
                        },
                    },
                    timeout=90,
                )
                if r.status_code == 429:
                    detalle = r.text
                    if "PerDay" in detalle or "limit: 0" in detalle or intento == 2:
                        print("   ℹ️ Cuota de Gemini TTS alcanzada; usando respaldo de voz local/silencio.")
                        TTS_CUOTA_AGOTADA = True
                        break
                    print("   ⏳ Pausa de 15s por límite de ritmo en Gemini TTS...")
                    time.sleep(15)
                    continue

                if not r.ok:
                    print(f"   ⚠️ Gemini TTS respondió {r.status_code}: {r.text[:200]}")
                    break

                candidates = r.json().get("candidates") or []
                parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
                inline = parts[0].get("inlineData") if parts else None
                if inline and inline.get("data"):
                    raw = base64.b64decode(inline["data"])
                    pcm = extraer_pcm_de_audio_gemini(raw)
                    if len(pcm) >= 2000:
                        with wave.open(str(wav_salida), "wb") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(24000)
                            wf.writeframes(pcm)
                        return True
                break
            except Exception as exc:
                print(f"   ⚠️ Fallo generando TTS con Gemini: {exc}")
                break

    return sintetizar_audio_respaldo_local(guion_limpio, wav_salida)


def ejecutar_ffmpeg(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg falló ({res.returncode}): {res.stderr[-500:]}")


def generar_voz_y_video_16x9(
    browser,
    guion: str,
    titulo_pantalla: str,
    subtitulo_pantalla: str,
    voz: str,
    mp4_salida: Path,
    tmp_dir: Path,
) -> None:
    """Genera locución con Gemini TTS (o respaldo) y compone vídeo 1920x1080 en 16:9 con FFmpeg."""
    wav_path = tmp_dir / f"voz_{mp4_salida.stem}.wav"
    tiene_voz = sintetizar_wav_gemini(guion, voz, wav_path)

    png_slide = tmp_dir / f"slide_{mp4_salida.stem}.png"
    render_miniatura_1280x720(
        browser,
        "TECNOCORE ACADEMIA",
        titulo_pantalla,
        subtitulo_pantalla,
        "pc_feliz",
        "",
        png_slide,
    )

    if tiene_voz and wav_path.exists() and wav_path.stat().st_size > 2000:
        ejecutar_ffmpeg(
            [
                "ffmpeg", "-y",
                "-loop", "1", "-i", str(png_slide),
                "-i", str(wav_path),
                "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:#050d1f,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-c:a", "aac", "-b:a", "128k",
                "-shortest",
                str(mp4_salida),
            ]
        )
    else:
        ejecutar_ffmpeg(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                "-loop", "1", "-i", str(png_slide),
                "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:#050d1f,format=yuv420p",
                "-t", "20",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                "-c:a", "aac", "-b:a", "96k",
                str(mp4_salida),
            ]
        )


def construir_html_pdf_tema(curso_titulo: str, numero_tema: int, tema: dict, logo_uri: str) -> str:
    titulo = tema.get("titulo") or f"Tema {numero_tema}"
    bloque = tema.get("bloque_titulo") or "Bloque principal"
    lema = tema.get("lema_portada") or "¡Sin rollos raros, directo a lo que sirve de verdad!"
    tipo_svg = tema.get("dibujo_tipo") or "pc_feliz"
    teoria = formatear_texto_rico(tema.get("contenido_teoria") or "")
    ejercicios = tema.get("ejercicios") or []

    ej_html = "".join(
        f"""<div class="ej-card">
          <div class="ej-num">Ejercicio {i + 1}: {esc(ej.get('titulo') or 'A practicar')}</div>
          <div>{formatear_texto_rico(ej.get('enunciado') or '')}</div>
          {f"<div class='ej-pista'>💡 Pista: {formatear_texto_rico(ej.get('pista'))}</div>" if ej.get('pista') else ""}
        </div>"""
        for i, ej in enumerate(ejercicios)
        if isinstance(ej, dict)
    ) or "<div class='ej-card'>Prueba todo lo visto en tu equipo con calma y sin miedo a equivocarte.</div>"

    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700;900&display=swap" rel="stylesheet">
<style>
  @page {{ size:A4; margin:0; }}
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ font-family:'Poppins',sans-serif; color:#0f172a; background:#fff; }}
  .portada {{
    width:210mm; height:297mm; padding:16mm 18mm;
    background:radial-gradient(circle at 85% 12%,#e0f2fe 0%,#f8fafc 55%,#eff6ff 100%);
    display:flex; flex-direction:column; justify-content:space-between; align-items:center;
    text-align:center; border:6px solid #1d4ed8; page-break-after:always;
  }}
  .pill {{ background:#1d4ed8; color:#fff; padding:7px 20px; border-radius:999px; font-weight:700; font-size:10.5pt; }}
  .logo {{ width:205px; height:205px; object-fit:contain; border-radius:34px; background:#071226; padding:14px; box-shadow:0 16px 34px rgba(29,78,216,0.22); }}
  .tema-tag {{ font-size:12pt; font-weight:900; color:#0284c7; text-transform:uppercase; }}
  h1 {{ font-size:25pt; font-weight:900; line-height:1.15; max-width:165mm; }}
  .lema {{ background:#fff; border:2px dashed #38bdf8; border-radius:18px; padding:12px 18px; font-size:11.5pt; font-weight:600; color:#334155; max-width:155mm; }}
  .pie {{ width:100%; border-top:2px solid #cbd5e1; padding-top:10px; display:flex; justify-content:space-between; font-size:9.5pt; font-weight:700; color:#1e3a8a; }}
  .cuerpo {{ padding:18mm 20mm; }}
  h2 {{ font-size:18pt; font-weight:900; color:#1d4ed8; margin-bottom:10px; }}
  .teoria {{ font-size:11pt; line-height:1.65; margin-bottom:22px; }}
  .ej-card {{ background:#f0f9ff; border-left:5px solid #0284c7; border-radius:10px; padding:12px 14px; margin-bottom:10px; font-size:10.5pt; page-break-inside:avoid; }}
  .ej-num {{ font-weight:700; color:#0f172a; margin-bottom:4px; }}
  .ej-pista {{ font-size:9.5pt; color:#0369a1; margin-top:4px; font-weight:600; }}
</style></head><body>
  <section class="portada">
    <span class="pill">{esc(curso_titulo)} · {esc(bloque)}</span>
    {f'<img class="logo" src="{logo_uri}"/>' if logo_uri else '<div style="font-size:32pt;font-weight:900;color:#1d4ed8">TecnoCore</div>'}
    <div>{svg_ilustracion(tipo_svg)}</div>
    <div>
      <div class="tema-tag">TEMA {numero_tema:02d} · APUNTES Y PRÁCTICA</div>
      <h1>{esc(titulo)}</h1>
    </div>
    <p class="lema">«{esc(lema)}»</p>
    <div class="pie">
      <span>TecnoCore Academia</span>
      <span>Apuntes claros y sin complicaciones</span>
    </div>
  </section>
  <main class="cuerpo">
    <h2>Vamos al lío: ¿de qué va este tema?</h2>
    <div class="teoria">{teoria}</div>
    <h2>Ejercicios para soltarte</h2>
    {ej_html}
  </main>
</body></html>"""


def main() -> None:
    curso_id = int(obtener_env_obligatoria("CURSO_ID"))
    raw_curso_json = obtener_env_obligatoria("CURSO_JSON")
    try:
        curso_data = json.loads(raw_curso_json)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"CURSO_JSON no contiene un JSON válido: {exc}") from exc

    titulo_curso = curso_data.get("titulo") or "Curso TecnoCore"
    es_gratis = curso_data.get("tipo_acceso") == "gratis"
    voz = curso_data.get("voz_ia") or "Aoede"
    temas = curso_data.get("temas") or []
    mapa = curso_data.get("mapa_tesoro") or {}

    logo_path = Path("logo.png")
    logo_uri = (
        f"data:image/png;base64,{base64.b64encode(logo_path.read_bytes()).decode('ascii')}"
        if logo_path.exists()
        else ""
    )

    estado_job: dict = {
        "curso_id": curso_id,
        "titulo_curso": titulo_curso,
        "tipo_acceso": "gratis" if es_gratis else "pago_unico",
        "estado_global": "en_proceso",
        "error_detalle": "",
        "playlist_url": "",
        "video_bienvenida_url": "",
        "pdf_mapa_tesoro_url": "",
        "temas": [
            {
                "orden": i + 1,
                "titulo": t.get("titulo") or f"Tema {i + 1}",
                "estado": "pendiente",
                "paso": "En cola",
                "video_url": "",
                "pdf_apuntes_url": "",
                "pdf_boletin_url": "",
            }
            for i, t in enumerate(temas)
        ],
    }
    actualizar_progreso_tiempo_real(estado_job)

    try:
        token_yt = obtener_token_youtube()
        playlist_id: str | None = None
        if token_yt:
            playlist_id = crear_playlist_youtube(
                token_yt,
                titulo_curso,
                curso_data.get("descripcion_larga") or curso_data.get("descripcion_corta") or titulo_curso,
                es_gratis,
            )
            estado_job["playlist_url"] = (
                f"https://www.youtube.com/playlist?list={playlist_id}" if playlist_id else ""
            )
            actualizar_progreso_tiempo_real(estado_job)

        with tempfile.TemporaryDirectory() as tmp_str, sync_playwright() as pw:
            tmp_dir = Path(tmp_str)
            browser = pw.chromium.launch(headless=True, args=CHROMIUM_ARGS)
            try:
                # 1. PDF Mapa del Tesoro + Vídeo 0 de bienvenida
                saludo_mapa = mapa.get("saludo") or (
                    "¡Arrancamos aventura! Aquí no venimos a sufrir, venimos a entenderlo todo con calma y buen rollo."
                )
                que_ofrece_mapa = mapa.get("que_ofrece") or curso_data.get("descripcion_larga") or ""
                ruta_mapa = mapa.get("ruta") or (
                    "Empieza por el Vídeo 0, sigue los temas uno a uno sin prisa y haz los ejercicios para fijar cada idea."
                )

                html_mapa = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700;900&display=swap" rel="stylesheet">
<style>
  @page {{ size:A4; margin:0; }}
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ font-family:'Poppins',sans-serif; color:#0f172a; background:#fff; }}
  .portada {{
    width:210mm; height:297mm; padding:16mm 18mm;
    background:radial-gradient(circle at 80% 15%,#fef3c7 0%,#fffbeb 50%,#eff6ff 100%);
    display:flex; flex-direction:column; justify-content:space-between; align-items:center;
    text-align:center; border:6px solid #d97706; page-break-after:always;
  }}
  .pill {{ background:#d97706; color:#fff; padding:7px 20px; border-radius:999px; font-weight:700; font-size:10.5pt; }}
  .logo {{ width:210px; height:210px; object-fit:contain; border-radius:34px; background:#071226; padding:14px; }}
  h1 {{ font-size:25pt; font-weight:900; line-height:1.15; max-width:165mm; }}
  .mapa-box {{ background:#fff; border:2px dashed #f59e0b; border-radius:18px; padding:14px 18px; font-size:11pt; font-weight:600; color:#334155; max-width:160mm; }}
  .cuerpo {{ padding:18mm 20mm; font-size:11pt; line-height:1.65; }}
  h2 {{ font-size:18pt; font-weight:900; color:#b45309; margin-bottom:10px; }}
</style></head><body>
  <section class="portada">
    <span class="pill">MAPA DEL TESORO · GUÍA DE BIENVENIDA</span>
    {f'<img class="logo" src="{logo_uri}"/>' if logo_uri else '<div style="font-size:32pt;font-weight:900">TecnoCore</div>'}
    <div>{svg_ilustracion("mapa_tesoro")}</div>
    <h1>{esc(titulo_curso)}</h1>
    <p class="mapa-box">«{esc(saludo_mapa)}»</p>
    <div style="font-weight:700;color:#92400e">TecnoCore Academia · Tu ruta paso a paso</div>
  </section>
  <main class="cuerpo">
    <h2>¿Qué tesoro te vas a llevar de este curso?</h2>
    <p style="margin-bottom:14px">{formatear_texto_rico(que_ofrece_mapa)}</p>
    <h2>Cómo recorrer este mapa</h2>
    <p>{formatear_texto_rico(ruta_mapa)}</p>
  </main>
</body></html>"""

                pdf_mapa = tmp_dir / "mapa_del_tesoro.pdf"
                render_pdf_con_portada(browser, html_mapa, pdf_mapa)
                url_mapa_pdf = subir_archivo_storage(
                    BUCKET_APUNTES,
                    f"curso-{curso_id}/00-mapa-del-tesoro.pdf",
                    pdf_mapa,
                    "application/pdf",
                )
                estado_job["pdf_mapa_tesoro_url"] = url_mapa_pdf
                actualizar_curso_db(curso_id, {"imagen_portada_url": url_mapa_pdf})

                mp4_cero = tmp_dir / "video_00_bienvenida.mp4"
                png_cero = tmp_dir / "thumb_00.png"
                guion_cero = mapa.get("guion_bienvenida") or (
                    f"¡Hola! Qué alegría tenerte por aquí en {titulo_curso}. "
                    "Hoy abrimos el mapa del tesoro para que veas qué vamos a conseguir juntos, "
                    "sin palabras raras y paso a paso. ¡Vamos allá!"
                )
                generar_voz_y_video_16x9(
                    browser,
                    guion_cero,
                    f"Bienvenida · {titulo_curso}",
                    "El Mapa del Tesoro del curso",
                    voz,
                    mp4_cero,
                    tmp_dir,
                )
                render_miniatura_1280x720(
                    browser,
                    "VÍDEO 0 · MAPA DEL TESORO",
                    titulo_curso[:48],
                    "Bienvenida y ruta del curso",
                    "mapa_tesoro",
                    logo_uri,
                    png_cero,
                )
                if token_yt:
                    url_v0 = subir_video_youtube(
                        token_yt,
                        mp4_cero,
                        png_cero,
                        playlist_id,
                        f"00 · Bienvenida y Mapa del Tesoro: {titulo_curso}",
                        f"Guía de bienvenida al curso {titulo_curso} en TecnoCore Academia.\nPDF Mapa del Tesoro: {url_mapa_pdf}",
                        (curso_data.get("etiquetas") or []) + ["tecnocore", "bienvenida curso"],
                        es_gratis,
                    )
                    if url_v0:
                        estado_job["video_bienvenida_url"] = url_v0
                        actualizar_curso_db(curso_id, {"video_trailer_url": url_v0})

                actualizar_progreso_tiempo_real(estado_job)

                # 2. Procesar cada tema (PDFs + Vídeo 16:9 + YouTube + Supabase)
                for idx, tema in enumerate(temas):
                    orden = idx + 1
                    titulo_tema = tema.get("titulo") or f"Tema {orden}"

                    estado_job["temas"][idx]["estado"] = "generando_pdf"
                    estado_job["temas"][idx]["paso"] = "Generando PDF con portada Poppins y SVG..."
                    actualizar_progreso_tiempo_real(estado_job)

                    pdf_tema = tmp_dir / f"tema_{orden:02d}.pdf"
                    render_pdf_con_portada(
                        browser,
                        construir_html_pdf_tema(titulo_curso, orden, tema, logo_uri),
                        pdf_tema,
                    )
                    url_pdf = subir_archivo_storage(
                        BUCKET_APUNTES,
                        f"curso-{curso_id}/tema-{orden:02d}.pdf",
                        pdf_tema,
                        "application/pdf",
                    )
                    estado_job["temas"][idx]["pdf_apuntes_url"] = url_pdf

                    estado_job["temas"][idx]["estado"] = "renderizando_video"
                    estado_job["temas"][idx]["paso"] = "Renderizando clase horizontal 16:9..."
                    actualizar_progreso_tiempo_real(estado_job)

                    mp4_tema = tmp_dir / f"tema_{orden:02d}.mp4"
                    png_tema = tmp_dir / f"thumb_{orden:02d}.png"
                    guion_tema = tema.get("guion_video_10min") or tema.get("contenido_teoria") or titulo_tema
                    generar_voz_y_video_16x9(
                        browser,
                        guion_tema,
                        f"Tema {orden:02d}: {titulo_tema}",
                        tema.get("resumen_corto") or titulo_curso,
                        voz,
                        mp4_tema,
                        tmp_dir,
                    )
                    render_miniatura_1280x720(
                        browser,
                        f"TEMA {orden:02d}",
                        tema.get("miniatura_titulo") or titulo_tema[:46],
                        tema.get("lema_portada") or "Explicado fácil y con ejemplos",
                        tema.get("dibujo_tipo") or "pc_feliz",
                        logo_uri,
                        png_tema,
                    )

                    video_url = ""
                    if token_yt:
                        estado_job["temas"][idx]["estado"] = "subiendo_youtube"
                        estado_job["temas"][idx]["paso"] = "Subiendo a YouTube con miniatura y etiquetas..."
                        actualizar_progreso_tiempo_real(estado_job)

                        video_url = (
                            subir_video_youtube(
                                token_yt,
                                mp4_tema,
                                png_tema,
                                playlist_id,
                                f"{orden:02d} · {titulo_tema} — {titulo_curso}",
                                f"{tema.get('resumen_corto') or titulo_tema}\n\nApuntes en PDF: {url_pdf}\nTecnoCore Academia",
                                tema.get("tags_video") or curso_data.get("etiquetas") or [],
                                es_gratis,
                            )
                            or ""
                        )

                    actualizar_leccion_db(
                        curso_id,
                        orden,
                        {
                            "pdf_apuntes_url": url_pdf,
                            "video_url": video_url or None,
                            "estado": "publicado",
                        },
                    )

                    estado_job["temas"][idx]["video_url"] = video_url
                    estado_job["temas"][idx]["estado"] = "completado"
                    estado_job["temas"][idx]["paso"] = (
                        "Listo y publicado" if video_url or not token_yt else "PDF publicado (vídeo omitido)"
                    )
                    actualizar_progreso_tiempo_real(estado_job)
                    if not TTS_CUOTA_AGOTADA:
                        time.sleep(5)
            finally:
                browser.close()

        estado_job["estado_global"] = "completado"
        actualizar_progreso_tiempo_real(estado_job)
        print("✅ Curso completado y publicado.")

    except Exception as exc:
        estado_job["estado_global"] = "error"
        estado_job["error_detalle"] = str(exc)[:500]
        actualizar_progreso_tiempo_real(estado_job)
        raise


if __name__ == "__main__":
    main()
