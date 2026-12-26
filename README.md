# Sequence builder

Build and version manufacturing operation sequences: the steps, their order and their times.
This repository is at its first piece, the shared sequence file format; the app itself comes in later pull requests.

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

## Run the tests

```bash
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install --require-hashes -r backend/requirements-dev.txt
backend/.venv/bin/python -m pytest backend
```

Python 3.13. `backend/requirements*.txt` are generated from the `.in` files with
`uv pip compile requirements-dev.in --python-version 3.13 --generate-hashes -o requirements-dev.txt` (and the
same for `requirements.in`), run in `backend/`; install with `--require-hashes`.

## Changing the format

This repository owns the format. After changing the schema, an example or `sequence_file.py`, run
`scripts/format-checksums.sh` and commit `format/CHECKSUMS.sha256` with the change. A new invalid example also
needs its expected message in `backend/tests/test_sequence_file.py`. ALB-SAM keeps an exact copy of the
checksummed files, and its tests compare its copy with this repository's checksum list.

## Licence

MIT. Made by Manuel Campos.

---

# Sequence builder (español)

Arma y versiona secuencias de operaciones de manufactura: los pasos, su orden y sus tiempos. Este repositorio
va en su primera pieza, el formato del archivo de secuencia que comparte con
[ALB-SAM](https://github.com/ccmanuelf/alb-sam); la aplicación llega en pull requests posteriores.

- `format/sequence-v1.schema.json`: el formato, como JSON Schema.
- `format/examples/`: ejemplos completos y archivos que un lector debe rechazar; sus valores son inventados.
- `backend/app/sequence_file.py`: lee, revisa y escribe el archivo.

El archivo guarda minutos básicos y la configuración; cada lector calcula los minutos permitidos a partir de
ella. Pruebas: los tres comandos de arriba. Licencia MIT. Hecho por Manuel Campos.
