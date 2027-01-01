# Sequence builder

Build and version manufacturing operation sequences: the steps, their order and their times.
The app is being built in pieces, in the order the build plan sets. So far: the front door, the app's first screen,
where a line leader picks a released product (each at its newest released version) and reads its allowed minutes per
piece, its steps in order with their allowed minutes and its three slowest steps per piece marked (a tie at the third
marks every step in it; steps per bundle are left out), with the math view one tap away and the other screens one tap
away under "Products and step editor"; the shared sequence file format; the products screen, where a product is saved as numbered versions in a local database; and the step editor, where the
steps of the version shown are added, changed, reordered and removed in a grid (operation, phase, kind of step,
predecessors and basic minutes), then saved as the next version. A saved version is never edited: a change saves the
next number, based on the version it came from. The format's reader checks every save and names the step it refuses.
Any version downloads as its sequence file, exactly as it was stored. The Guide button in the app bar opens the User
Guide: one short section per feature, in English and Spanish. Each version also holds its two allowances, added on
(personal and fatigue, 15% to start, on every step; machine delay, 5% to start, on machine steps), changed in the
step editor and saved as the next version; the backend works out each step's allowed minutes from the stored basic
minutes and allowances, in `backend/app/allowances.py`, and the page shows them with the math view, every formula
bracketed. A step can also carry machine run minutes and a time basis, per piece or per bundle; a step whose time basis
is per bundle stays out of the total per piece. A step can be timed by MTM-1, MTM-SD, MTM-MEK or MTM-2: it carries its
codes, looked up in a time-system library you load (the app ships none), and the backend works out their TMU and the
step's basic minutes at the version's pace level, MTM100 or BSI 100, in `backend/app/codes.py` and
`backend/app/time_base.py`, and again on every save. A GSD step can also carry sewing codes, such as S8MA (S, the
length, a guide letter and a stop letter), with its RPM, stitch density and length unit; the backend works each one out
by the GSD sewing formula at the version's speed term, banded by RPM or the high-speed factor, in `backend/app/gsd.py`.
A BasicMOST step carries one row of parameter letters and index values, such as A1 B0 G1 A16 B6 P1 A16, with
bracketed parts and their frequency written `( ... ){4}` right after the bracket; each index must be on the index scale
of the BasicMOST library you load, its letters must fit a sequence model of that library, and its TMU are its index sum
times 10, in `backend/app/basic_most.py`. A MODAPTS step carries MODAPTS codes, such as M3G1M2P2A4, each in the MODAPTS
chart you load and worth the whole number in it; 1 MOD is 0.129 s, and, by the app's own rule, decided with the owner
on 2026-12-27, the pace level applies to MODs through their TMU, at 0.036 s per TMU, in `backend/app/modapts.py`.
The step editor's phase, machine type and stitch class cells pick from built-in lists, and take a value typed outside
them, as the format allows: the phases per domain of SPEC D5, generic machine types, and stitch types by their ISO 4915
numbers (the numbers as ISO 4915:1991 lists them in its classes 100 to 600,
https://standards.iteh.ai/catalog/standards/iso/1d92a437-bb08-4296-82d6-3f49a145866c/iso-4915-1991, and the names
Coats' stitch guide gives them, https://www.coats.com/tr/?p=12500, both retrieved 2026-12-27). A list entry is stored
by its English name, shown in the language on screen; a value typed outside a list is stored as typed. "Add from
starter library" adds a step from the starter step library: generic steps written in the app's own words from the two
public sample studies of SPEC D4, each with the study's SMV, marked an estimate, with a phase, a kind and, where the
study names no machine, a machine type the app estimated, in `backend/app/builtin_lists.py`. Both studies print SMVs,
which already hold their allowances, so, by the app's own rule, decided with the owner on 2026-12-27 (reversible at
`STARTER_FIGURE_IS_SMV` there), an added step keeps its SMV as its allowed minutes: its basic minutes are worked back
as SMV ÷ its allowance factor (`backend/app/allowances.py`), stored by the figure rule. The step's notes name its
study. The lists and the starter library
are edited in "Lists and starter steps", and each edit is saved as that list's next version, never changing an older
one. No measured times ship in the starter library yet: none from the owner's own records (SPEC D5b) are in it.
"Import from a calculator", in the step editor, reads a hand-off file saved by the
[embroidery](https://github.com/ccmanuelf/embroidery-calculator),
[thread consumption](https://github.com/ccmanuelf/thread-consumption-calculator) or
[panel harness](https://github.com/ccmanuelf/panel-harness-calculator) calculator, in `backend/app/handoff.py`, one
reader per calculator. The file names no product, so the person importing it picks where each line lands: a work line
as a new step, with method calculator, the calculator's name and version and the line's source, or as new minutes for a
step imported from the same calculator; a material line on a step or on none, into the version's material list
(item, quantity per piece, unit, calculator); or either left out ("Not imported"), named in the version's note. An
imported step's minutes are read-only, in the grid and to the backend. Embroidery's minutes are basic minutes; the
panel harness calculator's already hold its allowance, so, by the app's rule (`HARNESS_FIGURE_IS_ALLOWED`), they are
the step's allowed minutes and its basic minutes are worked back from them. Importing a new run saves the next version;
its material lines replace that calculator's earlier ones on the steps it lands on, and on no step only when it brings
lines on no step. Removing a step removes its material lines. Material lines given for a whole order are divided by its
pieces; the embroidery calculator's cones, sheets and bobbins are rounded up for the order, so they read high per
piece. A file with a rate
or cost key, from another calculator or of a newer hand-off format version is refused by name. The reader takes hand-off
formats 1 and 2; format 2 adds the calculator's own capacity answer (`capacity`), which is checked (an object, with no
rate or cost) and not used here, since capacity belongs to ALB-SAM. The calculators are optional add-ons: the Sequence
builder does its own calculations without them. Once a calculator's file is imported, the Sequence builder's own math
governs any new calculation, and its figures may differ from the calculator's, because it can draw on variables, cases
and scenarios the calculator does not have; that does not mean the calculator is wrong.
With no released product, the front door offers the two sample t-shirts of SPEC D4, loaded in one tap, in
`backend/app/samples.py`: each study's steps from the starter library's first version, in the study's order, timed by
estimate as "Add from starter library" adds them, each keeping the study's SMV as its allowed minutes at the default
allowances, saved as version 1, released, with the study named in the version's note and each step's note. Each
step's predecessors are the app's estimate of standard garment build order, since the studies give the operation order
and SMV only, and the version's note says so. Their allowed minutes per piece are 6.8400025 and 16.080015, the
studies' 6.840 and 16.08 to their places. The samples are kept as backend data, not as files in `format/examples/valid/`: those values are made up to show the format, and ALB-SAM
keeps an exact copy of every file there. The front door and a version's screen export the version as CSV, XLSX or PDF,
in `backend/app/exports.py`, with headings in the language on screen (the front door also offers the sequence file as
JSON): every step with its system or method, basic minutes, allowance factor and allowed minutes, the total per piece,
and the version's pace level, speed term and allowances, every figure the one the minutes route gives. CSV and XLSX
write figures with a decimal point (a spreadsheet set to a decimal comma may need its import set to a point); the PDF
uses the decimal mark of its language. The XLSX and PDF are written with openpyxl and fpdf2, at the versions the
owner's published calculators use. A version's "Self-doc study" times one of its steps (any but a calculator's) from a video recorded with the phone's own camera and uploaded through the browser, in `backend/app/studies.py`: an MP4, MOV or WebM file of up to 1 GB (a limit set in this piece, reversible at `MAX_VIDEO_BYTES` in `backend/app/main.py`), any other type refused by name. On playback the user marks each cycle start, and the last mark ends the last cycle, so the fixed count of 10 cycles (SPEC D7), raised for more, takes 11 marks; the readings are the gaps between marks, and each mark keeps one still, taken in the browser as a small JPEG, so each cycle has its start's still, and a count raised after the last mark finds the next cycle's still there. When the readings spread widely the app warns without blocking: the test is the number of observations for 95% confidence and ±5% accuracy, N' = ((40 × √((N × Σx²) − (Σx × Σx))) ÷ (Σx))², with a warning when N' is above the N cycles taken (Novitasari et al., Jurnal Keteknikan Pertanian 13(2), 2025, Equation 5 and §3.2, https://doi.org/10.19028/jtep.013.2.211-226, retrieved 2026-12-27), and the app offers N' cycles, rounded up, or approval tagged "wide spread". One rating per study, slow, normal or fast, read as 90, 100 or 110, normal by default (SPEC D6), with single cycles rated apart where needed; the rating's guide is in words, since no clips exist to ship yet. Basic minutes are the mean of the readings, each at its rating ÷ 100. Approval saves the next version, based on the one studied, with that step's method timed, its readings counted, its basic minutes from the study and its source measured; the video is then deleted, and the marks, ratings and stills stay with the study, never changed again. An open study can be discarded instead, after one question, which deletes its video, marks, ratings and stills; an approved one can't. At startup the app removes any partial upload a crash or a stop left in the videos folder. What the app will do, and how it is checked, is in [`SPEC.md`](SPEC.md).

A "Teardown" turns a sample on the table into draft steps (SPEC S5), in `backend/app/teardowns.py`, from a version's view (its seams join the next version) or from the products screen (they make a new product's version 1). The supervisor or planner records the teardown with the phone's own camera, measuring each seam before unpicking it, and uploads the video through the Self-doc study's own upload; on playback each seam is marked and keeps one still. For each seam the user types its step name and phase, its measured length with its unit, in or cm, which has no default, the RPM, stitch density, guide and stop the GSD formula takes, and picks the handling it adds from the newest GSD library and from the starter library's steps that are not machine-sewn (manual and bundle handling: a machine-sewn starter step is a whole sewn operation, which would count sewing twice). Its draft basic minutes are the GSD sewing formula on the sewing code S(length)(guide)(stop), with the GSD library's handling codes, worked out by the same function a GSD step's codes go through, plus each starter step's SMV ÷ its own kind's allowance factor, by the figure rule. Saving adds each seam as a sewing step tagged derived (a GSD step, machine-held, its codes and sewing inputs worked out again at the save), followed by a step for each starter handling step it adds, made as "Add from starter library" makes one (an estimate in the starter step's own kind, its basic minutes worked back from its SMV, its notes naming the study, the step and the seam), so each keeps its own allowance factor; all are per piece, with no predecessors, numbered after the version's last step; the video is then deleted, and the seams and stills stay, never changed again. An open teardown can be discarded, after one question. The guide's worked example uses made-up figures, since SPEC.md's known answers hold no GSD row.

The "Anatomy reveal" turns product pictures or tech-pack pages, with no sample, into draft steps (SPEC S6), in `backend/app/anatomy.py`, from a version's view (its parts' steps join the next version) or from the products screen ("Anatomy reveal of a new product", a new product's version 1). The planner uploads PNG or JPEG pictures, each checked by its first bytes; the page first draws a picture longer than 1600 px on a side, or over the limit, down to 1600 px on its longest side as a JPEG at quality 0.7, the stills' quality (`PICTURE_SIDE` in `frontend/src/lib/anatomy.ts`), and the backend takes up to 2 MB a picture and up to 20 per map (limits set in this piece, reversible at `MAX_PICTURE_BYTES` and `MAX_PICTURES` there); a PDF is refused by name, since drawing a box on a page needs a page renderer the app does not have, so a page goes in saved as a picture. On a picture the planner drags a box for each part (or marks the whole picture), names it (two parts of one map may not share a name, compared trimmed and case-folded), and picks its phase and the library steps it takes: steps of the newest starter library, and codes of the newest library loaded for each coded system (a BasicMOST library lists sequence models, not steps, so it offers none). A starter step's basic minutes are worked back from its SMV as "Add from starter library" does (`builtin_lists.starter_basic_minutes`); a code's are its system's, by the function a coded step's codes go through. Saving adds one draft step per pick, tagged estimated, in the part's phase, per piece, with no predecessors, numbered after the version's last step: a starter pick as "Add from starter library" adds one, a library pick as a step of its system holding that one code, kind manual (the agent's call, reversible in `anatomy.draft_steps`); each step's notes name its part and its study or library. The map (its pictures, each part's box and name, and the op ids of its steps) is then frozen with the version, in the database, never in a folder the app serves. A later "Teardown" of that version, or of one based on it, can name for each seam the part it corrects: its save replaces that part's estimated steps still in the version with the seam's derived steps (a step that named one of them as a predecessor names the new ones instead), and the map records which part which teardown corrected, in which version. An open map can be discarded with its pictures. The public demo maps parts by hand like any install (SPEC S6, D8); only the AI draft is off there.

The AI draft (SPEC D8) is off by default. It runs only when a PowerUser or an Admin switched it on under "Settings" on the products screen, the parts map showed its notice and the user confirmed it (recorded with its time, and cleared when the switch goes off), the install is not the public demo, and Claude Code's `claude` executable is found on the PATH. Before each draft it runs `claude auth status --json`, a read of the CLI's stored login, and refuses by name unless that login bills a Claude subscription: logged in, `authMethod` `claude.ai` or `oauth_token`, `apiProvider` `firstParty`, no `apiKeySource`, and for `claude.ai` a `subscriptionType` (`anatomy.subscription_refusal`, the one place these checks are written). It then runs that CLI once, in print mode with JSON output, with `--setting-sources ""` so no user, project or local `settings.json` loads (its `env` block or an `apiKeyHelper` could switch the CLI to API billing), with the Read tool and no other, allowed only inside the temporary folder by its resolved path, no MCP server and a 300-second timeout (a limit set in this piece; the flags are in `cli_command`, the limit at `AI_TIMEOUT_SECONDS`), in a new temporary folder holding copies of the map's pictures and nothing else. Past the timeout the CLI is stopped with every process it started (its process group, or on Windows `taskkill /T /F`). Its environment passes the variables `CHILD_ENV` names and never `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX` or any `ANTHROPIC_*` or `AWS_*` variable. The prompt lists the step ids and names a part may pick and asks for parts, each a name, a picture, a box and step ids from that list; the reply is read strictly, and a step id not in the list, a malformed box or a field not asked for is refused by name. The drafted parts come back to the page, marked as from the AI draft, for the user to review, edit and save: the draft saves nothing by itself, and a step saved from it says in its notes that its part came from an AI draft the user reviewed. The tests run a fake `claude` placed first on the PATH; none of them calls an AI service. The guide's worked example uses the starter library's SMVs, from the first sample study of SPEC D4.

Team mode and roles (SPEC AC7), in `backend/app/access.py` and `backend/app/accounts.py`. In solo mode, the default,
the app runs on its user's own machine with no sign-in, and that one user is Admin. One permission table maps every
route to the least of four roles that may call it, checked before the route runs: a Reader opens and reviews (the front
door, versions, the math, exports); a Creator also makes and edits drafts, studies, teardowns, parts maps and imports (a
save always stores a draft); a PowerUser also releases (SPEC D2), loads the samples (saved released) and changes what
others use (libraries, built-in lists, the AI draft's switch); an Admin also manages accounts and turns team mode on or
off. A study's approval and a teardown's or parts map's save each save a draft, so their default owners, the supervisor
and the planner, need a Creator account. The app does not start while a route has no entry in the table. Under "Team
mode and accounts" on the products screen an Admin turns team mode on, naming their own account and password first so
they are not locked out, then creates accounts with a role, changes roles, resets passwords and disables accounts, which
are never deleted; the last enabled Admin keeps the role. A password is the only factor, so it has at least 15
characters (NIST SP 800-63B-4, §3.1.1.2, https://pages.nist.gov/800-63-4/sp800-63b.html, retrieved 2026-12-27) and is
kept only as a salted scrypt
hash from Python's standard library, at N = 2^14, r = 8, p = 1 (the interactive-login parameters of Percival's scrypt
paper, https://www.tarsnap.com/scrypt/scrypt.pdf, retrieved 2026-12-28), compared in constant time. A sign-in starts a
server-side session in an HttpOnly, SameSite=Strict cookie, Secure when the app is served over https; by the agent's
engineering choices of 2026-12-28, reversible in `accounts.py`, it lasts 12 hours or until sign-out; wrong passwords
are counted per name and client address, and after 3 for one name from one address, or 10 from one address across
names, each further try from that address waits 2 seconds, doubling, at most 5 minutes, and a count is forgotten an
hour after its last wrong try. A right password from another address is not held, so no one can keep an account out
by guessing at it, and a disabled account's right password gets the same answer as a wrong one. In solo mode the app
answers only its own machine: a request from another address, or one that names the app by anything but localhost,
127.0.0.1 or [::1] on its own port, is refused, so a page on another site, or one that points its own name at this
machine, can't act as the Admin; in both modes a change (POST, PUT, PATCH, DELETE) sent from another site or origin is
refused (`backend/app/gate.py`). The page hides what a role may
not use, and the backend refuses it anyway. The engineer position, off by default and the Admin's to switch, only names
the engineer beside the supervisor as a Self-doc study's owner (SPEC S4); it changes no permission. The public demo
stays in solo mode and refuses signing in and every account route (*The public demo*, below). Accounts and sessions stay in the local database: nothing about them leaves the machine.

## Works with the other apps

The Sequence builder works on its own; it is the first app of a toolset, and the front door's "Works with the other
apps" names the others (`frontend/src/screens/WorksWith.vue`, the list in `frontend/src/lib/coreApps.ts`): what each
adds, which file to bring or take, and where to get it. The chain: [ALB-SAM](https://github.com/ccmanuelf/alb-sam)
balances the line from a released version's sequence file; the VSM builder maps the value stream from ALB-SAM's
balance, or from a sequence file when there is no balance; the Layout builder and the Line simulator each take a
sequence, a balance or a VSM map. The VSM builder, the Layout builder and the Line simulator are planned, not
released, so the app shows them with no link. The
embroidery, thread consumption and panel harness calculators are optional add-ons whose hand-off files come in through
"Import from a calculator"; the Sequence builder reads no file of the
[cutting room](https://github.com/ccmanuelf/cutting-room-calculator) calculator. Precedence: the app that reads a file
applies its own math from then on, so its figures may differ from those of the app that wrote the file; neither is
wrong.

## The sequence file

One JSON file holds one saved version of one product's sequence. The Sequence builder writes it and
[ALB-SAM](https://github.com/ccmanuelf/alb-sam), the line balancing app, reads it.

- `format/sequence-v1.schema.json` is the format, as a JSON Schema (draft 2020-12).
- `format/examples/valid/` holds five full examples; `format/examples/invalid/` holds files a reader must refuse.
  The values in `format/examples/` are made up to show the format; none of them was measured.
- `backend/app/sequence_file.py` reads, checks and writes the file. Beyond the schema it checks that each
  `op_id` and phase key appears once, that every phase and predecessor named exists, that predecessors form no
  loop, and that numbers are finite and dates carry a time zone.

The file stores basic minutes and the settings (pace level, speed term, allowances), and may hold a material list
(`materials`): each line's item, unit, quantity per piece and source, and, for a line from a calculator import, the
calculator (name and version) and the step it belongs to (`op_id`), which must be in the file. A step with method
`calculator` names its calculator, and only such a step does. Readers work out allowed
minutes from those settings; the format has no field for allowed minutes. A step timed by a time system also stores
its `codes`, its `tmu` sum, `checked` and the `library` (name and version) they were worked out with, as the
Sequence builder worked them out when it saved the version. A GSD step also stores its `sewing` inputs: `rpm`,
`stitches_per_length` and `length_unit` (`in` or `cm`). A GSD figure whose decimal never ends is shown and stored
rounded half up from its exact value, minutes to 5 places and TMU to 2; one that ends keeps every digit. This is the
app's rule, decided with the owner on 2026-12-27 (`backend/app/gsd.py`, `FIGURE_RULE`).

## Time-system libraries

The app ships no time-system table. "Load a library file", in the step editor, takes one JSON file per system:

```json
{
  "system": "MTM-SD",
  "name": "My library",
  "version": "1",
  "source": "Where the figures come from",
  "licence_holder": "Who holds the rights to them",
  "codes": [{ "code": "XY1", "tmu": 10.5, "description": "What the code stands for" }]
}
```

`system` is one of MTM-1, MTM-SD, MTM-MEK, MTM-2, GSD, BasicMOST and MODAPTS; a GSD library holds no code that reads
as a sewing code (S8MA). A library holds 1 to 10,000 codes; each code is written once,
holds no space and does not read as a count and a code (`2×A`, `2xA`, `×A`, `-xA`), and its `tmu` is a number from 0 up to below
100,000,000. The file is checked and kept in the database, never changed. Loading it again with the same content
changes nothing; the same name and version with other content is refused, so a changed library needs a new version.
A step's codes are looked up in the newest library loaded for its system.

A BasicMOST library lists its index scale and its sequence models in place of codes. The index scale is 1 to 100 whole
numbers from 0 to 999,999, ascending, each once, 0 first; a step's index must be on it. Each model is a name, written
once, and its parameter letters in order, one capital letter each; no two models have the same letters. A MODAPTS
library is its chart: each code is
capital letters and then a whole number with no leading zero (W50, M2, P0), with a description and no `tmu`, since a
code's MODs are the number in it.

```json
{ "system": "BasicMOST", "name": "My models", "version": "1", "source": "...", "licence_holder": "...",
  "index_scale": [0, 1, 3, 6], "models": [{ "name": "General Move", "letters": ["A", "B", "G", "A", "B", "P", "A"] }] }
{ "system": "MODAPTS", "name": "My chart", "version": "1", "source": "...", "licence_holder": "...",
  "codes": [{ "code": "M2", "description": "What the code stands for" }] }
```

## Where data goes

As SPEC.md › *Where data goes* says, nothing leaves the machine by default; the public demo is the exception by
design, since it runs on a server and what a visitor loads or types goes to that server (*The public demo*, below). The optional AI draft of the Anatomy reveal
sends data off it: when it runs (above), the parts map's pictures and its prompt, the library's step ids and names, go
to Anthropic through the Claude Code CLI, and only on a Claude subscription login: the CLI's own login check must report
one before anything is sent, the draft loads no `settings.json`, and its environment carries no API key or other
provider's variable, so it adds no API billing. The "Settings" switch and the parts map say so on screen before the
first send. In `backend/app`, `anatomy.run_cli` is the one code path that reaches the network, as a search of that
folder for subprocess and network modules showed. The public demo never calls AI: `SEQUENCE_BUILDER_DEMO=1` turns the
switch, the AI draft and video upload off; its parts maps are marked by hand, and their pictures stay in the visitor's
own copy on the demo's machine, discarded with it (*The public demo*, below).

## Install, run and test

You need Node.js at a version `frontend/package.json` allows, Python 3.13 and uv.

```bash
cd backend
uv venv .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements-dev.txt
.venv/bin/python -m pytest

cd ../frontend
npm ci
npm run test:browser-install
npm run typecheck
npm test
npm run test:e2e
```

To run the app, build the page and start the backend, then open http://127.0.0.1:8720:

```bash
cd frontend
npm run build
npm run backend
```

To share a team install over the network, set `SEQUENCE_BUILDER_HOST` to the address to listen on (`0.0.0.0` for every
address of the machine) when starting the backend, open the app at http://localhost:8720 on that machine and turn team
mode on there; until then it answers other machines nothing, and it answers them nothing again once team mode is off.
Put https in front of it, with a reverse proxy of your choice on the same machine, before anyone signs in from
another machine: without it, passwords and session cookies cross the network in the clear. The proxy keeps the Host
header the browser sent and sends `X-Forwarded-Proto` and `X-Forwarded-For`, which the backend trusts from 127.0.0.1
only: the cookie is then marked Secure, and wrong passwords are counted per real client address. The app ships no
proxy.

The saved products live in `backend/data/sequence-builder.db`, on your machine only; set `SEQUENCE_BUILDER_DB` to keep
the file elsewhere. A Self-doc study's or a teardown's video is kept in a `videos` folder beside that file, made with
the first video uploaded, while its study or teardown is open, and deleted when it is approved or saved; its stills are
kept in the database, as are a parts map's pictures. None of these is sent off the machine, except a parts map's
pictures by the AI draft once it is switched on and its notice confirmed (*Where data goes*). Set
`SEQUENCE_BUILDER_DEMO=1` for the public demo's mode (*The public demo*, below). `npm run test:e2e` builds the page and starts the real backend itself, with an empty database of
its own, so stop your own backend first. The two ports
are set in `.env.example`: copy it to `.env` at the repository's root to change them.

`backend/requirements*.txt` are generated from the `.in` files, in `backend/`, with
`uv pip compile requirements-dev.in --python-version 3.13 --universal --generate-hashes --exclude-newer "<two weeks ago>" -o requirements-dev.txt`
(and the same for `requirements.in`). `DOCS-SOURCES.md` lists every direct dependency in `frontend/package.json` and `backend/*.in` and its docs, as
`frontend/tests/unit/docs-sources.test.ts` checks.

### The public demo

`SEQUENCE_BUILDER_DEMO=1` puts the app in the public demo's mode (SPEC D1), in `backend/app/demo.py`. Nothing is kept:
the app opens no shared database (`SEQUENCE_BUILDER_DB` is not read), and each visitor works in a private copy, a SQLite
file of its own in a temporary folder outside every folder the app serves, made on the visitor's first call with both
sample sequences loaded and released, and named by a random cookie (HttpOnly, SameSite=Strict, Secure over https). What
one visitor saves, releases, exports or maps is in that copy and in no other visitor's. A copy unused for 30 minutes is
discarded, and a copy that has only been read (no change accepted yet) after 2 minutes unused. A new copy needs room
under 200 live copies: copies only read go first, the one used longest ago first; a copy holding changes is never
discarded to make room, so when every copy holds changes a new visitor gets 503 and the page says, in English and
Spanish, that the demo is full and to try again in a few minutes. A copy holds at most 50 MB, its database file and
anything else in its folder: SQLite's own page limit refuses a write past it, and a change to a copy already there is
refused, both with 507 and a message naming the limit (the agent's engineering choices of 2026-12-28, reversible at
`IDLE_SECONDS`, `READ_ONLY_IDLE_SECONDS`, `MAX_VISITORS` and `MAX_COPY_BYTES` there). A visitor whose copy was
discarded starts again in a fresh one, and the page says so when that copy held changes; calls sent at once with the
cookie of a copy this server discarded (the page sends some together) share one fresh copy for a few seconds, and a
cookie the server never made is never shared that way. When the server stops, the temporary folder goes with every copy in
it; a server killed outright leaves it to the system's own clean-up of temporary files. Video upload, the AI draft, team
mode, signing in and the account routes are refused there; parts maps are marked by hand, and their pictures live and
die with the visitor's copy. Every screen says "Public demo: nothing is kept. Run and export as many times as you like."
and that what a visitor loads or types goes to the demo's server, where other visitors don't see it.
In demo mode the app answers any name and any client address, since a hosted demo has a public name; a change sent from
another site or origin is still refused (`backend/app/gate.py`). Behind a proxy it reads `X-Forwarded-Proto` for the
cookie's Secure flag, and for nothing else.

To host it, install the backend's own requirements and the page's, build the page, and start the backend in demo mode
on the address and port the host gives (on many hosts `0.0.0.0` and the port in a `PORT` variable; use what yours
names), with https in front, in one worker process (`--workers 1`): the visitors' copies live in the server process,
so a host that sets `WEB_CONCURRENCY`, or more workers, would split each visitor's calls between processes that hold
different copies:

```bash
cd backend
uv venv .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements.txt
cd ../frontend
npm ci
npm run build
cd ../backend
SEQUENCE_BUILDER_DEMO=1 .venv/bin/python -m uvicorn --factory app.main:create_app --host 0.0.0.0 --port "$PORT" --workers 1
```

## Changing the format

This repository owns the format and the allowance rule. After changing the schema, an example, `sequence_file.py`
or `allowances.py` (allowed minutes per step, which ALB-SAM uses too), run `scripts/format-checksums.sh` and commit
`format/CHECKSUMS.sha256` with the change. A new invalid example also needs its expected message in
`backend/tests/test_sequence_file.py`. ALB-SAM keeps an exact copy of the checksummed files, `allowances.py`
included, and its tests compare its copy with this repository's checksum list.

## Licence

MIT. Made by Manuel Campos. The PDF export's font, Source Sans 3, is under the SIL Open Font License 1.1; its text is in
`backend/app/fonts/`.

---

# Sequence builder (español)

Arma y versiona secuencias de operaciones de manufactura: los pasos, su orden y sus tiempos. La aplicación se
construye por piezas: ya están la pantalla de inicio, la primera, donde un líder de línea elige un producto liberado
(cada uno en su versión liberada más nueva) y lee sus minutos permitidos por pieza, sus pasos en orden con sus minutos
permitidos y sus tres pasos más lentos por pieza marcados (un empate en el tercero marca todos los empatados; los pasos
por bulto quedan fuera), con la vista del cálculo a un toque y las demás pantallas a un toque en "Productos y editor de
pasos"; el formato del archivo de secuencia que comparte con
[ALB-SAM](https://github.com/ccmanuelf/alb-sam), la pantalla de productos y el editor de pasos, donde los pasos de la
versión mostrada se agregan, cambian, reordenan y quitan en una tabla (operación, fase, tipo de paso, predecesores y
minutos básicos) y se guardan como la siguiente versión. El lector del formato revisa cada guardado y nombra el paso
que rechaza. Cualquier versión se descarga como su archivo de secuencia, tal como se guardó. El botón Guía de la barra
de la aplicación abre la guía de uso: una sección breve por función, en inglés y en español. Cada versión guarda
además sus dos tolerancias, que se suman (personal y fatiga, 15 % al empezar, en cada paso; demora de máquina, 5 % al
empezar, en pasos de máquina); se cambian en el editor de pasos y se guardan como la siguiente versión. El backend
calcula los minutos permitidos de cada paso a partir de los minutos básicos y las tolerancias guardados, en
`backend/app/allowances.py`, y la página los muestra con la vista del cálculo, cada fórmula entre paréntesis. Un paso
también puede llevar minutos de máquina en marcha y una base de tiempo, por pieza o por bulto; un paso cuya base de
tiempo es por bulto queda fuera del total por pieza. Un paso puede medirse con MTM-1, MTM-SD, MTM-MEK o MTM-2: lleva
sus códigos, que se buscan en una biblioteca de un sistema de tiempos que usted carga (la aplicación no incluye
ninguna), y el backend calcula sus TMU y los minutos básicos del paso al nivel de ritmo de la versión, MTM100 o BSI 100,
y de nuevo en cada guardado. Un paso GSD también puede llevar códigos de costura, como S8MA (S, la longitud, una letra
de guía y una de paro), con su RPM, su densidad de puntada y su unidad de longitud; el backend calcula cada uno con la
fórmula de costura GSD al término de velocidad de la versión, por bandas de RPM o con el factor de alta velocidad, en
`backend/app/gsd.py`. Un paso BasicMOST lleva una fila de letras de parámetro y valores de índice, como
A1 B0 G1 A16 B6 P1 A16, con partes entre paréntesis y su frecuencia escrita `( ... ){4}` justo después del paréntesis;
cada índice debe estar en la escala de índices de la biblioteca BasicMOST que usted carga, sus letras deben
corresponder a un modelo de secuencia de esa biblioteca, y sus TMU son su suma de índices por 10, en
`backend/app/basic_most.py`. Un paso MODAPTS lleva códigos MODAPTS, como M3G1M2P2A4, cada uno en la tabla MODAPTS que
usted carga y con el valor del número entero que lleva; 1 MOD son 0,129 s y, por una regla propia de la aplicación,
decidida con el propietario el 2026-12-27, el nivel de ritmo se aplica a los MOD a través de sus TMU, a 0,036 s por
TMU, en `backend/app/modapts.py`. La sección
*Time-system libraries* de arriba describe el archivo de una biblioteca. Las celdas de fase, tipo de máquina y clase de puntada del editor de pasos se eligen de listas incluidas, y aceptan
un valor escrito fuera de ellas, como lo permite el formato: las fases por dominio de SPEC D5, tipos de máquina
genéricos y tipos de puntada por su número ISO 4915 (fuentes arriba). "Agregar de la biblioteca inicial" agrega un paso
de la biblioteca de pasos iniciales: pasos genéricos escritos con palabras propias a partir de los dos estudios de
muestra públicos de SPEC D4, cada uno con el SMV del estudio, marcado como estimación, con fase, tipo de paso y, donde
el estudio no nombra máquina, tipo de máquina estimados por la aplicación. Una entrada de lista se guarda con su nombre
en inglés y se muestra en el idioma de la pantalla. Como el SMV ya incluye sus tolerancias, por una regla propia de la
aplicación, decidida con el propietario el 2026-12-27 (reversible en `STARTER_FIGURE_IS_SMV`), un paso agregado
conserva su SMV como sus minutos permitidos: sus minutos básicos se calculan como SMV ÷ su factor de tolerancia, y se
guardan con la regla de cifras. Las notas del paso nombran su estudio. Las listas y la biblioteca se editan en "Listas y pasos iniciales", y cada edición se guarda como la
siguiente versión de esa lista. Todavía no se incluyen tiempos medidos en la biblioteca inicial: ninguno de los
registros propios del propietario (SPEC D5b).
"Importar de una calculadora", en el editor de pasos, lee un archivo de traspaso que guardó la calculadora de bordado,
de consumo de hilo o de arneses de tablero (enlaces arriba), en `backend/app/handoff.py`. El archivo no nombra ningún
producto, así que quien lo importa elige dónde queda cada línea: una línea de trabajo como paso nuevo, con método
calculadora, el nombre y la versión de la calculadora y el origen de la línea, o como minutos nuevos de un paso
importado de la misma calculadora; una línea de material en un paso o en ninguno, en la lista de materiales de la
versión; o dejarla fuera ("No se importa"), lo que nombra la nota de la versión. Los minutos de un paso importado son
de solo lectura, en la tabla y para el backend. Los de bordado son minutos básicos; los de arneses de tablero ya
incluyen su tolerancia, así que, por la regla de la aplicación (`HARNESS_FIGURE_IS_ALLOWED`), son los minutos
permitidos del paso y sus minutos básicos se calculan hacia atrás. Importar una corrida nueva guarda la siguiente
versión, y sus líneas de material reemplazan las anteriores de esa calculadora en los pasos donde quedan, y en ningún
paso solo cuando trae líneas sin paso. Quitar un paso quita sus líneas de material. Las líneas de material que se dan
para toda una orden se dividen entre sus piezas; los conos, hojas y bobinas de bordado se redondean hacia arriba para
la orden, así que por pieza resultan altos. Un
archivo con una clave de tarifa o costo, de otra calculadora o de una versión más nueva del formato de traspaso se
rechaza, nombrando la causa. El lector acepta los formatos de traspaso 1 y 2; el formato 2 agrega la respuesta de
capacidad de la propia calculadora (`capacity`), que se revisa (un objeto, sin tarifa ni costo) y aquí no se usa, porque
la capacidad le corresponde a ALB-SAM. Las calculadoras son complementos opcionales: el Sequence builder hace sus
propios cálculos sin ellas. Una vez importado el archivo de una calculadora, la matemática propia del Sequence builder
rige cualquier cálculo nuevo, y sus cifras pueden diferir de las de la calculadora porque puede considerar variables,
casos y escenarios que la calculadora no contempla; eso no quiere decir que la calculadora esté mal. Sin ningún producto
liberado, la pantalla de inicio ofrece las dos camisetas de muestra de
SPEC D4, que se cargan con un toque (`backend/app/samples.py`): los pasos de cada estudio, tomados de la primera versión
de la biblioteca inicial, medidos por estimación, cada uno con el SMV del estudio como sus minutos permitidos con las
tolerancias por defecto, guardados como versión 1, liberada; sus minutos permitidos por pieza son 6,8400025 y
16,080015, los 6,840 y 16,08 de los estudios a sus decimales. La pantalla de inicio y la de una versión exportan la
versión como CSV, XLSX o PDF (`backend/app/exports.py`), con encabezados en el idioma de la pantalla (la de inicio
también ofrece el archivo de secuencia como JSON): cada paso con su sistema o método, minutos básicos, factor de
tolerancia y minutos permitidos, el total por pieza y el nivel de ritmo, el término de velocidad y las tolerancias de
la versión, cada cifra la misma que da la ruta de minutos. CSV y XLSX escriben las cifras con punto decimal (una hoja de
cálculo configurada con coma decimal puede necesitar que su importación use punto); el PDF usa la marca decimal de su
idioma. El "Estudio Self-doc" de una versión mide uno de sus pasos (cualquiera menos uno de calculadora) con un video grabado con la cámara del propio teléfono y subido por el navegador (`backend/app/studies.py`): un archivo MP4, MOV o WebM de hasta 1 GB (un límite puesto en esta pieza, reversible en `MAX_VIDEO_BYTES`); cualquier otro tipo se rechaza nombrándolo. Al reproducirlo se marca el inicio de cada ciclo y la última marca cierra el último ciclo, así que la cantidad fija de 10 ciclos (SPEC D7), que puede subirse, lleva 11 marcas; las lecturas son los intervalos entre marcas, y cada marca guarda una imagen fija, tomada en el navegador como un JPEG pequeño, así que cada ciclo tiene la de su inicio, y una cantidad subida después de la última marca encuentra ahí la del ciclo siguiente. Cuando las lecturas tienen una dispersión amplia la aplicación avisa sin bloquear: la prueba es el número de observaciones para 95 % de confianza y ±5 % de exactitud, N' = ((40 × √((N × Σx²) − (Σx × Σx))) ÷ (Σx))², con aviso cuando N' supera los N ciclos tomados (fuente arriba), y ofrece N' ciclos, redondeados hacia arriba, o aprobar con la etiqueta "dispersión amplia". Una calificación por estudio, lento, normal o rápido, leída como 90, 100 o 110, normal por defecto (SPEC D6), con ciclos calificados aparte donde haga falta; la guía de la calificación es en palabras, pues todavía no hay clips que incluir. Los minutos básicos son la media de las lecturas, cada una por su calificación ÷ 100. Aprobar guarda la siguiente versión, basada en la estudiada, con ese paso medido (método cronometrado, sus lecturas contadas, sus minutos básicos del estudio); luego el video se borra, y las marcas, las calificaciones y las imágenes fijas se quedan con el estudio, sin cambiar nunca más. Un estudio abierto puede descartarse en su lugar, tras una pregunta, lo que borra su video, sus marcas, sus calificaciones y sus imágenes fijas; uno aprobado no. Al arrancar, la aplicación quita cualquier carga parcial que un fallo o una parada dejó en la carpeta de videos. El video se guarda en una carpeta `videos` junto a la base de datos mientras el estudio está abierto; nada sale de la máquina. `SEQUENCE_BUILDER_DEMO=1` pone el modo de la demostración pública, que desactiva la carga de videos y el borrador con IA; ahí los mapas de partes se marcan a mano.

El "Despiece" convierte una muestra sobre la mesa en pasos en borrador (SPEC S5), en `backend/app/teardowns.py`, desde la vista de una versión (sus costuras se suman a la siguiente versión) o desde la pantalla de productos (forman la versión 1 de un producto nuevo). El supervisor o el planificador graba el despiece con la cámara del propio teléfono, midiendo cada costura antes de descoserla, y sube el video con la misma carga del estudio Self-doc; al reproducirlo se marca cada costura, que guarda una imagen fija. Para cada costura se escribe el nombre del paso y su fase, la longitud medida con su unidad, in o cm, sin valor por defecto, las RPM, la densidad de puntada, la guía y el paro que toma la fórmula GSD, y se elige el manejo que agrega de la biblioteca GSD más reciente y de los pasos de la biblioteca inicial que no son de máquina (manuales y de manejo de bultos: un paso inicial de máquina es una operación cosida completa, que contaría la costura dos veces). Sus minutos básicos en borrador son la fórmula de costura GSD con el código S(longitud)(guía)(paro), con los códigos de manejo de la biblioteca GSD, calculados por la misma función que los códigos de un paso GSD, más el SMV de cada paso inicial ÷ el factor de tolerancia de su propio tipo, por la regla de cifras. Guardar agrega cada costura como paso de costura con la etiqueta derivado (un paso GSD, de máquina, cuyos códigos y datos de costura se calculan de nuevo al guardar), seguido de un paso por cada paso inicial de manejo que agrega, hecho como lo hace "Agregar de la biblioteca inicial" (una estimación del tipo propio del paso inicial, sus minutos básicos calculados desde su SMV, con notas que nombran el estudio, el paso y la costura), de modo que cada uno conserva su propio factor de tolerancia; todos por pieza, sin predecesores, numerados después del último paso de la versión; luego el video se borra, y las costuras y las imágenes fijas se quedan, sin cambiar nunca más. Un despiece abierto puede descartarse, tras una pregunta. El ejemplo de la guía usa cifras inventadas, pues las respuestas conocidas de SPEC.md no tienen una fila GSD. El video de un despiece también se guarda en la carpeta `videos` mientras está abierto, y el modo de la demostración pública tampoco inicia despieces.

El "Revelado de anatomía" convierte imágenes de un producto o páginas de su ficha técnica, sin muestra, en pasos en borrador (SPEC S6), en `backend/app/anatomy.py`, desde la vista de una versión (los pasos de sus partes se suman a la siguiente versión) o desde la pantalla de productos ("Revelado de anatomía de un producto nuevo", la versión 1 de un producto nuevo). El planificador sube imágenes PNG o JPEG, revisadas por sus primeros bytes; la página primero reduce una imagen de más de 1600 px por lado, o por encima del límite, a 1600 px en su lado más largo como JPEG de calidad 0,7, la de las imágenes fijas (`PICTURE_SIDE` en `frontend/src/lib/anatomy.ts`), y el backend toma hasta 2 MB por imagen y hasta 20 por mapa (límites puestos en esta pieza, reversibles en `MAX_PICTURE_BYTES` y `MAX_PICTURES`); un PDF se rechaza nombrándolo, pues dibujar un recuadro sobre una página necesita un renderizador de páginas que la aplicación no tiene, así que una página entra guardada como imagen. Sobre una imagen el planificador arrastra un recuadro por cada parte (o marca la imagen completa), la nombra (dos partes de un mapa no pueden compartir nombre, comparado sin espacios en los extremos y sin distinguir mayúsculas) y elige su fase y los pasos de biblioteca que lleva: pasos de la biblioteca inicial más reciente y códigos de la biblioteca más reciente cargada de cada sistema con códigos (una biblioteca BasicMOST lista modelos de secuencia, no pasos, así que no ofrece ninguno). Los minutos básicos de un paso inicial se calculan desde su SMV como lo hace "Agregar de la biblioteca inicial"; los de un código, con su sistema, por la función por la que pasan los códigos de un paso. Guardar agrega un paso en borrador por cada paso elegido, con la etiqueta estimado, en la fase de la parte, por pieza, sin predecesores, numerado después del último paso de la versión: uno inicial como lo agrega "Agregar de la biblioteca inicial", uno de biblioteca como paso de su sistema con ese único código, de tipo manual (decisión del agente, reversible en `anatomy.draft_steps`); las notas de cada paso nombran su parte y su estudio o biblioteca. El mapa (sus imágenes, el recuadro y el nombre de cada parte y los op_id de sus pasos) queda entonces fijo con la versión, en la base de datos, nunca en una carpeta que la aplicación sirva. Un "Despiece" posterior de esa versión, o de una basada en ella, puede nombrar en cada costura la parte que corrige: al guardarlo, los pasos estimados de esa parte que sigan en la versión se reemplazan por los pasos derivados de la costura (un paso que nombraba a uno de ellos como predecesor nombra a los nuevos), y el mapa registra qué despiece corrigió qué parte y en qué versión. Un mapa abierto puede descartarse con sus imágenes. La demostración pública marca las partes a mano como cualquier instalación (SPEC S6, D8); ahí solo el borrador con IA está desactivado.

El borrador con IA (SPEC D8) está desactivado por defecto. Solo corre cuando un PowerUser o un Admin lo activó en "Configuración", en la pantalla de productos, el mapa de partes mostró su aviso y el usuario lo confirmó (se registra con su hora y se borra al desactivarlo), la instalación no es la demostración pública y el ejecutable `claude` de Claude Code se encuentra en el PATH. Antes de cada borrador corre `claude auth status --json`, una lectura de la sesión guardada de la CLI, y se niega nombrando la causa salvo que esa sesión cobre una suscripción de Claude: sesión iniciada, `authMethod` `claude.ai` u `oauth_token`, `apiProvider` `firstParty`, sin `apiKeySource` y, con `claude.ai`, un `subscriptionType` (`anatomy.subscription_refusal`, el único lugar donde se escriben estas revisiones). Luego corre esa CLI una vez, en modo de impresión con salida JSON, con `--setting-sources ""` para que no se cargue ningún `settings.json` de usuario, proyecto o local (su bloque `env` o un `apiKeyHelper` podrían pasar la CLI a cobro por API), solo con la herramienta Read, permitida solo dentro de la carpeta temporal por su ruta resuelta, sin servidores MCP y con un límite de 300 segundos (puesto en esta pieza, en `AI_TIMEOUT_SECONDS`; sus opciones están en `cli_command`), en una carpeta temporal nueva con copias de las imágenes del mapa y nada más. Pasado el límite, la CLI se detiene con todos los procesos que inició (su grupo de procesos o, en Windows, `taskkill /T /F`). Su entorno pasa solo las variables que nombra `CHILD_ENV` y nunca `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX` ni ninguna variable `ANTHROPIC_*` o `AWS_*`. La instrucción lista los id y nombres de los pasos que una parte puede llevar y pide partes, cada una con nombre, imagen, recuadro e id de pasos de esa lista; la respuesta se lee de forma estricta, y un id que no está en la lista, un recuadro mal formado o un campo no pedido se rechaza nombrándolo. Las partes del borrador vuelven a la página, marcadas como del borrador con IA, para que el usuario las revise, edite y guarde: el borrador no guarda nada por sí solo, y un paso guardado a partir de él dice en sus notas que su parte vino de un borrador con IA que el usuario revisó. Adónde van los datos: nada sale de la máquina por defecto (la demostración pública es la excepción por diseño, pues corre en un servidor y lo que un visitante cargue o escriba se envía a ese servidor); el borrador con IA, una vez activado y confirmado su aviso, envía las imágenes del mapa y su instrucción a Anthropic mediante la CLI de Claude Code, y solo con una sesión de suscripción de Claude: la propia revisión de sesión de la CLI debe informarla antes de enviar nada, el borrador no carga ningún `settings.json` y su entorno no lleva clave de API ni variable de otro proveedor, así que no agrega cobro por API. La demostración pública nunca llama a la IA (`SEQUENCE_BUILDER_DEMO=1` desactiva el interruptor, el borrador con IA y la carga de videos); ahí los mapas de partes se marcan a mano y sus imágenes se quedan en la copia propia del visitante, en la máquina de la demostración, y se descartan con ella.

El modo de equipo y los roles (SPEC AC7) están en `backend/app/access.py` y `backend/app/accounts.py`. En modo
individual, el predeterminado, la aplicación corre en la máquina de su usuario sin inicio de sesión, y ese único usuario
es Admin. Una sola tabla de permisos asigna a cada ruta el menor de cuatro roles que puede llamarla, y se revisa antes de
que la ruta corra: un Lector abre y revisa (la portada, las versiones, el cálculo, las exportaciones); un Creador además
hace y edita borradores, estudios, despieces, mapas de partes e importaciones (guardar siempre guarda un borrador); un
PowerUser además libera versiones (SPEC D2), carga las muestras (que se guardan liberadas) y cambia lo que otros usan
(bibliotecas, listas integradas, el interruptor del borrador con IA); un Admin además administra las cuentas y activa o
desactiva el modo de equipo. Aprobar un estudio y guardar un despiece o un mapa de partes guardan un borrador, así que
sus responsables por omisión, el supervisor y el planificador, necesitan una cuenta de Creador. La aplicación no arranca
mientras una ruta no tenga entrada en la tabla. En "Modo de equipo y cuentas", en la pantalla de productos, un Admin
activa el modo de equipo nombrando primero su propia cuenta y contraseña, para no quedarse fuera; luego crea cuentas con
un rol, cambia roles, restablece contraseñas y desactiva cuentas, que nunca se borran; el último Admin activo conserva
el rol. La contraseña es el único factor, así que tiene al menos 15 caracteres (NIST SP 800-63B-4, §3.1.1.2,
https://pages.nist.gov/800-63-4/sp800-63b.html, consultado el 2026-12-27) y se guarda solo como hash scrypt con sal, de
la biblioteca estándar de Python, con N = 2^14, r = 8, p = 1 (los parámetros para inicio de sesión interactivo del
artículo de Percival sobre scrypt, https://www.tarsnap.com/scrypt/scrypt.pdf, consultado el 2026-12-28), comparado en
tiempo constante. Iniciar sesión abre una sesión del lado del servidor en una cookie HttpOnly y SameSite=Strict, Secure
cuando la aplicación se sirve por https; por decisiones de ingeniería del agente del 2026-12-28, reversibles en
`accounts.py`, dura 12 horas o hasta cerrar sesión; las contraseñas equivocadas se cuentan por nombre y dirección del
cliente, y tras 3 para un nombre desde una dirección, o 10 desde una dirección entre todos los nombres, cada intento
siguiente desde esa dirección espera 2 segundos, el doble cada vez, hasta 5 minutos, y una cuenta se olvida una hora
después de su último intento equivocado. Una contraseña correcta desde otra dirección no espera, así que nadie puede
dejar fuera a una cuenta adivinando, y la contraseña correcta de una cuenta desactivada recibe la misma respuesta que
una equivocada. En modo individual la aplicación solo responde a su propia máquina: se rechaza una solicitud desde otra
dirección, o que nombre la aplicación con algo distinto de localhost, 127.0.0.1 o [::1] en su propio puerto, así que
una página de otro sitio, o una que apunte su propio nombre a esta máquina, no puede actuar como el Admin; en ambos
modos se rechaza un cambio (POST, PUT, PATCH, DELETE) enviado desde otro sitio u otro origen (`backend/app/gate.py`).
Para compartir una instalación de equipo por la red, ponga en `SEQUENCE_BUILDER_HOST` la dirección donde escuchar
(`0.0.0.0` para todas las de la máquina) al iniciar el backend, abra la aplicación en http://localhost:8720 en esa
máquina y active ahí el modo de equipo; hasta entonces no responde nada a otras máquinas, y tampoco una vez desactivado.
Ponga https delante, con un proxy inverso de su elección en la misma máquina, antes de que alguien inicie sesión desde
otra máquina: sin él, las contraseñas y las cookies de sesión cruzan la red en claro. El proxy conserva el encabezado
Host que envió el navegador y envía `X-Forwarded-Proto` y `X-Forwarded-For`, que el backend acepta solo desde
127.0.0.1: así la cookie se marca Secure y las contraseñas equivocadas se cuentan por la dirección real del cliente.
La aplicación no incluye un proxy. La página oculta lo que un rol no puede usar, y el backend lo rechaza de
todos modos. El puesto de ingeniero, desactivado por omisión y a cargo del Admin, solo nombra al ingeniero junto al
supervisor como responsable de un estudio Self-doc (SPEC S4); no cambia ningún permiso. La demostración pública se
queda en modo individual y rechaza el inicio de sesión y todas las rutas de cuentas. Las cuentas y las sesiones se quedan en la base de datos local: nada de ellas sale de la
máquina.
La demostración pública (SPEC D1, `backend/app/demo.py`): `SEQUENCE_BUILDER_DEMO=1` pone su modo. No se guarda nada:
la aplicación no abre ninguna base de datos compartida (no lee `SEQUENCE_BUILDER_DB`), y cada visitante trabaja en una
copia privada, un archivo SQLite propio en una carpeta temporal fuera de toda carpeta que la aplicación sirve, creada en
su primera llamada con las dos secuencias de muestra cargadas y liberadas, y nombrada por una cookie aleatoria
(HttpOnly, SameSite=Strict, Secure con https). Lo que un visitante guarda, libera, exporta o mapea está en esa copia y
en la de ningún otro visitante. Una copia sin uso durante 30 minutos se descarta, y una que solo se ha leído (sin
ningún cambio aceptado) tras 2 minutos sin uso. Una copia nueva necesita lugar bajo 200 copias vivas: primero se van
las que solo se han leído, la usada hace más tiempo primero; una copia con cambios nunca se descarta para hacer lugar,
así que cuando todas tienen cambios un visitante nuevo recibe 503 y la página dice, en inglés y en español, que la
demostración está llena y que lo intente de nuevo en unos minutos. Una copia guarda como máximo 50 MB, su archivo de
base de datos y todo lo demás en su carpeta: el propio límite de páginas de SQLite rechaza una escritura que lo pase, y
un cambio a una copia que ya llegó se rechaza, ambos con 507 y un mensaje que nombra el límite (decisiones de ingeniería
del agente del 2026-12-28, reversibles en `IDLE_SECONDS`, `READ_ONLY_IDLE_SECONDS`, `MAX_VISITORS` y
`MAX_COPY_BYTES`). Un visitante cuya copia se descartó empieza de nuevo en una copia nueva, y la página se lo dice
cuando esa copia tenía cambios; las llamadas enviadas a la vez con la cookie de una copia que este servidor descartó (la
página envía algunas juntas) comparten una sola copia nueva durante unos segundos, y una cookie que el servidor nunca
creó nunca se comparte así. Al detenerse el servidor, la carpeta temporal se va con todas sus copias; un servidor terminado a la
fuerza la deja a la limpieza de archivos temporales del propio sistema. Ahí se rechazan la carga de videos, el
borrador con IA, el modo de equipo, el inicio de sesión y las rutas de cuentas; los mapas de partes se marcan a mano, y
sus imágenes viven y se van con la copia del visitante. Cada pantalla dice "Demostración pública: no se guarda nada.
Calcule y exporte cuantas veces quiera." y que lo que un visitante cargue o escriba se envía al servidor de la
demostración, donde otros visitantes no lo ven. En este modo la aplicación responde a cualquier nombre y a cualquier dirección
de cliente, pues una demostración alojada tiene un nombre público; un cambio enviado desde otro sitio u otro origen se
sigue rechazando (`backend/app/gate.py`). Detrás de un proxy lee `X-Forwarded-Proto` para la marca Secure de la cookie,
y para nada más.

Para alojarla, instale los requisitos propios del backend y los de la página, construya la página e inicie el backend
en modo de demostración en la dirección y el puerto que da el servicio de alojamiento (en muchos, `0.0.0.0` y el
puerto de una variable `PORT`; use lo que nombre el suyo), con https delante, en un solo proceso de trabajo
(`--workers 1`): las copias de los visitantes viven en el proceso del servidor, así que un servicio que fije
`WEB_CONCURRENCY`, o más procesos, repartiría las llamadas de cada visitante entre procesos con copias distintas:

```bash
cd backend
uv venv .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements.txt
cd ../frontend
npm ci
npm run build
cd ../backend
SEQUENCE_BUILDER_DEMO=1 .venv/bin/python -m uvicorn --factory app.main:create_app --host 0.0.0.0 --port "$PORT" --workers 1
```

El Sequence builder funciona por sí solo; es la primera aplicación de un conjunto de herramientas, y "Funciona con las
otras aplicaciones", al pie de la pantalla de inicio, nombra las demás: qué agrega cada una, qué archivo traer o llevar
y dónde obtenerla. La cadena: [ALB-SAM](https://github.com/ccmanuelf/alb-sam) balancea la línea con el archivo de
secuencia de una versión liberada; el VSM builder mapea el flujo de valor desde el balance de ALB-SAM, o desde un
archivo de secuencia si no hay balance; el Layout builder y el Line simulator toman cada uno una secuencia, un balance o
un mapa VSM. El VSM builder, el Layout builder y el Line simulator están planeados, sin publicar, así que la
aplicación los muestra sin enlace. Las calculadoras de
bordado, consumo de hilo y arneses de tablero son complementos opcionales cuyos archivos de traspaso entran por
"Importar de una calculadora"; el Sequence builder no lee ningún archivo de la calculadora de
[sala de corte](https://github.com/ccmanuelf/cutting-room-calculator). Precedencia: la aplicación que lee un archivo
aplica sus propios cálculos desde entonces, así que sus cifras pueden diferir de las de la aplicación que escribió el
archivo; ninguna está mal.

Qué hará y cómo se revisa está en [`SPEC.md`](SPEC.md) (en inglés).

- `format/sequence-v1.schema.json`: el formato, como JSON Schema.
- `format/examples/`: ejemplos completos y archivos que un lector debe rechazar; sus valores son inventados.
- `backend/app/sequence_file.py`: lee, revisa y escribe el archivo.

El archivo guarda minutos básicos y la configuración; cada lector calcula los minutos permitidos a partir de
ella. Los productos se guardan como versiones numeradas en `backend/data/sequence-builder.db`, solo en su
máquina; una versión guardada nunca se edita. Instalación, uso y pruebas: los comandos de arriba. Licencia MIT. Hecho por Manuel Campos.
