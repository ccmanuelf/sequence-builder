// A grid cell editor that is a plain <select>, with its options in groups: the phase lists come in domains, as on the
// new product form. AG Grid Community's own list editor has no groups, and a native select is read by screen readers
// and keyboards as one. Picking an option ends the edit.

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
}

export class SelectEditor implements ICellEditorComp {
  private select!: HTMLSelectElement

  init(params: ICellEditorParams & SelectEditorParams) {
    const select = document.createElement('select')
    select.className = 'grid-select'
    select.setAttribute('aria-label', params.label())
    const blank = new Option(params.placeholder(), '')
    blank.disabled = true
    select.append(blank)
    for (const group of params.groups()) {
      const parent = group.label ? Object.assign(document.createElement('optgroup'), { label: group.label }) : select
      for (const option of group.options)
        parent.append(new Option(option.label, option.value))
      if (parent !== select)
        select.append(parent)
    }
    select.value = params.value == null ? '' : String(params.value)
    select.addEventListener('change', () => params.stopEditing())
    this.select = select
  }

  getGui() {
    return this.select
  }

  afterGuiAttached() {
    this.select.focus()
  }

  getValue() {
    return this.select.value
  }
}
