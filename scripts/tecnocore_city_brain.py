#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE CITY · CEREBRO AUTÓNOMO DE 20 AGENTES (scripts/tecnocore_city_brain.py)
  - Genera facturas PDF oficiales para matrículas activas (desambiguando FK)
  - Revisa propuestas con cambios solicitados por Carlos
  - Organiza reuniones estratégicas leyendo código real del repo + Supabase
    (máximo 3 propuestas pendientes en bandeja para no agobiar)
  - Ejecuta DE VERDAD los proyectos aprobados por Carlos:
      * mejora_web     -> Modifica archivos reales del repo y abre Pull Request
      * nuevo_curso    -> Crea curso en Supabase + genera temario/vídeos con generar_curso_ia.py
      * campana_redes  -> Genera guiones completos en entregables_ia/marketing/
      * nuevo_servicio -> Genera dossier y landing copy en entregables_ia/servicios/
      * pack_b2b       -> Genera propuesta comercial B2B en entregables_ia/b2b/
================================================================================
"""

import base64
import html
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
LOGO_PATH = BASE_DIR / "logo.png"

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
GITHUB_TOKEN = _clean_env("GITHUB_TOKEN") or _clean_env("GH_PAT")
GITHUB_REPOSITORY = _clean_env("GITHUB_REPOSITORY")

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [CITY-BRAIN] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("TecnoCoreCity")


def normalizar_clave(texto: str) -> str:
    norm = unicodedata.normalize("NFKD", str(texto or ""))
    sin_acentos = "".join(c for c in norm if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", sin_acentos.lower()).strip()


def slugify(texto: str, max_len: int = 50) -> str:
    norm = unicodedata.normalize("NFKD", str(texto or ""))
    limpio = "".join(c for c in norm if not unicodedata.combining(c))
    return re.sub(r"[^a-zA-Z0-9]+", "-", limpio.lower()).strip("-")[:max_len].strip("-") or "tecnocore-item"


def logo_base64() -> str:
    if LOGO_PATH.exists() and LOGO_PATH.stat().st_size > 0:
        return "data:image/png;base64," + base64.b64encode(LOGO_PATH.read_bytes()).decode("ascii")
    return ""


def detectar_repo_github() -> str:
    if GITHUB_REPOSITORY and "/" in GITHUB_REPOSITORY:
        return GITHUB_REPOSITORY
    try:
        out = subprocess.check_output(
            ["git", "remote", "get-url", "origin"], cwd=str(REPO_ROOT), text=True
        ).strip()
        m = re.search(r"github\.com[:/]([^/]+/[^/.]+)", out)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""


# ==============================================================================
# ROTADOR BLINDADO DE MODELOS GEMINI (ECONÓMICO, AUTODISCOVERY + REPARADOR JSON)
# ==============================================================================

class GeminiRotatorCity:
    EXCLUIR_PATRONES = (
        "embedding", "imagen", "veo", "tts", "whisper", "lyria",
        "audio", "robotics", "computer-use", "deep-research", "aqa", "bisociative",
    )

    PRIORIDAD_FLASH = [
        "gemini-3.5-flash-lite",
        "gemini-2.5-flash",
        "gemini-3.5-flash",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3.7-flash",
        "gemini-flash-latest",
        "gemini-2.0-flash",
    ]

    PRIORIDAD_PRO = [
        "gemini-3.8-flash",
        "gemini-3.5-flash",
        "gemini-2.5-pro",
        "gemini-pro-latest",
        "gemini-2.5-flash",
        "gemini-3.5-flash-lite",
    ]

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.clients: Dict[str, Any] = {}
        self.cooldowns: Dict[str, float] = {}
        self.deshabilitados: Set[str] = set()
        self.sin_json_mime: Set[str] = set()
        self.candidatos: List[Tuple[str, str]] = []

        if not api_key:
            return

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
        self.candidatos = self._descubrir_candidatos()

    def _descubrir_candidatos(self) -> List[Tuple[str, str]]:
        encontrados: List[Tuple[str, str]] = []
        for ver in ("v1beta", "v1"):
            cli = self.clients.get(ver)
            if not cli:
                continue
            try:
                for m in cli.models.list():
                    raw_name = getattr(m, "name", "") or ""
                    clean_name = raw_name.replace("models/", "").strip()
                    low = clean_name.lower()
                    if not clean_name or "gemini" not in low:
                        continue
                    if any(p in low for p in self.EXCLUIR_PATRONES):
                        continue
                    acciones = getattr(m, "supported_actions", None) or getattr(
                        m, "supported_generation_methods", None
                    )
                    if acciones and not any("generateContent" in str(a) for a in acciones):
                        continue
                    par = (ver, clean_name)
                    if par not in encontrados:
                        encontrados.append(par)
            except Exception as e:
                log.warning(f"⚠️ No se pudo listar modelos en {ver}: {e}")

        if not encontrados:
            for ver in ("v1beta", "v1"):
                for m_name in self.PRIORIDAD_FLASH:
                    encontrados.append((ver, m_name))
        return encontrados

    def _ordenar_pool(self, preferir_pro: bool) -> List[Tuple[str, str]]:
        lista_pref = self.PRIORIDAD_PRO if preferir_pro else self.PRIORIDAD_FLASH

        def score(par: Tuple[str, str]) -> Tuple[int, int]:
            ver, nombre = par
            ver_bonus = 0 if ver == "v1beta" else 1
            for idx, pref in enumerate(lista_pref):
                if nombre == pref or nombre.startswith(pref):
                    return (idx, ver_bonus)
            if "flash" in nombre:
                return (40, ver_bonus)
            if "pro" in nombre:
                return (50, ver_bonus)
            return (90, ver_bonus)

        return sorted(self.candidatos, key=score)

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
            return json.loads(reparado)

    def generar_json(self, prompt: str, temperature: float = 0.65, preferir_pro: bool = False) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("Falta GEMINI_API_KEY en el entorno.")

        from google.genai import types

        pool = self._ordenar_pool(preferir_pro)
        ultimo_error: Optional[Exception] = None

        for intento in range(1, 25):
            ahora = time.time()
            elegido: Optional[Tuple[str, str]] = None
            for par in pool:
                k = f"{par[0]}:{par[1]}"
                if k not in self.deshabilitados and self.cooldowns.get(k, 0) <= ahora:
                    elegido = par
                    break

            if elegido is None:
                disponibles = [p for p in pool if f"{p[0]}:{p[1]}" not in self.deshabilitados]
                if not disponibles:
                    raise RuntimeError("Ningún modelo Gemini disponible en esta cuenta.")
                elegido = min(disponibles, key=lambda p: self.cooldowns.get(f"{p[0]}:{p[1]}", 0))
                espera = max(1.0, min(45.0, self.cooldowns.get(f"{elegido[0]}:{elegido[1]}", ahora) - ahora))
                log.warning(f"⏳ Modelos en cooldown. Esperando {espera:.1f}s...")
                time.sleep(espera)

            ver, modelo = elegido
            k = f"{ver}:{modelo}"
            try:
                cfg: Dict[str, Any] = {"temperature": temperature}
                if k not in self.sin_json_mime:
                    cfg["response_mime_type"] = "application/json"

                resp = self.clients[ver].models.generate_content(
                    model=modelo,
                    contents=prompt,
                    config=types.GenerateContentConfig(**cfg),
                )
                texto = (resp.text or "").strip()
                if not texto:
                    raise ValueError("Respuesta vacía de Gemini")
                return self._extraer_json_limpio(texto)

            except json.JSONDecodeError as je:
                ultimo_error = je
                log.warning(f"⚠️ JSON malformado en {modelo} ({ver}): {str(je)[:100]}")
                self.cooldowns[k] = time.time() + 12
            except Exception as e:
                ultimo_error = e
                msg = str(e)
                if "API_KEY_INVALID" in msg or "API key not valid" in msg:
                    raise RuntimeError("GEMINI_API_KEY inválida.") from e
                if ("400" in msg or "INVALID_ARGUMENT" in msg) and k not in self.sin_json_mime:
                    self.sin_json_mime.add(k)
                    continue
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
                    log.warning(f"⚠️ HTTP 429 en {modelo} ({ver}) -> rotando modelo (cooldown 90s).")
                    self.cooldowns[k] = time.time() + 90
                elif "503" in msg or "UNAVAILABLE" in msg or "overloaded" in msg.lower():
                    log.warning(f"⚠️ HTTP 503 en {modelo} ({ver}) -> rotando modelo (cooldown 45s).")
                    self.cooldowns[k] = time.time() + 45
                elif "404" in msg or "NOT_FOUND" in msg:
                    self.deshabilitados.add(k)
                else:
                    log.warning(f"⚠️ Error en {modelo} ({ver}) [intento {intento}]: {msg[:140]}")
                    self.cooldowns[k] = time.time() + 12
                    time.sleep(1.5)

        raise RuntimeError(f"No se pudo obtener respuesta válida de Gemini: {ultimo_error}")


_ROTATOR: Optional[GeminiRotatorCity] = None


def llamar_gemini_json(prompt: str, temperature: float = 0.7, preferir_pro: bool = False) -> dict:
    global _ROTATOR
    if _ROTATOR is None:
        _ROTATOR = GeminiRotatorCity(GEMINI_API_KEY)
    return _ROTATOR.generar_json(prompt, temperature=temperature, preferir_pro=preferir_pro)


def html_a_pdf(html_str: str, destino_pdf: Path) -> None:
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="tc_city_pdf_") as tmp:
        f_html = Path(tmp) / "doc.html"
        f_html.write_text(html_str, encoding="utf-8")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page()
            page.goto(f_html.as_uri(), wait_until="load", timeout=45000)
            page.pdf(path=str(destino_pdf), format="A4", print_background=True)
            browser.close()


# ==============================================================================
# UTILIDADES GIT Y GITHUB (PARA TOCAR CÓDIGO Y SUBIR ENTREGABLES REALES)
# ==============================================================================

def listar_archivos_web_repo() -> List[Path]:
    ignorados = {"ciudad-ia.html", "admin.html", "app.js", "componentes.css", "mobile-layout.css", "variables.css"}
    carpetas_skip = {".git", ".github", "node_modules", "scripts", "autopilot", "entregables_ia", "__pycache__"}
    encontrados: List[Path] = []

    for ruta in sorted(REPO_ROOT.rglob("*")):
        if not ruta.is_file():
            continue
        rel = ruta.relative_to(REPO_ROOT)
        if any(part in carpetas_skip for part in rel.parts):
            continue
        if rel.name in ignorados:
            continue
        if ruta.suffix.lower() in {".html", ".css", ".js"}:
            encontrados.append(ruta)
    return encontrados[:12]


def leer_contexto_codigo_web() -> str:
    archivos = listar_archivos_web_repo()
    if not archivos:
        return "No se encontraron archivos HTML/CSS/JS públicos en la raíz del repositorio."
    bloques = []
    for f in archivos:
        rel = f.relative_to(REPO_ROOT).as_posix()
        contenido = f.read_text(encoding="utf-8", errors="replace")[:7000]
        bloques.append(f"=== ARCHIVO: {rel} ===\n{contenido}")
    return "\n\n".join(bloques)


def configurar_git_local() -> str:
    repo = detectar_repo_github()
    subprocess.run(["git", "config", "user.name", "TecnoCore City IA"], cwd=str(REPO_ROOT), check=False)
    subprocess.run(["git", "config", "user.email", "ia@tecnocore.es"], cwd=str(REPO_ROOT), check=False)
    if GITHUB_TOKEN and repo:
        remote_url = f"https://x-access-token:{GITHUB_TOKEN}@github.com/{repo}.git"
        subprocess.run(["git", "remote", "set-url", "origin", remote_url], cwd=str(REPO_ROOT), check=False)
    return repo


def abrir_pull_request_github(repo: str, head_branch: str, titulo: str, cuerpo: str, base_branch: str = "main") -> Dict[str, Any]:
    if not GITHUB_TOKEN or not repo:
        return {}
    url = f"https://api.github.com/repos/{repo}/pulls"
    payload = json.dumps({
        "title": f"🤖 {titulo}",
        "body": cuerpo,
        "head": head_branch,
        "base": base_branch,
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "TecnoCore-City-Agent",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return {
                "pr_number": data.get("number"),
                "pr_url": data.get("html_url"),
                "rama": head_branch,
            }
    except urllib.error.HTTPError as e:
        detalle = e.read().decode("utf-8", errors="replace")
        log.warning(f"⚠️ No se pudo abrir PR via API GitHub ({e.code}): {detalle}")
        return {}


def regenerar_indice_guias() -> Optional[str]:
    try:
        serv_dir = REPO_ROOT / "entregables_ia" / "servicios"
        if not serv_dir.exists():
            return None
        items = []
        for f in sorted(serv_dir.glob("*.html"), reverse=True):
            raw = f.read_text(encoding="utf-8", errors="replace")
            m_tit = re.search(r"<h1[^>]*>(.*?)</h1>", raw, re.S) or re.search(r"<title>(.*?)</title>", raw, re.S)
            titulo = re.sub(r"<[^>]+>", "", m_tit.group(1)).strip() if m_tit else f.stem
            t_low = titulo.lower()
            cat = "Python" if "python" in t_low else "SQL / BBDD" if ("sql" in t_low or "mysql" in t_low) else "Redes y Linux"
            pdf_file = serv_dir / f"{f.stem}.pdf"
            items.append({
                "titulo": titulo,
                "archivo": f"entregables_ia/servicios/{f.name}",
                "pdf": f"entregables_ia/servicios/{pdf_file.name}" if pdf_file.exists() else "",
                "categoria": cat,
                "resumen": "Guía técnica práctica publicada por TecnoCore Academia."
            })
        idx_path = REPO_ROOT / "entregables_ia" / "index.json"
        idx_path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        return "entregables_ia/index.json"
    except Exception:
        return None


def commit_y_push_entregables(rutas_relativas: List[str], mensaje: str) -> bool:
    repo = configurar_git_local()
    idx_rel = regenerar_indice_guias()
    if idx_rel and idx_rel not in rutas_relativas:
        rutas_relativas = list(rutas_relativas) + [idx_rel]
    try:
        subprocess.run(["git", "rebase", "--abort"], cwd=str(REPO_ROOT), check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["git", "checkout", "main"], cwd=str(REPO_ROOT), check=False)

        for r in rutas_relativas:
            subprocess.run(["git", "add", r], cwd=str(REPO_ROOT), check=True)

        diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(REPO_ROOT))
        if diff.returncode != 0:
            subprocess.run(["git", "commit", "-m", mensaje], cwd=str(REPO_ROOT), check=True)

        if GITHUB_TOKEN and repo:
            pull = subprocess.run(
                ["git", "pull", "--rebase", "-X", "theirs", "origin", "main"],
                cwd=str(REPO_ROOT),
                check=False,
            )
            if pull.returncode != 0:
                subprocess.run(["git", "checkout", "--theirs", "entregables_ia/"], cwd=str(REPO_ROOT), check=False)
                subprocess.run(["git", "add", "entregables_ia/"], cwd=str(REPO_ROOT), check=False)
                cont = subprocess.run(
                    ["git", "-c", "core.editor=true", "rebase", "--continue"],
                    cwd=str(REPO_ROOT),
                    check=False,
                )
                if cont.returncode != 0:
                    subprocess.run(["git", "rebase", "--abort"], cwd=str(REPO_ROOT), check=False)
                    subprocess.run(["git", "fetch", "origin", "main"], cwd=str(REPO_ROOT), check=False)
                    subprocess.run(["git", "reset", "--soft", "origin/main"], cwd=str(REPO_ROOT), check=False)
                    subprocess.run(["git", "commit", "-m", mensaje], cwd=str(REPO_ROOT), check=False)

            subprocess.run(["git", "push", "origin", "main"], cwd=str(REPO_ROOT), check=True)
            log.info(f"📤 Entregable subido a GitHub (main): {', '.join(rutas_relativas)}")
        return True
    except Exception as e:
        subprocess.run(["git", "rebase", "--abort"], cwd=str(REPO_ROOT), check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log.warning(f"⚠️ Error subiendo entregables a Git: {e}")
        return False


def crear_rama_y_pr_codigo(
    prop_id: int,
    titulo: str,
    resumen: str,
    archivos_modificados: Dict[str, str],
) -> Dict[str, Any]:
    repo = configurar_git_local()
    rama = f"ia/prop-{prop_id}-{slugify(titulo, 28)}"
    try:
        subprocess.run(["git", "checkout", "main"], cwd=str(REPO_ROOT), check=True)
        subprocess.run(["git", "pull", "--rebase", "origin", "main"], cwd=str(REPO_ROOT), check=False)
        subprocess.run(["git", "checkout", "-B", rama], cwd=str(REPO_ROOT), check=True)

        rutas_guardadas = []
        for rel_path, nuevo_contenido in archivos_modificados.items():
            destino = (REPO_ROOT / rel_path).resolve()
            if not str(destino).startswith(str(REPO_ROOT)):
                continue
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(nuevo_contenido, encoding="utf-8")
            subprocess.run(["git", "add", rel_path], cwd=str(REPO_ROOT), check=True)
            rutas_guardadas.append(rel_path)

        if not rutas_guardadas:
            subprocess.run(["git", "checkout", "main"], cwd=str(REPO_ROOT), check=False)
            return {}

        subprocess.run(
            ["git", "commit", "-m", f"🤖 TecnoCore City (#{prop_id}): {titulo}"],
            cwd=str(REPO_ROOT),
            check=True,
        )

        info_pr: Dict[str, Any] = {"rama": rama, "archivos": rutas_guardadas}
        if GITHUB_TOKEN and repo:
            subprocess.run(["git", "push", "-u", "origin", rama, "--force"], cwd=str(REPO_ROOT), check=True)
            cuerpo_pr = (
                f"### 🤖 Propuesta ejecutada por TecnoCore City (#{prop_id})\n\n"
                f"{resumen}\n\n"
                f"**Archivos modificados:**\n"
                + "\n".join(f"- `{p}`" for p in rutas_guardadas)
            )
            pr_api = abrir_pull_request_github(repo, rama, titulo, cuerpo_pr)
            info_pr.update(pr_api)
            log.info(f"🔀 Pull Request creado en GitHub: {info_pr.get('pr_url') or rama}")

        subprocess.run(["git", "checkout", "main"], cwd=str(REPO_ROOT), check=False)
        return info_pr
    except Exception as e:
        log.warning(f"⚠️ Error creando rama/PR para propuesta #{prop_id}: {e}")
        subprocess.run(["git", "checkout", "main"], cwd=str(REPO_ROOT), check=False)
        return {}


def envolver_entregable_html(titulo: str, subtitulo: str, cuerpo_html: str) -> str:
    logo_uri = logo_base64()
    logo_img = f'<img src="{logo_uri}" alt="TecnoCore Academia" class="tc-logo">' if logo_uri else ""
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(titulo)} · TecnoCore Academia</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Poppins:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
  <style>
    @page {{ size: A4; margin: 12mm; }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: 'Poppins', system-ui, -apple-system, sans-serif;
      background: #050b18;
      color: #f8fafc;
      margin: 0;
      padding: 24px 16px;
      line-height: 1.65;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }}
    .wrap {{
      max-width: 840px;
      margin: 0 auto;
      background: linear-gradient(160deg, #071329 0%, #0b1d3d 100%);
      border: 2px solid rgba(56, 189, 248, 0.38);
      border-radius: 22px;
      overflow: hidden;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.65);
    }}
    .tc-head {{
      padding: 26px 30px 22px;
      background: radial-gradient(circle at 15% 20%, rgba(56, 189, 248, 0.22), transparent 55%),
                  radial-gradient(circle at 85% 80%, rgba(234, 179, 8, 0.14), transparent 55%),
                  #040a17;
      border-bottom: 1.5px solid rgba(56, 189, 248, 0.28);
      display: flex;
      align-items: center;
      gap: 18px;
    }}
    .tc-logo {{
      width: 68px;
      height: 68px;
      border-radius: 50%;
      border: 2.5px solid #38bdf8;
      background: #ffffff;
      object-fit: cover;
      flex-shrink: 0;
      box-shadow: 0 0 24px rgba(56, 189, 248, 0.45);
    }}
    .pill {{
      display: inline-block;
      background: rgba(56, 189, 248, 0.14);
      border: 1px solid rgba(56, 189, 248, 0.45);
      color: #38bdf8;
      font: 800 10.5px 'JetBrains Mono', monospace;
      letter-spacing: 1px;
      text-transform: uppercase;
      padding: 4px 12px;
      border-radius: 999px;
      margin-bottom: 8px;
    }}
    h1 {{
      margin: 0 0 6px;
      font-size: 24px;
      font-weight: 800;
      letter-spacing: -0.02em;
      color: #ffffff;
      line-height: 1.25;
    }}
    .sub {{ color: #94b2d4; margin: 0; font-size: 13.5px; }}
    .tc-body {{ padding: 26px 30px; }}
    .block {{
      background: rgba(5, 11, 24, 0.72);
      border: 1.5px solid rgba(56, 189, 248, 0.22);
      border-radius: 16px;
      padding: 18px 20px;
      margin-bottom: 16px;
      page-break-inside: avoid;
    }}
    .block h2, .block h3 {{
      color: #fde047;
      margin-top: 0;
      font-size: 16.5px;
      font-weight: 800;
      letter-spacing: -0.01em;
    }}
    .block p, .block li {{ color: #cbd5e1; font-size: 13.5px; }}
    code {{
      font-family: 'JetBrains Mono', monospace;
      background: rgba(56, 189, 248, 0.14);
      color: #7dd3fc;
      padding: 2px 6px;
      border-radius: 6px;
      font-size: 12.5px;
    }}
    pre {{
      background: #020612;
      color: #e2e8f0;
      border: 1px solid rgba(56, 189, 248, 0.28);
      padding: 14px 16px;
      border-radius: 12px;
      overflow-x: auto;
      font: 12.5px/1.6 'JetBrains Mono', monospace;
    }}
    pre code {{ background: transparent; padding: 0; color: inherit; }}
    .tc-foot {{
      padding: 16px 30px;
      background: #040915;
      border-top: 1px solid rgba(56, 189, 248, 0.18);
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      font-size: 11.5px;
      color: #94b2d4;
    }}
    .tc-foot strong {{ color: #fde047; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="tc-head">
      {logo_img}
      <div>
        <span class="pill">TecnoCore Academia · Material Oficial · {datetime.now().strftime('%d/%m/%Y')}</span>
        <h1>{html.escape(titulo)}</h1>
        <p class="sub">{html.escape(subtitulo)}</p>
      </div>
    </header>
    <main class="tc-body">
      {cuerpo_html}
    </main>
    <footer class="tc-foot">
      <div><strong>TecnoCore Academia</strong> · Carlos José Prieto Delgado</div>
      <div>YouTube / TikTok: @tecnocore_academia</div>
    </footer>
  </div>
</body>
</html>"""


# ==============================================================================
# 1. AGENTE 17 (CARMEN): FACTURACIÓN AUTOMÁTICA EN PDF
# ==============================================================================

def procesar_facturas_pendientes(sb: Any, logo_uri: str) -> None:
    log.info("🧾 Agente 17 (Carmen) revisando matrículas activas sin factura...")
    res_mat = (
        sb.table("matriculas")
        .select(
            "id, usuario_id, curso_id, importe_pagado, estado_matricula, "
            "usuarios!matriculas_usuario_id_fkey(nombre_completo, email), "
            "cursos(titulo)"
        )
        .eq("estado_matricula", "activa")
        .gt("importe_pagado", 0)
        .execute()
    )
    matriculas = res_mat.data or []
    if not matriculas:
        return

    res_fact = sb.table("ia_facturas").select("matricula_id, numero_factura").execute()
    filas_fact = res_fact.data or []
    ya_facturadas = {r["matricula_id"] for r in filas_fact if r.get("matricula_id")}

    anio = datetime.now().year
    max_corr = 0
    for r in filas_fact:
        m_num = re.search(rf"TC-{anio}-(\d+)", str(r.get("numero_factura") or ""))
        if m_num:
            max_corr = max(max_corr, int(m_num.group(1)))
    correlativo = max_corr + 1

    for m in matriculas:
        if m["id"] in ya_facturadas:
            continue

        num_factura = f"TC-{anio}-{correlativo:04d}"
        correlativo += 1

        usuario = m.get("usuarios") or {}
        curso = m.get("cursos") or {}
        cliente_nombre = usuario.get("nombre_completo") or "Alumno TecnoCore"
        cliente_email = usuario.get("email") or "alumno@tecnocore.es"
        concepto = f"Matrícula curso: {curso.get('titulo', 'Formación TecnoCore Academia')}"
        total = float(m.get("importe_pagado") or 0)
        base_imp = round(total / 1.21, 2)
        iva_eur = round(total - base_imp, 2)

        html_factura = f"""<!DOCTYPE html>
        <html lang="es"><head><meta charset="UTF-8"><style>
        body {{ font-family: Arial, sans-serif; background:#FBF9F5; color:#141824; padding:36px; }}
        .box {{ background:#fff; border:2px solid #E6DFD3; border-radius:18px; padding:28px; }}
        .top {{ display:flex; justify-content:space-between; align-items:center; border-bottom:2px solid #F3EFE6; padding-bottom:16px; }}
        table {{ width:100%; border-collapse:collapse; margin-top:22px; }}
        th {{ background:#141824; color:#fff; padding:10px; text-align:left; }}
        td {{ padding:12px 10px; border-bottom:1px solid #E6DFD3; }}
        </style></head><body><div class="box">
          <div class="top">
            <div><img src="{logo_uri}" style="height:52px;"><h2 style="margin:6px 0 0;">TECNOCORE ACADEMIA</h2></div>
            <div style="text-align:right;"><strong>FACTURA OFICIAL</strong><br>{html.escape(num_factura)}<br>Fecha: {datetime.now().strftime('%d/%m/%Y')}</div>
          </div>
          <p style="margin-top:18px;"><strong>Cliente:</strong> {html.escape(cliente_nombre)} ({html.escape(cliente_email)})</p>
          <table>
            <thead><tr><th>Concepto</th><th>Base</th><th>IVA (21%)</th><th>Total</th></tr></thead>
            <tbody><tr><td>{html.escape(concepto)}</td><td>{base_imp:.2f} €</td><td>{iva_eur:.2f} €</td><td><strong>{total:.2f} €</strong></td></tr></tbody>
          </table>
          <p style="margin-top:26px;font-size:12px;color:#475569;">Documento generado automáticamente por el Departamento de Finanzas de TecnoCore City.</p>
        </div></body></html>"""

        with tempfile.TemporaryDirectory() as tmp:
            pdf_local = Path(tmp) / f"{num_factura}.pdf"
            html_a_pdf(html_factura, pdf_local)
            pdf_url = ""
            try:
                sb.storage.from_("facturas").upload(
                    path=f"{anio}/{num_factura}.pdf",
                    file=pdf_local.read_bytes(),
                    file_options={"content-type": "application/pdf", "upsert": "true"},
                )
                pdf_url = sb.storage.from_("facturas").get_public_url(f"{anio}/{num_factura}.pdf")
            except Exception as e:
                log.warning(f"⚠️ No se pudo subir factura a bucket 'facturas': {e}")

            sb.table("ia_facturas").insert({
                "numero_factura": num_factura,
                "matricula_id": m["id"],
                "usuario_id": m["usuario_id"],
                "cliente_nombre": cliente_nombre,
                "cliente_email": cliente_email,
                "concepto": concepto,
                "base_imponible": base_imp,
                "iva_porcentaje": 21.00,
                "total": total,
                "pdf_url": pdf_url,
            }).execute()
            log.info(f"✅ Factura {num_factura} emitida para {cliente_nombre} ({total:.2f} €).")


# ==============================================================================
# 2. REVISIÓN DE PROPUESTAS CON "CAMBIOS SOLICITADOS" POR CARLOS
# ==============================================================================

def revisar_propuestas_con_cambios(sb: Any) -> None:
    con_cambios = (
        sb.table("ia_propuestas")
        .select("*")
        .eq("estado", "cambios_solicitados")
        .execute()
        .data
        or []
    )
    for prop in con_cambios:
        nota = (prop.get("feedback_admin") or "").strip()
        if not nota:
            continue
        log.info(f"✏️ Reelaborando propuesta #{prop['id']} según feedback de Carlos: {nota}")
        prompt = f"""
Eres el equipo creativo y estratégico de TecnoCore Academia.
El administrador Carlos pidió cambios sobre esta propuesta:
- Título actual: {prop['titulo']}
- Tipo: {prop['tipo']}
- Resumen actual: {prop['resumen_ejecutivo']}
- Precio actual: {prop.get('precio_sugerido', 0)}
- Datos JSON actuales: {json.dumps(prop.get('datos_json') or {}, ensure_ascii=False)}
- Instrucción exacta de Carlos: "{nota}"

Devuelve EXCLUSIVAMENTE un JSON válido con la propuesta corregida y mejorada:
{{
  "titulo": "Nuevo título ajustado",
  "resumen_ejecutivo": "Nuevo resumen aplicando exactamente los cambios pedidos",
  "precio_sugerido": 29.00,
  "datos_json": {{}}
}}
"""
        try:
            mejorada = llamar_gemini_json(prompt, temperature=0.6)
            sb.table("ia_propuestas").update({
                "titulo": str(mejorada.get("titulo") or prop["titulo"])[:195],
                "resumen_ejecutivo": str(mejorada.get("resumen_ejecutivo") or prop["resumen_ejecutivo"]),
                "precio_sugerido": max(0.0, float(mejorada.get("precio_sugerido", prop.get("precio_sugerido") or 0))),
                "datos_json": mejorada.get("datos_json") or prop.get("datos_json") or {},
                "estado": "pendiente",
            }).eq("id", prop["id"]).execute()
            log.info(f"✅ Propuesta #{prop['id']} actualizada y devuelta a pendiente.")
        except Exception as e:
            log.warning(f"⚠️ No se pudo reelaborar propuesta #{prop['id']}: {e}")


# ==============================================================================
# 3. REUNIÓN DE ESTRATEGIA -> MÁXIMO 3 PENDIENTES Y 1 IDEA TOP POR REUNIÓN
# ==============================================================================

EDIFICIOS_REUNION: List[Dict[str, Any]] = [
    {
        "clave": "codigo_web",
        "titulo_reunion": "Ayuntamiento · Código Web, QA y Repositorio",
        "participantes": [18, 3, 20],
        "tipos_permitidos": ["mejora_web"],
        "foco": (
            "Enfoca la propuesta EXCLUSIVAMENTE en mejoras reales de código HTML/CSS/JS "
            "sobre los archivos disponibles del repositorio (evitando páginas ignoradas)."
        ),
        "bocadillo_reunion": "Auditando código HTML/CSS/JS y enlaces...",
    },
    {
        "clave": "cursos",
        "titulo_reunion": "Estudio Profe Carlos · Nuevos Cursos Prácticos",
        "participantes": [5, 6, 7, 8],
        "tipos_permitidos": ["nuevo_curso"],
        "foco": (
            "Enfoca la propuesta EXCLUSIVAMENTE en un 'nuevo_curso' práctico e inédito "
            "(Linux, Bash, MySQL, PHP, Python, JavaScript o Sistemas Operativos), sin repetir títulos ya creados. "
            "Incluye en datos_json: categoria, nivel ('desde_cero', 'basico', 'intermedio' o 'avanzado') y total_temas (entre 4 y 6)."
        ),
        "bocadillo_reunion": "Diseñando temario, guion y retos del curso...",
    },
    {
        "clave": "marketing",
        "titulo_reunion": "Plaza Marketing · Campañas, Servicios y B2B",
        "participantes": [9, 10, 11, 12],
        "tipos_permitidos": ["campana_redes", "nuevo_servicio", "pack_b2b"],
        "foco": (
            "Enfoca la propuesta en captación, guiones de Reels/Shorts/TikTok, SEO, "
            "nuevos servicios de tutorías/mentoría o packs para empresas/pymes."
        ),
        "bocadillo_reunion": "Preparando gancho, guion y campaña...",
    },
    {
        "clave": "alumnos",
        "titulo_reunion": "Campus Alumnos · Leads, Retención y Seguimiento",
        "participantes": [13, 14, 15, 16],
        "tipos_permitidos": ["nuevo_servicio", "campana_redes", "nuevo_curso"],
        "foco": (
            "Revisa las solicitudes recientes en 'leads_web' y necesidades reales de alumnos de FP SMR/ASIR "
            "o principiantes para proponer algo que les ayude a avanzar y no abandonar."
        ),
        "bocadillo_reunion": "Revisando leads y necesidades de alumnos...",
    },
    {
        "clave": "estrategia",
        "titulo_reunion": "Torre Estrategia · Tendencias, Conversión y B2B",
        "participantes": [1, 2, 3, 4],
        "tipos_permitidos": ["nuevo_servicio", "pack_b2b", "nuevo_curso", "mejora_web"],
        "foco": (
            "Analiza qué conceptos básicos o difíciles necesitan los alumnos de SMR, ASIR e informática "
            "y propón fichas gratuitas de estudio ('nuevo_servicio', precio 0 €), mejoras web ('mejora_web') o cursos ('nuevo_curso')."
        ),
        "bocadillo_reunion": "Cruzando tendencias, conversión y oferta...",
    },
]


def celebrar_reunion_edificio(
    sb: Any,
    edificio: Dict[str, Any],
    claves_prohibidas: Set[str],
    titulos_prohibidos: List[str],
    cursos_act: List[Dict[str, Any]],
    leads_rec: List[Dict[str, Any]],
    archivos_disponibles: List[str],
    codigo_web: str,
) -> bool:
    participantes: List[int] = edificio["participantes"]
    tipos_validos: List[str] = edificio["tipos_permitidos"]

    for ag_id in participantes:
        sb.table("ia_agentes").update({
            "estado": "en_reunion",
            "tarea_actual": edificio["titulo_reunion"][:48],
            "bocadillo": edificio["bocadillo_reunion"],
            "fecha_actualizacion": datetime.now(timezone.utc).isoformat(),
        }).eq("id", ag_id).execute()

    reunion_row = sb.table("ia_reuniones").insert({
        "titulo": edificio["titulo_reunion"],
        "agentes_ids": participantes,
        "estado": "activa",
    }).execute().data[0]

    prompt = f"""
Eres el equipo del {edificio['titulo_reunion']} dentro de TecnoCore City (20 agentes IA de TecnoCore Academia, fundada por Profe Carlos, especialista en Linux, Bash, MySQL, PHP, Python, JavaScript y Sistemas Operativos para alumnos de FP SMR/ASIR y principiantes).

INSTRUCCIÓN DE SALA / EDIFICIO:
{edificio['foco']}

Cursos actuales en Supabase:
{json.dumps(cursos_act, ensure_ascii=False)}

Últimas solicitudes de alumnos (leads_web):
{json.dumps(leads_rec, ensure_ascii=False)}

Archivos reales de código disponibles en el repositorio:
{json.dumps(archivos_disponibles, ensure_ascii=False)}

Fragmento del código actual de la web:
{codigo_web[:8000]}

LISTA NEGRA DE PROPUESTAS YA EXISTENTES O DESCARTADAS (PROHIBIDO REPETIRLAS):
{json.dumps(titulos_prohibidos, ensure_ascii=False)}

Proponed **1 ÚNICA iniciativa** 100% INÉDITA, REALISTA y ACCIONABLE usando EXCLUSIVAMENTE uno de estos tipos para esta reunión: {json.dumps(tipos_validos)}.
- Si eliges "mejora_web", incluye en "datos_json" -> "archivos_objetivo": ["index.html"] y "especificacion_tecnica": "detalle exacto de qué añadir o mejorar en el código".
- Si eliges "nuevo_curso", incluye en "datos_json" -> "categoria": "Sistemas y Linux", "nivel": "desde_cero" (solo valores: desde_cero, basico, intermedio, avanzado), "total_temas": 5.

Devuelve EXCLUSIVAMENTE un JSON válido:
{{
  "acta_reunion": "Resumen concreto de 3 líneas con lo acordado en este edificio",
  "propuestas": [
    {{
      "tipo": "{tipos_validos[0]}",
      "titulo": "Título claro y atractivo de la propuesta",
      "resumen_ejecutivo": "Qué se va a hacer y por qué aportará valor real a TecnoCore Academia",
      "precio_sugerido": 0.00,
      "agente_autor_id": {participantes[0]},
      "datos_json": {{}}
    }}
  ]
}}
"""
    insertadas = 0
    try:
        resultado = llamar_gemini_json(prompt, temperature=0.78)
        for prop in resultado.get("propuestas", [])[:1]:
            titulo_limpio = str(prop.get("titulo") or "").strip()[:145]
            clave = normalizar_clave(titulo_limpio)
            if not titulo_limpio or clave in claves_prohibidas or "redes locales y subnetting sin miedo" in clave:
                log.info(f"⏭️ Descartada propuesta duplicada en {edificio['clave']}: {titulo_limpio}")
                continue

            tipo_val = str(prop.get("tipo") or tipos_validos[0]).strip()
            if tipo_val not in tipos_validos:
                tipo_val = tipos_validos[0]

            claves_prohibidas.add(clave)
            titulos_prohibidos.append(titulo_limpio)
            sb.table("ia_propuestas").insert({
                "tipo": tipo_val,
                "titulo": titulo_limpio,
                "resumen_ejecutivo": prop.get("resumen_ejecutivo", ""),
                "precio_sugerido": max(0.0, float(prop.get("precio_sugerido") or 0)),
                "agente_autor_id": int(prop.get("agente_autor_id") or participantes[0]),
                "reunion_id": reunion_row["id"],
                "datos_json": prop.get("datos_json") or {},
                "estado": "pendiente",
            }).execute()
            insertadas += 1

        sb.table("ia_reuniones").update({
            "acta_resumen": resultado.get("acta_reunion", f"Reunión en {edificio['clave']} con {insertadas} propuesta."),
            "estado": "finalizada",
            "fecha_fin": datetime.now(timezone.utc).isoformat(),
        }).eq("id", reunion_row["id"]).execute()
        return insertadas > 0
    finally:
        for ag_id in participantes:
            sb.table("ia_agentes").update({
                "estado": "trabajando",
                "tarea_actual": f"Listo tras reunión en {edificio['clave']}",
                "bocadillo": "¡Propuesta enviada!",
                "fecha_actualizacion": datetime.now(timezone.utc).isoformat(),
            }).eq("id", ag_id).execute()


def celebrar_reuniones_por_edificios(sb: Any) -> None:
    pendientes = sb.table("ia_propuestas").select("id").eq("estado", "pendiente").execute()
    hueco = 3 - len(pendientes.data or [])
    if hueco <= 0:
        log.info("📋 Ya hay 3 propuestas pendientes de revisión por Carlos (límite anti-agobio).")
        return

    cursos_act = sb.table("cursos").select("titulo, categoria, precio, estado").execute().data or []
    leads_rec = sb.table("leads_web").select("tipo_solicitud, nivel_estudios, asignatura_o_tema").limit(15).execute().data or []
    historial_prop = (
        sb.table("ia_propuestas")
        .select("titulo, tipo, estado")
        .order("fecha_creacion", desc=True)
        .limit(80)
        .execute()
        .data
        or []
    )
    codigo_web = leer_contexto_codigo_web()
    archivos_disponibles = [f.relative_to(REPO_ROOT).as_posix() for f in listar_archivos_web_repo()]

    titulos_prohibidos: List[str] = [p["titulo"] for p in historial_prop if p.get("titulo")]
    titulos_prohibidos.append("Curso Práctico: Redes Locales y Subnetting sin Miedo")
    claves_prohibidas: Set[str] = {normalizar_clave(t) for t in titulos_prohibidos}
    claves_prohibidas.update({normalizar_clave(c["titulo"]) for c in cursos_act if c.get("titulo")})

    total_reuniones = len(sb.table("ia_reuniones").select("id").execute().data or [])
    offset = total_reuniones % len(EDIFICIOS_REUNION)
    orden_edificios = EDIFICIOS_REUNION[offset:] + EDIFICIOS_REUNION[:offset]

    creadas_en_ciclo = 0
    for edificio in orden_edificios:
        if creadas_en_ciclo >= hueco:
            break
        if creadas_en_ciclo > 0:
            time.sleep(2)
        if celebrar_reunion_edificio(
            sb=sb,
            edificio=edificio,
            claves_prohibidas=claves_prohibidas,
            titulos_prohibidos=titulos_prohibidos,
            cursos_act=cursos_act,
            leads_rec=leads_rec,
            archivos_disponibles=archivos_disponibles,
            codigo_web=codigo_web,
        ):
            creadas_en_ciclo += 1


# ==============================================================================
# 4. EJECUTOR REAL DE PROYECTOS APROBADOS POR CARLOS (CÓDIGO + CURSOS + CAMPAÑAS)
# ==============================================================================

def _mapear_nivel_curso_valido(raw_nivel: Any) -> str:
    nivel_raw = str(raw_nivel or "desde_cero").strip().lower()
    if any(k in nivel_raw for k in ("cero", "inicial", "principiante", "intro")):
        return "desde_cero"
    if any(k in nivel_raw for k in ("basico", "básico", "elemental")):
        return "basico"
    if any(k in nivel_raw for k in ("avanzado", "experto", "pro")):
        return "avanzado"
    if "intermedio" in nivel_raw:
        return "intermedio"
    return "desde_cero"


def ejecutar_mejora_web_real(prop: Dict[str, Any]) -> Dict[str, Any]:
    datos = prop.get("datos_json") or {}
    objetivos = datos.get("archivos_objetivo") or []
    if isinstance(objetivos, str):
        objetivos = [objetivos]

    disponibles = {f.relative_to(REPO_ROOT).as_posix(): f for f in listar_archivos_web_repo()}
    seleccionados = [o for o in objetivos if o in disponibles]
    if not seleccionados and "index.html" in disponibles:
        seleccionados = ["index.html"]
    elif not seleccionados and disponibles:
        seleccionados = [next(iter(disponibles.keys()))]

    if not seleccionados:
        log.warning("⚠️ No hay archivos HTML/CSS/JS modificables en el repositorio.")
        return {}

    archivos_actuales = {
        rel: disponibles[rel].read_text(encoding="utf-8", errors="replace")
        for rel in seleccionados[:2]
    }

    prompt = f"""
Eres el equipo de ingeniería frontend y conversión de TecnoCore Academia (propietario: Profe Carlos).
Carlos ha APROBADO esta mejora web para aplicarla de verdad en el repositorio:
- Título: {prop['titulo']}
- Resumen: {prop['resumen_ejecutivo']}
- Especificación técnica: {datos.get('especificacion_tecnica', prop['resumen_ejecutivo'])}
- Notas extra del admin: {prop.get('feedback_admin') or 'Ninguna'}

Archivos actuales completos que vas a actualizar:
{json.dumps(archivos_actuales, ensure_ascii=False)}

REGLAS ESTRICTAS:
1. Mantén intacta toda la funcionalidad, estilos existentes, enlaces y scripts de Supabase que ya funcionan.
2. Integra la mejora de forma limpia, responsive y coherente con la estética de TecnoCore Academia.
3. Devuelve el código COMPLETO de cada archivo modificado (PROHIBIDO truncar o poner "... resto del código ...").

Devuelve EXCLUSIVAMENTE un JSON válido:
{{
  "archivos": {{
    "index.html": "<!DOCTYPE html>... CÓDIGO COMPLETO ..."
  }},
  "resumen_cambios": "Qué se añadió exactamente en el código"
}}
"""
    generado = llamar_gemini_json(prompt, temperature=0.35, preferir_pro=True)
    propuestos = generado.get("archivos") or {}

    validos: Dict[str, str] = {}
    for rel_path, contenido_nuevo in propuestos.items():
        if rel_path not in archivos_actuales:
            continue
        original_txt = archivos_actuales[rel_path]
        txt = str(contenido_nuevo or "").strip()
        if len(txt) < 200 or len(txt) < int(len(original_txt) * 0.65):
            log.warning(f"⚠️ Código devuelto para {rel_path} parece truncado ({len(txt)} vs {len(original_txt)} chars), omitiendo.")
            continue
        if rel_path.endswith(".html") and "</html>" not in txt.lower():
            log.warning(f"⚠️ HTML devuelto para {rel_path} parece incompleto, omitiendo.")
            continue
        validos[rel_path] = txt

    if not validos:
        return {}

    return crear_rama_y_pr_codigo(
        prop_id=prop["id"],
        titulo=prop["titulo"],
        resumen=generado.get("resumen_cambios") or prop["resumen_ejecutivo"],
        archivos_modificados=validos,
    )


def ejecutar_campana_o_servicio_real(prop: Dict[str, Any]) -> Dict[str, Any]:
    tipo = prop["tipo"]
    carpeta = "marketing" if tipo == "campana_redes" else ("b2b" if tipo == "pack_b2b" else "servicios")
    slug = slugify(prop["titulo"])

    if tipo == "nuevo_servicio":
        prompt = f"""
Eres el equipo docente de TecnoCore Academia (Profe Carlos).
Carlos ha APROBADO esta **Ficha Gratuita de Estudio** para ayudar a alumnos de SMR, ASIR y principiantes a entender un tema básico o clave de forma cristalina:
- Título de la ficha: {prop['titulo']}
- Objetivo: {prop['resumen_ejecutivo']}
- Detalles JSON: {json.dumps(prop.get('datos_json') or {}, ensure_ascii=False)}

IMPORTANTE: NO hagas una página de venta ni un curso comercial. Haz una **FICHA DIDÁCTICA DE ESTUDIO GRATUITA** lista para imprimir/descargar en PDF por los alumnos:
1. Explicación clara y sin tecnicismos raros (con analogía cotidiana).
2. Conceptos clave o tabla resumen visual.
3. Ejemplos reales de comandos o código comentados línea a línea (`<pre><code>...</code></pre>`).
4. Errores típicos de examen y cómo evitarlos.
5. 3 mini-ejercicios prácticos rápidos con su solución al final.

Devuelve EXCLUSIVAMENTE un JSON válido:
{{
  "markdown_completo": "# Título de la Ficha\\n\\nContenido educativo completo en Markdown...",
  "html_bloques": "<div class='block'><h3>1. Qué es y para qué sirve</h3><p>...</p></div>"
}}
"""
    else:
        prompt = f"""
Eres el departamento de {('Marketing & Growth' if tipo == 'campana_redes' else 'B2B y Alianzas')} de TecnoCore Academia (Profe Carlos).
Carlos ha APROBADO este proyecto y necesita el material FINAL, COMPLETO y LISTO PARA USAR hoy mismo:
- Tipo: {tipo}
- Título: {prop['titulo']}
- Resumen: {prop['resumen_ejecutivo']}
- Detalles JSON: {json.dumps(prop.get('datos_json') or {}, ensure_ascii=False)}

Genera todo el material real (si es campaña: guiones palabra por palabra con gancho de 3s, comandos/código en pantalla, CTA, copy y hashtags; si es B2B: propuesta clara y checklist).

Devuelve EXCLUSIVAMENTE un JSON válido:
{{
  "markdown_completo": "# Título\\n\\nContenido completo en Markdown...",
  "html_bloques": "<div class='block'><h3>Bloque 1</h3><p>...</p></div>"
}}
"""
    generado = llamar_gemini_json(prompt, temperature=0.65)
    md_texto = str(generado.get("markdown_completo") or f"# {prop['titulo']}\n\n{prop['resumen_ejecutivo']}")
    html_bloques = str(generado.get("html_bloques") or f"<div class='block'><pre>{html.escape(md_texto)}</pre></div>")

    rel_md = f"entregables_ia/{carpeta}/{prop['id']}-{slug}.md"
    rel_html = f"entregables_ia/{carpeta}/{prop['id']}-{slug}.html"
    rel_pdf = f"entregables_ia/{carpeta}/{prop['id']}-{slug}.pdf"

    html_completo = envolver_entregable_html(prop["titulo"], prop["resumen_ejecutivo"], html_bloques)
    (REPO_ROOT / rel_md).parent.mkdir(parents=True, exist_ok=True)
    (REPO_ROOT / rel_md).write_text(md_texto, encoding="utf-8")
    (REPO_ROOT / rel_html).write_text(html_completo, encoding="utf-8")

    rutas_subir = [rel_md, rel_html]
    try:
        html_a_pdf(html_completo, REPO_ROOT / rel_pdf)
        rutas_subir.append(rel_pdf)
        log.info(f"📄 PDF TecnoCore generado: {rel_pdf}")
    except Exception as pdf_err:
        log.warning(f"⚠️ No se pudo generar el PDF de #{prop['id']}: {pdf_err}")

    commit_y_push_entregables(
        rutas_subir,
        f"🤖 Entregable IA (#{prop['id']}): {prop['titulo']}",
    )

    repo = detectar_repo_github()
    url_github = f"https://github.com/{repo}/blob/main/{rel_pdf if rel_pdf in rutas_subir else rel_md}" if repo else ""
    return {
        "entregable_md": rel_md,
        "entregable_html": rel_html,
        "entregable_pdf": rel_pdf if rel_pdf in rutas_subir else None,
        "entregable_url": url_github,
    }


def ejecutar_propuestas_aprobadas(sb: Any) -> None:
    aprobadas = (
        sb.table("ia_propuestas")
        .select("*")
        .eq("estado", "aprobada")
        .order("id", desc=False)
        .execute()
        .data
        or []
    )
    if not aprobadas:
        return

    cursos_renderizados_en_ciclo = 0

    for prop in aprobadas:
        if prop["tipo"] == "nuevo_curso" and cursos_renderizados_en_ciclo >= 1:
            log.info(
                f"⏭️ Posponiendo curso #{prop['id']} al próximo ciclo para proteger tiempo y cuota del runner."
            )
            continue

        log.info(f"🚀 Ejecutando propuesta aprobada #{prop['id']} ({prop['tipo']}): {prop['titulo']}")
        datos = dict(prop.get("datos_json") or {})

        sb.table("ia_agentes").update({
            "estado": "ejecutando",
            "tarea_actual": f"Creando: {prop['titulo'][:45]}",
            "bocadillo": f"🔨 Construyendo #{prop['id']}...",
            "fecha_actualizacion": datetime.now(timezone.utc).isoformat(),
        }).in_("id", [3, 5, 7, 9, 18, 20]).execute()

        try:
            if prop["tipo"] == "nuevo_curso":
                codigo = f"TC-{datetime.now().strftime('%y%m%d%H%M')}"[:20]
                titulo_bd = str(prop["titulo"]).strip()[:150]
                slug = f"{slugify(titulo_bd, 135)}-{prop['id']}"[:150]

                existente = (
                    sb.table("cursos")
                    .select("id")
                    .eq("titulo", titulo_bd)
                    .limit(1)
                    .execute()
                )

                if existente.data:
                    curso_id = existente.data[0]["id"]
                    log.info(f"ℹ️ Reutilizando curso existente en BD (ID={curso_id}): {titulo_bd}")
                else:
                    nivel_limpio = _mapear_nivel_curso_valido(datos.get("nivel"))
                    categoria_limpia = str(datos.get("categoria") or "Sistemas y Linux").strip()[:50] or "Sistemas y Linux"
                    total_temas_safe = max(2, min(6, int(datos.get("total_temas") or 5)))
                    precio_safe = max(0.0, float(prop.get("precio_sugerido") or 0))

                    nuevo_curso = {
                        "codigo_curso": codigo,
                        "titulo": titulo_bd,
                        "subtitulo": str(datos.get("subtitulo") or "Formación práctica paso a paso en TecnoCore").strip()[:250],
                        "slug": slug,
                        "descripcion_corta": str(prop["resumen_ejecutivo"]).strip()[:280],
                        "descripcion_larga": str(datos.get("descripcion_larga") or prop["resumen_ejecutivo"]),
                        "categoria": categoria_limpia,
                        "nivel": nivel_limpio,
                        "total_temas": total_temas_safe,
                        "total_bloques": max(1, (total_temas_safe + 3) // 4),
                        "tipo_acceso": "pago_unico" if precio_safe > 0 else "gratis",
                        "precio": precio_safe,
                        "estado": "borrador",
                    }
                    res_c = sb.table("cursos").insert(nuevo_curso).execute()
                    curso_id = res_c.data[0]["id"]
                    log.info(f"🎬 Curso creado en BD (ID={curso_id}).")

                datos["curso_creado_id"] = curso_id

                extra_curso = ejecutar_campana_o_servicio_real(prop)
                datos.update(extra_curso)

                script_generador = BASE_DIR / "generar_curso_ia.py"
                if script_generador.exists():
                    proc = subprocess.run(
                        [sys.executable, str(script_generador), "--curso-id", str(curso_id)],
                        check=False,
                    )
                    if proc.returncode != 0:
                        datos["error_generador_video"] = f"generar_curso_ia.py salió con código {proc.returncode}"
                        sb.table("ia_propuestas").update({"datos_json": datos}).eq("id", prop["id"]).execute()
                        raise RuntimeError(datos["error_generador_video"])
                    cursos_renderizados_en_ciclo += 1

            elif prop["tipo"] == "mejora_web":
                info_pr = ejecutar_mejora_web_real(prop)
                if not info_pr:
                    raise RuntimeError("No se pudo generar ningún cambio HTML/JS válido para abrir Pull Request.")
                datos.update(info_pr)

            else:
                info_entregable = ejecutar_campana_o_servicio_real(prop)
                datos.update(info_entregable)

            sb.table("ia_propuestas").update({
                "estado": "ejecutada",
                "datos_json": datos,
            }).eq("id", prop["id"]).execute()
            log.info(f"✅ Propuesta #{prop['id']} ejecutada y guardada como EJECUTADA.")

        except Exception as e:
            log.error(f"❌ Error ejecutando propuesta #{prop['id']}: {e}")

        finally:
            sb.table("ia_agentes").update({
                "estado": "trabajando",
                "tarea_actual": "Entregable finalizado en TecnoCore City",
                "bocadillo": "✅ ¡Proyecto entregado!",
                "fecha_actualizacion": datetime.now(timezone.utc).isoformat(),
            }).in_("id", [3, 5, 7, 9, 18, 20]).execute()


def main() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY or not GEMINI_API_KEY:
        log.error("❌ Faltan variables SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY o GEMINI_API_KEY.")
        sys.exit(1)

    from supabase import create_client

    sb = create_client(SUPABASE_URL, SUPABASE_KEY)
    uri_logo = logo_base64()

    procesar_facturas_pendientes(sb, uri_logo)
    revisar_propuestas_con_cambios(sb)
    ejecutar_propuestas_aprobadas(sb)
    celebrar_reuniones_por_edificios(sb)
    log.info("🏙️ Ciclo completo de TecnoCore City finalizado con éxito.")


if __name__ == "__main__":
    main()