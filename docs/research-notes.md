# Research notes

## Local state and serial state

The late brightness experiments recorded an on-screen value of zero after local adjustment while the serial starting brightness was still +15. A subsequent serial +1 command produced serial +16, and the operator then saw +16 in the menu. This supports distinct observable states under the tested conditions. Firmware storage, ownership and synchronization mechanisms remain **Unresolved**. See the [brightness recheck](../research/captures/pvm_brightness_recheck_20261216_145133.json) and [subsequent step test](../research/captures/pvm_brightness_step_test_20261216_145336.json).

The LOCAL input experiment retained RGB B in serial readback throughout the manually prompted selections. The physical observations fields are blank in that capture. This provides evidence of unchanged serial state during the run. Front-panel precedence, mini-DIN behavior and general synchronization need controlled comparison with recorded physical observations. [LOCAL state capture](../research/captures/pvm_state_test_20261216_140736.json)

## Geometry

The operator changed service-menu VCENTER from 106 to 107 and restored it. Two active inquiry runs each sampled before, during and after the change in RGB B, 240p and normal scan. One run recorded `6E` → `12` in REMOTE & LOCAL and the other `6E` → `22` in LOCAL. Repeated replies stayed stable within each run, including `60 01`, `60 03`, `60 FF`, `61 04`, `62 01`, `6B`, `6B 95`, `6C`, `6D 11`, `6D 10`, `6D 80`, and `6D FF`. [REMOTE & LOCAL run](../research/captures/pvm_geometry_probe_20261216_135224.json) · [LOCAL run](../research/captures/pvm_geometry_probe_20261216_135902.json)

A completed passive trial ran for approximately 103 seconds through idle, ordinary menu and service-menu stages. It transmitted zero bytes and received zero bytes. A separate shorter capture was marked incomplete and also recorded zero bytes. These observations leave serial geometry control **Unresolved**. [Completed passive trial](../research/captures/pvm_passive_geometry_capture_20261216_152138.json) · [Incomplete trial](../research/captures/pvm_passive_geometry_capture_20261216_152056.json)

## Anomalous picture runs

- An early relative attempt used `00 F8` for a presumed small negative move and `00 08` for restoration. The experiment did not restore the serial starting state. Later signed ±1 and brightness ±20 runs established the production encoding. [Early relative attempt](../research/captures/pvm_relative_brightness_test_20261216_144115.json)
- A contrast experiment acknowledged the writes but the offset moved was contrast when the script predicted aperture. The script stopped and the next multi-control test confirmed on-screen contrast +1 and restored it to zero. [Contrast experiment](../research/captures/pvm_contrast_test_20261216_150428.json) · [Follow-up controls test](../research/captures/pvm_picture_controls_test_20261216_150709.json)
- The multi-control test's volume +1 write was acknowledged before a `6D FF` NAK interrupted the script. The separate volume run recorded an on-screen and serial +1 baseline, followed by a successful −1 write to zero. [Volume follow-up](../research/captures/pvm_volume_restore_20261216_151323.json)
- Acknowledged `41` writes did not move the observed brightness. [Direct absolute command findings](picture-controls.md#direct-absolute-hardware-command)

## Research milestones

1. Repeat model-specific smoke tests against the released driver, with serial and independent visual logs.
2. Exercise scan/tally flag combinations and front-panel and mini-DIN precedence. Capture both before and after each individual change.
3. Verify RGB B signal and sync independently while observing RGB A. Map additional safe picture endpoints and PRESET modes with independent OSD checks.
4. Locate the 1953MD programmer's manual and continue geometry research using passive or read-only measurements.
