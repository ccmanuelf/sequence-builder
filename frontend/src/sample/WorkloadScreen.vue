<script setup lang="ts">
import type { ColDef } from 'ag-grid-community'
import { IconChevronDown, IconInfoCircle } from '@tabler/icons-vue'
import { computed, markRaw, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { toast } from 'vue-sonner'
import ChartCanvas from '@/components/shared/ChartCanvas.vue'
import DataGrid from '@/components/shared/DataGrid.vue'
import Field from '@/components/shared/Field.vue'
import StatusCell from '@/components/shared/StatusCell.vue'
import StatusChip from '@/components/shared/StatusChip.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { editableColumn, numberColumn } from '@/design-system/grid-theme.js'
import { evenOut, initialTeams, loadPercent, moveHours, toneFor } from './workload'

const { t } = useI18n()

const teams = ref(initialTeams())
const selectedId = ref<string | null>(null)
const capacityInput = ref<string | number>(40)
const chartUnit = ref<'hours' | 'percent'>('hours')

const rows = computed(() => teams.value.map((team) => {
  const tone = toneFor(team)
  return { ...team, load: loadPercent(team), tone, status: t(`sample.status.${tone}`) }
}))

const columns = computed<ColDef[]>(() => [
  { field: 'name', headerName: t('sample.columns.team'), flex: 1, minWidth: 96 },
  {
    field: 'assigned',
    headerName: t('sample.columns.assigned'),
    ...numberColumn(0),
    ...editableColumn,
    cellEditor: 'agNumberCellEditor',
    // Whole hours: the cell shows no decimals, so it must store none, or the chart and Even out would use a value not shown.
    cellEditorParams: { min: 0, precision: 0 },
  },
  { field: 'capacity', headerName: t('sample.columns.capacity'), ...numberColumn(0) },
  { field: 'load', headerName: t('sample.columns.load'), ...numberColumn(0) },
  { field: 'status', headerName: t('sample.columns.status'), cellRenderer: markRaw(StatusCell) },
])

const chartLabels = computed(() => rows.value.map(row => row.name))

const chartSeries = computed(() => {
  if (chartUnit.value === 'percent') {
    return [{ label: t('sample.columns.load'), data: rows.value.map(row => row.load), role: 'main' as const }]
  }
  return [
    { label: t('sample.columns.assigned'), data: rows.value.map(row => row.assigned), role: 'main' as const },
    { label: t('sample.columns.capacity'), data: rows.value.map(row => row.capacity), role: 'comparison' as const },
  ]
})

const badIndexes = computed(() => rows.value.flatMap((row, index) => (row.tone === 'danger' ? [index] : [])))
const overCapacity = computed(() => badIndexes.value.length)
const selectedIndex = computed(() => rows.value.findIndex(row => row.id === selectedId.value))
const selectedName = computed(() => rows.value.find(row => row.id === selectedId.value)?.name ?? null)

function applyCapacity() {
  const capacity = Number(capacityInput.value)
  if (!Number.isFinite(capacity) || capacity <= 0) {
    toast.error(t('sample.capacityInvalid'))
    return
  }
  teams.value = teams.value.map(team => ({ ...team, capacity }))
  toast.success(t('sample.capacityApplied', { hours: capacity }))
}

function reset() {
  teams.value = initialTeams()
  capacityInput.value = 40
  selectedId.value = null
}

function onCellEdit(change: { id: string | number, field: string, value: unknown }) {
  const { value } = change
  // Clearing a cell sends null, and Number(null) is 0, so only a real number counts. The editor's min: 0 stops negatives.
  const valid = change.field === 'assigned' && typeof value === 'number'
  // A new array either way: an invalid edit has to redraw the grid with the old value.
  teams.value = teams.value.map(team => (valid && team.id === change.id ? { ...team, assigned: value } : team))
}
</script>

<template>
  <Tabs default-value="workload" class="flex flex-col gap-4">
    <TabsList>
      <TabsTrigger value="workload">
        {{ t('sample.tabs.workload') }}
      </TabsTrigger>
      <TabsTrigger value="about">
        {{ t('sample.tabs.about') }}
      </TabsTrigger>
    </TabsList>

    <TabsContent value="workload" class="flex flex-col gap-4">
      <div class="flex flex-wrap items-end gap-2">
        <Field v-slot="{ id }" :label="t('sample.capacityLabel')">
          <!-- The rule is "above zero" (applyCapacity): the field stops at 0, and the rule refuses 0 itself, with its message. -->
          <Input :id="id" v-model="capacityInput" type="number" min="0" step="any" class="w-40" />
        </Field>
        <Button variant="primary" @click="applyCapacity">
          {{ t('sample.apply') }}
        </Button>
        <Button @click="reset">
          {{ t('sample.reset') }}
        </Button>
        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <Button>
              {{ t('sample.optimize.menu') }}
              <IconChevronDown />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" class="w-80">
            <DropdownMenuItem class="flex-col items-start gap-0" @select="teams = moveHours(teams)">
              <span>{{ t('sample.optimize.moveHours') }}</span>
              <span class="text-label font-normal text-muted-foreground">{{ t('sample.optimize.moveHoursHint') }}</span>
            </DropdownMenuItem>
            <DropdownMenuItem class="flex-col items-start gap-0" @select="teams = evenOut(teams)">
              <span>{{ t('sample.optimize.evenOut') }}</span>
              <span class="text-label font-normal text-muted-foreground">{{ t('sample.optimize.evenOutHint') }}</span>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        <!-- Wraps, so the longer Spanish words never push the page wider than a 320px screen. -->
        <div class="ml-auto flex min-w-0 flex-wrap items-center gap-2">
          <p data-testid="selected" class="text-body text-muted-foreground" aria-live="polite">
            {{ selectedName ? t('sample.selected', { name: selectedName }) : t('sample.noneSelected') }}
          </p>
          <Badge>{{ t('sample.teams', { count: rows.length }) }}</Badge>
          <StatusChip
            chip
            data-testid="over-capacity"
            :tone="overCapacity > 0 ? 'danger' : 'success'"
            :label="t('sample.overCapacityCount', { count: overCapacity })"
          />
          <Tooltip>
            <TooltipTrigger as-child>
              <Button variant="ghost" size="icon-sm" :aria-label="t('sample.statusHelpLabel')">
                <IconInfoCircle />
              </Button>
            </TooltipTrigger>
            <TooltipContent>{{ t('sample.statusHelp') }}</TooltipContent>
          </Tooltip>
        </div>
      </div>

      <!-- Rule 7: the chart sits beside its grid, and the two are linked. They stack on narrow screens. -->
      <div class="grid items-start gap-4 lg:grid-cols-2">
        <DataGrid
          :rows="rows"
          :columns="columns"
          :selected-id="selectedId"
          @select="selectedId = $event === null ? null : String($event)"
          @cell-edit="onCellEdit"
        />
        <Card>
          <CardContent class="flex flex-col gap-2">
            <ToggleGroup v-model="chartUnit" type="single" variant="outline" size="sm" :aria-label="t('sample.unitLabel')">
              <ToggleGroupItem value="hours">
                {{ t('sample.unitHours') }}
              </ToggleGroupItem>
              <ToggleGroupItem value="percent">
                {{ t('sample.unitPercent') }}
              </ToggleGroupItem>
            </ToggleGroup>
            <ChartCanvas
              :labels="chartLabels"
              :series="chartSeries"
              :selected-index="selectedIndex === -1 ? null : selectedIndex"
              :bad-indexes="badIndexes"
              :axis-label="t(chartUnit === 'hours' ? 'sample.unitHours' : 'sample.unitPercent')"
              :ariaLabel="t('sample.chartLabel')"
              @pick="selectedId = rows[$event]!.id"
            />
          </CardContent>
        </Card>
      </div>
    </TabsContent>

    <TabsContent value="about">
      <p class="max-w-prose text-body text-muted-foreground">
        {{ t('sample.about') }}
      </p>
    </TabsContent>
  </Tabs>
</template>
