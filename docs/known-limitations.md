# Known limitations

- Physical coverage comes from the supplied experiments on one PVM-1953MD. The release's transport and integration tests run offline.
- Serial readback may differ from the active input or on-screen controls after front-panel or mini-DIN activity. The driver returns snapshots that the caller should age or invalidate.
- Simultaneous scan flags have unresolved behavior. The driver disables the opposing mode before applying a requested mode. Other software, front-panel controls and other devices can still affect monitor state.
- RGB A writes are limited to the three tested configurations, with transitions through component/internal where needed. RGB B decoding is based on the observed baseline.
- Picture targets are deliberately bounded. The driver rejects out-of-envelope starting values, noninteger targets, and unaligned starting words. The hardware's full range and fractional precision remain unresolved.
- Direct absolute picture writes using `41` remain unresolved despite ACK responses. Geometry, calibration, EEPROM writes, service-menu commands and factory reset are outside the production API.
- Multi-step changes are serialized on one client. A later step can fail after an earlier one has applied. A catch-and-retry loop can compound an uncertain action. Read the current state before deciding how to recover.
- ACK/NAK packets lack request IDs. Use a single owner for the port. In a noisy or delayed link, readback is required after writes. Stale replies to an identical inquiry may be indistinguishable at the protocol level.
