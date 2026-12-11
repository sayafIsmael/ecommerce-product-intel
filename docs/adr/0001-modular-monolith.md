# 0001 Modular monolith
**Status:** accepted
**Context:** one operator, one machine, hundreds to thousands of images.
**Decision:** a single Python package with enforced inward dependencies. No services, brokers or
agent framework.
**Consequences:** simple to run and hand over. Scaling past one machine needs a new storage layer.
