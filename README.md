# Sequence builder

Build and version manufacturing operation sequences: the steps, their order and their times.
The app is being built in pieces, in the order the build plan sets. So far: the shared sequence file format; the
products screen, where a product is saved as numbered versions in a local database; and the step editor, where the
steps of the version shown are added, changed, reordered and removed in a grid (operation, phase, kind of step,
predecessors and basic minutes), then saved as the next version. A saved version is never edited: a change saves the
next number, based on the version it came from. The format's reader checks every save and names the step it refuses.
Any version downloads as its sequence file, exactly as it was stored. The Guide button in the app bar opens the User
Guide: one short section per feature, in English and Spanish. Each version also holds its two allowances, added on
(personal and fatigue, 15% to start, on every step; machine delay, 5% to start, on machine steps), changed in the
step editor and saved as the next version; the backend works out each step's allowed minutes from the stored basic
minutes and allowances, in `backend/app/allowances.py`, and the page shows them with the math view, every formula
bracketed. A step can also carry machine run minutes and a time basis, per piece or per bundle; a step whose time basis
is per bundle stays out of the total per piece. Time systems and the starter library come next. What the app will do,
and how it is checked, is in [`SPEC.md`](SPEC.md).

## The sequence file

One JSON file holds one saved version of one product's sequence. The Sequence builder writes it and
[ALB-SAM](https://github.com/ccmanuelf/alb-sam), the line balancing app, reads it.

- `format/sequence-v1.schema.json` is the format, as a JSON Schema (draft 2020-12).
- `format/examples/valid/` holds two full examples; `format/examples/invalid/` holds files a reader must refuse.
  The values in `format/examples/` are made up to show the format; none of them was measured.
- `backend/app/sequence_file.py` reads, checks and writes the file. Beyond the schema it checks that each
  `op_id` and phase key appears once, that every phase and predecessor named exists, that predecessors form no
  loop, and that numbers are finite and dates carry a time zone.

The file stores basic minutes and the settings (pace level, speed term, allowances). Readers work out allowed
minutes from those settings; the format has no field for allowed minutes.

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

The saved products live in `backend/data/sequence-builder.db`, on your machine only; set `SEQUENCE_BUILDER_DB` to keep
the file elsewhere. `npm run test:e2e` builds the page and starts the real backend itself, with an empty database of
its own, so stop your own backend first. The two ports
are set in `.env.example`: copy it to `.env` at the repository's root to change them.

`backend/requirements*.txt` are generated from the `.in` files, in `backend/`, with
`uv pip compile requirements-dev.in --python-version 3.13 --universal --generate-hashes --exclude-newer "<two weeks ago>" -o requirements-dev.txt`
(and the same for `requirements.in`). `DOCS-SOURCES.md` lists every direct dependency in `frontend/package.json` and `backend/*.in` and its docs, as
`frontend/tests/unit/docs-sources.test.ts` checks.

## Changing the format

This repository owns the format and the allowance rule. After changing the schema, an example, `sequence_file.py`
or `allowances.py` (allowed minutes per step, which ALB-SAM uses too), run `scripts/format-checksums.sh` and commit
`format/CHECKSUMS.sha256` with the change. A new invalid example also needs its expected message in
`backend/tests/test_sequence_file.py`. ALB-SAM keeps an exact copy of the checksummed files, `allowances.py`
included, and its tests compare its copy with this repository's checksum list.

## Licence

MIT. Made by Manuel Campos.

---

# Sequence builder (español)

Arma y versiona secuencias de operaciones de manufactura: los pasos, su orden y sus tiempos. La aplicación se
construye por piezas: ya están el formato del archivo de secuencia que comparte con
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
tiempo es por bulto queda fuera del total por pieza. Los sistemas de tiempos y la biblioteca inicial llegan después.
Qué hará y cómo se revisa está en [`SPEC.md`](SPEC.md) (en inglés).

- `format/sequence-v1.schema.json`: el formato, como JSON Schema.
- `format/examples/`: ejemplos completos y archivos que un lector debe rechazar; sus valores son inventados.
- `backend/app/sequence_file.py`: lee, revisa y escribe el archivo.

El archivo guarda minutos básicos y la configuración; cada lector calcula los minutos permitidos a partir de
ella. Los productos se guardan como versiones numeradas en `backend/data/sequence-builder.db`, solo en su
máquina; una versión guardada nunca se edita. Instalación, uso y pruebas: los comandos de arriba. Licencia MIT. Hecho por Manuel Campos.
