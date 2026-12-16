"""NOVA's narrowly scoped, safe website artifact creator.

This first filesystem capability writes only index.html and style.css into the
user-approved Desktop/testas_01 workspace. It does not expose shell execution,
arbitrary paths, overwrite, or external network access.
"""
from __future__ import annotations

import json
import re
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Mapping


MAX_HTML_BYTES = 48 * 1024
MAX_CSS_BYTES = 32 * 1024
WORKSPACE_NAME = "testas_01"


class WebsiteCreationError(RuntimeError):
    """Raised when website generation or safe file creation fails."""


def is_website_creation_request(message: str) -> bool:
    """Match only explicit website-creation requests targeting testas_01."""
    normalized = unicodedata.normalize("NFKC", str(message or "")).casefold()
    has_target = "testas_01" in normalized or "testas 01" in normalized
    has_creation = any(word in normalized for word in ("sukurk", "sukurti", "kurk", "create", "build"))
    has_web_artifact = any(word in normalized for word in ("tinklap", "svetaine", "html", "website", "ui/ux", "dizain"))
    return has_target and has_creation and has_web_artifact


def _built_in_starter_files() -> dict[str, str]:
    """Small, local-only fallback used when the model cannot return valid code."""
    html = """<!doctype html>
<html lang="lt">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="NOVA AI platformos pradinis puslapis">
  <title>NOVA — AI, kuris padeda judėti pirmyn</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <header class="site-header">
    <a class="brand" href="#" aria-label="NOVA pradžia"><span class="brand-mark">N</span><span>NOVA</span></a>
    <nav aria-label="Pagrindinė navigacija"><a href="#galimybes">Galimybės</a><a href="#apie">Apie NOVA</a><a class="nav-cta" href="#pradeti">Pradėti</a></nav>
  </header>
  <main>
    <section class="hero" id="apie">
      <div class="eyebrow"><span class="pulse"></span> Naujas būdas dirbti su AI</div>
      <h1>Idėjos virsta <span>veiksmais.</span></h1>
      <p class="hero-copy">NOVA sujungia dirbtinį intelektą, išmanius įrankius ir tavo darbo eigą į vieną aiškią aplinką.</p>
      <div class="hero-actions"><a class="button button-primary" href="#galimybes">Atrask galimybes <span>↗</span></a><a class="button button-quiet" href="#pradeti">Sužinok daugiau</a></div>
      <div class="hero-note"><span class="note-line"></span> Mažiau rutinos. Daugiau galimybių.</div>
    </section>
    <section class="features" id="galimybes">
      <div class="section-heading"><div><div class="eyebrow">KĄ GALI NOVA</div><h2>Vienas asistentas.<br><span>Daugiau galimybių.</span></h2></div><p>Nuo pirmos minties iki veikiančio rezultato – viskas vienoje vietoje.</p></div>
      <div class="feature-grid">
        <article class="feature-card"><div class="feature-icon">✳</div><h3>Išmanus mąstymas</h3><p>Analizuoja užduotis, planuoja žingsnius ir padeda priimti pagrįstus sprendimus.</p><span class="card-index">01 / THINK</span></article>
        <article class="feature-card"><div class="feature-icon">⌘</div><h3>Įrankių integracija</h3><p>Sujungia tavo darbo įrankius ir padeda atlikti pasikartojančias užduotis.</p><span class="card-index">02 / CONNECT</span></article>
        <article class="feature-card"><div class="feature-icon">↗</div><h3>Kūrimas ir augimas</h3><p>Paverčia idėjas prototipais, turiniu ir praktiškais projektais.</p><span class="card-index">03 / CREATE</span></article>
      </div>
    </section>
    <section class="closing" id="pradeti"><div><div class="eyebrow">TAVO KITA IDĖJA PRASIDEDA ČIA</div><h2>Pasiruošęs judėti<br><span>toliau?</span></h2></div><a class="button button-primary" href="mailto:hello@example.com">Pradėkime <span>↗</span></a></section>
  </main>
  <footer><a class="brand" href="#"><span class="brand-mark">N</span><span>NOVA</span></a><span>AI pagalba. Žmogaus kryptis.</span><span>© 2026 NOVA</span></footer>
</body>
</html>"""
    css = """:root{color-scheme:dark;--bg:#090d1a;--surface:#11182b;--surface2:#17213a;--text:#f4f6ff;--muted:#9aa7c2;--blue:#6c8cff;--violet:#a78bfa;--line:rgba(160,180,230,.14)}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:radial-gradient(ellipse at 50% 0%,#1a2450 0%,var(--bg) 48%);color:var(--text);font-family:Inter,Segoe UI,Arial,sans-serif;line-height:1.6}
a{color:inherit;text-decoration:none}
.site-header,footer{width:min(1120px,calc(100% - 48px));margin:auto;display:flex;align-items:center;justify-content:space-between}
.site-header{height:88px;border-bottom:1px solid var(--line)}
.brand{display:inline-flex;align-items:center;gap:11px;font-size:19px;font-weight:800;letter-spacing:.16em}
.brand-mark{display:grid;place-items:center;width:34px;height:34px;border-radius:11px;background:linear-gradient(135deg,var(--blue),var(--violet));color:white;font-size:17px;letter-spacing:0}
nav{display:flex;align-items:center;gap:34px;color:var(--muted);font-size:13px}
nav a:hover{color:var(--text)}
.nav-cta{padding:10px 17px;border:1px solid var(--line);border-radius:999px;color:var(--text)}
.hero{width:min(900px,calc(100% - 48px));margin:0 auto;padding:112px 0 124px;text-align:center}
.eyebrow{display:inline-flex;align-items:center;gap:9px;color:#aab8e0;font-size:11px;font-weight:700;letter-spacing:.18em;text-transform:uppercase}
.pulse{width:7px;height:7px;border-radius:50%;background:#70e1c0;box-shadow:0 0 14px #70e1c0}
h1{margin:25px 0 18px;font-size:clamp(48px,8vw,88px);line-height:1.04;letter-spacing:-.065em}
h1 span,.section-heading h2 span,.closing h2 span{background:linear-gradient(100deg,#91aaff 10%,#c4a6ff 85%);-webkit-background-clip:text;background-clip:text;color:transparent}
.hero-copy{max-width:620px;margin:0 auto;color:var(--muted);font-size:17px}
.hero-actions{display:flex;justify-content:center;gap:13px;margin-top:34px}
.button{display:inline-flex;align-items:center;gap:18px;padding:13px 20px;border-radius:999px;font-size:13px;font-weight:700}
.button-primary{background:linear-gradient(110deg,#5d7df4,#9675e8);color:white;box-shadow:0 10px 35px rgba(104,120,240,.22)}
.button-primary:hover{filter:brightness(1.12);transform:translateY(-1px)}
.button-quiet{border:1px solid var(--line);color:#c4cce0}
.hero-note{display:flex;align-items:center;justify-content:center;gap:12px;margin-top:58px;color:#7886a5;font-size:11px;letter-spacing:.08em}
.note-line{width:28px;height:1px;background:#586a9c}
.features{width:min(1120px,calc(100% - 48px));margin:0 auto;padding:0 0 110px}
.section-heading{display:flex;align-items:end;justify-content:space-between;gap:30px;margin-bottom:32px}
.section-heading h2,.closing h2{margin:12px 0 0;font-size:clamp(32px,5vw,48px);line-height:1.12;letter-spacing:-.045em}
.section-heading>p{max-width:330px;margin:0 0 5px;color:var(--muted);font-size:14px}
.feature-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.feature-card{min-height:240px;padding:27px;border:1px solid var(--line);border-radius:18px;background:linear-gradient(145deg,rgba(24,34,61,.92),rgba(14,21,39,.92))}
.feature-icon{display:grid;place-items:center;width:42px;height:42px;border-radius:13px;background:rgba(125,145,255,.13);color:#aab9ff;font-size:22px}
.feature-card h3{margin:24px 0 8px;font-size:17px}
.feature-card p{margin:0;color:var(--muted);font-size:13px}
.card-index{display:block;margin-top:25px;color:#7181a7;font-size:10px;letter-spacing:.14em}
.closing{width:min(1120px,calc(100% - 48px));margin:0 auto 80px;padding:38px 42px;border:1px solid var(--line);border-radius:22px;background:linear-gradient(110deg,rgba(43,58,108,.55),rgba(28,27,64,.55));display:flex;align-items:center;justify-content:space-between;gap:20px}
footer{min-height:86px;border-top:1px solid var(--line);color:#74819e;font-size:11px}
footer .brand{color:var(--text);font-size:15px}
footer .brand-mark{width:28px;height:28px;border-radius:9px;font-size:14px}
@media(max-width:700px){.site-header,footer{width:calc(100% - 32px)}nav{gap:14px}nav a:first-child,nav a:nth-child(2){display:none}.hero{padding:82px 0 88px}.hero-copy{font-size:15px}.hero-actions{flex-wrap:wrap}.features,.closing{width:calc(100% - 32px)}.section-heading{display:block}.section-heading>p{margin-top:15px}.feature-grid{grid-template-columns:1fr}.feature-card{min-height:205px}.closing{padding:28px;align-items:flex-start;flex-direction:column;margin-bottom:55px}footer{gap:12px;flex-wrap:wrap;padding:18px 0}}
"""
    return {"index.html": html, "style.css": css}


class _PageValidator(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.has_html = False
        self.has_title = False
        self.has_viewport = False
        self.has_stylesheet = False
        self.has_main = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        self.has_html |= tag == "html"
        self.has_title |= tag == "title"
        self.has_main |= tag in {"main", "body"}
        if tag == "meta" and attrs_dict.get("name", "").casefold() == "viewport":
            self.has_viewport = True
        if tag == "link" and "stylesheet" in (attrs_dict.get("rel") or "").casefold().split():
            href = attrs_dict.get("href") or ""
            self.has_stylesheet |= href == "style.css"


def _extract_json_object(text: str) -> Mapping[str, Any]:
    """Extract the two requested files; tolerate fenced code if JSON escaping fails."""
    raw = str(text or "").strip()
    html_block = re.search(r"```html\s*(.*?)```", raw, re.IGNORECASE | re.DOTALL)
    css_block = re.search(r"```css\s*(.*?)```", raw, re.IGNORECASE | re.DOTALL)
    if html_block and css_block:
        data = {"index.html": html_block.group(1).strip(), "style.css": css_block.group(1).strip()}
    else:
        fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.IGNORECASE | re.DOTALL)
        if fenced:
            raw = fenced.group(1)
        else:
            start, end = raw.find("{"), raw.rfind("}")
            if start < 0 or end <= start:
                raise WebsiteCreationError("AI nepateikė HTML ir CSS failų.")
            raw = raw[start:end + 1]
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise WebsiteCreationError("AI sugeneruotas failų formatas netaisyklingas arba nepilnas.") from exc
    if not isinstance(data, dict) or set(data) != {"index.html", "style.css"}:
        raise WebsiteCreationError("AI turi pateikti tik index.html ir style.css failus.")
    if not all(isinstance(data[name], str) and data[name].strip() for name in data):
        raise WebsiteCreationError("HTML ir CSS turinys turi būti netuščias tekstas.")
    return data


def _validate_artifacts(files: Mapping[str, Any]) -> tuple[str, str]:
    html = files["index.html"]
    css = files["style.css"]
    if len(html.encode("utf-8")) > MAX_HTML_BYTES or len(css.encode("utf-8")) > MAX_CSS_BYTES:
        raise WebsiteCreationError("Sugeneruoti failai viršija NOVA nustatytą dydžio limitą.")
    if re.search(r"<\s*(?:script|iframe|object|embed)\b|\bon[a-z]+\s*=|javascript:", html, re.IGNORECASE):
        raise WebsiteCreationError("HTML turi neleistino aktyvaus arba įterpto turinio.")
    if re.search(r"(?:src|href)\s*=\s*['\"]https?://", html, re.IGNORECASE):
        raise WebsiteCreationError("HTML turi išorinį resursą; šiame etape leidžiami tik vietiniai failai.")
    if re.search(r"@import\s+url|url\s*\(\s*['\"]?https?://", css, re.IGNORECASE):
        raise WebsiteCreationError("CSS turi išorinį resursą; šiame etape leidžiami tik vietiniai stiliai.")
    validator = _PageValidator()
    try:
        validator.feed(html)
        validator.close()
    except Exception as exc:
        raise WebsiteCreationError("HTML struktūros patikra nepavyko.") from exc
    if not all((validator.has_html, validator.has_title, validator.has_viewport, validator.has_stylesheet, validator.has_main)):
        raise WebsiteCreationError("HTML privalo turėti html, title, viewport, main/body ir style.css nuorodą.")
    return html, css


def create_website_artifact(
    engine: Any | None,
    user_request: str,
    *,
    desktop_path: Path | None = None,
    use_model_generation: bool = False,
) -> dict[str, Any]:
    """Create a small static website in the single approved Desktop/testas_01 workspace.

    Model-generated code is opt-in until the active local model consistently
    returns complete, valid HTML/CSS. The default uses the reviewed local starter.
    """
    desktop = (desktop_path or (Path.home() / "Desktop")).resolve()
    target = desktop / WORKSPACE_NAME
    if target.is_symlink() or (hasattr(target, "is_junction") and target.is_junction()):
        raise WebsiteCreationError("Tikslinis aplankas negali būti simbolinė nuoroda.")
    resolved = target.resolve()
    if resolved.parent != desktop or resolved.name != WORKSPACE_NAME:
        raise WebsiteCreationError("Tikslinis aplankas nepraeina NOVA kelio saugumo patikros.")
    target.mkdir(parents=False, exist_ok=True)
    if not target.is_dir() or target.is_symlink():
        raise WebsiteCreationError("Tikslinis kelias nėra saugus aplankas.")
    if any(target.iterdir()):
        raise WebsiteCreationError("testas_01 aplankas nėra tuščias; NOVA nieko neperrašys.")

    generation_mode = "built_in_template"
    files = _built_in_starter_files()
    if use_model_generation:
        if engine is None:
            raise WebsiteCreationError("Modelio generavimui reikia aktyvaus AI variklio.")
        prompt = (
            "Sukurk trumpą, kokybišką, responsyvų AI produkto landing page. "
            "Tamsus navy fonas, mėlynas/violetinis akcentas, hero antraštė, "
            "trys funkcijų kortelės ir CTA. HTML turi turėti doctype, title, viewport, "
            "link href=style.css ir main. CSS – mobiliesiems pritaikytas. "
            "Be JavaScript ir išorinių resursų. Atsakyk dviem kodo blokais: "
            "```html ir ```css. Vartotojo pageidavimas: " + str(user_request)[:500]
        )
        try:
            answer = engine.chat(
                messages=[
                    {"role": "system", "content": "Grąžink tik pilną HTML ir CSS dviem nurodytais kodo blokais."},
                    {"role": "user", "content": prompt},
                ],
                options={"temperature": 0.1, "num_ctx": 4096, "num_predict": 1400},
                timeout=240,
            )
            files = _extract_json_object(answer)
            generation_mode = "model"
        except Exception:
            # Keep the filesystem workflow usable without trusting malformed model output.
            files = _built_in_starter_files()
            generation_mode = "built_in_fallback"

    html, css = _validate_artifacts(files)
    created: list[Path] = []
    try:
        for filename, content in (("index.html", html), ("style.css", css)):
            path = target / filename
            # Exclusive create prevents accidental overwrite, including race conditions.
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
            created.append(path)
    except Exception as exc:
        for path in created:
            try:
                path.unlink()
            except OSError:
                pass
        raise WebsiteCreationError(f"Nepavyko saugiai įrašyti svetainės failų: {exc}") from exc

    # Read-after-write verification: exact files, non-empty contents and HTML/CSS linkage.
    verified = {}
    for filename in ("index.html", "style.css"):
        path = target / filename
        if not path.is_file() or path.is_symlink():
            raise WebsiteCreationError(f"Po įrašymo nerastas saugus failas: {filename}")
        content = path.read_text(encoding="utf-8")
        if not content.strip():
            raise WebsiteCreationError(f"Po įrašymo failas tuščias: {filename}")
        verified[filename] = {"bytes": path.stat().st_size, "exists": True}

    check = _PageValidator()
    check.feed((target / "index.html").read_text(encoding="utf-8"))
    if not check.has_stylesheet or not (target / "style.css").exists():
        raise WebsiteCreationError("HTML ir CSS tarpusavio nuorodos patikra nepavyko.")

    return {
        "success": True,
        "directory": str(target),
        "files": verified,
        "generation_mode": generation_mode,
        "verification": "read-after-write passed",
    }
