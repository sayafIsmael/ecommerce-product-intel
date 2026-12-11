import hashlib
import json

from pipeline.contracts.jobs import JobSpec


def job_identity(spec: JobSpec) -> str:
    """Stable across processes and providers.

    Input hashes are order-independent. A spec without input hashes is identified by its payload.
    """
    material = {
        "stage": spec.stage,
        "stage_version": spec.stage_version,
        "inputs": sorted(spec.input_hashes),
        "config": spec.config_fingerprint,
        "payload": None if spec.input_hashes else spec.payload,
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode()).hexdigest()
