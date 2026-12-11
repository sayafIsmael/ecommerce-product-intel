import hashlib
import json

from pipeline.contracts.jobs import JobSpec


def job_identity(spec: JobSpec) -> str:
    """Stable across processes and providers.

    Input hashes are order-independent. The payload is included, so two regions of one image are
    different jobs; it must therefore hold only values that change the result.
    """
    material = {
        "stage": spec.stage,
        "stage_version": spec.stage_version,
        "inputs": sorted(spec.input_hashes),
        "config": spec.config_fingerprint,
        "payload": spec.payload,
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode()).hexdigest()
