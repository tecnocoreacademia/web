#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TecnoCore Autopilot · Motor de Vídeo Vertical Animado (60s · 1080x1920 · 24 FPS)
- Voz generativa humana: ElevenLabs -> Gemini 2.5 Native TTS (Puck / Aoede, español de España) -> Edge-TTS
- 5 actos visuales animados con Pillow + FFmpeg:
  1) Gancho con mascota CoreBot o proyección 3D real
  2) El error típico (servidor echando humo / alerta + consola escribiendo en vivo)
  3) La solución PRO (cohete despegando + consola escribiendo en vivo)
  4) Claves de examen / puntos clave (medalla dorada animada)
  5) Cierre con logo oficial de TecnoCore Academia y oferta/CTA dinámico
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
            "modo_visual": "estandar",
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
            "escenas_terminal": [
                {
                    "etiqueta_consola": "CONSOLA · ERROR TÍPICO",
                    "titulo_bloque": "EL FALLO QUE TE CUESTA CARO",
                    "comando": "$ ejecutar --sin-comprobar *",
                    "salida": "ERROR CRÍTICO: Operación irreversible",
                    "nota": "Nunca lances acciones destructivas sin verificar antes"
                },
                {
                    "etiqueta_consola": "CONSOLA · MÉTODO PRO",
                    "titulo_bloque": "ASÍ SE HACE COMO UN PROFESIONAL",
                    "comando": "$ verificar --dry-run && ejecutar --seguro",
                    "salida": "[OK] Proceso validado y completado al 100%",
                    "nota": "Comprueba primero, automatiza después"
                }
            ],
            "claves_examen": [
                "Verifica siempre el contexto antes de ejecutar",
                "Usa modos de simulación o copias de seguridad",
                "Domina la lógica paso a paso sin memorizar a ciegas"
            ],
            "cta": {
                "titulo": "Aprende Informática Paso a Paso",
                "subtitulo": "Cursos guiados · Ejercicios reales · Diploma oficial",
                "oferta": "Desde 99 € · Plazas abiertas"
            }
        }

    prompt = f"""
Eres Carlos, técnico superior ASIR y fundador de TecnoCore Academia (academia española de informática, Linux, Bash, Bases de Datos, Informática Básica, Niños y Tecnología 3D).
Genera un guion completo de 55 a 60 segundos (entre 135 y 155 palabras exactas) para un Reel/TikTok/Short sobre: "{tema}".

Devuelve SOLO un JSON válido con esta estructura:
{{
  "tema_elegido": "{tema}",
  "categoria": "bash | bbdd | basica | ninos | 3d | fp",
  "modo_visual": "3d si el tema trata de 3D o visualización espacial, si no estandar",
  "voz_ia": "Puck",
  "gancho_3s": "Frase impactante de portada (máx 10 palabras)",
  "guion_locucion": "Texto hablado continuo de 135 a 155 palabras en español de España, ágil, cercano y muy claro.",
  "escenas_terminal": [
    {{
      "etiqueta_consola": "Nombre de la ventana (ej. TERMINAL LINUX, CONSOLA SQL, SIMULADOR 3D, TALLER PC)",
      "titulo_bloque": "EL ERROR O PROBLEMA TÍPICO",
      "comando": "$ ejemplo_error_o_problema",
      "salida": "Resultado del fallo",
      "nota": "Explicación corta del peligro"
    }},
    {{
      "etiqueta_consola": "Nombre de la ventana PRO",
      "titulo_bloque": "LA SOLUCIÓN PASO A PASO",
      "comando": "$ ejemplo_solucion_pro",
      "salida": "Resultado limpio y correcto",
      "nota": "Por qué funciona así"
    }}
  ],
  "claves_examen": [
    "Clave práctica 1",
    "Clave práctica 2",
    "Clave práctica 3"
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

    # 1. Prioridad máxima: ElevenLabs (si existe ELEVENLABS_API_KEY)
    try:
        res_el = sintetizar_elevenlabs(texto_voz, ruta_mp3, voz_preferida)
        if res_el is not None:
            tiempos = res_el
            print("   🎙️ Voz de estudio generada con ElevenLabs.")
    except Exception as e:
        print(f"   ⚠️ Aviso ElevenLabs ({e}), pasando a Gemini 2.5 Voz Nativa...")

    # 2. Segunda prioridad (0 €): Gemini 2.5 Flash Native Audio
    if not ruta_mp3.exists() or ruta_mp3.stat().st_size < 1500:
        try:
            sintetizar_gemini_nativo(texto_voz, ruta_mp3, voz_preferida)
        except Exception as e:
            print(f"   ⚠️ Aviso Gemini TTS ({e}), usando respaldo Edge-TTS...")

    # 3. Respaldo de emergencia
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
# DIBUJITOS VECTORIALES Y RENDERIZADOR 3D ANIMADO (PILLOW)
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

    bbox = draw.textbbox((0, 0), etiqueta_acto, font=FONT_BADGE)
    w_tag = (bbox[2] - bbox[0]) + 44
    x_ini = ANCHO - 54 - w_tag
    draw.rounded_rectangle(safe_rect(x_ini, 48, ANCHO - 54, 114), radius=32, fill=C_TARJETA, outline=color_acento, width=2)
    draw.text((x_ini + 22, 67), etiqueta_acto, fill=color_acento, font=FONT_BADGE)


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


def dibujar_cohete_pro(draw: ImageDraw.ImageDraw, cx: int, cy: int, t: float):
    flotacion = int(math.sin(t * 6.0) * 12)
    y = cy + flotacion

    for i in range(6):
        sy = int(((t * 360 + i * 70) % 260) + (y - 110))
        sx = cx - 130 + i * 52
        draw.line([(sx, sy), (sx, sy + 26)], fill=C_SKY, width=3)

    llama_largo = 65 + int(abs(math.sin(t * 22.0)) * 35)
    draw.polygon([(cx - 26, y + 72), (cx + 26, y + 72), (cx, y + 72 + llama_largo)], fill=C_ROJO)
    draw.polygon([(cx - 15, y + 72), (cx + 15, y + 72), (cx, y + 72 + int(llama_largo * 0.65))], fill=C_GOLD)

    draw.polygon([(cx - 42, y + 25), (cx - 78, y + 78), (cx - 34, y + 68)], fill=C_SKY)
    draw.polygon([(cx + 42, y + 25), (cx + 78, y + 78), (cx + 34, y + 68)], fill=C_SKY)

    draw.ellipse(safe_ellipse(cx, y - 10, 46, 95), fill=C_BLANCO, outline=C_SKY_CLARO, width=3)
    draw.polygon([(cx - 34, y - 62), (cx + 34, y - 62), (cx, y - 122)], fill=C_GOLD)

    draw.ellipse(safe_ellipse(cx, y - 22, 22, 22), fill=C_TARJETA, outline=C_SKY, width=4)
    draw.ellipse(safe_ellipse(cx - 5, y - 27, 6, 6), fill=C_BLANCO)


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


def dibujar_consola_viva(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    etiqueta: str,
    comando: str,
    salida: str,
    nota: str,
    progreso_acto: float,
    t: float,
    es_error: bool = False,
):
    color_marco = C_ROJO if es_error else C_VERDE
    draw.rounded_rectangle(safe_rect(x0, y0, x1, y1), radius=24, fill=C_TARJETA_OSCURA, outline=color_marco, width=3)

    draw.rounded_rectangle(safe_rect(x0, y0, x1, y0 + 52), radius=24, fill=(15, 27, 52))
    draw.rectangle(safe_rect(x0, y0 + 28, x1, y0 + 52), fill=(15, 27, 52))
    draw.ellipse(safe_ellipse(x0 + 28, y0 + 26, 8, 8), fill=C_ROJO)
    draw.ellipse(safe_ellipse(x0 + 54, y0 + 26, 8, 8), fill=C_GOLD)
    draw.ellipse(safe_ellipse(x0 + 80, y0 + 26, 8, 8), fill=C_VERDE)
    draw.text((x0 + 112, y0 + 13), etiqueta[:34], fill=C_GRIS, font=FONT_BADGE)

    ratio_cmd = min(1.0, progreso_acto / 0.45)
    n_chars = max(1, int(len(comando) * ratio_cmd))
    cmd_visible = comando[:n_chars]
    cursor = "█" if int(t * 4) % 2 == 0 else ""

    y_cursor = y0 + 76
    for lin in envolver_texto(draw, f"{cmd_visible}{cursor}", FONT_MONO, (x1 - x0) - 56)[:3]:
        draw.text((x0 + 28, y_cursor), lin, fill=C_SKY_CLARO if not es_error else C_GOLD, font=FONT_MONO)
        y_cursor += 38

    if progreso_acto > 0.42:
        y_cursor += 12
        for lin in envolver_texto(draw, salida, FONT_MONO_SM, (x1 - x0) - 56)[:3]:
            draw.text((x0 + 28, y_cursor), lin, fill=C_ROJO if es_error else C_VERDE, font=FONT_MONO_SM)
            y_cursor += 32

    if nota:
        draw.line([(x0 + 24, y1 - 74), (x1 - 24, y1 - 74)], fill=C_BORDE, width=2)
        nota_corta = envolver_texto(draw, f"💡 {nota}", FONT_BADGE, (x1 - x0) - 48)
        if nota_corta:
            draw.text((x0 + 24, y1 - 54), nota_corta[0], fill=C_BLANCO, font=FONT_BADGE)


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
# RENDERIZADO PRINCIPAL DE FOTOGRAMAS Y ENSAMBLAJE FFmpeg
# ==============================================================================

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

    gancho = str(plan.get("gancho_3s") or plan.get("tema_elegido") or "Domina la Informática").strip()
    tema = str(plan.get("tema_elegido") or "TecnoCore Academia").strip()
    modo_visual = str(plan.get("modo_visual") or "").lower()
    categoria = str(plan.get("categoria") or "").lower()
    usar_3d = ("3d" in modo_visual) or ("3d" in categoria) or ("3d" in tema.lower())

    escenas = plan.get("escenas_terminal") or []
    esc_error = escenas[0] if len(escenas) > 0 else {
        "etiqueta_consola": "CONSOLA · ERROR TÍPICO",
        "titulo_bloque": "EL ERROR MÁS COMÚN",
        "comando": "$ comando --sin-revisar",
        "salida": "ERROR: Fallo de ejecución",
        "nota": "Revisa siempre antes de confirmar"
    }
    esc_pro = escenas[1] if len(escenas) > 1 else {
        "etiqueta_consola": "CONSOLA · SOLUCIÓN PRO",
        "titulo_bloque": "LA FORMA PROFESIONAL",
        "comando": "$ comando --seguro --ok",
        "salida": "[OK] Ejecutado correctamente",
        "nota": "Así lo haces limpio y sin sustos"
    }

    claves = plan.get("claves_examen") or [
        "Comprende el porqué antes de ejecutar",
        "Valida datos y rutas en entorno seguro",
        "Practica con ejercicios reales paso a paso"
    ]
    cta = plan.get("cta") or {
        "titulo": "Curso Cero de Bash · TecnoCore",
        "subtitulo": "6 bloques · 20 temas · 200 ejercicios guiados",
        "oferta": "Oferta 99 € (antes 144 €)"
    }

    total_frames = max(int(math.ceil(duracion * FPS)), FPS * 5)
    print(f"🎬 Renderizando {total_frames} fotogramas animados ({duracion:.1f}s a {FPS} FPS)...")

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
            p = t / max(0.1, duracion)

            if p < 0.14:
                acto = 1
                p_acto = p / 0.14
                acento = C_SKY
                tag_acto = "ACTO 1/5 · GANCHO"
            elif p < 0.41:
                acto = 2
                p_acto = (p - 0.14) / 0.27
                acento = C_ROJO
                tag_acto = "ACTO 2/5 · EL ERROR"
            elif p < 0.69:
                acto = 3
                p_acto = (p - 0.41) / 0.28
                acento = C_VERDE
                tag_acto = "ACTO 3/5 · TRUCO PRO"
            elif p < 0.86:
                acto = 4
                p_acto = (p - 0.69) / 0.17
                acento = C_GOLD
                tag_acto = "ACTO 4/5 · CLAVES"
            else:
                acto = 5
                p_acto = (p - 0.86) / 0.14
                acento = C_SKY
                tag_acto = "ACTO 5/5 · ACADEMIA"

            img = Image.new("RGB", (ANCHO, ALTO), C_FONDO)
            draw = ImageDraw.Draw(img)

            dibujar_fondo_dinamico(draw, t, duracion, acento)
            dibujar_cabecera_marca(img, draw, logo_badge, tag_acto, acento)

            if acto == 1:
                if usar_3d:
                    dibujar_escena_3d(draw, ANCHO // 2, 410, t, escala=145.0)
                else:
                    dibujar_corebot(draw, ANCHO // 2, 410, t, expresion="feliz")

                draw.rounded_rectangle(safe_rect(64, 640, ANCHO - 64, 1260), radius=30, fill=C_TARJETA, outline=C_SKY, width=3)
                draw.rounded_rectangle(safe_rect(96, 676, 460, 728), radius=16, fill=(14, 39, 77))
                draw.text((118, 688), "⚡ ¿SABÍAS ESTO?", fill=C_GOLD, font=FONT_BADGE)

                lineas_g = envolver_texto(draw, gancho, FONT_GANCHO, ANCHO - 190)[:5]
                yg = 768
                for lg in lineas_g:
                    draw.text((96, yg), lg, fill=C_BLANCO, font=FONT_GANCHO)
                    yg += 72

                tema_corto = envolver_texto(draw, f"Tema: {tema}", FONT_CUERPO, ANCHO - 190)
                if tema_corto:
                    draw.text((96, 1185), tema_corto[0], fill=C_SKY_CLARO, font=FONT_CUERPO)

            elif acto == 2:
                dibujar_servidor_humo(draw, ANCHO // 2, 370, t)
                tit_err = str(esc_error.get("titulo_bloque") or "EL ERROR QUE TE SUSPENDE").upper()
                draw.text((74, 540), f"⚠️ {tit_err[:36]}", fill=C_ROJO, font=FONT_TITULO_ACTO)
                dibujar_consola_viva(
                    draw, 64, 595, ANCHO - 64, 1290,
                    etiqueta=str(esc_error.get("etiqueta_consola") or "CONSOLA · ERROR"),
                    comando=str(esc_error.get("comando") or "$ error"),
                    salida=str(esc_error.get("salida") or "FALLO CRÍTICO"),
                    nota=str(esc_error.get("nota") or ""),
                    progreso_acto=p_acto,
                    t=t,
                    es_error=True,
                )

            elif acto == 3:
                if usar_3d:
                    dibujar_escena_3d(draw, ANCHO // 2, 370, t * 1.4, escala=125.0)
                else:
                    dibujar_cohete_pro(draw, ANCHO // 2, 370, t)
                tit_pro = str(esc_pro.get("titulo_bloque") or "LA SOLUCIÓN PASO A PASO").upper()
                draw.text((74, 540), f"✅ {tit_pro[:36]}", fill=C_VERDE, font=FONT_TITULO_ACTO)
                dibujar_consola_viva(
                    draw, 64, 595, ANCHO - 64, 1290,
                    etiqueta=str(esc_pro.get("etiqueta_consola") or "CONSOLA · PRO"),
                    comando=str(esc_pro.get("comando") or "$ solucion --ok"),
                    salida=str(esc_pro.get("salida") or "[OK] Completado"),
                    nota=str(esc_pro.get("nota") or ""),
                    progreso_acto=p_acto,
                    t=t,
                    es_error=False,
                )

            elif acto == 4:
                dibujar_medalla_10(draw, ANCHO // 2, 355, t)
                draw.text((74, 535), "🎯 APUNTA ESTO PARA CLASE Y EXAMEN", fill=C_GOLD, font=FONT_TITULO_ACTO)

                y_card = 595
                for idx, clave in enumerate(claves[:3]):
                    umbral = idx * 0.25
                    if p_acto >= umbral:
                        draw.rounded_rectangle(
                            safe_rect(64, y_card, ANCHO - 64, y_card + 205),
                            radius=24,
                            fill=C_TARJETA,
                            outline=C_GOLD if idx == 0 else C_BORDE,
                            width=3,
                        )
                        draw.ellipse(safe_ellipse(122, y_card + 102, 30, 30), fill=C_VERDE)
                        draw.text((110, y_card + 84), "✓", fill=C_NEGRO_TEXTO, font=FONT_SUBTITULO)

                        lineas_c = envolver_texto(draw, str(clave), FONT_CUERPO_BOLD, ANCHO - 240)[:3]
                        yc_txt = y_card + 44 if len(lineas_c) > 1 else y_card + 82
                        for lc in lineas_c:
                            draw.text((176, yc_txt), lc, fill=C_BLANCO, font=FONT_CUERPO_BOLD)
                            yc_txt += 44
                    y_card += 232

            else:
                pulso_anillo = int(math.sin(t * 5.0) * 14)
                draw.ellipse(safe_ellipse(ANCHO // 2, 360, 155 + pulso_anillo, 155 + pulso_anillo), outline=C_SKY, width=4)
                draw.ellipse(safe_ellipse(ANCHO // 2, 360, 128, 128), fill=C_TARJETA, outline=C_GOLD, width=3)
                if logo_grande is not None:
                    img.paste(logo_grande, (ANCHO // 2 - 105, 255), logo_grande)

                draw.rounded_rectangle(safe_rect(64, 560, ANCHO - 64, 1300), radius=32, fill=C_TARJETA, outline=C_GOLD, width=4)
                draw.rounded_rectangle(safe_rect(96, 596, 520, 648), radius=16, fill=(14, 39, 77))
                draw.text((118, 608), "🎓 TECNOCORE ACADEMIA", fill=C_SKY, font=FONT_BADGE)

                tit_cta = envolver_texto(draw, str(cta.get("titulo") or "Fórmate en TecnoCore Academia"), FONT_GANCHO, ANCHO - 190)[:2]
                y_cta = 682
                for lt in tit_cta:
                    draw.text((96, y_cta), lt, fill=C_BLANCO, font=FONT_GANCHO)
                    y_cta += 68

                sub_cta = envolver_texto(draw, str(cta.get("subtitulo") or "Clases guiadas · Ejercicios prácticos · Diploma"), FONT_CUERPO, ANCHO - 190)[:2]
                y_cta += 18
                for ls in sub_cta:
                    draw.text((96, y_cta), ls, fill=C_GRIS, font=FONT_CUERPO)
                    y_cta += 44

                draw.rounded_rectangle(safe_rect(96, 985, ANCHO - 96, 1125), radius=22, fill=C_GOLD)
                oferta_txt = str(cta.get("oferta") or "Oferta Lanzamiento · Plazas Abiertas")
                bbox_of = draw.textbbox((0, 0), oferta_txt, font=FONT_SUBTITULO)
                w_of = bbox_of[2] - bbox_of[0]
                draw.text(((ANCHO - w_of) // 2, 1034), oferta_txt, fill=C_NEGRO_TEXTO, font=FONT_SUBTITULO)

                draw.text((96, 1185), "👉 Enlace en la bio · @tecnocoreacademia", fill=C_SKY_CLARO, font=FONT_CUERPO_BOLD)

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