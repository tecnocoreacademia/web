#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TecnoCore Autopilot · Motor de Vídeo Vertical Animado (60s · 1080x1920 · 24 FPS)
- Voz generativa humana: ElevenLabs -> Gemini 2.5 Native TTS (Puck / Aoede, español de España) -> Edge-TTS
- Escenas dinámicas libres (3 a 5 escenas adaptadas al tema con escena_visual y comando_opcional)
  + compatibilidad total con planes heredados (escenas_terminal / 5 actos)
- Dibujos específicos para cada escena_visual:
  * montaje_pc: placa base, RAM, CPU y ventilador sin terminal
  * cubo_3d: cubo tridimensional rotando en perspectiva
  * personaje_bucle: mascota CoreBot con bloques lógicos para niños/algoritmos
  * esquema_red: nodos de red e IPs con paquetes animados
  * tabla_sql: tabla relacional con filas y columnas animadas
  * alerta_fallo: servidor echando humo y parpadeo de alerta
  * medalla_claves: medalla dorada con puntos clave
  * cierre_marca: logo de TecnoCore Academia y oferta/CTA dinámico
  * terminal_bash: consola viva con comando opcional
- Subtítulos dinámicos tipo TikTok Karaoke en zona segura.
- Publicación automática en YouTube Shorts, TikTok, Instagram Reels y Facebook Reels.
"""

import asyncio
import base64
import json
import math
import os
import re
import subprocess
import sys
import wave
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

try:
    import edge_tts
except ImportError:
    edge_tts = None

# ==============================================================================
# CONFIGURACIÓN GLOBAL DE VÍDEO Y RUTAS
# ==============================================================================
ANCHO = 1080
ALTO = 1920
FPS = 24

REPO_ROOT = Path(__file__).resolve().parent.parent
RUTA_LOGO = REPO_ROOT / "logo.png"
DIR_SALIDA = REPO_ROOT / "autopilot" / "salida_reels"
DIR_SALIDA.mkdir(parents=True, exist_ok=True)

# Paleta TecnoCore Academia
C_FONDO = (5, 11, 24)
C_TARJETA = (11, 22, 44)
C_TARJETA_OSCURA = (7, 14, 30)
C_BORDE = (30, 58, 95)
C_SKY = (56, 189, 248)
C_SKY_CLARO = (125, 211, 252)
C_GOLD = (251, 191, 36)
C_GOLD_OSCURO = (180, 120, 10)
C_ROJO = (239, 68, 68)
C_VERDE = (34, 197, 94)
C_MORADO = (168, 85, 247)
C_BLANCO = (248, 250, 252)
C_GRIS = (148, 163, 184)
C_NEGRO_TEXTO = (8, 15, 30)


# ==============================================================================
# UTILIDADES DE TIPOGRAFÍA Y GEOMETRÍA SEGURA
# ==============================================================================

def cargar_fuente(tamano: int, mono: bool = False, bold: bool = True):
    rutas_mono = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        "C:/Windows/Fonts/consolab.ttf",
        "C:/Windows/Fonts/consola.ttf",
    ]
    rutas_sans = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for ruta in (rutas_mono if mono else rutas_sans):
        if os.path.exists(ruta):
            try:
                return ImageFont.truetype(ruta, tamano)
            except Exception:
                pass
    return ImageFont.load_default()


FONT_BADGE = cargar_fuente(24, bold=True)
FONT_TITULO_ACTO = cargar_fuente(30, bold=True)
FONT_GANCHO = cargar_fuente(52, bold=True)
FONT_SUBTITULO = cargar_fuente(34, bold=True)
FONT_CUERPO = cargar_fuente(30, bold=False)
FONT_CUERPO_BOLD = cargar_fuente(31, bold=True)
FONT_MONO = cargar_fuente(27, mono=True, bold=True)
FONT_MONO_SM = cargar_fuente(23, mono=True, bold=True)
FONT_KARAOKE = cargar_fuente(48, bold=True)
FONT_PRECIO = cargar_fuente(56, bold=True)


def safe_rect(x0, y0, x1, y1):
    xa, xb = min(x0, x1), max(x0, x1)
    ya, yb = min(y0, y1), max(y0, y1)
    if xb <= xa:
        xb = xa + 1
    if yb <= ya:
        yb = ya + 1
    return [int(xa), int(ya), int(xb), int(yb)]


def safe_ellipse(cx, cy, rx, ry):
    rx = max(1, abs(rx))
    ry = max(1, abs(ry))
    return [int(cx - rx), int(cy - ry), int(cx + rx), int(cy + ry)]


def envolver_texto(draw: ImageDraw.ImageDraw, texto: str, fuente, max_ancho: int) -> list[str]:
    palabras = str(texto or "").split()
    if not palabras:
        return []
    lineas = []
    actual = palabras[0]
    for p in palabras[1:]:
        prueba = f"{actual} {p}"
        bbox = draw.textbbox((0, 0), prueba, font=fuente)
        if (bbox[2] - bbox[0]) <= max_ancho:
            actual = prueba
        else:
            lineas.append(actual)
            actual = p
    lineas.append(actual)
    return lineas


# ==============================================================================
# PLANIFICACIÓN CON IA (SI SE EJECUTA POR CONSOLA SIN JSON PREVIO)
# ==============================================================================

def generar_plan_desde_tema(tema: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {
            "tema_elegido": tema,
            "categoria": "bash",
            "modo_visual": "dinamico",
            "voz_ia": os.environ.get("TECNOCORE_GEMINI_VOZ", "Puck"),
            "gancho_3s": f"¡Cuidado con esto en {tema}!",
            "guion_locucion": (
                f"Si cometes este fallo trabajando con {tema}, puedes perder horas de trabajo o suspender tu examen práctico. "
                "Mira lo que pasa cuando ejecutas las cosas con prisas sin comprobar el entorno ni validar los parámetros antes de lanzar la orden. "
                "En un segundo bloqueas el sistema o borras datos importantes. "
                "La forma profesional de hacerlo es verificar primero en modo seguro, automatizar la comprobación y mantener tus comandos limpios y documentados. "
                "Este concepto cae muchísimo en las pruebas prácticas de FP y en entrevistas técnicas reales. "
                "Si quieres dominar la informática, Linux y la programación paso a paso desde cero con ejercicios guiados reales, "
                "entra ahora en TecnoCore Academia y empieza hoy mismo con nuestra oferta especial de lanzamiento."
            ),
            "escenas_dinamicas": [
                {
                    "etiqueta": "GANCHO",
                    "escena_visual": "alerta_fallo",
                    "titulo": "EL FALLO QUE TE CUESTA CARO",
                    "texto_pantalla": "Ejecutar sin validar el entorno provoca sustos graves",
                    "comando_opcional": "",
                },
                {
                    "etiqueta": "PRÁCTICA",
                    "escena_visual": "terminal_bash",
                    "titulo": "COMPRUEBA ANTES DE EJECUTAR",
                    "texto_pantalla": "Simula o revisa el contexto antes de confirmar",
                    "comando_opcional": "$ ls -la && echo 'Entorno verificado'",
                },
                {
                    "etiqueta": "RESUMEN",
                    "escena_visual": "medalla_claves",
                    "titulo": "CLAVE DE EXAMEN Y PRODUCCIÓN",
                    "texto_pantalla": "Constancia, método paso a paso y validación previa",
                    "comando_opcional": "",
                },
            ],
            "cta": {
                "titulo": "Aprende Informática Paso a Paso",
                "subtitulo": "Cursos guiados · Ejercicios reales · Diploma oficial",
                "oferta": "Desde 99 € · Plazas abiertas",
            },
        }

    prompt = f"""
Eres Carlos, técnico superior ASIR y fundador de TecnoCore Academia (academia española de informática, Linux, Bash, Bases de Datos, Informática Básica, Niños y Tecnología 3D).
Genera un guion completo de 55 a 60 segundos (entre 135 y 155 palabras exactas) y una secuencia LIBRE de 3 a 5 escenas adaptadas al tema: "{tema}".

REGLAS VISUALES:
- 'escena_visual' debe ser uno de: "montaje_pc", "cubo_3d", "personaje_bucle", "esquema_red", "tabla_sql", "alerta_fallo", "medalla_claves", "cierre_marca", "terminal_bash".
- Usa "montaje_pc" si trata de hardware/PC (nunca terminal ahí).
- Usa "terminal_bash" SOLO si el vídeo trata de comandos Linux/Bash/scripting.
- Incluye 'comando_opcional' SOLO cuando 'escena_visual' sea "terminal_bash" o "tabla_sql"; en el resto déjalo vacío "".

Devuelve SOLO un JSON válido con esta estructura:
{{
  "tema_elegido": "{tema}",
  "categoria": "bash",
  "modo_visual": "dinamico",
  "voz_ia": "Puck",
  "gancho_3s": "Frase impactante de portada (máx 10 palabras)",
  "guion_locucion": "Texto hablado continuo de 135 a 155 palabras en español de España, ágil, cercano y muy claro.",
  "escenas_dinamicas": [
    {{
      "etiqueta": "Etiqueta corta",
      "escena_visual": "alerta_fallo",
      "titulo": "Título claro en pantalla",
      "texto_pantalla": "Idea o paso clave visible en pantalla",
      "comando_opcional": ""
    }}
  ],
  "cta": {{
    "titulo": "Título del curso o formación en TecnoCore Academia",
    "subtitulo": "Beneficio principal (ej. 6 bloques · 20 temas · 200 ejercicios)",
    "oferta": "Oferta destacada (ej. Oferta 99 € · Antes 144 €)"
  }}
}}"""

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    resp = requests.post(
        url,
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.75, "responseMimeType": "application/json"},
        },
        timeout=60,
    )
    resp.raise_for_status()
    return json.loads(resp.json()["candidates"][0]["content"]["parts"][0]["text"])


# ==============================================================================
# SÍNTESIS DE VOZ ULTRA-NATURAL (ELEVENLABS -> GEMINI 2.5 NATIVE TTS -> EDGE)
# ==============================================================================

def limpiar_texto_para_voz(texto: str) -> str:
    t = str(texto or "").strip()
    t = t.replace("€", " euros").replace("%", " por ciento")
    t = t.replace("&&", " y ").replace("||", " o ")
    t = t.replace("rm -rf /", "r m menos r f barra")
    t = re.sub(r"\s+", " ", t)
    return t


def calcular_tiempos_silabicos(texto: str, duracion: float) -> list[dict]:
    palabras = texto.split()
    if not palabras:
        return []

    pesos = []
    for p in palabras:
        silabas = len(re.findall(r"[aeiouáéíóúü]+", p.lower()))
        peso = max(1.5, float(silabas))
        if p.endswith(("...", ".", "!", "?")):
            peso += 3.2
        elif p.endswith((",", ";", ":")):
            peso += 1.6
        pesos.append(peso)

    total_peso = max(1.0, sum(pesos))
    tiempos = []
    cursor = 0.0
    for p, w in zip(palabras, pesos):
        seg = (w / total_peso) * duracion
        tiempos.append({
            "palabra": p,
            "inicio": round(cursor, 3),
            "fin": round(cursor + seg, 3),
        })
        cursor += seg
    return tiempos


def sintetizar_elevenlabs(texto: str, ruta_mp3: Path, voz_preferida: str = "") -> list[dict] | None:
    api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        return None

    default_voice = "EXAVITQu4vr4xnSDxMaL" if voz_preferida.lower() == "aoede" else "pNInz6obpgDQGcFmaJgB"
    voice_id = os.environ.get("ELEVENLABS_VOICE_ID", default_voice).strip()
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps"

    resp = requests.post(
        url,
        headers={"xi-api-key": api_key, "Content-Type": "application/json"},
        json={
            "text": texto,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {
                "stability": 0.42,
                "similarity_boost": 0.78,
                "style": 0.35,
                "use_speaker_boost": True,
            },
        },
        timeout=90,
    )
    if not resp.ok:
        raise RuntimeError(f"ElevenLabs ({resp.status_code}): {resp.text[:180]}")

    data = resp.json()
    audio_b64 = data.get("audio_base64")
    if not audio_b64:
        raise RuntimeError("ElevenLabs no devolvió audio_base64.")

    ruta_mp3.write_bytes(base64.b64decode(audio_b64))

    align = data.get("alignment") or {}
    chars = align.get("characters") or []
    starts = align.get("character_start_times_seconds") or []
    ends = align.get("character_end_times_seconds") or []

    tiempos = []
    palabra_actual = ""
    t_ini = None
    t_fin = 0.0
    for ch, s, e in zip(chars, starts, ends):
        if ch.isspace():
            if palabra_actual:
                tiempos.append({"palabra": palabra_actual, "inicio": round(t_ini, 3), "fin": round(t_fin, 3)})
                palabra_actual = ""
                t_ini = None
        else:
            if t_ini is None:
                t_ini = s
            palabra_actual += ch
            t_fin = e
    if palabra_actual and t_ini is not None:
        tiempos.append({"palabra": palabra_actual, "inicio": round(t_ini, 3), "fin": round(t_fin, 3)})

    return tiempos


def sintetizar_gemini_nativo(texto: str, ruta_mp3: Path, voz_preferida: str = "") -> bool:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return False

    voz_gemini = (voz_preferida or os.environ.get("TECNOCORE_GEMINI_VOZ") or "Puck").strip()
    if voz_gemini not in ("Puck", "Aoede", "Fenrir", "Kore", "Charon"):
        voz_gemini = "Puck"

    modelos_tts = ["models/gemini-2.5-flash-preview-tts", "models/gemini-2.5-pro-preview-tts"]
    prompt_locucion = (
        "Locuta el siguiente guion en español de España (acento castellano natural), "
        "con ritmo ágil, cercano, juvenil y expresivo de creador de TikTok:\n\n" + texto
    )

    for modelo in modelos_tts:
        url = f"https://generativelanguage.googleapis.com/v1beta/{modelo}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt_locucion}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {
                            "voiceName": voz_gemini
                        }
                    }
                },
            },
        }
        resp = requests.post(url, json=payload, timeout=90)
        if not resp.ok:
            print(f"   ⚠️ {modelo} no disponible ({resp.status_code}), probando alternativa...")
            continue

        parts = resp.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
        inline = next((p.get("inlineData") for p in parts if p.get("inlineData")), None)
        if not inline or not inline.get("data"):
            continue

        audio_bytes = base64.b64decode(inline["data"])
        mime = inline.get("mimeType", "")
        ruta_wav = ruta_mp3.with_suffix(".wav")

        if audio_bytes[:4] == b"RIFF":
            ruta_wav.write_bytes(audio_bytes)
        else:
            m_rate = re.search(r"rate=(\d+)", mime)
            sample_rate = int(m_rate.group(1)) if m_rate else 24000
            with wave.open(str(ruta_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(audio_bytes)

        subprocess.run(
            ["ffmpeg", "-y", "-i", str(ruta_wav), "-codec:a", "libmp3lame", "-q:a", "2", str(ruta_mp3)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if ruta_wav.exists():
            ruta_wav.unlink()
        print(f"   ✨ Voz generativa humana lista con {modelo} (voz: {voz_gemini})")
        return True

    return False


async def _sintetizar_edge_respaldo(texto: str, ruta_mp3: Path, voz_preferida: str = ""):
    if edge_tts is None:
        raise RuntimeError("No hay motor de voz disponible (falló Gemini TTS y edge-tts no está instalado).")
    voz_edge = "es-ES-XimenaNeural" if voz_preferida.lower() == "aoede" else "es-ES-AlvaroNeural"
    comunicador = edge_tts.Communicate(texto, voz_edge)
    with open(ruta_mp3, "wb") as f_audio:
        async for chunk in comunicador.stream():
            if chunk["type"] == "audio":
                f_audio.write(chunk["data"])


async def generar_audio_y_tiempos(
    texto: str, ruta_mp3: Path, ruta_tiempos: Path, voz_preferida: str = "Puck"
) -> tuple[float, list[dict]]:
    texto_voz = limpiar_texto_para_voz(texto)
    tiempos = []

    if ruta_mp3.exists():
        ruta_mp3.unlink()

    try:
        res_el = sintetizar_elevenlabs(texto_voz, ruta_mp3, voz_preferida)
        if res_el is not None:
            tiempos = res_el
            print("   🎙️ Voz de estudio generada con ElevenLabs.")
    except Exception as e:
        print(f"   ⚠️ Aviso ElevenLabs ({e}), pasando a Gemini 2.5 Voz Nativa...")

    if not ruta_mp3.exists() or ruta_mp3.stat().st_size < 1500:
        try:
            sintetizar_gemini_nativo(texto_voz, ruta_mp3, voz_preferida)
        except Exception as e:
            print(f"   ⚠️ Aviso Gemini TTS ({e}), usando respaldo Edge-TTS...")

    if not ruta_mp3.exists() or ruta_mp3.stat().st_size < 1500:
        await _sintetizar_edge_respaldo(texto_voz, ruta_mp3, voz_preferida)

    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(ruta_mp3)
    ]
    duracion = float(subprocess.check_output(cmd).decode().strip())

    if not tiempos:
        tiempos = calcular_tiempos_silabicos(texto_voz, duracion)

    with open(ruta_tiempos, "w", encoding="utf-8") as f_json:
        json.dump(tiempos, f_json, ensure_ascii=False, indent=2)

    return duracion, tiempos


# ==============================================================================
# DIBUJITOS VECTORIALES Y ESCENAS VISUALES DINÁMICAS (PILLOW)
# ==============================================================================

def dibujar_fondo_dinamico(draw: ImageDraw.ImageDraw, t: float, duracion: float, color_acento: tuple):
    offset_y = int((t * 36) % 80)
    for x in range(0, ANCHO + 80, 80):
        draw.line([(x, 0), (x, ALTO)], fill=(12, 24, 48), width=1)
    for y in range(-80 + offset_y, ALTO + 80, 80):
        draw.line([(0, y), (ANCHO, y)], fill=(12, 24, 48), width=1)

    for i in range(18):
        px = int((i * 197 + math.sin(t * 0.9 + i) * 45) % ANCHO)
        py = int((ALTO - ((t * (45 + (i % 4) * 18) + i * 130) % ALTO)))
        r = 3 + (i % 4)
        col = color_acento if i % 3 == 0 else (30, 64, 115)
        draw.ellipse(safe_ellipse(px, py, r, r), fill=col)

    progreso = min(1.0, max(0.0, t / max(0.1, duracion)))
    draw.rectangle(safe_rect(0, 0, ANCHO, 10), fill=(15, 23, 42))
    draw.rectangle(safe_rect(0, 0, int(ANCHO * progreso), 10), fill=color_acento)


def dibujar_cabecera_marca(img: Image.Image, draw: ImageDraw.ImageDraw, logo_img: Image.Image | None, etiqueta_acto: str, color_acento: tuple):
    draw.rounded_rectangle(safe_rect(54, 48, 520, 114), radius=32, fill=C_TARJETA, outline=C_BORDE, width=2)
    if logo_img is not None:
        img.paste(logo_img, (66, 56), logo_img)
        draw.text((132, 67), "TECNOCORE ACADEMIA", fill=C_BLANCO, font=FONT_BADGE)
    else:
        draw.ellipse(safe_ellipse(92, 81, 18, 18), fill=C_SKY)
        draw.text((124, 67), "TECNOCORE ACADEMIA", fill=C_BLANCO, font=FONT_BADGE)

    tag_limpia = str(etiqueta_acto or "TECNOCORE")[:28].upper()
    bbox = draw.textbbox((0, 0), tag_limpia, font=FONT_BADGE)
    w_tag = (bbox[2] - bbox[0]) + 44
    x_ini = max(540, ANCHO - 54 - w_tag)
    draw.rounded_rectangle(safe_rect(x_ini, 48, ANCHO - 54, 114), radius=32, fill=C_TARJETA, outline=color_acento, width=2)
    draw.text((x_ini + 22, 67), tag_limpia, fill=color_acento, font=FONT_BADGE)


def dibujar_corebot(draw: ImageDraw.ImageDraw, cx: int, cy: int, t: float, expresion: str = "feliz"):
    bob = int(math.sin(t * 5.0) * 14)
    y = cy + bob

    pulso = int(math.sin(t * 4.0) * 12)
    draw.ellipse(safe_ellipse(cx, y, 165 + pulso, 165 + pulso), outline=(22, 52, 96), width=3)
    draw.ellipse(safe_ellipse(cx, y, 138, 138), fill=(10, 24, 52), outline=C_SKY, width=3)

    draw.line([(cx, y - 92), (cx, y - 134)], fill=C_SKY, width=6)
    color_antena = C_GOLD if int(t * 4) % 2 == 0 else C_SKY
    draw.ellipse(safe_ellipse(cx, y - 142, 13, 13), fill=color_antena)

    draw.rounded_rectangle(safe_rect(cx - 118, y - 34, cx - 94, y + 34), radius=10, fill=C_GOLD)
    draw.rounded_rectangle(safe_rect(cx + 94, y - 34, cx + 118, y + 34), radius=10, fill=C_GOLD)

    draw.rounded_rectangle(safe_rect(cx - 96, y - 92, cx + 96, y + 84), radius=36, fill=C_TARJETA, outline=C_SKY_CLARO, width=4)
    draw.rounded_rectangle(safe_rect(cx - 74, y - 62, cx + 74, y + 48), radius=22, fill=(5, 12, 28), outline=C_BORDE, width=2)

    parpadeo = (t % 3.2) < 0.14
    color_ojos = C_ROJO if expresion == "alerta" else C_SKY
    if parpadeo:
        draw.line([(cx - 52, y - 14), (cx - 20, y - 14)], fill=color_ojos, width=6)
        draw.line([(cx + 20, y - 14), (cx + 52, y - 14)], fill=color_ojos, width=6)
    else:
        draw.ellipse(safe_ellipse(cx - 36, y - 16, 16, 18), fill=color_ojos)
        draw.ellipse(safe_ellipse(cx + 36, y - 16, 16, 18), fill=color_ojos)
        draw.ellipse(safe_ellipse(cx - 31, y - 21, 5, 5), fill=C_BLANCO)
        draw.ellipse(safe_ellipse(cx + 41, y - 21, 5, 5), fill=C_BLANCO)

    apertura = int(abs(math.sin(t * 14.0)) * 12) + 4
    draw.rounded_rectangle(safe_rect(cx - 26, y + 18, cx + 26, y + 18 + apertura), radius=8, fill=C_GOLD)


def dibujar_escena_3d(draw: ImageDraw.ImageDraw, cx: int, cy: int, t: float, escala: float = 135.0):
    ax = t * 1.15
    ay = t * 1.55
    az = t * 0.65

    vertices = [
        (-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
        (-1, -1,  1), (1, -1,  1), (1, 1,  1), (-1, 1,  1),
    ]
    aristas = [
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    ]

    proyectados = []
    for x, y, z in vertices:
        y1 = y * math.cos(ax) - z * math.sin(ax)
        z1 = y * math.sin(ax) + z * math.cos(ax)
        x2 = x * math.cos(ay) + z1 * math.sin(ay)
        z2 = -x * math.sin(ay) + z1 * math.cos(ay)
        x3 = x2 * math.cos(az) - y1 * math.sin(az)
        y3 = x2 * math.sin(az) + y1 * math.cos(az)

        factor = 3.4 / (3.4 + z2)
        px = int(cx + x3 * escala * factor)
        py = int(cy + y3 * escala * factor)
        proyectados.append((px, py, z2))

    draw.ellipse(safe_ellipse(cx, cy, int(escala * 1.55), int(escala * 0.55)), outline=(30, 64, 115), width=2)

    for i, j in aristas:
        p1, p2 = proyectados[i], proyectados[j]
        color_linea = C_SKY if (p1[2] + p2[2]) < 0 else (28, 95, 145)
        draw.line([(p1[0], p1[1]), (p2[0], p2[1])], fill=color_linea, width=4)

        ix1, iy1 = int(cx + (p1[0] - cx) * 0.48), int(cy + (p1[1] - cy) * 0.48)
        ix2, iy2 = int(cx + (p2[0] - cx) * 0.48), int(cy + (p2[1] - cy) * 0.48)
        draw.line([(ix1, iy1), (ix2, iy2)], fill=C_MORADO, width=2)

    for i, (px, py, z_val) in enumerate(proyectados):
        radio = 9 if z_val < 0 else 6
        col_nodo = C_GOLD if i % 2 == 0 else C_SKY_CLARO
        draw.ellipse(safe_ellipse(px, py, radio, radio), fill=col_nodo)


def dibujar_servidor_humo(draw: ImageDraw.ImageDraw, cx: int, cy: int, t: float):
    shake_x = int(math.sin(t * 38.0) * 7)
    x = cx + shake_x

    for i in range(7):
        fase = (t * 1.4 + i * 0.35) % 2.0
        hy = int(cy - 110 - fase * 95)
        hx = int(x - 35 + i * 14 + math.sin(t * 4 + i) * 18)
        radio = int(16 + fase * 22)
        tono = max(45, int(135 - fase * 45))
        draw.ellipse(safe_ellipse(hx, hy, radio, radio), fill=(tono, tono + 8, tono + 22))

    draw.rounded_rectangle(safe_rect(x - 105, cy - 110, x + 105, cy + 110), radius=18, fill=C_TARJETA, outline=C_ROJO, width=4)
    for idx, ry in enumerate([cy - 75, cy - 18, cy + 39]):
        draw.rounded_rectangle(safe_rect(x - 84, ry, x + 84, ry + 42), radius=8, fill=(15, 23, 42), outline=C_BORDE, width=2)
        led_on = int(t * 8 + idx) % 2 == 0
        draw.ellipse(safe_ellipse(x - 62, ry + 21, 8, 8), fill=C_ROJO if led_on else (90, 20, 20))
        draw.ellipse(safe_ellipse(x - 38, ry + 21, 8, 8), fill=C_GOLD if not led_on else (100, 75, 10))
        for slot in range(4):
            sx = x + 4 + slot * 18
            draw.line([(sx, ry + 10), (sx, ry + 32)], fill=C_GRIS, width=3)


def dibujar_montaje_pc(draw: ImageDraw.ImageDraw, cx: int, cy: int, t: float):
    # Placa base, CPU, módulos RAM y ventilador rotatorio (sin terminal ni consola)
    draw.rounded_rectangle(safe_rect(cx - 175, cy - 115, cx + 175, cy + 115), radius=20, fill=(12, 32, 54), outline=C_SKY, width=4)
    # Zócalo CPU
    draw.rounded_rectangle(safe_rect(cx - 125, cy - 68, cx - 15, cy + 42), radius=12, fill=C_TARJETA_OSCURA, outline=C_GOLD, width=3)
    draw.text((cx - 96, cy - 28), "CPU", fill=C_GOLD, font=FONT_CUERPO_BOLD)
    # Dos ranuras RAM con pulso activo
    for idx, rx in enumerate([cx + 18, cx + 68]):
        activo = int(t * 4 + idx) % 2 == 0
        draw.rounded_rectangle(safe_rect(rx, cy - 78, rx + 34, cy + 52), radius=6, fill=(16, 42, 72), outline=C_VERDE if activo else C_SKY_CLARO, width=3)
    # Ventilador giratorio en esquina inferior derecha
    vx, vy = cx + 125, cy + 58
    vr = 34
    draw.ellipse(safe_ellipse(vx, vy, vr, vr), fill=C_TARJETA_OSCURA, outline=C_SKY_CLARO, width=3)
    for k in range(4):
        ang = t * 7.0 + k * (math.pi / 2)
        x2 = int(vx + math.cos(ang) * (vr - 6))
        y2 = int(vy + math.sin(ang) * (vr - 6))
        draw.line([(vx, vy), (x2, y2)], fill=C_SKY, width=4)
    draw.text((cx - 125, cy + 68), "HARDWARE · PC", fill=C_SKY_CLARO, font=FONT_BADGE)


def dibujar_esquema_red(draw: ImageDraw.ImageDraw, cx: int, cy: int, t: float):
    nodos = [(cx - 150, cy - 55, "LAN"), (cx, cy + 55, "GW"), (cx + 150, cy - 55, "WAN")]
    pares = [(0, 1), (1, 2)]
    for a, b in pares:
        x1, y1, _ = nodos[a]
        x2, y2, _ = nodos[b]
        draw.line([(x1, y1), (x2, y2)], fill=C_SKY, width=4)
        fase = (t * 0.85) % 1.0
        px = int(x1 + (x2 - x1) * fase)
        py = int(y1 + (y2 - y1) * fase)
        draw.ellipse(safe_ellipse(px, py, 9, 9), fill=C_GOLD)

    for nx, ny, lbl in nodos:
        draw.ellipse(safe_ellipse(nx, ny, 44, 44), fill=C_TARJETA, outline=C_SKY_CLARO, width=3)
        bbox = draw.textbbox((0, 0), lbl, font=FONT_BADGE)
        tw = bbox[2] - bbox[0]
        draw.text((nx - tw // 2, ny - 14), lbl, fill=C_BLANCO, font=FONT_BADGE)


def dibujar_tabla_sql(draw: ImageDraw.ImageDraw, cx: int, cy: int, t: float):
    x0, y0 = cx - 185, cy - 95
    x1, y1 = cx + 185, cy + 95
    draw.rounded_rectangle(safe_rect(x0, y0, x1, y1), radius=16, fill=C_TARJETA_OSCURA, outline=C_MORADO, width=3)
    draw.rounded_rectangle(safe_rect(x0, y0, x1, y0 + 44), radius=16, fill=(59, 24, 98))
    draw.text((x0 + 22, y0 + 10), "ID   | CLAVE      | ESTADO", fill=C_BLANCO, font=FONT_MONO_SM)

    filas = [
        "01   | usuarios   | OK",
        "02   | pedidos    | OK",
        "03   | filtro_sql | INDEX",
    ]
    resaltada = int(t * 2.5) % len(filas)
    for idx, fila in enumerate(filas):
        fy = y0 + 54 + idx * 42
        if idx == resaltada:
            draw.rounded_rectangle(safe_rect(x0 + 10, fy - 4, x1 - 10, fy + 34), radius=8, fill=(28, 48, 86))
        draw.text((x0 + 22, fy), fila, fill=C_GOLD if idx == resaltada else C_SKY_CLARO, font=FONT_MONO_SM)


def dibujar_medalla_10(draw: ImageDraw.ImageDraw, cx: int, cy: int, t: float):
    for i in range(12):
        ang = t * 0.8 + i * (math.pi / 6)
        x2 = int(cx + math.cos(ang) * 145)
        y2 = int(cy + math.sin(ang) * 145)
        draw.line([(cx, cy), (x2, y2)], fill=(55, 45, 18), width=4)

    draw.polygon([(cx - 48, cy - 125), (cx - 12, cy - 125), (cx - 24, cy - 55), (cx - 58, cy - 65)], fill=C_SKY)
    draw.polygon([(cx + 12, cy - 125), (cx + 48, cy - 125), (cx + 58, cy - 65), (cx + 24, cy - 55)], fill=C_ROJO)

    pulso = int(math.sin(t * 5.0) * 5)
    draw.ellipse(safe_ellipse(cx, cy, 88 + pulso, 88 + pulso), fill=C_GOLD, outline=C_BLANCO, width=4)
    draw.ellipse(safe_ellipse(cx, cy, 70, 70), fill=C_GOLD_OSCURO, outline=C_GOLD, width=3)
    draw.text((cx - 36, cy - 30), "10", fill=C_BLANCO, font=FONT_PRECIO)


def dibujar_tarjeta_escena(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    etiqueta: str,
    titulo: str,
    texto_pantalla: str,
    comando_opcional: str,
    progreso_acto: float,
    t: float,
    color_acento: tuple,
    es_terminal: bool = False,
):
    draw.rounded_rectangle(safe_rect(x0, y0, x1, y1), radius=26, fill=C_TARJETA_OSCURA, outline=color_acento, width=3)

    draw.rounded_rectangle(safe_rect(x0, y0, x1, y0 + 54), radius=26, fill=(15, 27, 52))
    draw.rectangle(safe_rect(x0, y0 + 28, x1, y0 + 54), fill=(15, 27, 52))
    draw.ellipse(safe_ellipse(x0 + 28, y0 + 27, 8, 8), fill=C_ROJO)
    draw.ellipse(safe_ellipse(x0 + 54, y0 + 27, 8, 8), fill=C_GOLD)
    draw.ellipse(safe_ellipse(x0 + 80, y0 + 27, 8, 8), fill=C_VERDE)
    draw.text((x0 + 112, y0 + 14), str(etiqueta or "ESCENA")[:34].upper(), fill=color_acento, font=FONT_BADGE)

    y_cursor = y0 + 78
    for lin in envolver_texto(draw, str(titulo or ""), FONT_SUBTITULO, (x1 - x0) - 56)[:2]:
        draw.text((x0 + 28, y_cursor), lin, fill=C_BLANCO, font=FONT_SUBTITULO)
        y_cursor += 44

    y_cursor += 10
    for lin in envolver_texto(draw, str(texto_pantalla or ""), FONT_CUERPO, (x1 - x0) - 56)[:3]:
        draw.text((x0 + 28, y_cursor), lin, fill=C_GRIS, font=FONT_CUERPO)
        y_cursor += 40

    cmd_txt = str(comando_opcional or "").strip()
    if cmd_txt:
        ratio_cmd = min(1.0, max(0.05, progreso_acto / 0.55))
        n_chars = max(1, int(len(cmd_txt) * ratio_cmd))
        cursor = "█" if int(t * 4) % 2 == 0 else ""
        caja_y0 = max(y_cursor + 16, y0 + 295)
        caja_y1 = min(y1 - 24, caja_y0 + 175)
        if caja_y1 > caja_y0 + 50:
            draw.rounded_rectangle(safe_rect(x0 + 24, caja_y0, x1 - 24, caja_y1), radius=16, fill=(4, 10, 22), outline=C_BORDE, width=2)
            yc_cmd = caja_y0 + 20
            for lin in envolver_texto(draw, f"{cmd_txt[:n_chars]}{cursor}", FONT_MONO if es_terminal else FONT_MONO_SM, (x1 - x0) - 92)[:3]:
                draw.text((x0 + 44, yc_cmd), lin, fill=C_VERDE if es_terminal else C_SKY_CLARO, font=FONT_MONO if es_terminal else FONT_MONO_SM)
                yc_cmd += 38


def dibujar_subtitulos_karaoke(draw: ImageDraw.ImageDraw, tiempos: list[dict], t: float):
    if not tiempos:
        return

    idx_activa = 0
    for i, item in enumerate(tiempos):
        if item["inicio"] <= t <= item["fin"]:
            idx_activa = i
            break
        if t > item["fin"]:
            idx_activa = i

    grupo_tam = 4
    inicio_grupo = (idx_activa // grupo_tam) * grupo_tam
    grupo = tiempos[inicio_grupo: inicio_grupo + grupo_tam]
    if not grupo:
        return

    mitad = 2 if len(grupo) > 2 else len(grupo)
    filas = [grupo[:mitad], grupo[mitad:]] if len(grupo) > 2 else [grupo]

    y_base = 1465
    for fila in filas:
        if not fila:
            continue
        anchos = []
        espacio = 18
        for item in fila:
            pal = item["palabra"].upper()
            bbox = draw.textbbox((0, 0), pal, font=FONT_KARAOKE)
            anchos.append((bbox[2] - bbox[0]) + 26)

        ancho_total = sum(anchos) + espacio * (len(fila) - 1)
        x_actual = (ANCHO - ancho_total) // 2

        for item, w_box in zip(fila, anchos):
            pal = item["palabra"].upper()
            activa = (item["inicio"] <= t <= item["fin"]) or (
                item is tiempos[idx_activa] and t >= item["inicio"]
            )
            if activa:
                draw.rounded_rectangle(
                    safe_rect(x_actual, y_base - 8, x_actual + w_box, y_base + 58),
                    radius=16,
                    fill=C_GOLD,
                )
                draw.text((x_actual + 13, y_base), pal, fill=C_NEGRO_TEXTO, font=FONT_KARAOKE)
            else:
                draw.rounded_rectangle(
                    safe_rect(x_actual, y_base - 8, x_actual + w_box, y_base + 58),
                    radius=16,
                    fill=(8, 16, 34),
                )
                draw.text((x_actual + 13, y_base), pal, fill=C_BLANCO, font=FONT_KARAOKE)
            x_actual += w_box + espacio
        y_base += 78


# ==============================================================================
# RESOLUCIÓN DE ESCENAS (DINÁMICAS O HEREDADAS) Y RENDERIZADO FFmpeg
# ==============================================================================

ESTILOS_VISUALES = {
    "montaje_pc": (C_SKY, "🔧 HARDWARE PC"),
    "cubo_3d": (C_MORADO, "🧊 VISTA 3D"),
    "personaje_bucle": (C_SKY_CLARO, "🧒 LÓGICA Y BUCLES"),
    "esquema_red": (C_SKY, "🌐 REDES E IP"),
    "tabla_sql": (C_MORADO, "🗄️ BASE DE DATOS"),
    "alerta_fallo": (C_ROJO, "⚠️ ALERTA"),
    "medalla_claves": (C_GOLD, "🎯 CLAVE"),
    "cierre_marca": (C_GOLD, "🎓 ACADEMIA"),
    "terminal_bash": (C_VERDE, "💻 TERMINAL"),
}


def construir_escenas_plan(plan: dict) -> list[dict]:
    cta = plan.get("cta") or {
        "titulo": "Fórmate en TecnoCore Academia",
        "subtitulo": "Clases guiadas · Ejercicios prácticos · Diploma",
        "oferta": "Oferta Lanzamiento · Plazas Abiertas",
    }

    dinamicas = plan.get("escenas_dinamicas")
    if isinstance(dinamicas, list) and len(dinamicas) > 0:
        escenas = []
        for idx, sc in enumerate(dinamicas[:5]):
            visual = str(sc.get("escena_visual") or "").strip().lower()
            if visual not in ESTILOS_VISUALES:
                visual = "terminal_bash" if sc.get("comando_opcional") else "medalla_claves"
            acento, tag_def = ESTILOS_VISUALES[visual]
            escenas.append({
                "etiqueta": str(sc.get("etiqueta") or f"{tag_def} · {idx + 1}"),
                "escena_visual": visual,
                "titulo": str(sc.get("titulo") or plan.get("tema_elegido") or "Paso clave"),
                "texto_pantalla": str(sc.get("texto_pantalla") or ""),
                "comando_opcional": str(sc.get("comando_opcional") or "").strip(),
                "acento": acento,
            })

        tiene_cierre = any(e["escena_visual"] == "cierre_marca" for e in escenas)
        if not tiene_cierre:
            escenas.append({
                "etiqueta": "CIERRE · TECNOCORE",
                "escena_visual": "cierre_marca",
                "titulo": str(cta.get("titulo") or "Fórmate en TecnoCore Academia"),
                "texto_pantalla": str(cta.get("subtitulo") or "Clases guiadas · Ejercicios prácticos · Diploma"),
                "comando_opcional": "",
                "acento": C_GOLD,
                "oferta": str(cta.get("oferta") or "Oferta Lanzamiento · Plazas Abiertas"),
            })
        else:
            for e in escenas:
                if e["escena_visual"] == "cierre_marca":
                    e["oferta"] = str(cta.get("oferta") or "Oferta Lanzamiento · Plazas Abiertas")
        return escenas

    # Respaldo para planes con escenas_terminal
    gancho = str(plan.get("gancho_3s") or plan.get("tema_elegido") or "Domina la Informática").strip()
    tema = str(plan.get("tema_elegido") or "TecnoCore Academia").strip()
    modo_visual = str(plan.get("modo_visual") or "").lower()
    categoria = str(plan.get("categoria") or "").lower()
    usar_3d = ("3d" in modo_visual) or ("3d" in categoria) or ("3d" in tema.lower())
    es_linux = categoria in ("bash", "linux") or ("bash" in tema.lower()) or ("linux" in tema.lower())

    term = plan.get("escenas_terminal") or []
    e0 = term[0] if len(term) > 0 else {}
    e1 = term[1] if len(term) > 1 else {}
    claves = plan.get("claves_examen") or [
        "Comprende el porqué antes de ejecutar",
        "Valida datos y rutas en entorno seguro",
        "Practica con ejercicios reales paso a paso",
    ]

    return [
        {
            "etiqueta": "GANCHO",
            "escena_visual": "cubo_3d" if usar_3d else "personaje_bucle",
            "titulo": gancho,
            "texto_pantalla": f"Tema: {tema}",
            "comando_opcional": "",
            "acento": C_SKY,
        },
        {
            "etiqueta": str(e0.get("etiqueta_consola") or "ERROR TÍPICO"),
            "escena_visual": "terminal_bash" if (es_linux and e0.get("comando")) else "alerta_fallo",
            "titulo": str(e0.get("titulo_bloque") or "EL ERROR QUE TE SUSPENDE"),
            "texto_pantalla": f"{e0.get('nota') or ''} · {e0.get('salida') or ''}".strip(" ·"),
            "comando_opcional": str(e0.get("comando") or "") if es_linux else "",
            "acento": C_ROJO,
        },
        {
            "etiqueta": str(e1.get("etiqueta_consola") or "SOLUCIÓN PRO"),
            "escena_visual": "cubo_3d" if usar_3d else ("terminal_bash" if (es_linux and e1.get("comando")) else "medalla_claves"),
            "titulo": str(e1.get("titulo_bloque") or "LA FORMA PROFESIONAL"),
            "texto_pantalla": f"{e1.get('nota') or ''} · {e1.get('salida') or ''}".strip(" ·"),
            "comando_opcional": str(e1.get("comando") or "") if es_linux else "",
            "acento": C_VERDE,
        },
        {
            "etiqueta": "CLAVES",
            "escena_visual": "medalla_claves",
            "titulo": "APUNTA ESTO PARA CLASE Y EXAMEN",
            "texto_pantalla": " · ".join(str(c) for c in claves[:3]),
            "comando_opcional": "",
            "acento": C_GOLD,
        },
        {
            "etiqueta": "CIERRE · TECNOCORE",
            "escena_visual": "cierre_marca",
            "titulo": str(cta.get("titulo") or "Fórmate en TecnoCore Academia"),
            "texto_pantalla": str(cta.get("subtitulo") or "Clases guiadas · Ejercicios prácticos · Diploma"),
            "comando_opcional": "",
            "acento": C_GOLD,
            "oferta": str(cta.get("oferta") or "Oferta Lanzamiento · Plazas Abiertas"),
        },
    ]


def dibujar_ilustracion_escena(draw: ImageDraw.ImageDraw, visual: str, cx: int, cy: int, t: float):
    if visual == "montaje_pc":
        dibujar_montaje_pc(draw, cx, cy, t)
    elif visual == "cubo_3d":
        dibujar_escena_3d(draw, cx, cy, t, escala=140.0)
    elif visual == "personaje_bucle":
        dibujar_corebot(draw, cx, cy, t, expresion="feliz")
    elif visual == "esquema_red":
        dibujar_esquema_red(draw, cx, cy, t)
    elif visual == "tabla_sql":
        dibujar_tabla_sql(draw, cx, cy, t)
    elif visual == "alerta_fallo":
        dibujar_servidor_humo(draw, cx, cy, t)
    elif visual == "medalla_claves":
        dibujar_medalla_10(draw, cx, cy, t)
    elif visual == "terminal_bash":
        dibujar_corebot(draw, cx, cy, t, expresion="feliz")
    else:
        dibujar_escena_3d(draw, cx, cy, t, escala=130.0)


def renderizar_video_animado(plan: dict, ruta_mp3: Path, tiempos: list[dict], duracion: float, ruta_mp4: Path):
    logo_badge = None
    logo_grande = None
    if RUTA_LOGO.exists():
        try:
            raw_logo = Image.open(RUTA_LOGO).convert("RGBA")
            logo_badge = raw_logo.resize((48, 48), Image.Resampling.LANCZOS)
            logo_grande = raw_logo.resize((210, 210), Image.Resampling.LANCZOS)
        except Exception as e:
            print(f"   ⚠️ No se pudo cargar logo.png: {e}")

    escenas = construir_escenas_plan(plan)
    num_escenas = len(escenas)
    total_frames = max(int(math.ceil(duracion * FPS)), FPS * 5)
    print(f"🎬 Renderizando {total_frames} fotogramas ({duracion:.1f}s · {num_escenas} escenas a {FPS} FPS)...")

    cmd_ffmpeg = [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{ANCHO}x{ALTO}",
        "-r", str(FPS),
        "-i", "-",
        "-i", str(ruta_mp3),
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "21",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        str(ruta_mp4),
    ]

    proc = subprocess.Popen(cmd_ffmpeg, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    try:
        for frame_idx in range(total_frames):
            t = frame_idx / FPS
            p = min(0.9999, max(0.0, t / max(0.1, duracion)))

            idx_esc = min(num_escenas - 1, int(p * num_escenas))
            tramo = 1.0 / num_escenas
            p_esc = min(1.0, max(0.0, (p - idx_esc * tramo) / tramo))
            esc = escenas[idx_esc]

            visual = esc["escena_visual"]
            acento = esc.get("acento") or C_SKY
            tag_esc = f"{idx_esc + 1}/{num_escenas} · {esc['etiqueta']}"

            img = Image.new("RGB", (ANCHO, ALTO), C_FONDO)
            draw = ImageDraw.Draw(img)

            dibujar_fondo_dinamico(draw, t, duracion, acento)
            dibujar_cabecera_marca(img, draw, logo_badge, tag_esc, acento)

            if visual == "cierre_marca":
                pulso_anillo = int(math.sin(t * 5.0) * 14)
                draw.ellipse(safe_ellipse(ANCHO // 2, 360, 155 + pulso_anillo, 155 + pulso_anillo), outline=C_SKY, width=4)
                draw.ellipse(safe_ellipse(ANCHO // 2, 360, 128, 128), fill=C_TARJETA, outline=C_GOLD, width=3)
                if logo_grande is not None:
                    img.paste(logo_grande, (ANCHO // 2 - 105, 255), logo_grande)

                draw.rounded_rectangle(safe_rect(64, 560, ANCHO - 64, 1300), radius=32, fill=C_TARJETA, outline=C_GOLD, width=4)
                draw.rounded_rectangle(safe_rect(96, 596, 520, 648), radius=16, fill=(14, 39, 77))
                draw.text((118, 608), "🎓 TECNOCORE ACADEMIA", fill=C_SKY, font=FONT_BADGE)

                tit_cta = envolver_texto(draw, esc["titulo"], FONT_GANCHO, ANCHO - 190)[:2]
                y_cta = 682
                for lt in tit_cta:
                    draw.text((96, y_cta), lt, fill=C_BLANCO, font=FONT_GANCHO)
                    y_cta += 68

                sub_cta = envolver_texto(draw, esc["texto_pantalla"], FONT_CUERPO, ANCHO - 190)[:2]
                y_cta += 18
                for ls in sub_cta:
                    draw.text((96, y_cta), ls, fill=C_GRIS, font=FONT_CUERPO)
                    y_cta += 44

                draw.rounded_rectangle(safe_rect(96, 985, ANCHO - 96, 1125), radius=22, fill=C_GOLD)
                oferta_txt = str(esc.get("oferta") or "Oferta Lanzamiento · Plazas Abiertas")
                bbox_of = draw.textbbox((0, 0), oferta_txt, font=FONT_SUBTITULO)
                w_of = bbox_of[2] - bbox_of[0]
                draw.text(((ANCHO - w_of) // 2, 1034), oferta_txt, fill=C_NEGRO_TEXTO, font=FONT_SUBTITULO)

                draw.text((96, 1185), "👉 Enlace en la bio · @tecnocoreacademia", fill=C_SKY_CLARO, font=FONT_CUERPO_BOLD)
            else:
                dibujar_ilustracion_escena(draw, visual, ANCHO // 2, 375, t)
                dibujar_tarjeta_escena(
                    draw,
                    64,
                    575,
                    ANCHO - 64,
                    1290,
                    etiqueta=esc["etiqueta"],
                    titulo=esc["titulo"],
                    texto_pantalla=esc["texto_pantalla"],
                    comando_opcional=esc["comando_opcional"],
                    progreso_acto=p_esc,
                    t=t,
                    color_acento=acento,
                    es_terminal=(visual == "terminal_bash"),
                )

            dibujar_subtitulos_karaoke(draw, tiempos, t)
            proc.stdin.write(img.tobytes())

        proc.stdin.close()
        stderr_out = proc.stderr.read().decode(errors="ignore")
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg falló al renderizar vídeo ({ret}): {stderr_out[-400:]}")
    finally:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()


# ==============================================================================
# PUBLICACIÓN AUTOMÁTICA EN REDES (YOUTUBE, TIKTOK, INSTAGRAM, FACEBOOK)
# ==============================================================================

def _plataformas_activas() -> list[str]:
    raw = os.environ.get("PLATAFORMAS_DESTINO", "youtube,tiktok,instagram,facebook")
    return [p.strip().lower() for p in raw.split(",") if p.strip()]


def _subir_a_supabase_temporal(ruta_mp4: Path) -> str | None:
    url_base = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    bucket = os.environ.get("SUPABASE_REELS_BUCKET", "reels-public").strip() or "reels-public"
    if not url_base or not service_key:
        return None

    nombre_obj = f"autopilot/{ruta_mp4.stem}_{os.urandom(4).hex()}.mp4"
    upload_url = f"{url_base}/storage/v1/object/{bucket}/{nombre_obj}"
    resp = requests.post(
        upload_url,
        headers={
            "Authorization": f"Bearer {service_key}",
            "apikey": service_key,
            "Content-Type": "video/mp4",
            "x-upsert": "true",
        },
        data=ruta_mp4.read_bytes(),
        timeout=120,
    )
    if not resp.ok:
        raise RuntimeError(f"Supabase upload ({resp.status_code}): {resp.text[:200]}")
    return f"{url_base}/storage/v1/object/public/{bucket}/{nombre_obj}"


def _publicar_youtube(plan: dict, ruta_mp4: Path):
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    privacidad = os.environ.get("YOUTUBE_PRIVACY", "public").strip() or "public"
    if not (client_id and client_secret and refresh_token):
        print("   ⏭️ YouTube omitido: faltan credenciales en Secrets.")
        return

    tok_resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    tok_resp.raise_for_status()
    access_token = tok_resp.json()["access_token"]

    yt_info = plan.get("youtube_shorts") or {}
    titulo = str(yt_info.get("titulo") or plan.get("tema_elegido") or "TecnoCore Short")[:100]
    if "#shorts" not in titulo.lower() and len(titulo) <= 92:
        titulo = f"{titulo} #Shorts"
    descripcion = str(yt_info.get("descripcion") or plan.get("guion_locucion") or "")[:4900]

    metadata = {
        "snippet": {
            "title": titulo,
            "description": descripcion,
            "categoryId": "27",
        },
        "status": {"privacyStatus": privacidad, "selfDeclaredMadeForKids": False},
    }

    init_resp = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(ruta_mp4.stat().st_size),
        },
        json=metadata,
        timeout=30,
    )
    init_resp.raise_for_status()
    upload_uri = init_resp.headers.get("Location")
    if not upload_uri:
        raise RuntimeError("YouTube no devolvió cabecera Location.")

    up_resp = requests.put(
        upload_uri,
        headers={"Content-Type": "video/mp4"},
        data=ruta_mp4.read_bytes(),
        timeout=180,
    )
    up_resp.raise_for_status()
    print(f"   ✅ YouTube publicado (id: {up_resp.json().get('id')}, privacidad: {privacidad}).")


def _publicar_tiktok(plan: dict, ruta_mp4: Path):
    access_token = os.environ.get("TIKTOK_ACCESS_TOKEN", "").strip()
    refresh_token = os.environ.get("TIKTOK_REFRESH_TOKEN", "").strip()
    client_key = os.environ.get("TIKTOK_CLIENT_KEY", "").strip()
    client_secret = os.environ.get("TIKTOK_CLIENT_SECRET", "").strip()
    modo = os.environ.get("TIKTOK_MODE", "inbox").strip().lower()

    if refresh_token and client_key and client_secret:
        ref_resp = requests.post(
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
        if ref_resp.ok and ref_resp.json().get("access_token"):
            access_token = ref_resp.json()["access_token"]

    if not access_token:
        print("   ⏭️ TikTok omitido: falta TIKTOK_ACCESS_TOKEN / credenciales.")
        return

    tt_info = plan.get("tiktok") or {}
    caption = str(tt_info.get("descripcion") or plan.get("tema_elegido") or "")[:2200]
    tamano = ruta_mp4.stat().st_size

    endpoint = (
        "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
        if modo == "inbox"
        else "https://open.tiktokapis.com/v2/post/publish/video/init/"
    )
    payload = {
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": tamano,
            "chunk_size": tamano,
            "total_chunk_count": 1,
        }
    }
    if modo != "inbox":
        payload["post_info"] = {
            "title": caption,
            "privacy_level": "SELF_ONLY",
            "disable_duet": False,
            "disable_comment": False,
            "disable_stitch": False,
        }

    init_resp = requests.post(
        endpoint,
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    init_resp.raise_for_status()
    data = init_resp.json().get("data") or {}
    upload_url = data.get("upload_url")
    if not upload_url:
        raise RuntimeError(f"TikTok no devolvió upload_url: {init_resp.text[:200]}")

    put_resp = requests.put(
        upload_url,
        headers={
            "Content-Range": f"bytes 0-{tamano - 1}/{tamano}",
            "Content-Type": "video/mp4",
        },
        data=ruta_mp4.read_bytes(),
        timeout=180,
    )
    put_resp.raise_for_status()
    print(f"   ✅ TikTok enviado ({modo}, publish_id: {data.get('publish_id')}).")


def _publicar_meta_reels(plan: dict, url_publica_mp4: str, plataformas: list[str]):
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    fb_page_id = os.environ.get("FB_PAGE_ID", "").strip()
    if not token:
        print("   ⏭️ Meta (IG/FB) omitido: falta META_ACCESS_TOKEN.")
        return

    caption = str((plan.get("tiktok") or {}).get("descripcion") or plan.get("tema_elegido") or "")[:2200]

    if "instagram" in plataformas:
        if not ig_user_id:
            print("   ⏭️ Instagram Reels omitido: falta IG_USER_ID.")
        else:
            c_resp = requests.post(
                f"https://graph.facebook.com/v21.0/{ig_user_id}/media",
                data={
                    "media_type": "REELS",
                    "video_url": url_publica_mp4,
                    "caption": caption,
                    "access_token": token,
                },
                timeout=60,
            )
            c_resp.raise_for_status()
            creation_id = c_resp.json()["id"]
            p_resp = requests.post(
                f"https://graph.facebook.com/v21.0/{ig_user_id}/media_publish",
                data={"creation_id": creation_id, "access_token": token},
                timeout=60,
            )
            p_resp.raise_for_status()
            print(f"   ✅ Instagram Reel publicado (id: {p_resp.json().get('id')}).")

    if "facebook" in plataformas:
        if not fb_page_id:
            print("   ⏭️ Facebook Reels omitido: falta FB_PAGE_ID.")
        else:
            fb_resp = requests.post(
                f"https://graph.facebook.com/v21.0/{fb_page_id}/video_reels",
                data={
                    "upload_phase": "start",
                    "access_token": token,
                },
                timeout=30,
            )
            fb_resp.raise_for_status()
            video_id = fb_resp.json().get("video_id")
            if video_id:
                fin_resp = requests.post(
                    f"https://graph.facebook.com/v21.0/{fb_page_id}/video_reels",
                    data={
                        "upload_phase": "finish",
                        "video_id": video_id,
                        "video_state": "PUBLISHED",
                        "file_url": url_publica_mp4,
                        "description": caption,
                        "access_token": token,
                    },
                    timeout=90,
                )
                fin_resp.raise_for_status()
                print(f"   ✅ Facebook Reel publicado (video_id: {video_id}).")


def publicar_en_redes(plan: dict, ruta_mp4: Path):
    plataformas = _plataformas_activas()
    print(f"📲 Plataformas solicitadas: {', '.join(plataformas) or 'ninguna'}")
    if not plataformas:
        return

    if "youtube" in plataformas:
        try:
            _publicar_youtube(plan, ruta_mp4)
        except Exception as e:
            print(f"   ⚠️ Error publicando en YouTube: {e}")

    if "tiktok" in plataformas:
        try:
            _publicar_tiktok(plan, ruta_mp4)
        except Exception as e:
            print(f"   ⚠️ Error publicando en TikTok: {e}")

    if "instagram" in plataformas or "facebook" in plataformas:
        try:
            url_mp4 = _subir_a_supabase_temporal(ruta_mp4)
            if not url_mp4:
                print("   ⏭️ IG/FB omitidos: faltan SUPABASE_URL o SUPABASE_SERVICE_KEY.")
            else:
                _publicar_meta_reels(plan, url_mp4, plataformas)
        except Exception as e:
            print(f"   ⚠️ Error publicando en Meta (IG/FB): {e}")


# ==============================================================================
# PUNTO DE ENTRADA (SOPORTA CLI, PLAN_JSON_INPUT / PLAN_JSON EN ENV O ARCHIVO)
# ==============================================================================

def cargar_plan_entrada() -> dict:
    if len(sys.argv) > 1 and sys.argv[1].strip():
        arg = sys.argv[1].strip()
        p_arg = Path(arg)
        if p_arg.exists() and p_arg.is_file():
            return json.loads(p_arg.read_text(encoding="utf-8"))
        if arg.startswith("{"):
            return json.loads(arg)
        return generar_plan_desde_tema(arg)

    for var_env in ("PLAN_JSON_INPUT", "PLAN_JSON"):
        env_json = os.environ.get(var_env, "").strip()
        if env_json.startswith("{"):
            return json.loads(env_json)

    for candidato in [REPO_ROOT / "autopilot" / "plan.json", REPO_ROOT / "plan.json"]:
        if candidato.exists():
            return json.loads(candidato.read_text(encoding="utf-8"))

    return generar_plan_desde_tema("El error de Bash con rm -rf que suspende en ASIR")


def main():
    plan = cargar_plan_entrada()
    guion = str(plan.get("guion_locucion") or "").strip()
    if not guion:
        plan = generar_plan_desde_tema(str(plan.get("tema_elegido") or "Trucos de Linux y Bash"))
        guion = plan["guion_locucion"]

    voz_elegida = str(plan.get("voz_ia") or os.environ.get("TECNOCORE_GEMINI_VOZ") or "Puck").strip()

    ruta_mp3 = DIR_SALIDA / "voz_tecnocore.mp3"
    ruta_tiempos = DIR_SALIDA / "tiempos_palabras.json"
    ruta_mp4 = DIR_SALIDA / "reel_tecnocore.mp4"
    ruta_plan_usado = DIR_SALIDA / "copys_y_plan.json"

    ruta_plan_usado.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"🎙️ Generando locución humana ({voz_elegida})...")
    duracion, tiempos = asyncio.run(generar_audio_y_tiempos(guion, ruta_mp3, ruta_tiempos, voz_elegida))
    print(f"   ✅ Audio listo: {duracion:.2f}s ({len(tiempos)} palabras sincronizadas)")

    renderizar_video_animado(plan, ruta_mp3, tiempos, duracion, ruta_mp4)
    print(f"🎉 ¡Vídeo terminado! Guardado en: {ruta_mp4}")

    publicar_en_redes(plan, ruta_mp4)


if __name__ == "__main__":
    main()
