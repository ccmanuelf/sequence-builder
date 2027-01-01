# SPEC — Sequence builder

**Status:** approved (2026-12-26, the owner's recorded approval: 【M】 *"Approve both"*, for this SPEC and ALB-SAM's)

Provenance: 【M】 the owner said it, with the date · 【C】 an agent's inference, removable while a draft. The marks stay
when the SPEC is published.

## Problem

Whoever estimates labor content, often a supervisor or planner now that many shops have cut their engineers, builds an
operation sequence by hand in a spreadsheet or in a tool that hides its math, and each tool gives a slightly different
minute for the same step. The Sequence builder makes one versioned sequence per product, with every step's time
traceable to its method and source, and hands it to ALB-SAM as one file.

## Who it is for (enterprise | didactic)

Line leaders, supervisors, production planners-schedulers and operations managers, who can do every step without an
engineer; an industrial engineer is an optional role a shop turns on where it still has one (【M】 Dec 26: the tools
exist "because of the lack or shortage of engineers"). Line leaders and supervisors read sequences on the floor
(【M】 first users are supervisors and line leaders, Dec 23). Usable by any labor-intensive shop: apparel, upholstery,
seating, harness (【M】 Dec 10).

## Scenarios

### S1 — Line leader reads a released product
Given a released version, when the line leader opens it, then the front door shows allowed minutes per piece, the
steps in order and the slowest steps, with the math one tap away.

### S2 — A planner builds a new version
Given version 2, when the planner or supervisor (or an engineer, where the shop has one) retimes the side seam and
saves, then version 3 exists with `based_on_version` 2 and a note, version 2 is unchanged, and every step keeps its
`op_id`.

### S3 — A step timed by a system
Given a step entered by any Creator in MTM-1, MTM-SD, MTM-MEK, MTM-2, BasicMOST, MODAPTS or GSD (【M】 Dec 25; open to
every Creator with the user guide, 【M】 Dec 26), when its codes are entered, then basic minutes come from the codes at
the file's pace level, and codes outside the loaded library are refused, never invented.

### S4 — Line-mode Self-doc study
Given a phone on a tripod at a station, when the line leader records with the phone's own camera, uploads the video
later and marks each cycle start on playback (【M】 Dec 26), then the supervisor (default owner; an engineer where the
role is on) sees the readings for the fixed count of cycles (10 by default; when the readings spread widely the app
warns without blocking and offers more cycles or approval tagged "wide spread"), gives one rating per study by picking
slow, normal or fast from a short guide with clips, read as 90, 100 or 110, normal by default, rates single cycles
where needed, and approves a new version tagged measured; the video is deleted at approval and the marks, ratings and
one still per cycle stay (【M】 Dec 26).

### S5 — Table-mode teardown
Given a sample on the table, when the supervisor or planner records the teardown with the phone's own camera,
measuring each seam before unpicking it, uploads the video and marks each seam on playback, then each seam becomes a
draft step whose time comes from the measured seam length through the GSD sewing formula plus library handling,
tagged derived (【M】 Dec 26).

### S6 — Anatomy reveal from pictures
Given product pictures or a tech pack and no sample, when the planner marks parts and picks library steps, then draft
steps tagged estimated appear on a parts map; wherever Claude is connected the AI draft comes first, with manual entry
always available, and the public demo and installs without Claude stay manual; on the owner's own machine it runs
through the Claude Code CLI on the subscription login with no API billing (【M】 Dec 26). The later teardown corrects
the same map.

### S7 — Calculator import
Given a hand-off file from the embroidery, thread or harness calculator, when the Creator picks the sequence and step
it belongs to, then its minutes or material lines land read-only, tagged with the calculator and its version (【M】
Dec 25).
Update, Dec 31, 2026 (【M】): the calculators are optional, and the Sequence builder runs its own calculations without
them: *"if there is data from the calculators that can be pulled, then fine but if not then the app should be able to
run its corresponding calculations on its own."* Once a calculator's file is imported, the Sequence builder's math takes
precedence for every new calculation, which may differ from the calculator's: *"once the data from the calculators is
imported or pulled into the CORE apps, then the CORE apps take priority and precedence. Meaning that any new calculation
made from that point on will follow the math and calculations from the CORE app even if that represents a difference
from the calculator app. ... there might be cases where the CORE app may have access to additional variables, cases or
scenarios not contemplated originally on the Calculators and therefore is possible to have different results from the
CORE app when compared directly with the calculator. That doesn't make the calculator as incorrect or defective, and
must be clear on that."*

### S8 — Errors
A predecessor loop, an unknown predecessor, a blank or null number, a repeated `op_id`, or a file from a newer format
version is refused with a message that names the step; a blank is never read as 0.

## Expectations

- Basic and allowed minutes stay two named values; allowance is add-on, 15% personal and fatigue plus 5% machine
  delay on machine steps, both editable (【M】 Dec 25).
- Pace level MTM100 by default, switchable to BSI 100; speed term banded by RPM by default, switchable to the
  high-speed factor; both written in each file and shown in the math view (【M】 Dec 26).
- Mixed systems in one sequence carry no warning; each step's system shows in details, the math view and the export
  (【M】 Dec 25).
- No owner tables of a time system are copied word for word; the tool ships its own editable starter library, marked
  as estimates (【M】 Dec 25).
- Built-in lists for machine types, stitch classes and phases per domain, all editable (【M】 Dec 26).
- The math view brackets every group and splits long formulas into named steps (【M】).
- Rates and costs never appear here; ALB-SAM owns them (【M】 Dec 26).
- No step needs an engineer. Each step has a default owner among line leader, supervisor, planner-scheduler and
  operations manager; "engineer" is an optional role, off by default. Where a step needs trained judgment, the app
  carries it as a safe default, a plain guide or a guard (【M】 Dec 26).
- The user guide is the reference for the time systems: criteria, hints and tips for each, ranked by the training it
  takes, from library times plus timed cycles, to MODAPTS with a short guided example, to the systems that normally
  take formal training, where it suggests checking a coded time against a stopwatch at first (【M】 Dec 26). It
  encourages the reader and points to training; it never says engineers are not needed.
- Only a PowerUser or Admin releases a version; a Creator saves drafts (【M】 Dec 26).
- Update, Jan 1, 2027 (【M】): the app suggests the other core apps: *"it would be recommended that each CORE app
  suggests the user to pull or use the other CORE apps and understand their dependence and precedence. So the user can
  build their entire toolset."*

## Goals

One trusted minute per step, from capture to file, that any reader can recompute; a line leader can answer "how long
does this take" in a few taps; published once, in full (【M】 Dec 25).

## Approaches considered

1. **Web app on localhost, files between apps (chosen, 【M】 Dec 25).** Right when each plant runs its own copy and the
   apps must work alone.
2. **One combined app with ALB-SAM.** Right if one team always uses both; rejected by the one-owner-per-function rule
   (【M】 Dec 10).
3. **Live link between apps (registry or embedded apps).** Right once each app is defined; held until then (【M】
   Dec 15).

## Acceptance criteria

| ID | Criterion (observable) | Verified by |
|---|---|---|
| AC1 | A saved version is never edited; a change saves the next number with `based_on_version` | Test through the API and storage |
| AC2 | Every file written passes the format v1 reader, and ALB-SAM reads the same example files | Contract tests in both repos |
| AC3 | Each system's codes give their known minutes at each pace level | Known answers below, every build |
| AC4 | Allowed minutes equal basic × (1 + personal and fatigue + machine delay where it applies), shown with every group bracketed | Known answers, math-view test |
| AC5 | A line-mode study turns playback marks into readings, one rating per study gives basic time, and approval saves a measured version and deletes the video | Playwright floor path, storage check |
| AC6 | A teardown seam's draft time equals the GSD sewing formula on the measured length plus library handling | Known answer, test |
| AC7 | Four roles see and change only what they should, in solo and team mode | Role tests |
| AC8 | Front door, EN and ES, answers S1 in a few taps | Playwright, both languages |
| AC9 | Each "must not appear" value (2.15 TMU per MOD, compounded allowances) never appears | Guardian tests |
| AC10 | Every scenario completes with the engineer role switched off, by the default owner named in its step | Playwright floor paths run with no engineer role |

## Known-answer checks

Each known answer carries a public source or the owner's dated decision; a sample:

| Input | Expected | Tolerance | Source |
|---|---|---|---|
| 311 TMU at MTM100, BSI 100, BSI 75 | 0.18660, 0.15550, 0.20733 min | exact to 5 places | MTM100 = 100,000 TMU per hour and BS100 = 2,000 TMU per minute: Scott-Grant, "The difference between BS100 and MTM100", https://scott-grant.co.uk/wp-content/uploads/2020/04/BS100-and-MTM100.pdf (retrieved 2026-12-10) |
| 1 TMU, from 100,000 TMU = 1 h | 0.0006 min | exact | MTM Association, MTM-SD data card, https://mtm.org/fileadmin/user_upload/MTM-SD_BW_datacard_2019_EN.pdf (retrieved 2026-12-10) |
| BasicMOST A1 B0 G1 A16 B6 P1 A16 | 410 TMU, 0.246 min | exact | Index values summed, then × 10 for TMU: Mazareinezhad, Sekkay and Imbeau (2025), Discover Applied Sciences 7:356, §1.1, https://link.springer.com/article/10.1007/s42452-025-06813-9 (retrieved 2026-12-10) |
| 0.50 basic on a machine step, 15% + 5% | 0.600 min | exact | The owner's allowance decision (【M】 Dec 25) |
| 0.20 basic manual, 15% | 0.230 min | exact | The owner's allowance decision (【M】 Dec 25) |
| Basic t-shirt sample, 19 operations as published | 6.840 SMV | exact to 3 places | Rahman, Baten, Hoque and Mahmud (2023), International Journal of Industrial Management 17(3), https://journal.ump.edu.my/ijim/article/download/8955/2955 (retrieved 2026-12-26) |
| Placket t-shirt sample, 31 operations as published | 16.08 SMV summed (16.06 printed) | exact to 2 places on the sum | Aziz and Parvin (2019), Journal of Engineering Science 10(2), pp. 13-18, https://www2.kuet.ac.bd/JES/images/files/v102/02_JES_225_21-10-2019.pdf (retrieved 2026-12-26) |

## Where data goes

Nothing leaves the machine by default. The optional AI draft (S6) sends the pictures and prompt to Anthropic through
the Claude Code CLI only on an install where its owner connected Claude, switched it on in settings and was told on
screen before the first send; the public demo never calls AI. Measured step times from the owner's own records go
into the starter library only anonymized: generic step names, no plant, client, style or product name, and no date
that points to a source; each is tagged measured, with no source named (【M】 Dec 26).

## Out of scope

Stations, operators, takt, balance, capacity, rates and costs (ALB-SAM); the Layout builder, VSM builder and Line
simulator; the live link between apps; app-suggested cuts in video (【M】 dropped Dec 26).

## Stack and deployment

Delivery rung: 2 for the demo, 1 for a local install.
Licence: MIT (【M】 Dec 26).
Interface language: English and Spanish.
Platforms: macOS and Windows desktop browsers; the phone's own camera for Self-doc, with the video uploaded through the
browser.
Public demo: free, like the owner's calculators, with a sample sequence, nothing kept, AI and video upload off, and
exports working (【M】 Dec 26).
Web interface: follows the visual standard, from the web starter and the approved calculator look.
Stack: Vue 3 + Vite, shadcn-vue, AG Grid Community, ECharts, FastAPI, SQLite. Ports 8720 and 5720.

## Open questions

- [x] D1 — Public demo: free, like the calculators, with a sample sequence, nothing kept, AI and video upload off,
  exports working (【M】 Dec 26)
- [x] D2 — Releasing a version: PowerUser and Admin only (【M】 Dec 26)
- [x] D3 — Self-doc capture: record with the phone's own camera, upload later, mark cycles and seams on playback; no
  live mode over local HTTPS (【M】 Dec 26)
- [x] D4 — Sample garments: both published full-sleeve t-shirt studies above, used through the whole build of the core
  apps (guide mode, tests, demo); steps written in our own words, machine types added as estimates where a study gives
  none, sums rechecked (【M】 Dec 26)
- [x] D5 — Phase lists and starter steps: sewing (cutting, prep, fusing, assembly, attachment, closure, finishing,
  hemming, labeling, QC, pressing, packing) and harness or assembly (kitting, cut-strip, crimp, route, splice,
  assembly, test, label, pack); starter steps written in our own words from public studies, marked estimates (【M】
  Dec 26)
- [x] D5b — Measured times: in the starter library once anonymized, as *Where data goes* says (【M】 Dec 26: "Ship
  anonymized")
- [x] D6 — Pace rating: the supervisor picks slow, normal or fast from a short guide with clips, read as 90, 100 or 110;
  normal (100) is the default (【M】 Dec 26)
- [x] D7 — Cycle count: 10 by default; when the readings spread widely the app warns without blocking and offers more
  cycles or approval tagged "wide spread" (【M】 Dec 26)
- [x] D8 — Anatomy reveal: the AI draft comes first wherever Claude is connected; manual entry is always available, and
  the public demo and installs without Claude stay manual (【M】 Dec 26)
- [x] D9 — Time systems: all six systems and GSD are open to every Creator, not behind the engineer role; the user
  guide is the reference, with criteria, hints and tips ranked by the training each takes (【M】 Dec 26)

## Approval

Approved on 2026-12-26 by the owner's recorded approval. Changes after approval: —
