"""Pipeline stages. Phase 00 ships only the self-test stage."""

from pipeline.contracts.ports import Stage
from pipeline.stages.selftest import SelfTestStage


def registry() -> dict[str, Stage]:
    stage = SelfTestStage()
    return {stage.name: stage}
