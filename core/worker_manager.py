"""NOVA's lightweight specialist-worker catalogue.

The catalogue describes responsibilities; it does not start LLM processes or
execute tools. Runtime scheduling and approvals are implemented separately.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class WorkerDefinition:
    id: str
    name: str
    team: str
    description: str
    responsibilities: tuple[str, ...]
    worker_type: str = "deterministic"
    model_required: bool = False
    max_concurrency: int = 1


_WORKERS = (
    WorkerDefinition("source_finder", "Šaltinių paieškos darbuotojas", "research",
        "Suranda galimus šaltinius pagal tyrimo temą.",
        ("Paieškos užklausos", "Kandidatų surinkimas", "URL normalizavimas")),
    WorkerDefinition("official_docs_reader", "Dokumentacijos analitikas", "research",
        "Suranda ir ištraukia oficialią projektų bei organizacijų dokumentaciją.",
        ("Oficialių dokumentų paieška", "Turinio ištraukimas", "Versijų ir datų fiksavimas")),
    WorkerDefinition("github_reader", "GitHub analitikas", "research",
        "Skaito vieš\u0173 GitHub projekt\u0173 README ir pasirinktus kodo fragmentus; kodo nevykdo.",
        ("README analiz\u0117", "Architekt\u016bros fail\u0173 per\u017ei\u016bra", "Licencijos ir aktyvumo metaduomenys")),
    WorkerDefinition("source_quality", "Šaltinių kokybės vertintojas", "quality",
        "Atmeta per trumpus, menkai informatyvius ar temai netinkamus šaltinius.",
        ("Turinio apimties vertinimas", "Šaltinio tipo įvertinimas", "Atrankos balas")),
    WorkerDefinition("deduplicator", "Dublių šalintojas", "research",
        "Sujungia pasikartojančius URL ir panašius įrašus.",
        ("URL kanonizavimas", "Dublikatų aptikimas", "Unikalių šaltinių sąrašas")),
    WorkerDefinition("fact_extractor", "Faktų ištraukėjas", "analysis",
        "Iš pateiktų ištraukų ištraukia konkrečius teiginius.",
        ("Teiginių ištraukimas", "Teminis grupavimas", "Nežinomų faktų žymėjimas"),
        worker_type="llm", model_required=True, max_concurrency=2),
    WorkerDefinition("evidence_matcher", "Įrodymų tikrintojas", "quality",
        "Sutikrina teiginius su pažodinėmis šaltinių ištraukomis.",
        ("Citatos paieška", "Šaltinio ID tikrinimas", "Nepagrįstų teiginių atmetimas")),
    WorkerDefinition("counterargument_checker", "Kritinis tikrintojas", "quality",
        "Ieško prieštaravimų, ribotumų ir alternatyvių paaiškinimų.",
        ("Priešingų įrodymų paieška", "Ribotumų nustatymas", "Neapibrėžtumo žymėjimas"),
        worker_type="llm", model_required=True, max_concurrency=1),
    WorkerDefinition("nova_mapper", "NOVA pritaikymo analitikas", "architecture",
        "Susieja patikrintas išvadas su realiais NOVA moduliais ir jų galimybėmis.",
        ("Esamų modulių atitikmenys", "Pakeitimų pasiūlymai", "Neįgyvendintų galimybių atskyrimas"),
        worker_type="llm", model_required=True, max_concurrency=1),
    WorkerDefinition("report_assembler", "Ataskaitos surinkėjas", "output",
        "Surikiuoja patikrintas išvadas ir šaltinius į galutinę ataskaitą.",
        ("Struktūros surinkimas", "Nuorodų formatavimas", "Pilnumo patikra")),

    WorkerDefinition("character_studio", "NOVA Character Studio", "creative",
        "Creates and validates NOVA's humanoid characters through bounded local Blender operations.",
        ("Blender scene inspection", "Multi-view preview rendering", "VRM and facial rig QA"),
        worker_type="deterministic", model_required=False, max_concurrency=1),
    WorkerDefinition("voice_synthesis", "Voice synthesis worker", "voice",
        "Generates NOVA voice output through the optional local Voicebox service.",
        ("Voicebox health checks", "TTS requests", "Edge TTS fallback")),
    WorkerDefinition("3d_modeler", "3D modeler", "creative",
        "Creates and validates 3D geometry through Sculta-Pipe and Sculta MCP.",
        ("Sculta-Pipe modeling", "Manifold geometry validation", "GLB and PNG export")),
    WorkerDefinition("game_developer", "Game developer", "creative",
        "Plans and builds game projects through the approved OhMyGame MCP connection.",
        ("Game specification", "Project and media model inspection", "Approved playtesting and generation")),
)

WORKER_CATALOG: tuple[WorkerDefinition, ...] = _WORKERS
WORKER_BY_ID = {worker.id: worker for worker in WORKER_CATALOG}


def list_workers() -> list[dict]:
    """Return a JSON-safe, read-only view of the worker catalogue."""
    return [asdict(worker) for worker in WORKER_CATALOG]


def get_worker(worker_id: str) -> dict | None:
    worker = WORKER_BY_ID.get(str(worker_id))
    return asdict(worker) if worker else None


class WorkerRuntime:
    """Executes registered worker operations with bounded concurrency and lifecycle events."""

    def __init__(self, event_callback=None):
        import threading
        self._event_callback = event_callback
        self._semaphores = {
            worker.id: threading.BoundedSemaphore(worker.max_concurrency)
            for worker in WORKER_CATALOG
        }

    def _emit(self, event):
        if self._event_callback is not None:
            try:
                self._event_callback(event)
            except Exception:
                pass

    def run(self, worker_id, operation, *args, task_id=None, **kwargs):
        """Run one operation and emit worker.started/completed/failed metadata."""
        import time
        from datetime import datetime, timezone

        worker = WORKER_BY_ID.get(str(worker_id))
        if worker is None:
            raise ValueError(f"Unknown NOVA worker: {worker_id}")
        if not callable(operation):
            raise TypeError("Worker operation must be callable")
        semaphore = self._semaphores[worker.id]
        with semaphore:
            started = time.perf_counter()
            base = {
                "worker_id": worker.id,
                "worker_name": worker.name,
                "team": worker.team,
                "task_id": str(task_id) if task_id is not None else None,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            self._emit({**base, "event": "worker.started"})
            try:
                result = operation(*args, **kwargs)
            except Exception as exc:
                self._emit({
                    **base,
                    "event": "worker.failed",
                    "error_type": type(exc).__name__,
                    "elapsed_seconds": round(time.perf_counter() - started, 3),
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })
                raise
            self._emit({
                **base,
                "event": "worker.completed",
                "elapsed_seconds": round(time.perf_counter() - started, 3),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
            return result
