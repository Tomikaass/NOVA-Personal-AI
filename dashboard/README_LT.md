# NOVA Dashboard

Atskiras React 19 + Astryx 0.7.21 valdymo centras. Esamas PySide6 pokalbio langas ir avataras nekeiÄ¨iami.

## Paleidimas

1. Paleisti NOVA Local API: iÅ projekto Åaknies `.venv\Scripts\python.exe -m core.local_api`.
2. Kitame terminale: `cd dashboard`.
3. Paleisti `npm.cmd run dev`.
4. Atidaryti `http://127.0.0.1:4173`.

Dashboard skaito tik NOVA loopback API (127.0.0.1:8765). Visi ekranai yra read-only. Neprieinami endpointai rodomi kaip nepasiekiami; jokie veiklos duomenys neimituojami.

## Skyriai

ApÅ¾valga, AgentÅ³ komanda, Mokymasis, Ä®gÅ«dÅ¾iai, Atmintis, Research Radar, Veikla ir Integracijos.

## Dizaino sistema

Astryx React komponentai ir neutral theme. Versijos prisegtos package.json. `npm run astryx:doctor` ā€“ Astryx patikra.
