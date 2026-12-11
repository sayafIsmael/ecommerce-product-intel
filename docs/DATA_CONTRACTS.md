# Data contracts

Source of truth: `src/pipeline/contracts/`. JSON Schemas in `config/schemas/` are generated and
checked by the gate.

| Contract | Use |
|---|---|
| `JobSpec`, `Job`, `JobState` | Engine work units |
| `PacketRequest`, `PacketResponse` | Exchange with an external agent; also run `check_response` |
| `ReviewItem` | Manual review queue |
| `TemplateSpec`, `MappingSpec` | Any CSV template; run `check_mapping` before registering |
| `ProviderConfig`, `WorkflowProfile` | Configuration |
| `ports.py` | Stage and provider Protocols |

Rules:
- Models are closed and immutable. A breaking change bumps `schema_version` and keeps a reader
  for the old one if data was stored with it.
- An `ok` result needs evidence; any other result needs a reason.
- Each packet job lists its own assets and may cite only those. Asset paths stay in the packet.
- A required template column cannot use `missing: blank` without a default or constant.

Known limits, to settle in Phase 02: transforms take no parameters, canonical field names,
`sources` and `validators` are free strings until the field registry exists.
- Money is integer minor units. Unknown is absent, never guessed.
- JSON Schema cannot express cross-field rules, so `submit` must validate with the models.
- Examples: `config/*.example.yaml`, `config/mappings/`.
- `DiscoveryOutput` (`config/schemas/DiscoveryOutput.schema.json`): regions, products, variants, prices (integer poisha, basis explicit or profile_assumed), URL candidates. Every product, variant and price cites a region.
