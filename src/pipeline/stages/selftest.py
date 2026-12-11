"""Synthetic stage that exercises the engine without touching any data."""

import sqlite3
import time

from pydantic import BaseModel

from pipeline.contracts.jobs import Job, JobSpec


class SelfTestOutput(BaseModel):
    number: int


class SelfTestStage:
    name = "selftest"
    version = "1"
    phase = 0
    output_model: type[BaseModel] = SelfTestOutput

    def spec(self, number: int, delay: float = 0.0) -> JobSpec:
        return JobSpec(
            stage=self.name,
            stage_version=self.version,
            input_hashes=(f"selftest-{number}",),
            payload={"number": number, "delay": delay},
        )

    def execute(self, job: Job) -> BaseModel:
        time.sleep(float(job.payload.get("delay", 0)))
        return SelfTestOutput(number=int(job.payload["number"]))

    def commit(self, conn: sqlite3.Connection, job: Job, output: BaseModel) -> None:
        return None
