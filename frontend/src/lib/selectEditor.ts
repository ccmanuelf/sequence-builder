// A grid cell editor that is a plain <select>, with its options in groups: the phase lists come in domains, as on the
// new product form. AG Grid Community's own list editor has no groups, and a native select is read by screen readers
// and keyboards as one. Picking an option ends the edit.
//
// Where a cell also takes a value typed outside its list (`other`), the select ends with an option that turns it into
// a text box; Enter then ends the edit, and the text is read by `other.read`. A cell whose value is not one of the
// options opens as that text box, holding the value.

import type { ICellEditorComp, ICellEditorParams } from 'ag-grid-community'

export interface SelectGroup {
  label?: string
  options: { value: string, label: string }[]
}

export interface SelectEditorParams {
  /** The groups, read when the editor opens, so they follow the language on screen. */
  groups: () => SelectGroup[]
  /** The disabled first option shown while nothing is picked. */
  placeholder: () => string
  /** The select's accessible name. */
  label: () => string
  /** The cell's value as one of the options' values, where it is written another way (another language). */
  current?: (value: unknown) => string
  /** A value typed outside the list: the option that opens the text box, the box's name, and how its text is read. */
  other?: { option: () => string, label: () => string, read: (text: string) => string }
}

export const OTHER = '\u0000other'

export class SelectEditor implements ICellEditorComp {
  private wrap!: HTMLElement
  private select!: HTMLSelectElement
  private input: HTMLInputElement | null = null
  private params!: ICellEditorParams & SelectEditorParams

  init(params: ICellEditorParams & SelectEditorParams) {
    this.params = params
    const wrap = document.createElement('div')
    wrap.className = 'grid-select-wrap'
    const select = document.createElement('select')
    select.className = 'grid-select'
    select.setAttribute('aria-label', params.label())
    const blank = new Option(params.placeholder(), '')
    blank.disabled = true
    select.append(blank)
    const values = new Set<string>()
    for (const group of params.groups()) {
      const parent = group.label ? Object.assign(document.createElement('optgroup'), { label: group.label }) : select
      for (const option of group.options) {
        parent.append(new Option(option.label, option.value))
        values.add(option.value)
      }
      if (parent !== select)
        select.append(parent)
    }
    if (params.other)
      select.append(new Option(params.other.option(), OTHER))
    const value = params.current ? params.current(params.value) : (params.value == null ? '' : String(params.value))
    wrap.append(select)
    this.wrap = wrap
    this.select = select
    if (params.other && value !== '' && !values.has(value))
      this.typeInstead(value)
    else
      select.value = value
    select.addEventListener('change', () => {
      if (select.value === OTHER)
        this.typeInstead('')
      else
        params.stopEditing()
    })
  }

  // The select gives way to a text box holding `text`. The box takes the focus before the select leaves: a browser
  // blurs a focused element as it is removed (Chromium does), and the grid ends the edit when its focus goes nowhere
  // (stopEditingWhenCellsLoseFocus), which would close the cell before anything is typed.
  private typeInstead(text: string) {
    const input = document.createElement('input')
    input.className = 'grid-select'
    input.setAttribute('aria-label', this.params.other!.label())
    input.value = text
    this.select.after(input)
    this.input = input
    input.focus()
    this.select.remove()
  }

  getGui() {
    return this.wrap
  }

  afterGuiAttached() {
    (this.input ?? this.select).focus()
  }

  getValue() {
    return this.input ? this.params.other!.read(this.input.value) : this.select.value
  }
}
