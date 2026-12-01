import base64
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

import requests
from playwright.sync_api import sync_playwright

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_SERVICE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

YT_CLIENT_ID = os.environ.get("YOUTUBE_CLIENT_ID", "")
YT_CLIENT_SECRET = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
YT_REFRESH_TOKEN = os.environ.get("YOUTUBE_REFRESH_TOKEN", "")

BUCKET_APUNTES = os.environ.get("BUCKET_APUNTES", "apuntes")
BUCKET_BOLETINES = os.environ.get("BUCKET_BOLETINES", "boletines")


def sb_headers(prefer: str = "return=representation") -> dict:
    return {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        "Prefer": prefer,
    }


def actualizar_progreso_tiempo_real(estado_job: dict) -> None:
    """Guarda el estado en vivo en public.configuracion para el monitor de admin.html."""
    url = f"{SUPABASE_URL}/rest/v1/configuracion?on_conflict=clave"
    payload = [{"clave": "curso_job_actual", "valor": estado_job}]
    r = requests.post(url, headers=sb_headers(), json=payload, timeout=20)
    if not r.ok:
        print(f"⚠️ Aviso actualizando progreso en Supabase ({r.status_code}): {r.text[:200]}")


def actualizar_leccion_db(curso_id: int, orden_leccion: int, datos: dict) -> None:
    url = f"{SUPABASE_URL}/rest/v1/lecciones?curso_id=eq.{curso_id}&orden_leccion=eq.{orden_leccion}"
    r = requests.patch(url, headers=sb_headers(), json=datos, timeout=20)
    if not r.ok:
        print(f"⚠️ Aviso actualizando lección {orden_leccion} ({r.status_code}): {r.text[:200]}")


def actualizar_curso_db(curso_id: int, datos: dict) -> None:
    url = f"{SUPABASE_URL}/rest/v1/cursos?id=eq.{curso_id}"
    r = requests.patch(url, headers=sb_headers(), json=datos, timeout=20)
    if not r.ok:
        print(f"⚠️ Aviso actualizando curso {curso_id} ({r.status_code}): {r.text[:200]}")


def subir_archivo_storage(bucket: str, ruta_remota: str, ruta_local: Path, content_type: str) -> str:
    limpia = quote(ruta_remota.lstrip("/"))
    url = f"{SUPABASE_URL}/storage/v1/object/{bucket}/{limpia}"
    headers = {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": content_type,
        "x-upsert": "true",
    }
    r = requests.post(url, headers=headers, data=ruta_local.read_bytes(), timeout=120)
    if not r.ok:
        raise RuntimeError(f"Error subiendo {ruta_remota} a {bucket}: {r.status_code} {r.text[:250]}")
    return f"{SUPABASE_URL}/storage/v1/object/public/{bucket}/{limpia}"


def obtener_token_youtube() -> str | None:
    if not (YT_CLIENT_ID and YT_CLIENT_SECRET and YT_REFRESH_TOKEN):
        return None
    r = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": YT_CLIENT_ID,
            "client_secret": YT_CLIENT_SECRET,
            "refresh_token": YT_REFRESH_TOKEN,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def crear_playlist_youtube(token: str, titulo_curso: str, descripcion: str, es_gratis: bool) -> str:
    privacidad = "public" if es_gratis else "unlisted"
    r = requests.post(
        "https://www.googleapis.com/youtube/v3/playlists?part=snippet,status",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        json={
            "snippet": {
                "title": f"{titulo_curso} · TecnoCore Academia"[:150],
                "description": descripcion[:4900],
                "defaultLanguage": "es",
            },
            "status": {"privacyStatus": privacidad},
        },
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["id"]


def subir_video_youtube(
    token: str,
    ruta_mp4: Path,
    ruta_miniatura: Path | None,
    playlist_id: str | None,
    titulo: str,
    descripcion: str,
    tags: list[str],
    es_gratis: bool,
) -> str:
    privacidad = "public" if es_gratis else "unlisted"
    tags_limpios = [str(t).strip()[:30] for t in (tags or []) if str(t).strip()][:18]

    metadata = {
        "snippet": {
            "title": titulo[:100],
            "description": descripcion[:4900],
            "tags": tags_limpios,
            "categoryId": "27",
            "defaultLanguage": "es",
            "defaultAudioLanguage": "es",
        },
        "status": {
            "privacyStatus": privacidad,
            "selfDeclaredMadeForKids": False,
        },
    }

    init_resp = requests.post(
        "https://www.googleapis.com/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(ruta_mp4.stat().st_size),
        },
        json=metadata,
        timeout=30,
    )
    init_resp.raise_for_status()
    upload_uri = init_resp.headers["Location"]

    up_resp = requests.put(
        upload_uri,
        headers={"Content-Type": "video/mp4"},
        data=ruta_mp4.read_bytes(),
        timeout=300,
    )
    up_resp.raise_for_status()
    video_id = up_resp.json()["id"]

    if ruta_miniatura and ruta_miniatura.exists():
        th_resp = requests.post(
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

    if playlist_id:
        pl_resp = requests.post(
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
        pl_resp.raise_for_status()

    return f"https://www.youtube.com/watch?v={video_id}"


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


def render_pdf_con_portada(html_completo: str, pdf_salida: Path) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1240, "height": 1754})
        page.set_content(html_completo, wait_until="networkidle")
        page.pdf(
            path=str(pdf_salida),
            format="A4",
            print_background=True,
            margin={"top": "0mm", "right": "0mm", "bottom": "0mm", "left": "0mm"},
        )
        browser.close()


def render_miniatura_1280x720(badge: str, titular: str, sub: str, tipo_svg: str, logo_data_uri: str, png_salida: Path) -> None:
    html = f"""<!DOCTYPE html>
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
  h1 {{ font-size:58px; font-weight:900; line-height:1.08; max-width:740px; text-shadow:0 6px 24px rgba(0,0,0,0.45); }}
  p.sub {{ font-size:24px; color:#bae6fd; margin-top:14px; font-weight:700; max-width:700px; }}
  .bot {{ font-size:20px; font-weight:700; color:#fde68a; }}
</style></head><body>
  <div class="top">
    <span class="badge">{badge}</span>
    {f'<img class="logo" src="{logo_data_uri}"/>' if logo_data_uri else '<div style="font-weight:900;font-size:24px">TECNOCORE</div>'}
  </div>
  <div class="mid">
    <div>
      <h1>{titular}</h1>
      <p class="sub">{sub}</p>
    </div>
    <div>{svg_ilustracion(tipo_svg)}</div>
  </div>
  <div class="bot">TecnoCore Academia · Aprende sin complicaciones</div>
</body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.set_content(html, wait_until="networkidle")
        page.screenshot(path=str(png_salida), full_page=False)
        browser.close()


def generar_voz_y_video_16x9(guion: str, titulo_pantalla: str, subtitulo_pantalla: str, voz: str, mp4_salida: Path, tmp_dir: Path) -> None:
    """Genera locución con Gemini TTS (o silencio de respaldo) y compone vídeo 1920x1080 en 16:9 con FFmpeg."""
    wav_path = tmp_dir / f"voz_{mp4_salida.stem}.wav"
    texto_limpio = re.sub(r"[#*_`]+", "", guion).replace("€", " euros").replace("%", " por ciento")[:1400]

    r = requests.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent",
        params={"key": GEMINI_API_KEY},
        json={
            "contents": [{"parts": [{"text": f"Habla en español de España con tono cercano, amigable y natural: {texto_limpio}"}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz or "Aoede"}}},
            },
        },
        timeout=90,
    )
    if r.ok:
        inline = r.json().get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("inlineData")
        if inline and inline.get("data"):
            wav_path.write_bytes(base64.b64decode(inline["data"]))

    png_slide = tmp_dir / f"slide_{mp4_salida.stem}.png"
    render_miniatura_1280x720("TECNOCORE ACADEMIA", titulo_pantalla, subtitulo_pantalla, "pc_feliz", "", png_slide)

    if wav_path.exists() and wav_path.stat().st_size > 1000:
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-loop", "1", "-i", str(png_slide),
                "-i", str(wav_path),
                "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:#050d1f,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-c:a", "aac", "-b:a", "128k",
                "-shortest",
                str(mp4_salida),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                "-loop", "1", "-i", str(png_slide),
                "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:#050d1f,format=yuv420p",
                "-t", "20",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                "-c:a", "aac", "-b:a", "96k",
                str(mp4_salida),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def construir_html_pdf_tema(curso_titulo: str, numero_tema: int, tema: dict, logo_uri: str) -> str:
    titulo = tema.get("titulo", f"Tema {numero_tema}")
    bloque = tema.get("bloque_titulo", "Bloque principal")
    lema = tema.get("lema_portada", "¡Sin rollos raros, directo a lo que sirve de verdad!")
    tipo_svg = tema.get("dibujo_tipo", "pc_feliz")
    teoria = (tema.get("contenido_teoria") or "").replace("\n", "<br>")
    ejercicios = tema.get("ejercicios") or []

    ej_html = "".join(
        f"""<div class="ej-card">
          <div class="ej-num">Ejercicio {i + 1}: {ej.get('titulo', 'A practicar')}</div>
          <div>{ej.get('enunciado', '')}</div>
          {f"<div class='ej-pista'>💡 Pista: {ej.get('pista')}</div>" if ej.get('pista') else ""}
        </div>"""
        for i, ej in enumerate(ejercicios)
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
  .ej-card {{ background:#f0f9ff; border-left:5px solid #0284c7; border-radius:10px; padding:12px 14px; margin-bottom:10px; font-size:10.5pt; }}
  .ej-num {{ font-weight:700; color:#0f172a; margin-bottom:4px; }}
  .ej-pista {{ font-size:9.5pt; color:#0369a1; margin-top:4px; font-weight:600; }}
</style></head><body>
  <section class="portada">
    <span class="pill">{curso_titulo} · {bloque}</span>
    {f'<img class="logo" src="{logo_uri}"/>' if logo_uri else '<div style="font-size:32pt;font-weight:900;color:#1d4ed8">TecnoCore</div>'}
    <div>{svg_ilustracion(tipo_svg)}</div>
    <div>
      <div class="tema-tag">TEMA {numero_tema:02d} · APUNTES Y PRÁCTICA</div>
      <h1>{titulo}</h1>
    </div>
    <p class="lema">«{lema}»</p>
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
    curso_id = int(os.environ["CURSO_ID"])
    curso_data = json.loads(os.environ["CURSO_JSON"])
    titulo_curso = curso_data.get("titulo", "Curso TecnoCore")
    es_gratis = (curso_data.get("tipo_acceso") == "gratis")
    voz = curso_data.get("voz_ia", "Aoede")
    temas = curso_data.get("temas") or []
    mapa = curso_data.get("mapa_tesoro") or {}

    logo_path = Path("logo.png")
    logo_uri = (
        f"data:image/png;base64,{base64.b64encode(logo_path.read_bytes()).decode('ascii')}"
        if logo_path.exists()
        else ""
    )

    estado_job = {
        "curso_id": curso_id,
        "titulo_curso": titulo_curso,
        "tipo_acceso": "gratis" if es_gratis else "pago_unico",
        "playlist_url": "",
        "video_bienvenida_url": "",
        "pdf_mapa_tesoro_url": "",
        "temas": [
            {
                "orden": i + 1,
                "titulo": t.get("titulo", f"Tema {i + 1}"),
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

    token_yt = obtener_token_youtube()
    playlist_id = None
    if token_yt:
        playlist_id = crear_playlist_youtube(
            token_yt,
            titulo_curso,
            curso_data.get("descripcion_larga") or curso_data.get("descripcion_corta") or titulo_curso,
            es_gratis,
        )
        estado_job["playlist_url"] = f"https://www.youtube.com/playlist?list={playlist_id}"
        actualizar_progreso_tiempo_real(estado_job)

    with tempfile.TemporaryDirectory() as tmp_str:
        tmp_dir = Path(tmp_str)

        # 1. PDF Mapa del Tesoro + Vídeo 0 de bienvenida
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
    <h1>{titulo_curso}</h1>
    <p class="mapa-box">«{mapa.get("saludo") or "¡Arrancamos aventura! Aquí no venimos a sufrir, venimos a entenderlo todo con calma y buen rollo."}»</p>
    <div style="font-weight:700;color:#92400e">TecnoCore Academia · Tu ruta paso a paso</div>
  </section>
  <main class="cuerpo">
    <h2>¿Qué tesoro te vas a llevar de este curso?</h2>
    <p style="margin-bottom:14px">{mapa.get("que_ofrece") or curso_data.get("descripcion_larga") or ""}</p>
    <h2>Cómo recorrer este mapa</h2>
    <p>{mapa.get("ruta") or "Empieza por el Vídeo 0, sigue los temas uno a uno sin prisa y haz los ejercicios para fijar cada idea."}</p>
  </main>
</body></html>"""

        pdf_mapa = tmp_dir / "mapa_del_tesoro.pdf"
        render_pdf_con_portada(html_mapa, pdf_mapa)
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
            f"Hoy abrimos el mapa del tesoro para que veas qué vamos a conseguir juntos, sin palabras raras y paso a paso. ¡Vamos allá!"
        )
        generar_voz_y_video_16x9(
            guion_cero,
            f"Bienvenida · {titulo_curso}",
            "El Mapa del Tesoro del curso",
            voz,
            mp4_cero,
            tmp_dir,
        )
        render_miniatura_1280x720(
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
            estado_job["video_bienvenida_url"] = url_v0
            actualizar_curso_db(curso_id, {"video_trailer_url": url_v0})

        actualizar_progreso_tiempo_real(estado_job)

        # 2. Procesar cada tema (PDFs + Vídeo 16:9 + YouTube + Supabase)
        for idx, tema in enumerate(temas):
            orden = idx + 1
            titulo_tema = tema.get("titulo", f"Tema {orden}")
            estado_job["temas"][idx]["estado"] = "generando_pdf"
            estado_job["temas"][idx]["paso"] = "Generando PDF con portada Poppins y SVG..."
            actualizar_progreso_tiempo_real(estado_job)

            pdf_tema = tmp_dir / f"tema_{orden:02d}.pdf"
            render_pdf_con_portada(construir_html_pdf_tema(titulo_curso, orden, tema, logo_uri), pdf_tema)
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
                guion_tema,
                f"Tema {orden:02d}: {titulo_tema}",
                tema.get("resumen_corto") or titulo_curso,
                voz,
                mp4_tema,
                tmp_dir,
            )
            render_miniatura_1280x720(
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

                video_url = subir_video_youtube(
                    token_yt,
                    mp4_tema,
                    png_tema,
                    playlist_id,
                    f"{orden:02d} · {titulo_tema} — {titulo_curso}",
                    f"{tema.get('resumen_corto') or titulo_tema}\n\nApuntes en PDF: {url_pdf}\nTecnoCore Academia",
                    tema.get("tags_video") or curso_data.get("etiquetas") or [],
                    es_gratis,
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
            estado_job["temas"][idx]["paso"] = "Listo y publicado"
            actualizar_progreso_tiempo_real(estado_job)
            time.sleep(1)

    print("✅ Curso completado y publicado.")


if __name__ == "__main__":
    main()