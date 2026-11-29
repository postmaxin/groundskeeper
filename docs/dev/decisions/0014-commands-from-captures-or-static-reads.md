# 0014. Robot commands from a capture or a static read of the official app; writes proved, read back and undone

- **Status:** Accepted
- **Date:** 2026-11-28
- **Links:** supersedes [0004](0004-writes-from-captures-read-back.md); `docs/dev/protocol.md` (the **[static read]** label)

## Context
ADR 0004 let a write command be used only after it was captured from the official app. When it was written, a
capture was the only way to see what the app sends. Since then the app's own code has been read statically (it is
not run, and nothing is sent to a robot), and the facts are in `docs/dev/` marked **[static read]**.

A static read shows what a capture cannot: every branch the app can take (all the options of a setting, not just the
one someone clicked), the app's own names and texts for values, and commands nobody thought to record. It has
already corrected readings that were inferred from captures. It cannot show what the robot accepts or does: it says
what the app sends, for one app version, while the robot's firmware moves on separately. Runtime values (ids, points,
a person's choices) are only seen in traffic.

## Decision
- A command, its payload, a field's meaning, a unit or a state code may come from a **capture** of the official app
  (or the SDK) or from a **static read** of the official app's code. Either way it is documented in `docs/dev/`
  first, with its source: static-read lines are marked **[static read]** and name the app version.
- The repository holds facts only: no code, keys, secrets or assets copied from the app.
- When a capture and a static read disagree about what happened on the wire, the capture wins and both are noted.
  For the app's names and texts for a value, the static read is the better source.
- Unchanged from 0004: writes go only through `MapWriter` (and the settings writers built on it), only with the
  map-writing switch on, one at a time. Map, area, plan and network writes need the robot on its charger with no plan;
  settings writes need it idle; backup bookkeeping may run during a plan. Every write is read back and compared, and a
  mismatch undoes what was sent where the panel can put the old state back; where it cannot, the result is checked
  afterwards.
- A write command is first replayed against a harmless test object on a real robot and the result recorded in
  `docs/dev/map-writes.md`, whatever its source. For a write known only from a static read, that replay is also the
  first proof that the robot accepts it. A run command is tested on a real robot by a maintainer before merging.
- Nothing here changes which commands may be sent at all: manual driving stays blocked (ADR 0002), and robot
  schedules stay unwritten (ADR 0003).

## Consequences
- Write and read support can be added without waiting for someone to record each app edit; the replay on a test
  object still needs the owner of a real robot.
- A static read can be wrong in ways a capture is not (a misread integer, the wrong branch): the read-back and the
  test-object replay are what catch that before it touches the map the robot mows by.
- A static read is tied to one app version; a later app or firmware can change the payload. Revisit a fact when a
  capture contradicts it.
- Captures stay welcome and are still the only source for runtime values and for what the robot does in reply.

## Enforced by
`app/mapwrite.py`, `app/areasettings.py`, `app/link.py` (`write_command`); `tests/test_guards.py`
`test_only_the_map_writer_gets_the_write_door` and `test_every_robot_command_is_documented`; the read-back tests in
`tests/test_area_writes.py`, `tests/test_pathway_params.py`, `tests/test_deadends.py`.
