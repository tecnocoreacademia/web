#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TecnoCore Autopilot · Motor de Vídeo Vertical Generativo (1080x1920 · 30 FPS)
Renderizado determinista de escenas HTML5 + CSS3 + SVG diseñadas por IA con
Playwright (Chromium) + FFmpeg, marca de agua continua, subtítulos Karaoke
sincronizados y locución actoral ultra-natural en español de España.
"""

import asyncio
import base64
import html
import json
import math
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import requests

try:
    import edge_tts
except ImportError:
    edge_tts = None

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


# ==============================================================================
# CONFIGURACIÓN GLOBAL
# ==============================================================================
ANCHO = 1080
ALTO = 1920
FPS = 30

REPO_ROOT = Path(__file__).resolve().parent.parent
RUTA_LOGO = REPO_ROOT / "logo.png"
DIR_SALIDA = REPO_ROOT / "autopilot" / "salida_reels"
DIR_SALIDA.mkdir(parents=True, exist_ok=True)


# ==============================================================================
# PLANIFICACIÓN GENERATIVA CON IA (CUANDO SE EJECUTA SIN JSON DE ADMIN.HTML)
# ==============================================================================

def _plan_respaldo_generativo(tema: str) -> dict:
    """Plan generativo local de respaldo si no hay GEMINI_API_KEY disponible."""
    tema_esc = html.escape(tema)
    return {
        "tema_elegido": tema,
        "categoria": "basica",
        "voz_ia": "Aoede",
        "guion_locucion": (
            "¿Sabías que cuando le das a apagar... tu ordenador en realidad no se cierra del todo? "
            "Ojo, porque este es el fallo número uno por el que tu equipo va cada día más lento. "
            "Windows guarda parte de la sesión para encender más rápido, sí... pero arrastrando errores acumulados. "
            "Así que si notas el ordenador atascado, dale siempre a reiniciar. "
            "Eso sí vacía la memoria desde cero y soluciona el ochenta por ciento de los fallos al instante. "
            "Si quieres dominar tu ordenador sin palabras raras, síguenos en TecnoCore Academia."
        ),
        "escenas_dinamicas": [
            {
                "titulo": "El mito de Apagar el PC",
                "concepto_visual": "Botón de encendido pulsando con alerta energética",
                "duracion_relativa": 1.0,
                "html_escena": f"""
                <style>
                  .wrap {{ width:1080px; height:1920px; position:relative; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:230px 90px 440px; background:radial-gradient(circle at 50% 42%, #102a56 0%, #040916 72%); }}
                  .orb {{ width:260px; height:260px; border-radius:50%; border:10px solid #fbbf24; display:flex; align-items:center; justify-content:center; font-size:120px; box-shadow:0 0 60px rgba(251,191,36,0.45); animation:pulse 1.8s ease-in-out infinite; margin-bottom:46px; }}
                  .h1 {{ font-size:66px; font-weight:900; text-align:center; line-height:1.15; color:#fff; margin-bottom:26px; }}
                  .h1 span {{ color:#fbbf24; }}
                  .card {{ background:rgba(15,31,61,0.88); border:2px solid rgba(56,189,248,0.4); border-radius:28px; padding:34px 40px; font-size:36px; font-weight:700; text-align:center; color:#bae6fd; }}
                  @keyframes pulse {{ 0%,100% {{ transform:scale(1); }} 50% {{ transform:scale(1.07); }} }}
                </style>
                <div class="wrap">
                  <div class="orb">⏻</div>
                  <div class="h1">¿Crees que <span>APAGAR</span> cierra tu PC?</div>
                  <div class="card">{tema_esc}</div>
                </div>""",
            },
            {
                "titulo": "Apagar vs Reiniciar",
                "concepto_visual": "Comparativa visual entre memoria saturada y limpieza total",
                "duracion_relativa": 1.3,
                "html_escena": """
                <style>
                  .wrap { width:1080px; height:1920px; position:relative; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:230px 85px 440px; background:linear-gradient(180deg,#050c1d 0%,#091833 100%); gap:34px; }
                  .tit { font-size:62px; font-weight:900; text-align:center; color:#fff; }
                  .row { width:100%; display:grid; grid-template-columns:1fr 1fr; gap:26px; }
                  .box { border-radius:28px; padding:42px 26px; text-align:center; }
                  .bad { background:rgba(76,20,30,0.9); border:3px solid #ef4444; }
                  .good { background:rgba(14,66,44,0.92); border:3px solid #22c55e; animation:glow 2s ease-in-out infinite; }
                  .bt { font-size:44px; font-weight:900; margin-bottom:16px; }
                  .bad .bt { color:#f87171; } .good .bt { color:#4ade80; }
                  .bd { font-size:30px; font-weight:600; color:#e2e8f0; line-height:1.3; }
                  .pill { width:100%; background:linear-gradient(90deg,#d97706,#fbbf24); color:#050b18; font-size:34px; font-weight:900; padding:26px; border-radius:22px; text-align:center; }
                  @keyframes glow { 0%,100% { transform:translateY(0); } 50% { transform:translateY(-8px); } }
                </style>
                <div class="wrap">
                  <div class="tit">El secreto del <span style="color:#38bdf8">Inicio Rápido</span></div>
                  <div class="row">
                    <div class="box bad"><div class="bt">❌ Apagar</div><div class="bd">Guarda procesos y errores en disco</div></div>
                    <div class="box good"><div class="bt">✅ Reiniciar</div><div class="bd">Vacía la RAM y arranca limpio</div></div>
                  </div>
                  <div class="pill">⚡ Soluciona el 80 % de bloqueos al instante</div>
                </div>""",
            },
            {
                "titulo": "Aprende en TecnoCore Academia",
                "concepto_visual": "Cierre visual con llamada a la acción",
                "duracion_relativa": 1.0,
                "html_escena": """
                <style>
                  .wrap { width:1080px; height:1920px; position:relative; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:230px 90px 440px; background:radial-gradient(circle at 50% 50%, #0e2954 0%, #040916 75%); gap:32px; }
                  .badge { background:#fbbf24; color:#040916; font-size:26px; font-weight:900; padding:12px 28px; border-radius:999px; letter-spacing:1.5px; }
                  .h1 { font-size:66px; font-weight:900; text-align:center; color:#fff; line-height:1.15; }
                  .cta { background:rgba(13,28,56,0.92); border:2.5px solid #38bdf8; border-radius:28px; padding:36px 48px; text-align:center; animation:float 2.2s ease-in-out infinite; }
                  .cta strong { display:block; font-size:40px; color:#38bdf8; margin-bottom:8px; }
                  .cta span { font-size:30px; color:#cbd5e1; }
                  @keyframes float { 0%,100% { transform:translateY(0); } 50% { transform:translateY(-10px); } }
                </style>
                <div class="wrap">
                  <div class="badge">TECNOCORE ACADEMIA</div>
                  <div class="h1">Informática explicada <span style="color:#38bdf8">sin palabras raras</span></div>
                  <div class="cta"><strong>@tecnocore_academia</strong><span>Guías, cursos y trucos cada día</span></div>
                </div>""",
            },
        ],
    }


def generar_plan_desde_tema(tema: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return _plan_respaldo_generativo(tema)

    prompt = f"""
Eres Carlos, técnico superior ASIR, pedagogo y director de arte de TecnoCore Academia (academia española de informática).
Crea un guion de 55 a 60 segundos (135 a 155 palabras en español de España, cercano, ágil, con pausas naturales "..." y listo para locución humana) y diseña LIBREMENTE entre 4 y 6 escenas visuales animadas para el tema: "{tema}".

LEYES DEL PLATÓ PARA "html_escena" (OBLIGATORIAS):
- Lienzo vertical exacto de 1080px de ancho por 1920px de alto (width:1080px; height:1920px; position:relative; overflow:hidden).
- ZONA SEGURA: concentra todos los elementos importantes entre top:210px y top:1470px, y entre left:70px y left:940px.
- ESTÉTICA DE ALTO IMPACTO: fondos oscuros profundos (#040916, #071329, degradados radiales), tarjetas glassmorphism, diagramas SVG animados, transformaciones 3D CSS, animaciones @keyframes suaves y tipografía grande (52px-92px títulos, 30px-42px etiquetas).
- PROHIBIDO usar <script> o URLs externas (solo HTML, <style>, emojis y <svg> inline).

Devuelve ÚNICAMENTE un JSON válido con:
- "tema_elegido": string
- "categoria": string
- "voz_ia": "Aoede"
- "guion_locucion": string
- "escenas_dinamicas": [
    {{
      "titulo": string,
      "concepto_visual": string,
      "duracion_relativa": number,
      "html_escena": string
    }}
  ]
- "youtube_shorts": {{ "titulo": string, "descripcion": string }}
- "tiktok": {{ "descripcion": string }}
"""

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    resp = requests.post(
        url,
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.88, "responseMimeType": "application/json"},
        },
        timeout=75,
    )
    resp.raise_for_status()
    return json.loads(resp.json()["candidates"][0]["content"]["parts"][0]["text"])


# ==============================================================================
# NORMALIZACIÓN FONÉTICA, DIRECCIÓN ACTORAL Y RESPIRACIONES HUMANAS
# ==============================================================================

def normalizar_guion_espanol(texto: str) -> str:
    """
    Convierte símbolos, siglas técnicas y precios en su forma hablada natural
    en español de España para evitar lecturas robóticas.
    """
    t = str(texto or "").strip()
    t = t.replace("**", "")
    t = re.sub(r"(\d+)[,.](\d{2})\s*€", r"\1 con \2 euros", t)
    t = re.sub(r"(\d+)\s*€", r"\1 euros", t)
    t = re.sub(r"(\d+)\s*%", r"\1 por ciento", t)

    reemplazos = [
        (r"\bCtrl\b", "Control"),
        (r"\bWin\b", "Windows"),
        (r"\bPC\b", "ordenador"),
        (r"\bWi-?Fi\b", "guifi"),
        (r"\bSMS\b", "ese eme ese"),
        (r"\bPDFs?\b", "pe de efe"),
        (r"\b2FA\b", "doble factor"),
        (r"\bDM\b", "mensaje directo"),
        (r"\bIA\b", "inteligencia artificial"),
        (r"\bURL\b", "enlace"),
        (r"\bUSB\b", "u ese be"),
        (r"\bSSD\b", "ese ese de"),
        (r"\bRAM\b", "memoria ram"),
        (r"\bCl@ve\b", "Clave"),
        (r"@tecnocore_academia", "arroba tecnocore academia"),
        (r"tecnocoreacademia\.github\.io/web/?", "tecnocore academia punto github punto io barra web"),
        (r"&&", " y "),
        (r"\|\|", " o "),
    ]
    for patron, sust in reemplazos:
        t = re.sub(patron, sust, t, flags=re.IGNORECASE)

    t = re.sub(r"\s+", " ", t).strip()
    return t


def preparar_guion_con_expresion(texto_limpio: str) -> str:
    oraciones = re.split(r"(?<=[.!?…])\s+", texto_limpio.strip())
    resultado = []
    total = len(oraciones)

    for idx, oracion in enumerate(oraciones):
        o = oracion.strip()
        if not o:
            continue

        if idx == 0 and ("?" in o or o.startswith("¿")):
            prefijo = "[respiración corta y tono intrigado, cercano] "
        elif "?" in o or o.startswith("¿"):
            prefijo = "[respiración suave, tono curioso] "
        elif any(w in o.lower() for w in ("fallo", "cuidado", "ojo", "error", "estafa", "peligro", "atascado", "lento", "borra", "susto")):
            prefijo = "[respiración leve, tono de advertencia cercana] "
        elif any(w in o.lower() for w in ("escondite", "vida propia", "secreto", "curioso", "imagina", "magia")):
            prefijo = "[con una ligera sonrisa en la voz, tono cómplice] "
        elif any(w in o.lower() for w in ("soluciona", "al instante", "te presento", "paso a paso", "fácil")):
            prefijo = "[respiración fresca, tono entusiasta y claro] "
        elif idx == total - 1:
            prefijo = "[respiración cálida, invitación cercana y amable] "
        elif idx % 2 == 1:
            prefijo = "[respiración suave] "
        else:
            prefijo = ""

        o = re.sub(r",\s*(pero|aunque|así que|porque|y aquí)\b", r"... \1", o, flags=re.IGNORECASE)
        resultado.append(f"{prefijo}{o}")

    return " ".join(resultado)


def _duracion_audio(ruta: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(ruta),
    ]
    return float(subprocess.check_output(cmd).decode().strip())


def _generar_respiracion_humana_wav(ruta_wav: Path, duracion_ms: int = 260, intensidad: float = 1.0):
    sr = 24000
    n_samples = max(1200, int((duracion_ms / 1000.0) * sr))
    rng = random.Random(duracion_ms + int(intensidad * 100))

    b0 = b1 = b2 = b3 = b4 = b5 = b6 = 0.0
    crudo = []
    for i in range(n_samples):
        white = rng.uniform(-1.0, 1.0)
        b0 = 0.99886 * b0 + white * 0.0555179
        b1 = 0.99332 * b1 + white * 0.0750759
        b2 = 0.96900 * b2 + white * 0.1538520
        b3 = 0.86650 * b3 + white * 0.3104856
        b4 = 0.55000 * b4 + white * 0.5329522
        b5 = -0.7616 * b5 - white * 0.0168980
        pink = b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362
        b6 = white * 0.115926

        p = i / n_samples
        if p < 0.12:
            env = 0.05
        elif p < 0.62:
            env = math.sin(((p - 0.12) / 0.50) * (math.pi / 2.0)) ** 1.4
        else:
            env = math.cos(((p - 0.62) / 0.38) * (math.pi / 2.0)) ** 1.8

        muestra = int(max(-32767, min(32767, pink * env * 340 * intensidad)))
        crudo.append(muestra)

    ruta_tmp = ruta_wav.with_name(ruta_wav.stem + "_raw.wav")
    with wave.open(str(ruta_tmp), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(crudo)}h", *crudo))

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(ruta_tmp),
            "-af", "highpass=f=320,lowpass=f=2400,equalizer=f=950:width_type=o:width=1.5:g=3.5",
            str(ruta_wav),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if ruta_tmp.exists():
        ruta_tmp.unlink()


def _analizar_clausulas_expresivas(texto: str) -> list[dict]:
    oraciones = re.split(r"(?<=[.!?…])\s+", texto.strip())
    bloques = []
    for idx, orac in enumerate(oraciones):
        orac = orac.strip()
        if not orac:
            continue

        if "?" in orac or orac.startswith("¿"):
            rate, pitch, pausa_ms, resp_int = "+5%", "+3Hz", 310, 1.15
        elif any(w in orac.lower() for w in ("fallo", "cuidado", "ojo", "error", "atascado", "lento", "borra")):
            rate, pitch, pausa_ms, resp_int = "-1%", "-1Hz", 290, 1.05
        elif "!" in orac:
            rate, pitch, pausa_ms, resp_int = "+6%", "+2Hz", 280, 1.10
        elif idx == len(oraciones) - 1:
            rate, pitch, pausa_ms, resp_int = "+2%", "+1Hz", 340, 0.90
        else:
            rate, pitch, pausa_ms, resp_int = "+3%", "+1Hz", 250, 0.85

        bloques.append({
            "texto": orac,
            "rate": rate,
            "pitch": pitch,
            "pausa_ms": pausa_ms,
            "resp_int": resp_int,
        })
    return bloques


def _es_voz_masculina(voz_pref: str) -> bool:
    return voz_pref.strip().lower() in ("masculina", "puck", "fenrir", "alvaro", "orus")


def _sintetizar_gemini_tts_actoral(texto_limpio: str, ruta_mp3: Path, voz_pref: str = "Aoede") -> bool:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return False

    voz_gemini = "Puck" if _es_voz_masculina(voz_pref) else "Aoede"
    guion_dirigido = preparar_guion_con_expresion(texto_limpio)

    prompt_actoral = (
        "Eres una persona real de España (acento castellano natural) grabando con un micrófono "
        "cercano en tu estudio un vídeo corto muy cercano y ameno para redes sociales. "
        "INSTRUCCIONES DE INTERPRETACIÓN:\n"
        "- Prohibido sonar como un locutor de telediario, contestador o voz robótica.\n"
        "- Habla con calidez, naturalidad, cercanía y ritmo conversacional vivo.\n"
        "- Haz respiraciones suaves y audibles de forma natural antes de ideas importantes, "
        "micro-pausas en los puntos suspensivos y cambios reales de expresión según las "
        "indicaciones entre corchetes.\n"
        "- NUNCA leas en voz alta los textos entre corchetes [ ... ]; úsalos solo como guía.\n\n"
        "GUION A INTERPRETAR:\n" + guion_dirigido
    )

    modelos = ["models/gemini-2.5-flash-preview-tts", "models/gemini-2.5-pro-preview-tts"]
    for modelo in modelos:
        url = f"https://generativelanguage.googleapis.com/v1beta/{modelo}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt_actoral}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz_gemini}}
                },
            },
        }
        try:
            resp = requests.post(url, json=payload, timeout=90)
        except Exception:
            continue

        if not resp.ok:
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
            sr = int(m_rate.group(1)) if m_rate else 24000
            with wave.open(str(ruta_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(audio_bytes)

        subprocess.run(
            ["ffmpeg", "-y", "-i", str(ruta_wav), "-codec:a", "libmp3lame", "-q:a", "2", str(ruta_mp3)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if ruta_wav.exists():
            ruta_wav.unlink()
        print(f"   ✨ Voz actoral ultra-natural lista con {modelo} (voz: {voz_gemini})")
        return True

    return False


async def _sintetizar_edge_con_respiracion(texto_limpio: str, ruta_mp3: Path, voz_pref: str = "Aoede") -> list[dict]:
    if edge_tts is None:
        raise RuntimeError("edge-tts no está instalado.")

    preferidas = (
        ["es-ES-AlvaroNeural", "es-ES-TristanMultilingualNeural", "es-ES-XimenaNeural"]
        if _es_voz_masculina(voz_pref)
        else ["es-ES-XimenaNeural", "es-ES-ArabellaMultilingualNeural", "es-ES-ElviraNeural"]
    )

    voz_elegida = preferidas[0]
    try:
        voces = await edge_tts.list_voices()
        disponibles = {v.get("ShortName") for v in voces}
        for cand in preferidas:
            if cand in disponibles:
                voz_elegida = cand
                break
    except Exception:
        pass

    bloques = _analizar_clausulas_expresivas(texto_limpio)
    if not bloques:
        bloques = [{"texto": texto_limpio, "rate": "+3%", "pitch": "+1Hz", "pausa_ms": 260, "resp_int": 1.0}]

    tiempos_totales: list[dict] = []
    cursor_tiempo = 0.0

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        lista_concat = tmp / "concat.txt"
        lineas_concat = []

        resp_ini = tmp / "resp_ini.wav"
        _generar_respiracion_humana_wav(resp_ini, duracion_ms=240, intensidad=1.05)
        lineas_concat.append(f"file '{resp_ini.as_posix()}'")
        cursor_tiempo += _duracion_audio(resp_ini)

        for idx, bl in enumerate(bloques):
            f_wav = tmp / f"frase_{idx:03d}.wav"
            f_mp3 = tmp / f"frase_{idx:03d}.mp3"

            com = edge_tts.Communicate(
                bl["texto"],
                voz_elegida,
                rate=bl["rate"],
                pitch=bl["pitch"],
            )
            boundaries = []
            with open(f_mp3, "wb") as f_out:
                async for chunk in com.stream():
                    if chunk["type"] == "audio":
                        f_out.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        ini = (chunk["offset"] / 10_000_000.0) + cursor_tiempo
                        dur = chunk["duration"] / 10_000_000.0
                        boundaries.append({
                            "palabra": chunk["text"],
                            "inicio": round(ini, 3),
                            "fin": round(ini + dur, 3),
                        })

            subprocess.run(
                ["ffmpeg", "-y", "-i", str(f_mp3), "-ar", "24000", "-ac", "1", str(f_wav)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            dur_frase = _duracion_audio(f_wav)
            if boundaries:
                tiempos_totales.extend(boundaries)
            else:
                tiempos_totales.extend(
                    _calcular_tiempos_silabicos(bl["texto"], dur_frase, offset=cursor_tiempo)
                )

            lineas_concat.append(f"file '{f_wav.as_posix()}'")
            cursor_tiempo += dur_frase

            if idx < len(bloques) - 1:
                r_wav = tmp / f"resp_{idx:03d}.wav"
                _generar_respiracion_humana_wav(
                    r_wav,
                    duracion_ms=bl["pausa_ms"],
                    intensidad=bl["resp_int"],
                )
                lineas_concat.append(f"file '{r_wav.as_posix()}'")
                cursor_tiempo += _duracion_audio(r_wav)

        lista_concat.write_text("\n".join(lineas_concat), encoding="utf-8")
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                "-i", str(lista_concat), "-c:a", "libmp3lame", "-q:a", "2", str(ruta_mp3),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    print(f"   🎙️ Voz cercana con respiraciones generada en Edge-TTS ({voz_elegida})")
    return tiempos_totales


def _sintetizar_kokoro_offline(texto_limpio: str, ruta_mp3: Path, voz_pref: str = "Aoede") -> bool:
    try:
        from kokoro import KPipeline
        import numpy as np
    except ImportError:
        return False

    voz_k = "em_alex" if _es_voz_masculina(voz_pref) else "ef_dora"
    pipeline = KPipeline(lang_code="e")
    chunks = []
    for _, _, audio in pipeline(texto_limpio, voice=voz_k, speed=1.03):
        if audio is not None:
            chunks.append(audio)
    if not chunks:
        return False

    completo = np.concatenate(chunks)
    pcm16 = np.clip(completo * 32767.0, -32768, 32767).astype(np.int16)
    ruta_wav = ruta_mp3.with_suffix(".wav")
    with wave.open(str(ruta_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(pcm16.tobytes())

    subprocess.run(
        ["ffmpeg", "-y", "-i", str(ruta_wav), "-codec:a", "libmp3lame", "-q:a", "2", str(ruta_mp3)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if ruta_wav.exists():
        ruta_wav.unlink()
    print(f"   🔊 Voz 100% offline generada con Kokoro-82M ({voz_k})")
    return True


def _calcular_tiempos_silabicos(texto: str, duracion: float, offset: float = 0.0) -> list[dict]:
    palabras = texto.split()
    if not palabras:
        return []
    pesos = []
    for p in palabras:
        sil = len(re.findall(r"[aeiouáéíóúü]+", p.lower()))
        w = max(1.5, float(sil))
        if p.endswith(("...", ".", "!", "?")):
            w += 3.0
        elif p.endswith((",", ";", ":")):
            w += 1.5
        pesos.append(w)
    tot = max(1.0, sum(pesos))
    res = []
    cur = offset
    for p, w in zip(palabras, pesos):
        seg = (w / tot) * duracion
        res.append({"palabra": p, "inicio": round(cur, 3), "fin": round(cur + seg, 3)})
        cur += seg
    return res


def _masterizar_voz_estudio(ruta_voz_cruda: Path, ruta_final_mp3: Path):
    dur = _duracion_audio(ruta_voz_cruda)
    ruta_pad = ruta_voz_cruda.with_name("pad_ambiental.wav")

    sr = 24000
    n_samples = int((dur + 0.6) * sr)
    freqs = [110.0, 164.81, 196.0, 246.94, 329.63]
    rng = random.Random(42)
    with wave.open(str(ruta_pad), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        buf = bytearray()
        for i in range(n_samples):
            t = i / sr
            env = 0.5 + 0.5 * math.sin(2 * math.pi * 0.16 * t)
            acorde = sum(math.sin(2 * math.pi * f * t) for f in freqs) / len(freqs)
            room_tone = rng.uniform(-1.0, 1.0) * 18.0
            muestra = int(max(-32767, min(32767, acorde * env * 1450 + room_tone)))
            buf.extend(struct.pack("<h", muestra))
        wf.writeframes(bytes(buf))

    fade_out_ini = max(0.5, dur - 1.5)
    filtro = (
        "[0:a]highpass=f=78,"
        "equalizer=f=165:width_type=o:width=1.1:g=2.5,"
        "equalizer=f=3200:width_type=o:width=1.4:g=2.0,"
        "equalizer=f=6800:width_type=o:width=0.9:g=-2.2,"
        "acompressor=threshold=-19dB:ratio=2.6:attack=18:release=210[voz];"
        f"[1:a]lowpass=f=480,volume=0.055,afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_ini:.2f}:d=1.5[pad];"
        "[voz][pad]amix=inputs=2:duration=first:dropout_transition=2,loudnorm=I=-14:TP=-1.5:LRA=10[out]"
    )

    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(ruta_voz_cruda),
            "-i", str(ruta_pad),
            "-filter_complex", filtro,
            "-map", "[out]",
            "-c:a", "libmp3lame", "-q:a", "2",
            str(ruta_final_mp3),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if ruta_pad.exists():
        ruta_pad.unlink()


async def generar_audio_y_tiempos(
    texto: str, ruta_mp3: Path, ruta_tiempos: Path, voz_pref: str = "Aoede"
) -> tuple[float, list[dict]]:
    texto_limpio = normalizar_guion_espanol(texto)
    motor = os.environ.get("TECNOCORE_TTS_ENGINE", "auto").strip().lower()
    ruta_cruda = ruta_mp3.with_name("voz_cruda.mp3")
    tiempos = []

    if ruta_cruda.exists():
        ruta_cruda.unlink()

    if motor in ("auto", "gemini"):
        try:
            _sintetizar_gemini_tts_actoral(texto_limpio, ruta_cruda, voz_pref)
        except Exception as e:
            print(f"   ⚠️ Aviso Gemini TTS ({e}), usando Edge-TTS con respiraciones...")

    if (not ruta_cruda.exists() or ruta_cruda.stat().st_size < 1500) and motor in ("auto", "edge"):
        try:
            tiempos = await _sintetizar_edge_con_respiracion(texto_limpio, ruta_cruda, voz_pref)
        except Exception as e:
            print(f"   ⚠️ Aviso Edge-TTS ({e}), probando motor offline Kokoro...")

    if not ruta_cruda.exists() or ruta_cruda.stat().st_size < 1500:
        if not _sintetizar_kokoro_offline(texto_limpio, ruta_cruda, voz_pref):
            raise RuntimeError("No se pudo generar voz con ninguno de los motores gratuitos.")

    duracion = _duracion_audio(ruta_cruda)
    if not tiempos:
        tiempos = _calcular_tiempos_silabicos(texto_limpio, duracion)

    _masterizar_voz_estudio(ruta_cruda, ruta_mp3)
    if ruta_cruda.exists():
        ruta_cruda.unlink()

    duracion_final = _duracion_audio(ruta_mp3)
    ruta_tiempos.write_text(json.dumps(tiempos, ensure_ascii=False, indent=2), encoding="utf-8")
    return duracion_final, tiempos


# ==============================================================================
# ADAPTADOR DE ESCENAS GENERATIVAS Y VENTANAS DE TIEMPO
# ==============================================================================

def _sanitizar_fragmento_escena(html_raw: str) -> str:
    """Elimina cualquier etiqueta <script> manteniendo intactos HTML, <style> y <svg>."""
    limpio = re.sub(r"<script[\s\S]*?>[\s\S]*?</script>", "", str(html_raw or ""), flags=re.IGNORECASE)
    return limpio.strip()


def _envolver_documento_iframe(html_escena: str) -> str:
    limpio = _sanitizar_fragmento_escena(html_escena)
    return (
        "<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'>"
        "<style>"
        "*,*::before,*::after{box-sizing:border-box;}"
        "html,body{margin:0;padding:0;width:1080px;height:1920px;overflow:hidden;"
        "background:transparent;color:#f8fafc;"
        "font-family:'Poppins','Segoe UI','Noto Color Emoji','DejaVu Sans',sans-serif;"
        "-webkit-font-smoothing:antialiased;}"
        "</style></head><body>" + limpio + "</body></html>"
    )


def normalizar_escenas_generativas(plan: dict) -> list[dict]:
    """
    Extrae las escenas generativas con 'html_escena' creadas por la IA.
    Si el JSON no trae 'html_escena', convierte el plan o usa el respaldo generativo.
    """
    dinamicas = plan.get("escenas_dinamicas")
    if isinstance(dinamicas, list) and len(dinamicas) > 0:
        escenas_listas = []
        for idx, sc in enumerate(dinamicas):
            raw_html = str(sc.get("html_escena") or "").strip()
            try:
                peso = float(sc.get("duracion_relativa", 1.0))
            except (TypeError, ValueError):
                peso = 1.0
            peso = max(0.4, min(3.0, peso))

            if raw_html:
                escenas_listas.append({
                    "titulo": str(sc.get("titulo") or f"Escena {idx + 1}"),
                    "duracion_relativa": peso,
                    "html_escena": raw_html,
                })
            else:
                tit = html.escape(str(sc.get("titulo") or plan.get("tema_elegido") or f"Acto {idx + 1}"))
                sub = html.escape(str(sc.get("concepto_visual") or sc.get("texto_pantalla") or ""))
                escenas_listas.append({
                    "titulo": tit,
                    "duracion_relativa": peso,
                    "html_escena": f"""
                    <div style="width:1080px;height:1920px;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:240px 90px 440px;background:radial-gradient(circle at 50% 40%,#0e2954,#040916)">
                      <div style="font-size:66px;font-weight:900;text-align:center;color:#fff;margin-bottom:28px">{tit}</div>
                      <div style="background:rgba(15,31,61,0.9);border:2px solid #38bdf8;border-radius:26px;padding:36px 42px;font-size:36px;color:#cbd5e1;text-align:center">{sub}</div>
                    </div>""",
                })
        if escenas_listas:
            return escenas_listas

    respaldo = _plan_respaldo_generativo(str(plan.get("tema_elegido") or "Trucos de informática"))
    return respaldo["escenas_dinamicas"]


def calcular_ventanas_escenas(escenas: list[dict], duracion: float) -> list[tuple[float, float]]:
    pesos = [float(s.get("duracion_relativa") or 1.0) for s in escenas]
    total_p = max(0.1, sum(pesos))
    ventanas = []
    cursor = 0.0
    for w in pesos:
        seg = (w / total_p) * duracion
        ventanas.append((cursor, cursor + seg))
        cursor += seg
    if ventanas:
        ventanas[-1] = (ventanas[-1][0], duracion)
    return ventanas


def _logo_data_uri() -> str:
    if RUTA_LOGO.exists():
        b64 = base64.b64encode(RUTA_LOGO.read_bytes()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
        '<circle cx="60" cy="60" r="54" fill="#0b192e" stroke="#38bdf8" stroke-width="5"/>'
        '<path d="M28 42 Q60 32 60 48 Q60 32 92 42 V82 Q60 72 60 86 Q60 72 28 82 Z" '
        'fill="#1d4ed8" stroke="#7dd3fc" stroke-width="3"/>'
        '<text x="60" y="67" text-anchor="middle" fill="#fbbf24" font-family="monospace" '
        'font-weight="bold" font-size="22">&gt;_</text></svg>'
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def _agrupar_subtitulos_karaoke(tiempos: list[dict], max_palabras: int = 4) -> list[dict]:
    """Agrupa las palabras sincronizadas en bloques cortos tipo Reels/TikTok."""
    if not tiempos:
        return []
    grupos = []
    actual = []
    for item in tiempos:
        actual.append(item)
        pal = str(item.get("palabra") or "")
        cierra_frase = pal.endswith((".", "!", "?", "...", ","))
        if len(actual) >= max_palabras or cierra_frase:
            grupos.append({
                "inicio": actual[0]["inicio"],
                "fin": actual[-1]["fin"],
                "palabras": actual,
            })
            actual = []
    if actual:
        grupos.append({
            "inicio": actual[0]["inicio"],
            "fin": actual[-1]["fin"],
            "palabras": actual,
        })
    return grupos


def construir_html_reel(
    plan: dict,
    escenas: list[dict],
    ventanas: list[tuple[float, float]],
    duracion: float,
    tiempos: list[dict],
) -> str:
    logo_uri = _logo_data_uri()
    categoria = str(plan.get("categoria") or "").upper()
    mapa_etiquetas = {
        "BASH": "LINUX & BASH · TECNOCORE",
        "BBDD": "BASES DE DATOS & SQL",
        "BASICA": "INFORMÁTICA FÁCIL · PC",
        "NINOS": "PROGRAMACIÓN PARA NIÑOS",
        "3D": "TECNOLOGÍA EXPLICADA EN 3D",
        "FP": "FP INFORMÁTICA · SMR & ASIR",
    }
    subetiqueta = html.escape(mapa_etiquetas.get(categoria, "TECNOCORE ACADEMIA · 60S"))

    iframes_html = []
    for idx, (sc, (t0, t1)) in enumerate(zip(escenas, ventanas)):
        doc_escena = _envolver_documento_iframe(sc.get("html_escena") or "")
        srcdoc_attr = html.escape(doc_escena, quote=True)
        iframes_html.append(f"""
        <div class="scene-layer" id="scene-layer-{idx}" data-t0="{t0:.4f}" data-t1="{t1:.4f}">
          <iframe class="scene-iframe" id="scene-iframe-{idx}" srcdoc="{srcdoc_attr}" sandbox="allow-same-origin" scrolling="no"></iframe>
        </div>
        """)

    grupos_karaoke = _agrupar_subtitulos_karaoke(tiempos, max_palabras=4)
    karaoke_json = json.dumps(grupos_karaoke, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8"/>
<style>
  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}
  html, body {{
    width: {ANCHO}px;
    height: {ALTO}px;
    overflow: hidden;
    background: #040914;
    color: #f8fafc;
    font-family: 'Poppins', 'Segoe UI', 'Noto Color Emoji', 'DejaVu Sans', sans-serif;
    -webkit-font-smoothing: antialiased;
  }}

  .bg-fallback {{
    position: absolute;
    inset: 0;
    background:
      radial-gradient(circle at 50% 10%, rgba(30, 88, 168, 0.32), transparent 48%),
      linear-gradient(180deg, #050b18 0%, #071022 50%, #040914 100%);
    z-index: 1;
  }}

  .scene-layer {{
    position: absolute;
    inset: 0;
    width: {ANCHO}px;
    height: {ALTO}px;
    z-index: 5;
    opacity: 0;
    pointer-events: none;
    will-change: opacity, transform;
  }}
  .scene-iframe {{
    width: {ANCHO}px;
    height: {ALTO}px;
    border: 0;
    display: block;
    background: transparent;
  }}

  /* Marca de agua permanente de TecnoCore en el fondo central de todas las escenas */
  .bg-watermark-wrap {{
    position: absolute;
    top: 47%;
    left: 50%;
    width: 560px;
    height: 560px;
    transform: translate(-50%, -50%);
    z-index: 12;
    pointer-events: none;
    display: flex;
    align-items: center;
    justify-content: center;
    mix-blend-mode: screen;
    opacity: 0.11;
  }}
  .bg-watermark-ring {{
    position: absolute;
    inset: 0;
    border-radius: 50%;
    border: 3px solid rgba(56, 189, 248, 0.55);
    box-shadow: 0 0 60px rgba(56, 189, 248, 0.35), inset 0 0 40px rgba(56, 189, 248, 0.25);
  }}
  .bg-watermark-logo {{
    width: 460px;
    height: 460px;
    border-radius: 50%;
    object-fit: contain;
    filter: drop-shadow(0 0 32px rgba(56, 189, 248, 0.45));
  }}

  /* HUD Superior de Marca TecnoCore */
  .hud-top {{
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    padding: 42px 58px 46px;
    background: linear-gradient(180deg, rgba(4, 9, 20, 0.92) 0%, rgba(4, 9, 20, 0.65) 68%, transparent 100%);
    z-index: 20;
    pointer-events: none;
  }}
  .brand-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .brand-left {{
    display: flex;
    align-items: center;
    gap: 18px;
  }}
  .brand-logo {{
    width: 74px;
    height: 74px;
    border-radius: 18px;
    box-shadow: 0 0 22px rgba(56, 189, 248, 0.4);
  }}
  .brand-name {{
    font-size: 33px;
    font-weight: 900;
    letter-spacing: -0.4px;
    color: #ffffff;
    text-shadow: 0 2px 10px rgba(0, 0, 0, 0.7);
  }}
  .brand-handle {{
    font-size: 22px;
    font-weight: 600;
    color: #93c5fd;
  }}
  .subtag-pill {{
    font-family: 'DejaVu Sans Mono', monospace;
    font-size: 18px;
    font-weight: 800;
    letter-spacing: 1.4px;
    color: #fbbf24;
    background: rgba(15, 23, 42, 0.82);
    border: 1.5px solid rgba(251, 191, 36, 0.45);
    padding: 8px 16px;
    border-radius: 999px;
  }}
  .progress-track {{
    width: 100%;
    height: 8px;
    background: rgba(30, 48, 82, 0.85);
    border-radius: 999px;
    margin-top: 18px;
    overflow: hidden;
  }}
  .progress-fill {{
    height: 100%;
    width: 0%;
    border-radius: 999px;
    background: linear-gradient(90deg, #38bdf8 0%, #60a5fa 60%, #fbbf24 100%);
    box-shadow: 0 0 14px rgba(56, 189, 248, 0.75);
  }}

  /* Subtítulos Karaoke en Zona Segura Inferior */
  .karaoke-wrap {{
    position: absolute;
    left: 64px;
    right: 110px;
    bottom: 165px;
    z-index: 25;
    display: flex;
    justify-content: center;
    pointer-events: none;
  }}
  .karaoke-box {{
    background: rgba(5, 11, 24, 0.86);
    border: 2px solid rgba(56, 189, 248, 0.38);
    border-radius: 24px;
    padding: 18px 30px;
    box-shadow: 0 14px 36px rgba(0, 0, 0, 0.7);
    text-align: center;
    line-height: 1.25;
    max-width: 900px;
  }}
  .kw-word {{
    display: inline-block;
    font-size: 44px;
    font-weight: 900;
    color: #f8fafc;
    margin: 0 7px;
    text-shadow: 0 3px 10px rgba(0, 0, 0, 0.85);
    transition: none;
  }}
  .kw-word.active {{
    color: #fbbf24;
    transform: scale(1.10);
    text-shadow: 0 0 22px rgba(251, 191, 36, 0.65), 0 3px 10px rgba(0, 0, 0, 0.9);
  }}
  .kw-word.spoken {{
    color: #7dd3fc;
  }}
</style>
</head>
<body>
  <div class="bg-fallback"></div>

  {"".join(iframes_html)}

  <div class="bg-watermark-wrap" id="bg-watermark">
    <div class="bg-watermark-ring"></div>
    <img class="bg-watermark-logo" src="{logo_uri}" alt="TecnoCore Fondo"/>
  </div>

  <header class="hud-top">
    <div class="brand-row">
      <div class="brand-left">
        <img class="brand-logo" src="{logo_uri}" alt="TecnoCore"/>
        <div>
          <div class="brand-name">TecnoCore Academia</div>
          <div class="brand-handle">@tecnocore_academia</div>
        </div>
      </div>
      <div class="subtag-pill">{subetiqueta}</div>
    </div>
    <div class="progress-track">
      <div class="progress-fill" id="progress-fill"></div>
    </div>
  </header>

  <div class="karaoke-wrap" id="karaoke-wrap" style="display:none">
    <div class="karaoke-box" id="karaoke-box"></div>
  </div>

<script>
  const DURACION = {duracion:.4f};
  const KARAOKE_GRUPOS = {karaoke_json};
  const layers = Array.from(document.querySelectorAll('.scene-layer'));
  const progressFill = document.getElementById('progress-fill');
  const karaokeWrap = document.getElementById('karaoke-wrap');
  const karaokeBox = document.getElementById('karaoke-box');
  const bgWatermark = document.getElementById('bg-watermark');

  function easeOutCubic(x) {{
    return 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);
  }}

  function escHtml(str) {{
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }}

  function sincronizarAnimacionesIframe(iframe, tiempoLocalSeg) {{
    try {{
      const doc = iframe.contentDocument;
      if (!doc || typeof doc.getAnimations !== 'function') return;
      const anims = doc.getAnimations({{ subtree: true }});
      const ms = Math.max(0, tiempoLocalSeg * 1000.0);
      for (const anim of anims) {{
        if (anim.playState !== 'paused') {{
          anim.pause();
        }}
        anim.currentTime = ms;
      }}
    }} catch (e) {{}}
  }}

  function actualizarKaraoke(t) {{
    if (!KARAOKE_GRUPOS.length) {{
      karaokeWrap.style.display = 'none';
      return;
    }}
    let grupo = null;
    for (let i = 0; i < KARAOKE_GRUPOS.length; i++) {{
      const g = KARAOKE_GRUPOS[i];
      const finExt = (i + 1 < KARAOKE_GRUPOS.length) ? KARAOKE_GRUPOS[i + 1].inicio : (g.fin + 0.45);
      if (t >= g.inicio - 0.05 && t < finExt) {{
        grupo = g;
        break;
      }}
    }}
    if (!grupo) {{
      karaokeWrap.style.display = 'none';
      return;
    }}
    karaokeWrap.style.display = 'flex';
    karaokeBox.innerHTML = grupo.palabras.map(w => {{
      let cls = 'kw-word';
      if (t >= w.inicio - 0.03 && t <= w.fin + 0.06) cls += ' active';
      else if (t > w.fin + 0.06) cls += ' spoken';
      return `<span class="${{cls}}">${{escHtml(w.palabra)}}</span>`;
    }}).join('');
  }}

  window.renderAtTime = function(t) {{
    const pct = Math.min(100, Math.max(0, (t / Math.max(0.1, DURACION)) * 100));
    progressFill.style.width = pct.toFixed(3) + '%';

    if (bgWatermark) {{
      const pulso = 1 + 0.035 * Math.sin(t * 2.1);
      bgWatermark.style.transform = `translate(-50%, -50%) scale(${{pulso.toFixed(4)}})`;
    }}

    layers.forEach((layer, idx) => {{
      const t0 = parseFloat(layer.dataset.t0);
      const t1 = parseFloat(layer.dataset.t1);
      const isLast = idx === layers.length - 1;
      const iframe = layer.querySelector('iframe');

      if (t >= t0 - 0.15 && (t < t1 + 0.15 || (isLast && t <= t1 + 0.6))) {{
        const fadeIn = idx === 0 ? 1 : easeOutCubic(Math.min(1, (t - t0) / 0.28));
        const fadeOut = isLast ? 1 : Math.min(1, Math.max(0, (t1 - t) / 0.22));
        const op = Math.max(0, Math.min(1, fadeIn * fadeOut));
        layer.style.opacity = op.toFixed(4);
        layer.style.transform = `scale(${{(1.02 - 0.02 * fadeIn).toFixed(4)}})`;
        if (iframe) {{
          sincronizarAnimacionesIframe(iframe, Math.max(0, t - t0));
        }}
      }} else {{
        layer.style.opacity = '0';
      }}
    }});

    actualizarKaraoke(t);
  }};

  window.renderAtTime(0);
</script>
</body>
</html>"""


# ==============================================================================
# RENDERIZADO DETERMINISTA CON PLAYWRIGHT + FFMPEG
# ==============================================================================

def renderizar_video_playwright(
    plan: dict, ruta_mp3: Path, duracion: float, tiempos: list[dict], ruta_mp4: Path
):
    if sync_playwright is None:
        raise RuntimeError(
            "Playwright no está instalado. Ejecuta: pip install playwright && playwright install chromium"
        )

    escenas = normalizar_escenas_generativas(plan)
    ventanas = calcular_ventanas_escenas(escenas, duracion)
    contenido_html = construir_html_reel(plan, escenas, ventanas, duracion, tiempos)

    ruta_html = DIR_SALIDA / "escena_render.html"
    ruta_html.write_text(contenido_html, encoding="utf-8")

    total_frames = max(int(math.ceil(duracion * FPS)), FPS * 5)
    print(f"🎬 Renderizando {total_frames} fotogramas en Chromium ({len(escenas)} escenas generativas · {duracion:.1f}s @ {FPS} FPS)...")

    cmd_ffmpeg = [
        "ffmpeg", "-y",
        "-f", "image2pipe",
        "-vcodec", "mjpeg",
        "-r", str(FPS),
        "-i", "-",
        "-i", str(ruta_mp3),
        "-c:v", "libx264",
        "-preset", "slow",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        str(ruta_mp4),
    ]

    proc = subprocess.Popen(cmd_ffmpeg, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage", "--font-render-hinting=none"],
            )
            context = browser.new_context(
                viewport={"width": ANCHO, "height": ALTO},
                device_scale_factor=1,
            )
            page = context.new_page()
            page.goto(ruta_html.as_uri(), wait_until="load")
            page.evaluate("""async () => {
                if (document.fonts) await document.fonts.ready;
                const frames = Array.from(document.querySelectorAll('iframe'));
                await Promise.all(frames.map(f => new Promise(res => {
                    if (f.contentDocument && f.contentDocument.readyState === 'complete') return res();
                    f.addEventListener('load', () => res(), { once: true });
                    setTimeout(res, 1500);
                })));
            }""")

            cdp = context.new_cdp_session(page)
            for idx in range(total_frames):
                t = idx / FPS
                page.evaluate(f"window.renderAtTime({t:.4f})")
                shot = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 95})
                proc.stdin.write(base64.b64decode(shot["data"]))

            browser.close()

        proc.stdin.close()
        stderr_out = proc.stderr.read().decode(errors="ignore")
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg falló al codificar ({ret}): {stderr_out[-400:]}")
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
        "snippet": {"title": titulo, "description": descripcion, "categoryId": "27"},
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
            print("   🔄 Token de TikTok renovado automáticamente.")
        else:
            print(f"   ⚠️ Aviso al renovar token de TikTok ({ref_resp.status_code}): {ref_resp.text[:300]}")

    if not access_token:
        print("   ⏭️ TikTok omitido: falta TIKTOK_ACCESS_TOKEN / credenciales.")
        return

    tt_info = plan.get("tiktok") or {}
    caption = str(tt_info.get("descripcion") or plan.get("tema_elegido") or "")[:2200]
    video_bytes = ruta_mp4.read_bytes()
    tamano = len(video_bytes)

    # TikTok Content Posting API v2: un único chunk soporta hasta 64 MB; si supera 64 MB se divide en chunks de 10 MB.
    max_single_chunk = 64 * 1024 * 1024
    if tamano <= max_single_chunk:
        chunk_size = tamano
        total_chunks = 1
    else:
        chunk_size = 10 * 1024 * 1024
        total_chunks = max(1, tamano // chunk_size)

    if modo == "direct":
        endpoint = "https://open.tiktokapis.com/v2/post/publish/video/init/"
        payload = {
            "post_info": {
                "title": caption,
                "privacy_level": "SELF_ONLY",
                "disable_duet": False,
                "disable_comment": False,
                "disable_stitch": False,
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": tamano,
                "chunk_size": chunk_size,
                "total_chunk_count": total_chunks,
            },
        }
    else:
        endpoint = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
        payload = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": tamano,
                "chunk_size": chunk_size,
                "total_chunk_count": total_chunks,
            }
        }

    init_resp = requests.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        json=payload,
        timeout=30,
    )

    try:
        resp_json = init_resp.json()
    except Exception:
        resp_json = {}

    err_obj = resp_json.get("error") or {}
    err_code = str(err_obj.get("code") or "")
    if not init_resp.ok or (err_code and err_code != "ok"):
        detalle = init_resp.text[:450]
        pista = ""
        if err_code == "scope_not_authorized":
            pista = " -> El token no tiene el permiso 'video.upload' (reautoriza el OAuth con scope video.upload)."
        elif err_code == "spam_risk_too_many_pending_share":
            pista = " -> Tienes borradores pendientes sin abrir en la app de TikTok; ábrelos/límpialos en el móvil."
        elif "unaudited_client" in err_code:
            pista = " -> App en modo Sandbox: añade tu cuenta en Target Users del portal de TikTok Developers."
        elif "access_token" in err_code or init_resp.status_code == 401:
            pista = " -> Token caducado o inválido: actualiza TIKTOK_ACCESS_TOKEN y TIKTOK_REFRESH_TOKEN."
        raise RuntimeError(f"TikTok init ({init_resp.status_code} · {err_code}): {detalle}{pista}")

    data = resp_json.get("data") or {}
    upload_url = data.get("upload_url")
    if not upload_url:
        raise RuntimeError(f"TikTok no devolvió upload_url: {init_resp.text[:300]}")

    for idx in range(total_chunks):
        start = idx * chunk_size
        end = tamano if idx == total_chunks - 1 else (idx + 1) * chunk_size
        parte = video_bytes[start:end]
        put_resp = requests.put(
            upload_url,
            headers={
                "Content-Range": f"bytes {start}-{end - 1}/{tamano}",
                "Content-Type": "video/mp4",
            },
            data=parte,
            timeout=180,
        )
        if not put_resp.ok:
            raise RuntimeError(f"TikTok subida chunk {idx + 1}/{total_chunks} ({put_resp.status_code}): {put_resp.text[:300]}")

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
                data={"media_type": "REELS", "video_url": url_publica_mp4, "caption": caption, "access_token": token},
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
                data={"upload_phase": "start", "access_token": token},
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
    if os.environ.get("AUTOPILOT_NO_PUBLISH") == "1":
        print("⏸️ Modo preview (AUTOPILOT_NO_PUBLISH=1): vídeo guardado sin publicar en redes.")
        return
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
# ENTRADA PRINCIPAL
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

    return generar_plan_desde_tema("Por qué darle a Apagar en Windows no cierra el PC del todo")


def main():
    plan = cargar_plan_entrada()
    guion = str(plan.get("guion_locucion") or "").strip()
    if not guion:
        plan = generar_plan_desde_tema(str(plan.get("tema_elegido") or "Trucos de informática para el día a día"))
        guion = plan["guion_locucion"]

    voz_pref = str(
        plan.get("voz_ia")
        or plan.get("voz_estilo")
        or os.environ.get("TECNOCORE_VOZ_ESTILO")
        or "Aoede"
    ).strip()

    ruta_mp3 = DIR_SALIDA / "voz_tecnocore.mp3"
    ruta_tiempos = DIR_SALIDA / "tiempos_palabras.json"
    ruta_mp4 = DIR_SALIDA / "reel_tecnocore.mp4"
    ruta_plan_usado = DIR_SALIDA / "copys_y_plan.json"

    ruta_plan_usado.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"🎙️ Generando locución actoral con respiraciones y cambios de expresión ({voz_pref})...")
    duracion, tiempos = asyncio.run(generar_audio_y_tiempos(guion, ruta_mp3, ruta_tiempos, voz_pref))
    print(f"   ✅ Audio masterizado listo: {duracion:.2f}s ({len(tiempos)} palabras sincronizadas)")

    renderizar_video_playwright(plan, ruta_mp3, duracion, tiempos, ruta_mp4)
    print(f"🎉 ¡Vídeo generativo terminado! Guardado en: {ruta_mp4}")

    publicar_en_redes(plan, ruta_mp4)


if __name__ == "__main__":
    main()