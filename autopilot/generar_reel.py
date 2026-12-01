#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TecnoCore Autopilot · Motor de Vídeo Vertical Profesional (1080x1920 · 30 FPS)
Renderizado web determinista con HTML5 + CSS3 + SVG + Playwright (Chromium) + FFmpeg
y Locución Ultra-Natural con Respiraciones, Pausas Orgánicas y Cambios de Expresión.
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
# PLANIFICACIÓN DE CONTENIDO CON IA (SI NO SE PASA JSON EXTERNO)
# ==============================================================================

def generar_plan_desde_tema(tema: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {
            "tema_elegido": tema,
            "subetiqueta": "TRUCOS Y CURIOSIDADES · INFORMÁTICA",
            "voz_estilo": "femenina",
            "guion_locucion": (
                "¿Sabías que cuando le das a apagar... tu ordenador en realidad no se cierra del todo? "
                "Ojo, porque este es el fallo número uno por el que tu equipo va cada día más lento. "
                "Windows guarda parte de la sesión para encender más rápido, sí... pero arrastrando errores acumulados. "
                "Así que si notas el ordenador atascado, dale siempre a reiniciar. "
                "Eso sí vacía la memoria y soluciona el 80 % de los problemas al instante. "
                "Ahora apúntate dos atajos que te salvan la vida: "
                "Control, Shift y T para resucitar esa pestaña que cerraste sin querer, "
                "y Windows más V para abrir tu historial secreto de copiado. "
                "Si quieres dominar tu ordenador sin palabras raras, síguenos en TecnoCore Academia."
            ),
            "secciones": [
                {
                    "estilo": "hero_card",
                    "titular": "¿Sabías que darle a **APAGAR** no cierra tu PC del todo?",
                    "icono": "⏻",
                    "texto_card": "Windows guarda parte de la sesión oculta...",
                },
                {
                    "estilo": "comparativa",
                    "titular": "El fallo nº 1 que vuelve lento tu ordenador 🐢",
                    "banner_alerta": "⚠️ El Inicio Rápido arrastra errores acumulados día tras día",
                    "izq": {
                        "titulo": "❌ Apagar",
                        "detalle": "Mantiene procesos en memoria",
                    },
                    "der": {
                        "titulo": "✅ Reiniciar",
                        "detalle": "Vacía la memoria desde cero",
                    },
                    "banner_oro": "⚡ Soluciona el 80 % de los problemas al instante",
                },
                {
                    "estilo": "atajos",
                    "titular": "2 atajos que te salvan la vida ⌨️",
                    "items": [
                        {
                            "teclas": ["Ctrl", "Shift", "T"],
                            "icono_tecla": "🔄",
                            "titulo": "Resucita pestañas",
                            "detalle": "Recupera al instante la pestaña que cerraste por error",
                        },
                        {
                            "teclas": ["Win", "V"],
                            "icono_tecla": "📋",
                            "titulo": "Historial secreto de copiado",
                            "detalle": "Recupera textos o enlaces que copiaste antes",
                        },
                    ],
                },
                {
                    "estilo": "cierre",
                    "titular": "Domina tu PC sin palabras raras 👇",
                    "oferta": "GUÍAS Y TRUCOS · TECNOCORE ACADEMIA",
                    "cta": "📩 Escríbenos al DM",
                    "handle": "@tecnocore_academia",
                    "enlace": "tecnocoreacademia.github.io/web/",
                },
            ],
        }

    prompt = f"""
Eres el creador de contenido de TecnoCore Academia (@tecnocore_academia).
Crea un guion de unos 55-65 segundos (145-165 palabras en español de España, tono muy cercano, conversacional, cálido y expresivo —como si se lo contaras a un amigo con entusiasmo y claridad—) y una estructura visual por secciones para un Reel/Short sobre: "{tema}".

Usa **doble asterisco** en 1 o 2 palabras clave de cada titular para resaltarlas en dorado/cian.
Devuelve SOLO un JSON válido con este formato:
{{
  "tema_elegido": "{tema}",
  "subetiqueta": "TRUCOS Y CURIOSIDADES · INFORMÁTICA",
  "voz_estilo": "femenina",
  "guion_locucion": "Texto hablado natural, expresivo y cercano en español de España.",
  "secciones": [
    {{
      "estilo": "hero_card",
      "titular": "Pregunta gancho con **PALABRA** clave",
      "icono": "⚡",
      "texto_card": "Subtítulo corto impactante..."
    }},
    {{
      "estilo": "comparativa",
      "titular": "Titular del problema 🐢",
      "banner_alerta": "⚠️ Dato clave que provoca el fallo",
      "izq": {{"titulo": "❌ Error común", "detalle": "Qué pasa si lo haces mal"}},
      "der": {{"titulo": "✅ Forma correcta", "detalle": "Qué ocurre al hacerlo bien"}},
      "banner_oro": "⚡ Beneficio directo del cambio"
    }},
    {{
      "estilo": "pasos",
      "titular": "Cómo aplicarlo **paso a paso** 👇",
      "items": [
        {{"num": "1", "titulo": "Primer paso claro", "detalle": "Explicación corta"}},
        {{"num": "2", "titulo": "Segundo paso claro", "detalle": "Explicación corta"}},
        {{"num": "3", "titulo": "Resultado final", "detalle": "Explicación corta"}}
      ]
    }},
    {{
      "estilo": "cierre",
      "titular": "Aprende informática **sin palabras raras**",
      "oferta": "RECURSOS Y GUÍAS · TECNOCORE ACADEMIA",
      "cta": "📩 Escríbenos al DM",
      "handle": "@tecnocore_academia",
      "enlace": "tecnocoreacademia.github.io/web/"
    }}
  ]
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
    """
    Enriquece el guion con marcas de respiración natural, micro-pausas y cambios
    de intención actoral para modelos de voz expresiva (Gemini 2.5 Native TTS).
    """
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
        elif any(w in o.lower() for w in ("fallo", "cuidado", "ojo", "error", "estafa", "peligro", "atascado", "lento")):
            prefijo = "[respiración leve, tono de advertencia cercana] "
        elif any(w in o.lower() for w in ("escondite", "chino antiguo", "vida propia", "secreto", "curioso", "imagina")):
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
    """
    Sintetiza una inhalación vocal realista (aire pasando por tracto vocal filtrado)
    en lugar de silencio digital muerto, eliminando la sensación de cortes robóticos.
    """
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
    """
    Divide el guion en frases y cláusulas con prosodia adaptativa (velocidad, tono
    e intensidad de respiración) para lograr una locución viva y cercana.
    """
    oraciones = re.split(r"(?<=[.!?…])\s+", texto.strip())
    bloques = []
    for idx, orac in enumerate(oraciones):
        orac = orac.strip()
        if not orac:
            continue

        if "?" in orac or orac.startswith("¿"):
            rate, pitch, pausa_ms, resp_int = "+5%", "+3Hz", 310, 1.15
        elif any(w in orac.lower() for w in ("fallo", "cuidado", "ojo", "error", "atascado", "lento")):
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


def _sintetizar_gemini_tts_actoral(texto_limpio: str, ruta_mp3: Path, voz_estilo: str = "femenina") -> bool:
    """
    Capa gratuita de Google AI Studio (gemini-2.5-flash-preview-tts) con dirección
    actoral completa: respiraciones naturales, sonrisa en la voz, cercanía de micro
    y acento español de España auténtico.
    """
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return False

    voz_gemini = "Puck" if voz_estilo.lower() in ("masculina", "puck", "fenrir") else "Aoede"
    guion_dirigido = preparar_guion_con_expresion(texto_limpio)

    prompt_actoral = (
        "Eres una persona real de España (acento castellano natural) grabando con un micrófono "
        "cercano en tu estudio un vídeo corto muy cercano y ameno para redes sociales. "
        "INSTRUCCIONES DE INTERPRETACIÓN:\n"
        "- Prohibido sonar como un locutor de telediario, contestador o voz robótica.\n"
        "- Habla con calidez, naturalidad, cercanía y ritmo conversacional vivo.\n"
        "- Haz respiraciones suaves y audibles de forma natural antes de ideas importantes, "
        "micro-pausas en los puntos suspensivos y cambios reales de expresión según las "
        "indicaciones entre corchetes (curiosidad en preguntas, complicidad con ligera sonrisa "
        "en datos curiosos, énfasis claro en consejos clave).\n"
        "- NUNCA leas en voz alta los textos entre corchetes [ ... ]; úsalos solo como guía "
        "de actuación y respiración.\n\n"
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


async def _sintetizar_edge_con_respiracion(texto_limpio: str, ruta_mp3: Path, voz_estilo: str = "femenina") -> list[dict]:
    """
    Motor 100% gratuito sin API key (Edge-TTS) con prosodia por cláusulas,
    inhalaciones humanas sintetizadas entre frases y tono de sala continuo.
    """
    if edge_tts is None:
        raise RuntimeError("edge-tts no está instalado.")

    preferidas = (
        ["es-ES-AlvaroNeural", "es-ES-TristanMultilingualNeural", "es-ES-XimenaNeural"]
        if voz_estilo.lower() in ("masculina", "puck", "alvaro")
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


def _sintetizar_kokoro_offline(texto_limpio: str, ruta_mp3: Path, voz_estilo: str = "femenina") -> bool:
    """
    Motor 100% open-source offline en CPU (Kokoro-82M) si está instalado.
    """
    try:
        from kokoro import KPipeline
        import numpy as np
    except ImportError:
        return False

    voz_k = "em_alex" if voz_estilo.lower() in ("masculina", "puck") else "ef_dora"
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
    """
    Aplica acabado de micrófono cercano de estudio:
    - Calidez vocal (proximity effect en 165 Hz), claridad en 3.2 kHz y control
      suave de sibilancias en 6.8 kHz.
    - Tono de sala imperceptible (-54 dB) para continuidad orgánica entre frases.
    - Colchón ambiental tecnológico muy sutil (0% copyright) por debajo de la voz.
    """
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
    texto: str, ruta_mp3: Path, ruta_tiempos: Path, voz_estilo: str = "femenina"
) -> tuple[float, list[dict]]:
    texto_limpio = normalizar_guion_espanol(texto)
    motor = os.environ.get("TECNOCORE_TTS_ENGINE", "auto").strip().lower()
    ruta_cruda = ruta_mp3.with_name("voz_cruda.mp3")
    tiempos = []

    if ruta_cruda.exists():
        ruta_cruda.unlink()

    # 1. Prioridad: Gemini 2.5 Native TTS con dirección actoral (si hay GEMINI_API_KEY)
    if motor in ("auto", "gemini"):
        try:
            _sintetizar_gemini_tts_actoral(texto_limpio, ruta_cruda, voz_estilo)
        except Exception as e:
            print(f"   ⚠️ Aviso Gemini TTS ({e}), usando Edge-TTS con respiraciones...")

    # 2. Motor 100% gratuito sin API key: Edge-TTS por cláusulas + respiraciones humanas
    if (not ruta_cruda.exists() or ruta_cruda.stat().st_size < 1500) and motor in ("auto", "edge"):
        try:
            tiempos = await _sintetizar_edge_con_respiracion(texto_limpio, ruta_cruda, voz_estilo)
        except Exception as e:
            print(f"   ⚠️ Aviso Edge-TTS ({e}), probando motor offline Kokoro...")

    # 3. Respaldo 100% offline en CPU: Kokoro-82M
    if not ruta_cruda.exists() or ruta_cruda.stat().st_size < 1500:
        if not _sintetizar_kokoro_offline(texto_limpio, ruta_cruda, voz_estilo):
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
# ADAPTADOR DE PLANES Y SINCRONIZACIÓN CON LA LOCUCIÓN
# ==============================================================================

def normalizar_secciones(plan: dict) -> list[dict]:
    if isinstance(plan.get("secciones"), list) and len(plan["secciones"]) > 0:
        return plan["secciones"]

    dinamicas = plan.get("escenas_dinamicas")
    cta = plan.get("cta") or {}
    if isinstance(dinamicas, list) and len(dinamicas) > 0:
        secs = []
        for idx, sc in enumerate(dinamicas):
            vis = str(sc.get("escena_visual") or "").lower()
            tit = str(sc.get("titulo") or plan.get("tema_elegido") or "Clave")
            txt = str(sc.get("texto_pantalla") or "")
            cmd = str(sc.get("comando_opcional") or "").strip()
            if vis == "cierre_marca":
                secs.append({
                    "estilo": "cierre",
                    "titular": tit,
                    "oferta": str(cta.get("oferta") or txt or "TECNOCORE ACADEMIA"),
                    "cta": "📩 Escríbenos al DM",
                    "handle": "@tecnocore_academia",
                    "enlace": "tecnocoreacademia.github.io/web/",
                })
            elif cmd:
                partes = [p.strip() for p in re.split(r"\s*(?:&&|\|)\s*", cmd) if p.strip()][:3]
                secs.append({
                    "estilo": "atajos",
                    "titular": f"**{tit}**",
                    "items": [
                        {"teclas": [p], "icono_tecla": "⚡", "titulo": sc.get("etiqueta") or "Comando", "detalle": txt}
                        for p in partes
                    ],
                })
            else:
                secs.append({
                    "estilo": "hero_card",
                    "titular": tit,
                    "icono": "⚠️" if vis == "alerta_fallo" else "💡",
                    "texto_card": txt,
                })
        return secs

    return generar_plan_desde_tema(str(plan.get("tema_elegido") or "Trucos de informática"))["secciones"]


def calcular_ventanas_secciones(secciones: list[dict], duracion: float) -> list[tuple[float, float]]:
    pesos = []
    for s in secciones:
        est = str(s.get("estilo") or "")
        n_items = len(s.get("items") or [])
        if est in ("comparativa", "grid_temas"):
            pesos.append(1.35 + n_items * 0.12)
        elif est in ("atajos", "pasos", "extras"):
            pesos.append(1.25 + n_items * 0.15)
        elif est == "cierre":
            pesos.append(1.20)
        else:
            pesos.append(1.0)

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


# ==============================================================================
# PLANTILLA HTML5 + CSS3 + SVG DETERMINISTA (1080x1920)
# ==============================================================================

def _formatear_titular_html(texto: str, color_clase: str = "hl-gold") -> str:
    escapado = html.escape(str(texto or ""))
    return re.sub(r"\*\*([^*]+)\*\*", rf'<span class="{color_clase}">\1</span>', escapado)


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


def construir_html_reel(plan: dict, secciones: list[dict], ventanas: list[tuple[float, float]], duracion: float) -> str:
    subetiqueta = html.escape(str(plan.get("subetiqueta") or "TRUCOS Y CURIOSIDADES · INFORMÁTICA").upper())
    logo_uri = _logo_data_uri()

    bloques_html = []
    for idx, (sec, (t0, t1)) in enumerate(zip(secciones, ventanas)):
        estilo = str(sec.get("estilo") or "hero_card").strip().lower()
        color_hl = "hl-sky" if estilo in ("libro_3d", "grid_temas", "pasos") else "hl-gold"
        tit_html = _formatear_titular_html(sec.get("titular") or "", color_hl)

        if estilo == "comparativa":
            alerta = _formatear_titular_html(sec.get("banner_alerta") or "⚠️ Dato clave", "hl-gold")
            izq = sec.get("izq") or {}
            der = sec.get("der") or {}
            oro = html.escape(str(sec.get("banner_oro") or ""))
            cuerpo = f"""
            <div class="alert-banner anim-step" data-step="0.06">{alerta}</div>
            <div class="comp-grid">
              <div class="comp-card comp-bad anim-step" data-step="0.22">
                <div class="comp-title">{html.escape(str(izq.get("titulo") or "❌ Error"))}</div>
                <div class="comp-desc">{html.escape(str(izq.get("detalle") or ""))}</div>
              </div>
              <div class="comp-card comp-good anim-step" data-step="0.44">
                <div class="comp-title">{html.escape(str(der.get("titulo") or "✅ Solución"))}</div>
                <div class="comp-desc">{html.escape(str(der.get("detalle") or ""))}</div>
              </div>
            </div>
            {f'<div class="gold-banner anim-step" data-step="0.66">{oro}</div>' if oro else ''}
            """

        elif estilo == "atajos":
            items = (sec.get("items") or [])[:3]
            cards = []
            for i, it in enumerate(items):
                step = round(0.10 + i * 0.28, 2)
                teclas = it.get("teclas") or ["Ctrl", "Shift", "T"]
                k_parts = []
                for ki, tk in enumerate(teclas):
                    k_parts.append(f'<span class="keycap">{html.escape(str(tk))}</span>')
                    if ki < len(teclas) - 1:
                        k_parts.append('<span class="key-plus">+</span>')
                ic_t = html.escape(str(it.get("icono_tecla") or ""))
                if ic_t:
                    k_parts.append(f'<span class="key-badge">{ic_t}</span>')
                cards.append(f"""
                <div class="shortcut-card anim-step" data-step="{step}">
                  <div class="keys-row">{"".join(k_parts)}</div>
                  <div class="shortcut-title">{html.escape(str(it.get("titulo") or ""))}</div>
                  <div class="shortcut-desc">{html.escape(str(it.get("detalle") or ""))}</div>
                </div>
                """)
            cuerpo = f'<div class="stack-col">{"".join(cards)}</div>'

        elif estilo == "archivo_curiosidad":
            subt = _formatear_titular_html(sec.get("subtitulo") or "", "hl-gold")
            tag_arch = html.escape(str(sec.get("tag_archivo") or "[ ARCHIVO · DATO CURIOSO ]"))
            icono = html.escape(str(sec.get("icono") or "🦋"))
            texto_arch = _formatear_titular_html(sec.get("texto_card") or "", "hl-sky")
            cuerpo = f"""
            {f'<div class="sub-headline">{subt}</div>' if subt else ''}
            <div class="archive-card anim-step" data-step="0.18">
              <div class="archive-tag">{tag_arch}</div>
              <div class="archive-icon">{icono}</div>
              <div class="archive-text">{texto_arch}</div>
            </div>
            """

        elif estilo == "libro_3d":
            cinta = html.escape(str(sec.get("cinta") or ""))
            badge_sup = html.escape(str(sec.get("badge_sup") or "EDICIÓN 2026 · DESDE CERO"))
            titulo_libro = html.escape(str(sec.get("titulo_libro") or "MANUAL DE SUPERVIVENCIA DIGITAL 2026"))
            sub_libro = html.escape(str(sec.get("subtitulo_libro") or "Informática básica, Internet, ciberseguridad e IA"))
            chips = sec.get("chips") or ["30 páginas ilustradas", "27 capítulos"]
            chips_html = "".join(f'<div class="chip-pill">{html.escape(str(c))}</div>' for c in chips[:2])
            cuerpo = f"""
            <div class="book-stage anim-step" data-step="0.08">
              <div class="book-3d">
                <div class="book-spine"></div>
                <div class="book-badge">{badge_sup}</div>
                <img class="book-logo" src="{logo_uri}" alt="TecnoCore"/>
                <div class="book-brand">TECNOCORE ACADEMIA</div>
                <div class="book-title">{titulo_libro}</div>
                <div class="book-sub">{sub_libro}</div>
                {f'<div class="book-ribbon">{cinta}</div>' if cinta else ''}
              </div>
            </div>
            <div class="chips-row anim-step" data-step="0.45">{chips_html}</div>
            """

        elif estilo == "grid_temas":
            items = (sec.get("items") or [])[:8]
            celdas = []
            for i, it in enumerate(items):
                step = round(0.06 + i * 0.10, 2)
                celdas.append(f"""
                <div class="grid-item anim-step" data-step="{step}">
                  <div class="grid-ico">{html.escape(str(it.get("icono") or "💡"))}</div>
                  <div class="grid-txt">
                    <div class="grid-tit">{html.escape(str(it.get("titulo") or ""))}</div>
                    <div class="grid-det">{html.escape(str(it.get("detalle") or ""))}</div>
                  </div>
                </div>
                """)
            cuerpo = f'<div class="topics-grid">{"".join(celdas)}</div>'

        elif estilo in ("pasos", "extras"):
            items = (sec.get("items") or [])[:4]
            filas = []
            for i, it in enumerate(items):
                step = round(0.10 + i * 0.22, 2)
                badge_izq = (
                    f'<div class="step-num">{html.escape(str(it.get("num")))}</div>'
                    if it.get("num")
                    else f'<div class="step-emoji">{html.escape(str(it.get("icono") or "✨"))}</div>'
                )
                tit_f = _formatear_titular_html(it.get("titulo") or "", "hl-sky")
                det_f = html.escape(str(it.get("detalle") or ""))
                filas.append(f"""
                <div class="step-card anim-step" data-step="{step}">
                  {badge_izq}
                  <div class="step-body">
                    <div class="step-title">{tit_f}</div>
                    {f'<div class="step-det">{det_f}</div>' if det_f else ''}
                  </div>
                </div>
                """)
            cuerpo = f'<div class="stack-col">{"".join(filas)}</div>'

        elif estilo == "precio_card":
            producto = html.escape(str(sec.get("producto") or "Manual de Supervivencia Digital 2026"))
            precio = html.escape(str(sec.get("precio") or "4,99 €"))
            subprecio = html.escape(str(sec.get("subprecio") or "📲 Edición Digital en Amazon Kindle"))
            pie_precio = _formatear_titular_html(sec.get("pie_precio") or "Disponible ya en **Amazon** 🛒", "hl-sky")
            cuerpo = f"""
            <div class="price-box anim-step" data-step="0.10">
              <div class="price-prod">{producto}</div>
              <div class="price-val">{precio}</div>
              <div class="price-sub">{subprecio}</div>
            </div>
            <div class="price-footer anim-step" data-step="0.48">{pie_precio}</div>
            """

        elif estilo == "cierre":
            oferta = html.escape(str(sec.get("oferta") or "TECNOCORE ACADEMIA · 100% PRÁCTICO"))
            cta = html.escape(str(sec.get("cta") or "📩 Escríbenos al DM"))
            handle = html.escape(str(sec.get("handle") or "@tecnocore_academia"))
            enlace = html.escape(str(sec.get("enlace") or "tecnocoreacademia.github.io/web/"))
            cuerpo = f"""
            <div class="close-logo-wrap anim-step" data-step="0.05">
              <div class="close-ring"></div>
              <img class="close-logo" src="{logo_uri}" alt="Logo"/>
            </div>
            <div class="gold-banner close-offer anim-step" data-step="0.20">{oferta}</div>
            <div class="dm-card anim-step" data-step="0.38">
              <div class="dm-top">{cta}</div>
              <div class="dm-handle">{handle}</div>
            </div>
            <div class="close-url anim-step" data-step="0.54">{enlace}</div>
            <svg class="cursor-svg" viewBox="0 0 48 48">
              <path d="M10 6 L10 38 L18 30 L25 43 L30 40 L23 27 L34 27 Z"
                    fill="#ffffff" stroke="#050b16" stroke-width="2.5" stroke-linejoin="round"/>
            </svg>
            """

        else:
            icono = html.escape(str(sec.get("icono") or "⚡"))
            txt_c = html.escape(str(sec.get("texto_card") or ""))
            cuerpo = f"""
            <div class="hero-card anim-step" data-step="0.12">
              <div class="hero-circle">{icono}</div>
              <div class="hero-card-text">{txt_c}</div>
            </div>
            """

        bloques_html.append(f"""
        <section class="scene" id="scene-{idx}" data-t0="{t0:.4f}" data-t1="{t1:.4f}">
          <h1 class="headline">{tit_html}</h1>
          <div class="scene-content">{cuerpo}</div>
        </section>
        """)

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8"/>
<style>
  @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@600;700;800&family=Poppins:wght@600;700;800;900&display=swap');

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
    font-family: 'Poppins', 'Segoe UI', 'Noto Color Emoji', sans-serif;
    -webkit-font-smoothing: antialiased;
  }}

  .bg-layer {{
    position: absolute;
    inset: 0;
    background:
      radial-gradient(circle at 50% 8%, rgba(30, 88, 168, 0.34), transparent 46%),
      radial-gradient(circle at 50% 94%, rgba(24, 72, 142, 0.28), transparent 44%),
      linear-gradient(180deg, #050b18 0%, #071022 50%, #040914 100%);
  }}
  .grid-layer {{
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(to right, rgba(56, 189, 248, 0.045) 1px, transparent 1px),
      linear-gradient(to bottom, rgba(56, 189, 248, 0.045) 1px, transparent 1px);
    background-size: 76px 76px;
  }}
  .circuit-svg {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
  }}

  .header {{
    position: absolute;
    top: 46px;
    left: 60px;
    right: 60px;
    z-index: 20;
  }}
  .brand-row {{
    display: flex;
    align-items: center;
    gap: 20px;
  }}
  .brand-logo {{
    width: 82px;
    height: 82px;
    border-radius: 20px;
    box-shadow: 0 0 24px rgba(56, 189, 248, 0.35);
  }}
  .brand-name {{
    font-size: 36px;
    font-weight: 800;
    letter-spacing: -0.5px;
    line-height: 1.1;
    color: #ffffff;
  }}
  .brand-handle {{
    font-size: 24px;
    font-weight: 600;
    color: #94a3b8;
    margin-top: 4px;
  }}
  .progress-track {{
    width: 100%;
    height: 8px;
    background: rgba(30, 48, 82, 0.85);
    border-radius: 999px;
    margin-top: 22px;
    overflow: hidden;
  }}
  .progress-fill {{
    height: 100%;
    width: 0%;
    border-radius: 999px;
    background: linear-gradient(90deg, #38bdf8 0%, #60a5fa 60%, #fbbf24 100%);
    box-shadow: 0 0 14px rgba(56, 189, 248, 0.7);
  }}
  .subtag {{
    text-align: center;
    margin-top: 18px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 21px;
    font-weight: 700;
    letter-spacing: 2.2px;
    color: #7dd3fc;
  }}

  .scene {{
    position: absolute;
    top: 250px;
    left: 60px;
    right: 60px;
    bottom: 90px;
    display: flex;
    flex-direction: column;
    align-items: center;
    opacity: 0;
    pointer-events: none;
  }}
  .headline {{
    font-size: 62px;
    font-weight: 900;
    line-height: 1.16;
    text-align: center;
    letter-spacing: -1px;
    color: #ffffff;
    text-shadow: 0 6px 26px rgba(0, 0, 0, 0.65);
    margin-bottom: 34px;
    max-width: 940px;
  }}
  .sub-headline {{
    font-size: 38px;
    font-weight: 800;
    text-align: center;
    color: #e2e8f0;
    margin-top: -12px;
    margin-bottom: 30px;
  }}
  .hl-gold {{ color: #fbbf24; }}
  .hl-sky  {{ color: #38bdf8; }}

  .scene-content {{
    width: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 26px;
  }}

  .hero-card {{
    width: 100%;
    background: linear-gradient(180deg, rgba(14, 29, 56, 0.92), rgba(9, 20, 40, 0.96));
    border: 2px solid rgba(56, 189, 248, 0.35);
    border-radius: 32px;
    padding: 64px 44px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 36px;
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55), inset 0 0 36px rgba(56, 189, 248, 0.08);
  }}
  .hero-circle {{
    width: 210px;
    height: 210px;
    border-radius: 50%;
    border: 8px solid #fbbf24;
    background: radial-gradient(circle, rgba(251, 191, 36, 0.22), rgba(10, 20, 38, 0.95));
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 96px;
    color: #fbbf24;
    box-shadow: 0 0 46px rgba(251, 191, 36, 0.38);
  }}
  .hero-card-text {{
    font-size: 40px;
    font-weight: 800;
    text-align: center;
    line-height: 1.28;
    color: #f8fafc;
  }}

  .alert-banner {{
    width: 100%;
    background: linear-gradient(90deg, rgba(66, 48, 12, 0.85), rgba(88, 64, 14, 0.9), rgba(66, 48, 12, 0.85));
    border: 2px solid rgba(251, 191, 36, 0.65);
    border-radius: 22px;
    padding: 26px 32px;
    font-size: 32px;
    font-weight: 700;
    text-align: center;
    line-height: 1.3;
    box-shadow: 0 12px 30px rgba(0, 0, 0, 0.4);
  }}
  .comp-grid {{
    width: 100%;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 28px;
  }}
  .comp-card {{
    border-radius: 26px;
    padding: 40px 28px;
    text-align: center;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 18px;
    box-shadow: 0 16px 40px rgba(0, 0, 0, 0.45);
  }}
  .comp-bad {{
    background: linear-gradient(180deg, rgba(68, 22, 30, 0.92), rgba(45, 14, 20, 0.96));
    border: 2.5px solid #ef4444;
  }}
  .comp-good {{
    background: linear-gradient(180deg, rgba(16, 62, 42, 0.92), rgba(11, 42, 28, 0.96));
    border: 2.5px solid #22c55e;
  }}
  .comp-title {{
    font-size: 40px;
    font-weight: 900;
  }}
  .comp-bad .comp-title {{ color: #f87171; }}
  .comp-good .comp-title {{ color: #4ade80; }}
  .comp-desc {{
    font-size: 28px;
    font-weight: 600;
    color: #e2e8f0;
    line-height: 1.32;
  }}
  .gold-banner {{
    width: 100%;
    background: linear-gradient(90deg, #b45309 0%, #eab308 50%, #b45309 100%);
    border-radius: 22px;
    padding: 28px 32px;
    font-size: 33px;
    font-weight: 900;
    color: #080e1a;
    text-align: center;
    box-shadow: 0 14px 36px rgba(234, 179, 8, 0.32);
  }}

  .stack-col {{
    width: 100%;
    display: flex;
    flex-direction: column;
    gap: 26px;
  }}
  .shortcut-card {{
    width: 100%;
    background: rgba(13, 26, 50, 0.92);
    border: 2px solid rgba(56, 189, 248, 0.35);
    border-radius: 26px;
    padding: 36px 34px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 18px;
    box-shadow: 0 16px 40px rgba(0, 0, 0, 0.45);
  }}
  .keys-row {{
    display: flex;
    align-items: center;
    gap: 16px;
  }}
  .keycap {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 34px;
    font-weight: 800;
    background: linear-gradient(180deg, #1e293b, #0f172a);
    border: 2px solid #64748b;
    border-bottom-width: 6px;
    border-radius: 14px;
    padding: 12px 24px;
    color: #ffffff;
    box-shadow: 0 6px 14px rgba(0, 0, 0, 0.5);
  }}
  .key-plus {{
    font-size: 34px;
    font-weight: 800;
    color: #94a3b8;
  }}
  .key-badge {{
    font-size: 42px;
    margin-left: 8px;
  }}
  .shortcut-title {{
    font-size: 38px;
    font-weight: 900;
    color: #fbbf24;
    text-align: center;
  }}
  .shortcut-desc {{
    font-size: 28px;
    font-weight: 600;
    color: #e2e8f0;
    text-align: center;
    line-height: 1.32;
  }}

  .archive-card {{
    width: 100%;
    background: linear-gradient(180deg, rgba(16, 28, 52, 0.94), rgba(10, 18, 36, 0.98));
    border: 2.5px solid #fbbf24;
    border-radius: 30px;
    padding: 44px 38px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 28px;
    box-shadow: 0 20px 50px rgba(0, 0, 0, 0.5), 0 0 30px rgba(251, 191, 36, 0.14);
  }}
  .archive-tag {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 22px;
    font-weight: 800;
    letter-spacing: 2px;
    color: #fbbf24;
  }}
  .archive-icon {{
    font-size: 132px;
    line-height: 1;
    filter: drop-shadow(0 10px 24px rgba(56, 189, 248, 0.35));
  }}
  .archive-text {{
    font-size: 36px;
    font-weight: 800;
    line-height: 1.34;
    text-align: center;
    color: #f8fafc;
  }}

  .book-stage {{
    perspective: 1400px;
    margin: 10px 0 18px;
  }}
  .book-3d {{
    position: relative;
    width: 520px;
    min-height: 700px;
    background: linear-gradient(155deg, #0d2144 0%, #071329 65%, #040b18 100%);
    border: 2.5px solid rgba(56, 189, 248, 0.55);
    border-radius: 16px 28px 28px 16px;
    padding: 40px 36px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: space-between;
    text-align: center;
    transform: rotateY(-12deg) rotateX(3deg);
    box-shadow:
      -18px 22px 0 #061024,
      -22px 26px 50px rgba(0, 0, 0, 0.75),
      0 0 44px rgba(56, 189, 248, 0.25);
    overflow: hidden;
  }}
  .book-badge {{
    background: #fbbf24;
    color: #080e1a;
    font-size: 18px;
    font-weight: 900;
    padding: 8px 20px;
    border-radius: 999px;
    letter-spacing: 0.8px;
  }}
  .book-logo {{
    width: 145px;
    height: 145px;
    border-radius: 50%;
    box-shadow: 0 0 30px rgba(56, 189, 248, 0.45);
  }}
  .book-brand {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 20px;
    font-weight: 700;
    color: #7dd3fc;
    letter-spacing: 2px;
  }}
  .book-title {{
    font-size: 40px;
    font-weight: 900;
    line-height: 1.15;
    color: #ffffff;
  }}
  .book-sub {{
    font-size: 22px;
    font-weight: 600;
    color: #cbd5e1;
    line-height: 1.35;
  }}
  .book-ribbon {{
    position: absolute;
    top: 52%;
    left: -12%;
    right: -12%;
    background: linear-gradient(90deg, #eab308, #facc15, #eab308);
    color: #080e1a;
    font-size: 38px;
    font-weight: 900;
    padding: 14px 0;
    transform: rotate(-10deg);
    box-shadow: 0 12px 28px rgba(0, 0, 0, 0.65);
  }}
  .chips-row {{
    display: flex;
    gap: 22px;
    flex-wrap: wrap;
    justify-content: center;
  }}
  .chip-pill {{
    background: rgba(15, 30, 58, 0.92);
    border: 2px solid rgba(56, 189, 248, 0.4);
    border-radius: 18px;
    padding: 18px 28px;
    font-size: 27px;
    font-weight: 800;
    color: #e2e8f0;
  }}

  .topics-grid {{
    width: 100%;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 22px;
  }}
  .grid-item {{
    background: rgba(13, 27, 52, 0.92);
    border: 2px solid rgba(56, 189, 248, 0.3);
    border-radius: 22px;
    padding: 24px 20px;
    display: flex;
    align-items: flex-start;
    gap: 16px;
    box-shadow: 0 12px 28px rgba(0, 0, 0, 0.38);
  }}
  .grid-ico {{
    font-size: 42px;
    line-height: 1;
    flex-shrink: 0;
  }}
  .grid-tit {{
    font-size: 26px;
    font-weight: 800;
    color: #38bdf8;
    line-height: 1.2;
    margin-bottom: 6px;
  }}
  .grid-det {{
    font-size: 21px;
    font-weight: 600;
    color: #cbd5e1;
    line-height: 1.28;
  }}

  .step-card {{
    width: 100%;
    background: rgba(13, 27, 52, 0.92);
    border: 2px solid rgba(56, 189, 248, 0.35);
    border-radius: 24px;
    padding: 30px 32px;
    display: flex;
    align-items: center;
    gap: 26px;
    box-shadow: 0 14px 34px rgba(0, 0, 0, 0.42);
  }}
  .step-num {{
    width: 72px;
    height: 72px;
    border-radius: 50%;
    background: #fbbf24;
    color: #080e1a;
    font-size: 36px;
    font-weight: 900;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }}
  .step-emoji {{
    font-size: 54px;
    flex-shrink: 0;
  }}
  .step-title {{
    font-size: 34px;
    font-weight: 800;
    color: #ffffff;
    line-height: 1.25;
  }}
  .step-det {{
    font-size: 26px;
    font-weight: 600;
    color: #cbd5e1;
    margin-top: 6px;
  }}

  .price-box {{
    width: 100%;
    background: linear-gradient(180deg, rgba(16, 30, 56, 0.95), rgba(10, 20, 40, 0.98));
    border: 3px solid #fbbf24;
    border-radius: 32px;
    padding: 52px 36px;
    text-align: center;
    box-shadow: 0 22px 55px rgba(0, 0, 0, 0.55), 0 0 40px rgba(251, 191, 36, 0.22);
  }}
  .price-prod {{
    font-size: 36px;
    font-weight: 800;
    color: #f8fafc;
  }}
  .price-val {{
    font-size: 132px;
    font-weight: 900;
    color: #fbbf24;
    line-height: 1.08;
    margin: 22px 0;
    text-shadow: 0 0 36px rgba(251, 191, 36, 0.45);
  }}
  .price-sub {{
    font-size: 32px;
    font-weight: 700;
    color: #7dd3fc;
  }}
  .price-footer {{
    font-size: 42px;
    font-weight: 900;
    margin-top: 18px;
    text-align: center;
  }}

  .close-logo-wrap {{
    position: relative;
    width: 240px;
    height: 240px;
    display: flex;
    align-items: center;
    justify-content: center;
    margin-bottom: 10px;
  }}
  .close-ring {{
    position: absolute;
    inset: 0;
    border-radius: 50%;
    border: 4px solid rgba(56, 189, 248, 0.65);
    box-shadow: 0 0 40px rgba(56, 189, 248, 0.35);
  }}
  .close-logo {{
    width: 206px;
    height: 206px;
    border-radius: 50%;
  }}
  .dm-card {{
    background: rgba(13, 27, 52, 0.94);
    border: 2.5px solid rgba(56, 189, 248, 0.55);
    border-radius: 26px;
    padding: 32px 56px;
    text-align: center;
    box-shadow: 0 16px 40px rgba(0, 0, 0, 0.45);
  }}
  .dm-top {{
    font-size: 36px;
    font-weight: 800;
    color: #ffffff;
  }}
  .dm-handle {{
    font-size: 38px;
    font-weight: 900;
    color: #38bdf8;
    margin-top: 8px;
  }}
  .close-url {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 27px;
    font-weight: 700;
    color: #94a3b8;
    margin-top: 8px;
  }}
  .cursor-svg {{
    position: absolute;
    width: 58px;
    height: 58px;
    left: 360px;
    bottom: 110px;
    opacity: 0;
    filter: drop-shadow(0 6px 12px rgba(0, 0, 0, 0.7));
  }}
</style>
</head>
<body>
  <div class="bg-layer"></div>
  <div class="grid-layer"></div>

  <svg class="circuit-svg" viewBox="0 0 1080 1920">
    <g stroke="#1e3a66" stroke-width="3" fill="none" opacity="0.65">
      <polyline points="0,390 120,390 165,435 280,435"/>
      <circle cx="280" cy="435" r="5" fill="#38bdf8"/>
      <polyline points="1080,520 960,520 915,565 810,565"/>
      <circle cx="810" cy="565" r="5" fill="#38bdf8"/>
      <polyline points="0,1480 150,1480 195,1435 310,1435"/>
      <circle cx="310" cy="1435" r="5" fill="#fbbf24"/>
      <polyline points="1080,1620 930,1620 885,1575 760,1575"/>
      <circle cx="760" cy="1575" r="5" fill="#38bdf8"/>
    </g>
  </svg>

  <header class="header">
    <div class="brand-row">
      <img class="brand-logo" src="{logo_uri}" alt="TecnoCore"/>
      <div>
        <div class="brand-name">TecnoCore Academia</div>
        <div class="brand-handle">@tecnocore_academia</div>
      </div>
    </div>
    <div class="progress-track">
      <div class="progress-fill" id="progress-fill"></div>
    </div>
    <div class="subtag">[ {subetiqueta} ]</div>
  </header>

  {"".join(bloques_html)}

<script>
  const DURACION = {duracion:.4f};
  const scenes = Array.from(document.querySelectorAll('.scene'));
  const progressFill = document.getElementById('progress-fill');

  function easeOutCubic(x) {{
    return 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);
  }}

  window.renderAtTime = function(t) {{
    const pct = Math.min(100, Math.max(0, (t / Math.max(0.1, DURACION)) * 100));
    progressFill.style.width = pct.toFixed(3) + '%';

    scenes.forEach((sc, idx) => {{
      const t0 = parseFloat(sc.dataset.t0);
      const t1 = parseFloat(sc.dataset.t1);
      const isLast = idx === scenes.length - 1;

      if (t >= t0 && (t < t1 || (isLast && t <= t1 + 0.5))) {{
        const durSc = Math.max(0.2, t1 - t0);
        const p = Math.min(1, Math.max(0, (t - t0) / durSc));

        const fadeIn = easeOutCubic(Math.min(1, (t - t0) / 0.32));
        const fadeOut = isLast ? 1 : Math.min(1, Math.max(0, (t1 - t) / 0.25));
        sc.style.opacity = (fadeIn * fadeOut).toFixed(4);
        sc.style.transform = `translateY(${{((1 - fadeIn) * 22).toFixed(2)}}px)`;

        const steps = sc.querySelectorAll('.anim-step');
        steps.forEach((el) => {{
          const st = parseFloat(el.dataset.step || '0');
          const localP = easeOutCubic((p - st) / 0.16);
          el.style.opacity = localP.toFixed(4);
          el.style.transform = `translateY(${{((1 - localP) * 26).toFixed(2)}}px) scale(${{(0.95 + 0.05 * localP).toFixed(4)}})`;
        }});

        const ring = sc.querySelector('.close-ring');
        if (ring) {{
          const s = 1 + 0.04 * Math.sin(t * 4.5);
          ring.style.transform = `scale(${{s.toFixed(4)}})`;
        }}
        const cursor = sc.querySelector('.cursor-svg');
        if (cursor) {{
          const cp = easeOutCubic((p - 0.58) / 0.25);
          const clickScale = p > 0.85 ? (1 - 0.14 * Math.sin((p - 0.85) * 40)) : 1;
          cursor.style.opacity = cp.toFixed(4);
          cursor.style.transform = `translate(${{(cp * 135).toFixed(1)}}px, ${{(-cp * 95).toFixed(1)}}px) scale(${{clickScale.toFixed(3)}})`;
        }}
      }} else {{
        sc.style.opacity = '0';
      }}
    }});
  }};

  window.renderAtTime(0);
</script>
</body>
</html>"""


# ==============================================================================
# RENDERIZADO DETERMINISTA CON PLAYWRIGHT + FFMPEG
# ==============================================================================

def renderizar_video_playwright(plan: dict, ruta_mp3: Path, duracion: float, ruta_mp4: Path):
    if sync_playwright is None:
        raise RuntimeError(
            "Playwright no está instalado. Ejecuta: pip install playwright && playwright install chromium"
        )

    secciones = normalizar_secciones(plan)
    ventanas = calcular_ventanas_secciones(secciones, duracion)
    contenido_html = construir_html_reel(plan, secciones, ventanas, duracion)

    ruta_html = DIR_SALIDA / "escena_render.html"
    ruta_html.write_text(contenido_html, encoding="utf-8")

    total_frames = max(int(math.ceil(duracion * FPS)), FPS * 5)
    print(f"🎬 Renderizando {total_frames} fotogramas en Chromium ({duracion:.1f}s @ {FPS} FPS)...")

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
            page.goto(ruta_html.as_uri(), wait_until="networkidle")
            page.evaluate("document.fonts && document.fonts.ready")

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

    if not access_token:
        print("   ⏭️ TikTok omitido: falta TIKTOK_ACCESS_TOKEN / credenciales.")
        return

    tt_info = plan.get("tiktok") or {}
    caption = str(tt_info.get("descripcion") or plan.get("tema_elegido") or "")[:2200]
    tamano = ruta_mp4.stat().st_size

    endpoint = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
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
        headers={"Content-Range": f"bytes 0-{tamano - 1}/{tamano}", "Content-Type": "video/mp4"},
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

    voz_estilo = str(plan.get("voz_estilo") or os.environ.get("TECNOCORE_VOZ_ESTILO") or "femenina").strip()

    ruta_mp3 = DIR_SALIDA / "voz_tecnocore.mp3"
    ruta_tiempos = DIR_SALIDA / "tiempos_palabras.json"
    ruta_mp4 = DIR_SALIDA / "reel_tecnocore.mp4"
    ruta_plan_usado = DIR_SALIDA / "copys_y_plan.json"

    ruta_plan_usado.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"🎙️ Generando locución actoral con respiraciones y cambios de expresión ({voz_estilo})...")
    duracion, tiempos = asyncio.run(generar_audio_y_tiempos(guion, ruta_mp3, ruta_tiempos, voz_estilo))
    print(f"   ✅ Audio masterizado listo: {duracion:.2f}s ({len(tiempos)} palabras sincronizadas)")

    renderizar_video_playwright(plan, ruta_mp3, duracion, ruta_mp4)
    print(f"🎉 ¡Vídeo profesional terminado! Guardado en: {ruta_mp4}")

    publicar_en_redes(plan, ruta_mp4)


if __name__ == "__main__":
    main()