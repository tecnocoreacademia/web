
import asyncio
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFont

# Rutas del proyecto (funciona tanto en Windows local como en GitHub Actions)
BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
SALIDA_DIR = BASE_DIR / "salida_reels"
SALIDA_DIR.mkdir(parents=True, exist_ok=True)

# Busca logo.png en la raíz del repositorio o dentro de autopilot/
LOGO_PATH = ROOT_DIR / "logo.png" if (ROOT_DIR / "logo.png").exists() else BASE_DIR / "logo.png"

WIDTH, HEIGHT = 1080, 1920
VOZ_IA = os.environ.get("TECNOCORE_VOZ_IA", "es-ES-AlvaroNeural")


def cargar_fuente(tamano: int, mono: bool = False, negrita: bool = True):
    candidatas = (
        [
            r"C:\Windows\Fonts\consolab.ttf" if negrita else r"C:\Windows\Fonts\consola.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
        if mono
        else [
            r"C:\Windows\Fonts\segoeuib.ttf" if negrita else r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arialbd.ttf" if negrita else r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for ruta in candidatas:
        if os.path.exists(ruta):
            return ImageFont.truetype(ruta, tamano)
    return ImageFont.load_default()


def dividir_lineas(draw: ImageDraw.ImageDraw, texto: str, fuente, max_ancho: int) -> list[str]:
    palabras = str(texto or "").split()
    lineas, actual = [], ""
    for palabra in palabras:
        prueba = f"{actual} {palabra}".strip()
        bbox = draw.textbbox((0, 0), prueba, font=fuente)
        if bbox[2] - bbox[0] <= max_ancho:
            actual = prueba
        else:
            if actual:
                lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    return lineas


def pegar_logo(img: Image.Image, x: int, y: int, tamano: int):
    if not LOGO_PATH.exists():
        print(f"⚠️ Aviso: No se encontró logo.png en {LOGO_PATH}. Se generará sin logotipo.")
        return
    logo = Image.open(LOGO_PATH).convert("RGBA")
    logo.thumbnail((tamano, tamano), Image.Resampling.LANCZOS)
    offset_x = x + (tamano - logo.width) // 2
    offset_y = y + (tamano - logo.height) // 2
    img.paste(logo, (offset_x, offset_y), logo)


def obtener_modelos_gemini_activos(api_key: str) -> list[str]:
    res = requests.get(
        f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}",
        timeout=20,
    )
    if not res.ok:
        raise RuntimeError(f"Error al consultar modelos de Gemini ({res.status_code}): {res.text}")

    excluidos = ("omni", "live", "image", "audio", "tts", "embedding", "vision")
    modelos = res.json().get("models", [])
    validos = [
        m["name"]
        for m in modelos
        if "generateContent" in m.get("supportedGenerationMethods", [])
        and "flash" in m["name"].lower()
        and not any(bloqueado in m["name"].lower() for bloqueado in excluidos)
    ]

    prioridad = [
        "models/gemini-2.5-flash-lite",
        "models/gemini-2.5-flash",
        "models/gemini-2.0-flash",
        "models/gemini-2.0-flash-lite",
        "models/gemini-flash-latest",
        "models/gemini-1.5-flash",
    ]

    def clave_orden(nombre: str):
        if nombre in prioridad:
            return (0, prioridad.index(nombre), nombre)
        return (1, 999, nombre)

    validos.sort(key=clave_orden)
    if not validos:
        raise RuntimeError("No se encontró ningún modelo Flash estándar activo en tu API Key de Gemini.")
    return validos


def limpiar_json_gemini(texto: str) -> dict:
    limpio = texto.strip()
    limpio = re.sub(r"^```(?:json)?\s*", "", limpio)
    limpio = re.sub(r"\s*```$", "", limpio)
    return json.loads(limpio)


def generar_guion_gemini(tema_usuario: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Falta la variable de entorno GEMINI_API_KEY.")

    candidatos = obtener_modelos_gemini_activos(api_key)
    tema_texto = tema_usuario.strip() or "Un comando oculto de Bash en Linux que te salva en exámenes de ASIR y SMR"
    prompt = f"""
Eres Carlos, técnico superior ASIR y creador de TecnoCore Academia (academia española de Linux, Bash y FP SMR/ASIR).
Crea el guion y escenas para un vídeo vertical (Reels/TikTok/Shorts) de 32-38 segundos sobre:
"{tema_texto}"

Incluye de forma natural al final una llamada a la acción al 'Curso Cero de Bash' de TecnoCore (6 bloques, 20 temas, 200 ejercicios guiados, oferta lanzamiento 99 € frente a 144 € habitual).

Devuelve SOLO un JSON válido con esta estructura exacta:
{{
  "tema_elegido": "Título corto del vídeo",
  "gancho_3s": "Frase directa e impactante para portada (máx 11 palabras)",
  "guion_locucion": "Texto hablado continuo de 65 a 85 palabras, cercano, claro y con ritmo.",
  "escenas_terminal": [
    {{
      "titulo_bloque": "EL PROBLEMA EN LINUX",
      "comando": "$ comando_ejemplo",
      "salida": "salida realista corta",
      "nota": "Por qué pasa esto en servidores o prácticas"
    }},
    {{
      "titulo_bloque": "EL TRUCO PRO EN BASH",
      "comando": "$ comando_pro",
      "salida": "resultado limpio",
      "nota": "Te ahorra tiempo y suma puntos en examen"
    }}
  ],
  "youtube_shorts": {{
    "titulo": "Título SEO < 65 chars #Shorts",
    "descripcion": "Descripción completa con temario del Curso Cero de Bash en TecnoCore (99€ oferta vs 144€) y hashtags."
  }},
  "tiktok": {{
    "descripcion": "Copy corto con gancho + CTA a TecnoCore Academia + 5 hashtags"
  }}
}}
"""
    ultimo_error = "No se pudo obtener respuesta de Gemini."
    for ronda in range(2):
        for modelo in candidatos:
            url = f"https://generativelanguage.googleapis.com/v1beta/{modelo}:generateContent?key={api_key}"
            resp = requests.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
                },
                timeout=45,
            )
            if resp.ok:
                print(f"   → Usando modelo activo: {modelo}")
                raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return limpiar_json_gemini(raw)

            ultimo_error = f"Error {resp.status_code} en {modelo}: {resp.text}"
            if resp.status_code in (429, 404, 500, 502, 503, 504):
                print(f"   → {modelo} saturado o sin cuota ({resp.status_code}), saltando al siguiente...")
                continue
            raise RuntimeError(ultimo_error)

        if ronda == 0:
            time.sleep(2)

    raise RuntimeError(f"Ningún modelo Flash pudo responder ahora mismo.\nDetalle: {ultimo_error}")


async def generar_audio_y_tiempos(texto: str, ruta_mp3: Path, ruta_tiempos: Path) -> float:
    try:
        comunicador = edge_tts.Communicate(texto, VOZ_IA, rate="+6%", boundary="WordBoundary")
    except TypeError:
        comunicador = edge_tts.Communicate(texto, VOZ_IA, rate="+6%")

    tiempos = []
    with open(ruta_mp3, "wb") as f_audio:
        async for chunk in comunicador.stream():
            if chunk["type"] == "audio":
                f_audio.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                inicio = round(chunk["offset"] / 10_000_000, 3)
                dur = round(chunk["duration"] / 10_000_000, 3)
                tiempos.append({
                    "palabra": chunk["text"],
                    "inicio": inicio,
                    "fin": round(inicio + dur, 3),
                })

    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(ruta_mp3)
    ]
    duracion = float(subprocess.check_output(cmd).decode().strip())

    if not tiempos:
        palabras = texto.split()
        paso = duracion / max(1, len(palabras))
        for i, p in enumerate(palabras):
            tiempos.append({
                "palabra": p,
                "inicio": round(i * paso, 3),
                "fin": round((i + 1) * paso, 3),
            })

    with open(ruta_tiempos, "w", encoding="utf-8") as f_json:
        json.dump(tiempos, f_json, ensure_ascii=False, indent=2)

    return duracion


def crear_base_tecnocore(subtitulo_superior: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#050b18")
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([36, 36, WIDTH - 36, HEIGHT - 36], radius=42, outline="#16325c", width=3, fill="#071022")

    pegar_logo(img, 76, 74, 86)
    f_marca = cargar_fuente(34, mono=False, negrita=True)
    f_sub = cargar_fuente(22, mono=True, negrita=True)
    draw.text((180, 78), "TECNOCORE ACADEMIA", fill="#ffffff", font=f_marca)
    draw.text((180, 122), subtitulo_superior, fill="#38bdf8", font=f_sub)

    draw.line([(76, 184), (WIDTH - 76, 184)], fill="#16325c", width=2)

    f_pie = cargar_fuente(23, mono=True, negrita=False)
    draw.text((76, HEIGHT - 105), "tecnocoreacademia.github.io  ·  Linux & Bash FP", fill="#64748b", font=f_pie)
    return img, draw


def renderizar_escenas(plan: dict) -> list[Path]:
    rutas = []
    f_titulo = cargar_fuente(62, mono=False, negrita=True)
    f_tag = cargar_fuente(28, mono=True, negrita=True)
    f_cmd = cargar_fuente(34, mono=True, negrita=True)
    f_out = cargar_fuente(29, mono=True, negrita=False)
    f_nota = cargar_fuente(34, mono=False, negrita=False)

    # ESCENA 1: Portada / Gancho 3s
    img1, d1 = crear_base_tecnocore("LINUX · BASH · SMR & ASIR")
    d1.rounded_rectangle([76, 260, 500, 322], radius=16, fill="#0e274d")
    d1.text((100, 275), "⚡ TRUCO DE TERMINAL", fill="#38bdf8", font=f_tag)

    y = 380
    gancho = plan.get("gancho_3s") or plan.get("tema_elegido", "Domina Bash en Linux")
    for linea in dividir_lineas(d1, gancho, f_titulo, WIDTH - 160):
        d1.text((76, y), linea, fill="#ffffff", font=f_titulo)
        y += 82

    d1.rounded_rectangle([76, y + 50, WIDTH - 76, y + 340], radius=26, fill="#030712", outline="#38bdf8", width=2)
    d1.ellipse([108, y + 76, 126, y + 94], fill="#ef4444")
    d1.ellipse([138, y + 76, 156, y + 94], fill="#f59e0b")
    d1.ellipse([168, y + 76, 186, y + 94], fill="#22c55e")
    d1.text((108, y + 135), "carlos@tecnocore:~$ ./automatizar.sh", fill="#4ade80", font=f_cmd)
    d1.text((108, y + 205), "[OK] Lo que antes tardabas 20 min, ahora 1 seg.", fill="#94a3b8", font=f_out)

    p1 = SALIDA_DIR / "escena_1.png"
    img1.save(p1)
    rutas.append(p1)

    # ESCENAS 2 y 3: Terminal práctica
    for idx, esc in enumerate(plan.get("escenas_terminal", [])[:2], start=2):
        img, d = crear_base_tecnocore(f"PASO {idx - 1} · PRÁCTICA REAL")
        d.rounded_rectangle([76, 240, WIDTH - 76, 310], radius=16, fill="#0e274d")
        d.text((100, 258), esc.get("titulo_bloque", "EJEMPLO BASH").upper(), fill="#fbbf24", font=f_tag)

        d.rounded_rectangle([76, 350, WIDTH - 76, 1080], radius=28, fill="#020617", outline="#1e3a5f", width=3)
        d.ellipse([110, 380, 128, 398], fill="#ef4444")
        d.ellipse([140, 380, 158, 398], fill="#f59e0b")
        d.ellipse([170, 380, 188, 398], fill="#22c55e")
        d.text((220, 376), "bash — 80x24", fill="#64748b", font=f_tag)

        ty = 450
        for l_cmd in dividir_lineas(d, esc.get("comando", "$ ls -la"), f_cmd, WIDTH - 220):
            d.text((110, ty), l_cmd, fill="#4ade80", font=f_cmd)
            ty += 50

        ty += 30
        for l_out in dividir_lineas(d, esc.get("salida", ""), f_out, WIDTH - 220):
            d.text((110, ty), l_out, fill="#e2e8f0", font=f_out)
            ty += 44

        d.rounded_rectangle([76, 1130, WIDTH - 76, 1430], radius=24, fill="#0b1933", outline="#38bdf8", width=2)
        d.text((106, 1160), "💡 CLAVE DE PROFE:", fill="#38bdf8", font=f_tag)
        ny = 1215
        for l_nota in dividir_lineas(d, esc.get("nota", ""), f_nota, WIDTH - 220):
            d.text((106, ny), l_nota, fill="#f8fafc", font=f_nota)
            ny += 48

        p_esc = SALIDA_DIR / f"escena_{idx}.png"
        img.save(p_esc)
        rutas.append(p_esc)

    # ESCENA FINAL: Cierre con Logo Grande + Oferta Curso Cero de Bash
    img_end, d_end = crear_base_tecnocore("FORMACIÓN OFICIAL TECNOCORE")
    pegar_logo(img_end, (WIDTH - 220) // 2, 260, 220)

    f_cta_tit = cargar_fuente(58, mono=False, negrita=True)
    f_cta_sub = cargar_fuente(34, mono=False, negrita=False)
    f_precio = cargar_fuente(66, mono=False, negrita=True)
    f_boton = cargar_fuente(38, mono=False, negrita=True)

    d_end.text((155, 530), "CURSO CERO DE BASH", fill="#ffffff", font=f_cta_tit)
    d_end.text((145, 620), "6 Bloques · 20 Temas · 200 Ejercicios", fill="#38bdf8", font=f_cta_sub)

    d_end.rounded_rectangle([110, 730, WIDTH - 110, 1080], radius=30, fill="#0d1f3d", outline="#fbbf24", width=4)
    d_end.text((255, 765), "🔥 OFERTA LANZAMIENTO", fill="#fbbf24", font=f_tag)
    d_end.text((220, 835), "99 €", fill="#4ade80", font=f_precio)
    d_end.text((435, 858), "(Antes 144 €)", fill="#94a3b8", font=f_cta_sub)
    d_end.text((195, 955), "Diploma oficial verificable incluido", fill="#e2e8f0", font=f_cta_sub)

    d_end.rounded_rectangle([140, 1160, WIDTH - 140, 1270], radius=24, fill="#38bdf8")
    d_end.text((225, 1192), "👉 Empieza hoy en TecnoCore", fill="#050b18", font=f_boton)

    p_end = SALIDA_DIR / "escena_final.png"
    img_end.save(p_end)
    rutas.append(p_end)
    return rutas


def montar_video_ffmpeg(escenas: list[Path], ruta_mp3: Path, duracion_total: float, ruta_mp4: Path):
    pesos = [0.18, 0.32, 0.32, 0.18][: len(escenas)]
    suma = sum(pesos)
    pesos = [p / suma for p in pesos]

    lista_concat = SALIDA_DIR / "concat.txt"
    with open(lista_concat, "w", encoding="utf-8") as f:
        for img_path, peso in zip(escenas, pesos):
            dur = max(2.0, round(duracion_total * peso, 2))
            f.write(f"file '{img_path.as_posix()}'\n")
            f.write(f"duration {dur}\n")
        f.write(f"file '{escenas[-1].as_posix()}'\n")

    cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", str(lista_concat),
        "-i", str(ruta_mp3),
        "-vf", "fps=30,format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        str(ruta_mp4),
    ]
    subprocess.run(cmd, check=True)


# ==============================================================================
# PUBLICACIÓN AUTOMÁTICA EN REDES (YouTube Shorts, TikTok, Instagram, Facebook)
# ==============================================================================

def subir_a_supabase_temporal(ruta_mp4: Path) -> str | None:
    """Sube el MP4 a un bucket público de Supabase Storage para que Meta (IG/FB) lo descargue."""
    sb_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    sb_key = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    bucket = os.environ.get("SUPABASE_REELS_BUCKET", "reels-public").strip()
    if not sb_url or not sb_key:
        return None

    nombre_obj = f"reel_{int(time.time())}.mp4"
    endpoint = f"{sb_url}/storage/v1/object/{bucket}/{nombre_obj}"
    headers = {
        "Authorization": f"Bearer {sb_key}",
        "apikey": sb_key,
        "Content-Type": "video/mp4",
        "x-upsert": "true",
    }
    with open(ruta_mp4, "rb") as f:
        resp = requests.post(endpoint, headers=headers, data=f, timeout=120)
    if not resp.ok:
        print(f"   ⚠️ Error subiendo MP4 temporal a Supabase ({resp.status_code}): {resp.text}")
        return None

    return f"{sb_url}/storage/v1/object/public/{bucket}/{nombre_obj}"


def publicar_youtube_shorts(ruta_mp4: Path, plan: dict) -> str:
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not (client_id and client_secret and refresh_token):
        return "⏭️ YouTube Shorts omitido (faltan secrets YOUTUBE_CLIENT_ID / SECRET / REFRESH_TOKEN)."

    # 1. Obtener access_token fresco
    tok_res = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if not tok_res.ok:
        return f"❌ Error token YouTube ({tok_res.status_code}): {tok_res.text}"
    access_token = tok_res.json()["access_token"]

    yt_info = plan.get("youtube_shorts", {})
    titulo = (yt_info.get("titulo") or plan.get("tema_elegido") or "Truco Bash Linux #Shorts")[:95]
    if "#shorts" not in titulo.lower():
        titulo = f"{titulo[:85]} #Shorts"
    descripcion = yt_info.get("descripcion") or plan.get("guion_locucion", "")

    metadata = {
        "snippet": {
            "title": titulo,
            "description": descripcion,
            "tags": ["linux", "bash", "asir", "smr", "fp", "tecnocore", "shorts"],
            "categoryId": "27",  # Educación
        },
        "status": {
            "privacyStatus": os.environ.get("YOUTUBE_PRIVACY", "public"),
            "selfDeclaredMadeForKids": False,
        },
    }

    tamano = ruta_mp4.stat().st_size
    init_res = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(tamano),
            "X-Upload-Content-Type": "video/mp4",
        },
        json=metadata,
        timeout=30,
    )
    if not init_res.ok:
        return f"❌ Error iniciando subida a YouTube ({init_res.status_code}): {init_res.text}"

    upload_url = init_res.headers["Location"]
    with open(ruta_mp4, "rb") as f_vid:
        up_res = requests.put(
            upload_url,
            headers={"Content-Type": "video/mp4", "Content-Length": str(tamano)},
            data=f_vid,
            timeout=180,
        )
    if not up_res.ok:
        return f"❌ Error subiendo vídeo a YouTube ({up_res.status_code}): {up_res.text}"

    vid_id = up_res.json().get("id", "")
    return f"✅ YouTube Shorts publicado: https://youtube.com/shorts/{vid_id}"


def obtener_token_tiktok_valido() -> str:
    """Renueva automáticamente el access_token de TikTok usando el refresh_token anual."""
    access_token = os.environ.get("TIKTOK_ACCESS_TOKEN", "").strip()
    refresh_token = os.environ.get("TIKTOK_REFRESH_TOKEN", "").strip()
    client_key = os.environ.get("TIKTOK_CLIENT_KEY", "").strip()
    client_secret = os.environ.get("TIKTOK_CLIENT_SECRET", "").strip()

    if refresh_token and client_key and client_secret:
        try:
            res = requests.post(
                "https://open.tiktokapis.com/v2/oauth/token/",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data={
                    "client_key": client_key,
                    "client_secret": client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
                timeout=30,
            )
            data = res.json()
            if res.ok and data.get("access_token"):
                print("   🔄 Token de TikTok renovado automáticamente con TIKTOK_REFRESH_TOKEN.")
                return data["access_token"]
            print(f"   ⚠️ Aviso al renovar token TikTok ({res.status_code}), usando TIKTOK_ACCESS_TOKEN guardado.")
        except Exception as e:
            print(f"   ⚠️ Error de red renovando token TikTok ({e}), usando TIKTOK_ACCESS_TOKEN guardado.")

    return access_token


def publicar_tiktok(ruta_mp4: Path, plan: dict) -> str:
    access_token = obtener_token_tiktok_valido()
    if not access_token:
        return "⏭️ TikTok omitido (faltan secrets TIKTOK_ACCESS_TOKEN / TIKTOK_REFRESH_TOKEN)."

    copy_tt = (plan.get("tiktok", {}).get("descripcion") or plan.get("tema_elegido") or "Truco Bash Linux")[:2200]
    tamano = ruta_mp4.stat().st_size
    modo = os.environ.get("TIKTOK_MODE", "inbox").strip().lower()

    if modo == "direct":
        endpoint = "https://open.tiktokapis.com/v2/post/publish/video/init/"
        payload = {
            "post_info": {
                "title": copy_tt,
                "privacy_level": "PUBLIC_TO_EVERYONE",
                "disable_duet": False,
                "disable_comment": False,
                "disable_stitch": False,
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": tamano,
                "chunk_size": tamano,
                "total_chunk_count": 1,
            },
        }
    else:
        # Modo bandeja de entrada: envía el vídeo directo a tu móvil listo para publicar en 1 toque
        endpoint = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
        payload = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": tamano,
                "chunk_size": tamano,
                "total_chunk_count": 1,
            }
        }

    init_res = requests.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        json=payload,
        timeout=30,
    )
    if not init_res.ok:
        return f"❌ Error iniciando subida a TikTok ({init_res.status_code}): {init_res.text}"

    init_data = init_res.json()
    err_code = init_data.get("error", {}).get("code")
    if err_code and err_code != "ok":
        return f"❌ TikTok rechazó la inicialización ({err_code}): {init_res.text}"

    upload_url = init_data.get("data", {}).get("upload_url")
    if not upload_url:
        return f"❌ TikTok no devolvió upload_url: {init_res.text}"

    with open(ruta_mp4, "rb") as f_vid:
        up_res = requests.put(
            upload_url,
            headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(tamano),
                "Content-Range": f"bytes 0-{tamano - 1}/{tamano}",
            },
            data=f_vid,
            timeout=180,
        )
    if not up_res.ok:
        return f"❌ Error subiendo binario a TikTok ({up_res.status_code}): {up_res.text}"

    return "✅ TikTok enviado correctamente (revisa tu bandeja/notificación en la app de TikTok)."


def publicar_instagram_reels(video_public_url: str | None, plan: dict) -> str:
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    if not (token and ig_user_id):
        return "⏭️ Instagram Reels omitido (faltan secrets META_ACCESS_TOKEN / IG_USER_ID)."
    if not video_public_url:
        return "⏭️ Instagram Reels omitido (necesita SUPABASE_URL y SUPABASE_SERVICE_KEY para URL pública)."

    caption = plan.get("tiktok", {}).get("descripcion") or plan.get("tema_elegido", "")
    # 1. Crear contenedor de Reel
    c_res = requests.post(
        f"https://graph.facebook.com/v21.0/{ig_user_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_public_url,
            "caption": caption,
            "share_to_feed": "true",
            "access_token": token,
        },
        timeout=45,
    )
    if not c_res.ok:
        return f"❌ Error creando contenedor Instagram ({c_res.status_code}): {c_res.text}"

    creation_id = c_res.json()["id"]

    # 2. Esperar procesamiento de vídeo en Meta
    for _ in range(18):
        time.sleep(5)
        st = requests.get(
            f"https://graph.facebook.com/v21.0/{creation_id}",
            params={"fields": "status_code", "access_token": token},
            timeout=20,
        ).json()
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code == "ERROR":
            return f"❌ Instagram falló procesando el vídeo: {st}"

    # 3. Publicar Reel
    p_res = requests.post(
        f"https://graph.facebook.com/v21.0/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=30,
    )
    if not p_res.ok:
        return f"❌ Error publicando Reel en Instagram ({p_res.status_code}): {p_res.text}"

    return f"✅ Instagram Reel publicado (ID: {p_res.json().get('id')})"


def publicar_facebook_reels(video_public_url: str | None, plan: dict) -> str:
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    fb_page_id = os.environ.get("FB_PAGE_ID", "").strip()
    if not (token and fb_page_id):
        return "⏭️ Facebook Reels omitido (faltan secrets META_ACCESS_TOKEN / FB_PAGE_ID)."
    if not video_public_url:
        return "⏭️ Facebook Reels omitido (necesita SUPABASE_URL y SUPABASE_SERVICE_KEY para URL pública)."

    descripcion = plan.get("tiktok", {}).get("descripcion") or plan.get("tema_elegido", "")
    # 1. Iniciar sesión de Reel en Página de Facebook
    init_res = requests.post(
        f"https://graph.facebook.com/v21.0/{fb_page_id}/video_reels",
        data={"upload_phase": "start", "access_token": token},
        timeout=30,
    )
    if not init_res.ok:
        return f"❌ Error iniciando Reel en Facebook ({init_res.status_code}): {init_res.text}"

    video_id = init_res.json()["video_id"]

    # 2. Subir desde URL pública
    up_res = requests.post(
        f"https://rupload.facebook.com/video-upload/v21.0/{video_id}",
        headers={"Authorization": f"OAuth {token}", "file_url": video_public_url},
        timeout=90,
    )
    if not up_res.ok:
        return f"❌ Error subiendo vídeo a Facebook ({up_res.status_code}): {up_res.text}"

    # 3. Publicar Reel
    fin_res = requests.post(
        f"https://graph.facebook.com/v21.0/{fb_page_id}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": descripcion,
            "access_token": token,
        },
        timeout=45,
    )
    if not fin_res.ok:
        return f"❌ Error publicando Reel en Facebook ({fin_res.status_code}): {fin_res.text}"

    return f"✅ Facebook Reel publicado (Video ID: {video_id})"


def publicar_en_redes_seleccionadas(ruta_mp4: Path, plan: dict, plataformas_raw: str):
    plataformas = {p.strip().lower() for p in plataformas_raw.split(",") if p.strip()}
    if not plataformas:
        print("ℹ️ Ninguna red social marcada para subida automática. Vídeo guardado en salida_reels/.")
        return

    print(f"🚀 5/5 Publicando automáticamente en: {', '.join(sorted(plataformas))}...")
    resultados = []

    video_public_url = None
    if plataformas & {"instagram", "facebook"}:
        video_public_url = subir_a_supabase_temporal(ruta_mp4)

    if "youtube" in plataformas:
        resultados.append(publicar_youtube_shorts(ruta_mp4, plan))
    if "tiktok" in plataformas:
        resultados.append(publicar_tiktok(ruta_mp4, plan))
    if "instagram" in plataformas:
        resultados.append(publicar_instagram_reels(video_public_url, plan))
    if "facebook" in plataformas:
        resultados.append(publicar_facebook_reels(video_public_url, plan))

    print("\n📊 RESUMEN DE PUBLICACIÓN:")
    for r in resultados:
        print(f"   {r}")

    ruta_resumen = SALIDA_DIR / "resultado_publicacion.txt"
    ruta_resumen.write_text("\n".join(resultados), encoding="utf-8")


def main():
    argumento = " ".join(sys.argv[1:]).strip()
    plan_env = os.environ.get("PLAN_JSON_INPUT", "").strip()
    plataformas_env = os.environ.get("PLATAFORMAS_DESTINO", "").strip()

    ruta_json_entrada = Path(argumento) if argumento.endswith(".json") else None

    if plan_env:
        print("📂 1/5 Cargando plan exacto enviado desde admin.html...")
        plan = json.loads(plan_env)
    elif ruta_json_entrada and ruta_json_entrada.exists():
        print(f"📂 1/5 Cargando plan descargado desde {ruta_json_entrada.name}...")
        with open(ruta_json_entrada, "r", encoding="utf-8") as f:
            plan = json.load(f)
    else:
        print("🧠 1/5 Generando guion y escenas con Gemini...")
        plan = generar_guion_gemini(argumento)

    ruta_plan = SALIDA_DIR / "plan_y_copys.json"
    with open(ruta_plan, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)

    print("🎙️ 2/5 Generando voz IA y tiempos palabra por palabra...")
    ruta_mp3 = SALIDA_DIR / "locucion.mp3"
    ruta_tiempos = SALIDA_DIR / "tiempos_palabras.json"
    duracion = asyncio.run(generar_audio_y_tiempos(plan["guion_locucion"], ruta_mp3, ruta_tiempos))

    print(f"🎨 3/5 Renderizando pantallas con logo ({LOGO_PATH.name})...")
    escenas = renderizar_escenas(plan)

    print("🎬 4/5 Ensamblando vídeo final MP4 con FFmpeg...")
    ruta_mp4 = SALIDA_DIR / "video_final.mp4"
    montar_video_ffmpeg(escenas, ruta_mp3, duracion, ruta_mp4)

    publicar_en_redes_seleccionadas(ruta_mp4, plan, plataformas_env)

    print("\n✅ ¡PROCESO COMPLETADO!")
    print(f"   📹 Vídeo MP4:   {ruta_mp4}")


if __name__ == "__main__":
    main()