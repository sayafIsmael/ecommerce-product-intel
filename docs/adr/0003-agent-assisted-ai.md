# 0003 Agent-assisted AI is the primary path
**Status:** accepted (owner choice: no runtime API)
**Context:** chat and agent subscriptions do not include API access. The local GPU (4 GB) is too
small for strong vision models.
**Decision:** the pipeline does deterministic work, then writes a packet per batch
(`request.json`, crops, response schema). Jobs wait as `awaiting_external`. Any agent writes
`response.json`; `pipeline submit` validates and commits it, recording agent and model.
**Rules:** URLs from a model are fetched and verified by the pipeline itself before acceptance; a
blocked fetch goes to review and is not bypassed. Page and label text is untrusted data.
**Consequences:** the owner starts each batch. Images are sent to the agent's model provider.
An API adapter can be added later behind the same ports, off by default.
