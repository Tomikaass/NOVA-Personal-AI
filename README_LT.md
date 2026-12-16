# NOVA — asmeninis dirbtinio intelekto asistentas

NOVA – „local-first“ asmeninis AI asistentas. Projektą sudaro Python darbalaukio programa, specializuotų agentų koordinavimas, mokymosi ir tyrimų variklis, tik skaitymo vietinė diagnostikos API ir React valdymo skydelis.

**Vieša demonstracinė versija:** čia pateikiamas atrinktas programinis kodas ir paleidimo pavyzdžiai. Asmeninės duomenų bazės, pokalbių istorija, API raktai, vietinių modelių svoriai, privatūs integracijų nustatymai ir nebaigti žmogaus 3D avataro failai neįtraukti.

## Galimybės
- Vietiniai AI varikliai: Ollama ir OpenJarvis suderinamas vietinis API.
- Specializuotų agentų parinkimas ir darbuotojų būsenų stebėjimas.
- Šaltiniais pagrįstas mokymasis ir tyrimų koordinavimas.
- Lietuviškas balso sintezavimas ir pasirenkamas kalbos atpažinimas.
- Tik skaitymo vietinė API, pateikianti sistemos, agentų, darbuotojų, įgūdžių, mokymosi ir veiklos būsenas.
- React 19 + Vite valdymo skydelis.
- Aiškūs patvirtinimai svarbiems darbalaukio ir integracijų veiksmams.

## Struktūra
- `nova.py` – PySide6 darbalaukio programos paleidimo failas.
- `core/` – AI variklis, agentų koordinavimas, įvykių sistema, API, darbuotojai ir tyrimų komponentai.
- `nova_learning.py` – mokymosi ir tyrimų saugykla.
- `dashboard/` – React valdymo skydelis.
- `skills/research-official-sources/` – NOVA sukurtas tyrimų įgūdis.
- `tests/` – automatiniai Python regresiniai testai.

## Reikalavimai
- Windows 10/11; rekomenduojama Python 3.12.
- Node.js 20+ ir npm valdymo skydeliui.
- Ollama arba atskirai paleistas OpenJarvis serveris ir vietinis modelis.

## Diegimas

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Pasirink vietinį Ollama modelį:

```powershell
$env:NOVA_AI_BACKEND = "ollama"
$env:NOVA_OLLAMA_MODEL = "qwen3.5:2b"
python nova.py
```

Valdymo skydelio paleidimas:

```powershell
# 1 terminalas – vietinė, tik skaitymo API
python -m core.local_api

# 2 terminalas – Dashboard
cd dashboard
npm ci
npm run dev
```

Naršyklėje atidaryk `http://127.0.0.1:4173`.

## Testai

```powershell
python -m unittest discover -s tests -v
python -m compileall -q core nova.py nova_learning.py nova_lithuanian.py nova_voice.py tests
cd dashboard
npm ci
npm run build
```

## Saugumas
- Neįkelk `.env`, API raktų, slaptažodžių, duomenų bazių, žurnalų, atsarginių kopijų ar modelių failų.
- Diagnostikos API veikia tik vietiniame kompiuteryje ir leidžia tik skaitymo užklausas.
- Trečiųjų šalių MCP integracijas konfigūruok vietoje; asmeninių serverių nustatymų į GitHub nekelk.

## Licencija
NOVA sukurtas kodas platinamas pagal MIT licenciją. Trečiųjų šalių priklausomybėms taikomos jų pačių licencijos ir sąlygos.
