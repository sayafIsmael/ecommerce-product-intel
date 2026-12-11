"""Pipeline stages. External stages are parked for an agent and never run here."""

from pipeline.contracts.ports import Stage
from pipeline.stages.reading import BarcodeStage, DiscoverStage, OcrStage
from pipeline.stages.selftest import SelfTestStage


def registry() -> dict[str, Stage]:
    stages: list[Stage] = [SelfTestStage(), OcrStage(), BarcodeStage(), DiscoverStage()]
    return {stage.name: stage for stage in stages}


def runnable(phase: int | None = None) -> dict[str, Stage]:
    stages = {
        name: stage for name, stage in registry().items() if phase is None or stage.phase == phase
    }
    return {name: stage for name, stage in stages.items() if not getattr(stage, "external", False)}
