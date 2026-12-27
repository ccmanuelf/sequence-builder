// The Anatomy reveal on the page (SPEC S6, D8). The page holds each part as the user marks it: a box drawn on one
// picture, its name, phase and picks. Every figure comes back from the backend (backend/app/anatomy.py), the one place
// they are worked out; the page only turns a drag on a picture into a box and a box into what it shows.
import type { AnatomyPart, PartBox, PartDetails, PickOption } from '@/lib/api'
import { nameIn } from '@/lib/lists'

// A part as the editor holds it. Its phase is blank until picked.
export interface PartForm {
  name: string
  phase: string
  picture: number
  box: PartBox
  picks: string[]
  ai: boolean
}

// The smallest box a drag makes, as a fraction of the picture: a click with no drag makes no part.
export const MIN_BOX = 0.01

const clamp = (value: number) => Math.min(1, Math.max(0, value))
// Fractions kept to 4 places, a hundredth of a percent: what a drag on a screen can tell apart.
const round = (value: number) => Math.round(value * 10000) / 10000

// The box a drag from `start` to `end` makes on a picture of `width` × `height` pixels, both points in pixels from its
// top left corner, as fractions of the picture, inside it; null when it is too small to be a part.
export function boxFromDrag(start: { x: number, y: number }, end: { x: number, y: number }, width: number, height: number): PartBox | null {
  if (!(width > 0 && height > 0))
    return null
  const x1 = clamp(Math.min(start.x, end.x) / width)
  const y1 = clamp(Math.min(start.y, end.y) / height)
  const x2 = clamp(Math.max(start.x, end.x) / width)
  const y2 = clamp(Math.max(start.y, end.y) / height)
  const box = { x: round(x1), y: round(y1), w: round(x2 - x1), h: round(y2 - y1) }
  if (box.w < MIN_BOX || box.h < MIN_BOX)
    return null
  // Rounding never takes the box past the picture's edge.
  return { ...box, w: Math.min(box.w, round(1 - box.x)), h: Math.min(box.h, round(1 - box.y)) }
}

// A box's edges as percentages, for its position on the picture and its fields.
export function percentOf(box: PartBox) {
  return { left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.w * 100}%`, height: `${box.h * 100}%` }
}

// A box with one field typed as a percentage; null when the text is not a number. The backend checks the box.
export function withPercent(box: PartBox, field: keyof PartBox, text: string): PartBox | null {
  const value = Number(text.trim().replace(',', '.'))
  if (text.trim() === '' || !Number.isFinite(value))
    return null
  return { ...box, [field]: round(value / 100) }
}

export const percentText = (fraction: number) => String(round(fraction * 100))

// The form for a part kept by the backend, or drafted by the AI (no phase yet).
export function formOf(part: AnatomyPart | PartDetails): PartForm {
  return { name: part.name, phase: part.phase ?? '', picture: part.picture, box: { ...part.box }, picks: [...part.picks], ai: part.ai }
}

// The parts as sent: a blank phase is sent as none, which the backend keeps and the save asks for.
export function partsOf(forms: PartForm[]): PartDetails[] {
  return forms.map(form => ({ name: form.name, phase: form.phase === '' ? null : form.phase, picture: form.picture, box: form.box, picks: form.picks, ai: form.ai }))
}

// A pick's name in the language on screen: a starter step by its name, a library code by its system, code and
// description.
export function pickName(option: PickOption | undefined, id: string, locale: string) {
  if (!option)
    return id
  return option.from === 'starter' ? nameIn(option, locale) : `${option.system} ${option.key} · ${option.en}`
}

// A picture's longest side on upload, and the JPEG quality it is drawn at when it has to shrink: 1600 pixels keeps a
// tech pack's labels and a part's seams readable, and 0.7 is the stills' quality (src/lib/still.ts). The backend's
// limit per picture (backend/app/anatomy.py, MAX_PICTURE_BYTES) is set to match. The agent's call, 2026-12-27,
// reversible here.
export const PICTURE_SIDE = 1600
export const PICTURE_QUALITY = 0.7

// The size a picture of `width` × `height` pixels is drawn at: its longest side at most PICTURE_SIDE, never enlarged.
export function pictureSize(width: number, height: number) {
  const scale = Math.min(1, PICTURE_SIDE / Math.max(1, width, height))
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) }
}

export interface Decoded { width: number, height: number, draw: (context: CanvasRenderingContext2D, width: number, height: number) => void, close?: () => void }

async function decodeInBrowser(file: Blob): Promise<Decoded | null> {
  if (typeof createImageBitmap !== 'function')
    return null
  const bitmap = await createImageBitmap(file)
  return { width: bitmap.width, height: bitmap.height, draw: (context, width, height) => context.drawImage(bitmap, 0, 0, width, height), close: () => bitmap.close() }
}

function encode(decoded: Decoded): Promise<Blob> {
  const size = pictureSize(decoded.width, decoded.height)
  const canvas = document.createElement('canvas')
  canvas.width = size.width
  canvas.height = size.height
  const context = canvas.getContext('2d')
  if (!context)
    return Promise.reject(new Error('no canvas'))
  // A PNG's transparent parts are white in the JPEG, as on paper: every channel of every pixel at its full value, laid
  // under the picture (pixel data, not a color of the page's design, which tokens.css alone sets).
  const paper = context.createImageData(size.width, size.height)
  paper.data.fill(255)
  context.putImageData(paper, 0, 0)
  decoded.draw(context, size.width, size.height)
  return new Promise((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('no picture')), 'image/jpeg', PICTURE_QUALITY))
}

// The picture as it is uploaded: kept as it is when its longest side is at most PICTURE_SIDE and it is within
// `maxBytes`; otherwise drawn down to PICTURE_SIDE as a JPEG. A file the browser cannot read as a picture (a PDF, say)
// goes as it is, so the backend refuses it by name.
export async function shrinkPicture(file: Blob, maxBytes: number, decode: (file: Blob) => Promise<Decoded | null> = decodeInBrowser): Promise<Blob> {
  let decoded: Decoded | null
  try {
    decoded = await decode(file)
  }
  catch {
    return file
  }
  if (!decoded)
    return file
  try {
    if (Math.max(decoded.width, decoded.height) <= PICTURE_SIDE && file.size <= maxBytes)
      return file
    return await encode(decoded)
  }
  finally {
    decoded.close?.()
  }
}
