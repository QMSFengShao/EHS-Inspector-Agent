# v0 Static Checklist Coverage Audit

No VLM/API calls. This is a deterministic source audit plus explicit semantic target mapping, not measured recall.

- Catalog: 18 questions; route limit: 14; always-on: G01, G02, G03, G04.
- Scenes: egress, electrical, fire, general, height, machinery, pressure, storage, vehicle
- Routing: intersect valid scene tags; add tags using case-insensitive substring matches over visible object strings; prepend all general questions; retain catalog order and truncate.
- All-scenes routed: G01, G02, G03, G04, M01, M02, M03, E01, E02, E03, H01, H02, F01, F02
- All-scenes excluded by cap: S01, S02, V01, P01
- Catalog SHA-256: a0a5f10539df1f8ac9d47b7650ac92fefb51d46fed4779bacceeaa7cb62b77b7
- Router SHA-256: 4641608e544a624ac75367b885989deb3aaff4f203a0e1b9eb826b401ad5a900

## Object keyword inventory

| Scene | Literal keywords |
|---|---|
| machinery | conveyor, roller, shaft, crusher, machine, belt, 输送机, 破碎机, 皮带 |
| electrical | transformer, electric, electrical, cabinet, switchboard, 变压器, 配电, 电柜, 电线 |
| egress | door, exit, corridor, passage, walkway, 门, 通道 |
| height | stairs, ladder, platform, handrail, guardrail, 楼梯, 平台, 栏杆 |
| fire | extinguisher, hydrant, fire, 消防 |
| storage | stack, pallet, warehouse, stockpile, 货架, 堆料 |
| vehicle | forklift, truck, loader, 叉车 |
| pressure | compressor, air tank, gas cylinder, 储罐 |

## Checklist scene mapping

| Check ID | Scene tags |
|---|---|
| G01 | general |
| G02 | general |
| G03 | general |
| G04 | general |
| M01 | machinery |
| M02 | machinery |
| M03 | machinery |
| E01 | electrical |
| E02 | electrical |
| E03 | electrical |
| H01 | height |
| H02 | height |
| F01 | fire |
| F02 | fire |
| S01 | storage |
| S02 | storage |
| V01 | vehicle |
| P01 | pressure |

## Target coverage and route probes

Probe columns: explicit scene + canonical object / English object only / Chinese object only / all valid scenes (cap stress). YES means all mapped IDs survive; '-' means no target mapping. This tests plausible strings, not actual model outputs.

| image_id | Target fact | Check IDs | Scene / EN / ZH / cap | Classification | Rationale |
|---|---|---|---|---|---|
| dev_01 | Opening obstructed by diagonal metal structure | G01 | YES / YES / YES / YES | ROUTABLE_COVERED | G01 directly asks about bars/structures obstructing doors or passages; not proof of emergency-exit designation. |
| dev_05 | Exposed conveyor end roller without guard | M01, M02 | YES / YES / YES / YES | ROUTABLE_COVERED | Both questions explicitly cover roller guarding or end rollers. |
| dev_07 | No catch plate/net below conveyor crossing stairs/walkway | MISSING | - / - / - / - | CHECKLIST_MISSING | M02 asks about rollers, access and spill/accumulation, not catch plates or falling-material protection beneath an overhead conveyor. |
| dev_08 | Fixed ladder without cage; physical state only | MISSING | - / - / - / - | CHECKLIST_MISSING | H02 asks about obstructed/damaged/discontinuous ladders; no cage question. H01 concerns edge guards, not ladder cages. |
| dev_09 | Platform guardrail without toe board | MISSING | - / - / - / - | CHECKLIST_MISSING | H01 asks about missing guardrails/handrails/covers, not toe boards beneath an existing guardrail. |
| dev_12 | Exposed motor cooling fan blades without cover | M01 | YES / NO / NO / YES | IN_TABLE_BUT_ROUTING_GAP | M01 covers rotating parts generally. Motor/fan alone is absent from machinery OBJECT_HINTS; the machinery scene tag is needed for these probes. |
| dev_13 | Pole-mounted transformer; no fence visible below; vegetation | E02 | YES / YES / YES / YES | ROUTABLE_COVERED | E02 directly covers vegetation/access around transformers, only partial coverage of this compound target; no explicit fence-presence question. G03 is generic isolation, not an exact fence check. |
| dev_16 | Open floor cable trench without cover | G02 | YES / YES / YES / YES | ROUTABLE_COVERED | G02 explicitly covers open trenches and is always retrieved. |
| dev_23 | Yellow hose connected to vessel port; physical state only | MISSING | - / - / - / - | CHECKLIST_MISSING | P01 asks about unsupported/damaged/impact-exposed/inaccessible components; mere hose connection is not the question. No inference of illegality or permanence. |

## Structural ceiling (nine targets)

- ROUTABLE_COVERED: 4/9 (44.4%)
- IN_TABLE_BUT_ROUTING_GAP: 1/9 (11.1%)
- CHECKLIST_MISSING: 4/9 (44.4%)
- Potential structural guided-coverage shortfall: 5/9 (55.6%); includes completely absent questions and fragile routing, not an observed false-negative rate.
- A target mapped to any relevant explicit question is in-table; dev_13 is only partially covered (vegetation, not fencing). Full-fact coverage is therefore weaker than this coarse binary split.
- Open remains independent and can recover targets; no claim that a missing question makes a miss inevitable.
- dev_08 and dev_23 are physical-state targets only, not proof of a mandatory cage or an unlawful hose.
- Re-run and re-review semantic mappings after any production checklist change.
