# 0015. A plan must be for the attached head

- **Status:** Accepted
- **Date:** 2026-11-29
- **Links:** #249, #250, #257, #260, ADR 0009

## Context
ADR 0009 decided which mowing rules the snow blower skips, and said every other rule applies to every head unchanged.
Nothing looked at which head a plan is for: with the snow blower on, Live offered the robot's mow plans and the start
checks passed them, so a mow plan could drive the snow blower over the lawn. The robot's map says which heads a
feature is for: each area carries `labels` in the robot's head numbers, and a sidewalk carries a `head_type`
([static read] Yarbo app 3.19.10, `docs/dev/map-writes.md`). Only four heads have a label of their own (1 snow
blower, 2 blower, 3 lawn mower, 4 Smart Cover); the Mower Pro, Lawn Mini, Plower and trimmer have none. The app also
knows a robot error "Head does not support this plan" (−13, static read, never seen), so the robot may refuse such a
start itself; the panel does not rely on that. Since #250 the panel can also write an area's labels from Map Studio.

## Decision
- **A plan is for the heads of its features**: its areas' labels and its sidewalks' heads (a sidewalk counts as the
  snow blower's, a patrol line as the Smart Cover's, a path memory as no head's). The Mower Pro and the Lawn Mini
  count as a lawn mower (for the Lawn Mini this is inferred).
- **"Plan is for the attached head" is a hard start check**, for every actor, and no override reaches it. It refuses
  a plan with any labelled feature whose labels leave out the head on the robot: a mow plan with the snow blower on,
  and a plan mixing lawn and snow areas with either. An area labelled for two heads is for both; an unlabelled feature
  adds nothing either way.
- **It fails closed** when the head is not known (none reported within the robot-online limit, not a whole number, a
  negative code), when a plan feature's labels cannot be read, and when an id names both an area and a sidewalk.
- **It does not block where the map cannot say**: a head with no label of its own, or a plan none of whose features
  is labelled. It is listed as not known. Blocking those would stop every start on such a robot or map.
- **The robot's map is the source of truth.** The labels come from the map the panel last read, and from the robot's
  area records where the map leaves them out. When a start is sent to a robot that is online, not running and not
  being written to, every plan area is also read from the records, one read at a time: an area whose record disagrees
  with the map, or that has gone, refuses the start, and the map is read again at once. The stricter of the two always
  wins, since a write that ends during the read can leave either one behind; if the read fails, the map's labels
  stand. The panel keeps no list of its own of which plan is for which head. A labels write from Map Studio is a map
  write like any other (ADR 0014): behind the map-writing switch, made by a person, read back and put back on a
  mismatch.
- It only ever refuses. It relaxes nothing that ADR 0009 keeps for other heads.

## Consequences
- A plan with a feature labelled for another head never starts, so a plan mixing heads runs with neither: split it
  in the app. An unlabelled map gives no protection: the check says "not known".
- A start costs one more read of the robot's area records, usually a second or two, up to the read's 15 s timeout;
  a Pause or Dock pressed meanwhile waits for it.
  After a relabel in the app the first start is refused, and the next one, once the map is read again, judges the new
  labels. A preview or the readiness line uses the map the panel last read.
- The panel now writes an input of one of its own interlocks. Relabelling an area lets a plan through, as it would
  in the app; the write is in the control log.
- Live hides the plans that can't run with the attached head (the server's `runs_with`); Schedule lists every plan
  with its heads. A schedule window has its own head (mower = the lawn mower, Mower Pro or Lawn Mini; snow; any),
  matched against the last message that named a head, however old (matching only ever skips a window quietly; a
  window that is judged still needs a fresh head report); a window for a head that isn't attached is skipped without a
  notification. A Plower or trimmer runs only "any" windows.
- A head with no label (Plower, trimmer) and no head at all pass this check as "not known", and under ADR 0009 they
  get the full mower rules, the Plower included though it clears snow. Revisit once one of them, or the Lawn Mini, is
  seen on a robot.
- Each rule that depends on the head is tested with the snow blower and with a head it doesn't relax (ADR 0009).

## Enforced by
`app/control.py` (`head_check`, `plan_runs_with`, `area_labels`, `plan_heads`, `HEAD_LABEL`, `SIDEWALK_LABEL`,
`FRESH_LABELS`, `check`), `app/ops.py` (`context`, `_plan_area_labels`, `_window_head`), `app/scheduler.py`
(`HEADS`), `app/main.py` (`_with_heads`), `web/ops.js` (`planFitsHead`), `app/why.py` (`plan_head`),
`app/mapwrite.py` (the labels read-back), `tests/test_plan_head.py`, `tests/start_plan_flow.cjs` (Live's plan picker),
`tests/test_phase2.py` (windows and the head they match).
