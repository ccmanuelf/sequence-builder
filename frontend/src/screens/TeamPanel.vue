<script setup lang="ts">
import type { Account, Role } from '@/lib/api'
import { IconKey, IconLock, IconLockOpen, IconSettings, IconUserPlus, IconUsers } from '@tabler/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Field from '@/components/shared/Field.vue'
import { Input } from '@/components/ui/input'
import { roles } from '@/composables/useRole'
import { api, ApiError } from '@/lib/api'
import { loadSession, setSession, useSession } from '@/lib/session'

// The Admin's screen (backend/app/accounts.py, SPEC AC7): team mode on, with the Admin's own account named first so
// they are never locked out, asked once; the accounts, each with a role, a password the Admin may reset, and disabled
// rather than deleted, so its history stays; team mode off again, asked once; and the engineer position, off by
// default, which changes no permission. Every refusal is the backend's own words.
const { t } = useI18n()
const session = useSession()
const team = computed(() => session.value?.mode === 'team')

// The public demo stays in solo mode (backend/app/main.py, team): it offers no way to turn team mode on.
const demo = ref(false)
const errors = ref<string[]>([])
const message = ref('')
const busy = ref(false)

async function run(work: () => Promise<void>) {
  if (busy.value)
    return
  busy.value = true
  errors.value = []
  message.value = ''
  try {
    await work()
  }
  catch (error) {
    errors.value = error instanceof ApiError ? error.messages : [t('products.unreachable')]
  }
  finally {
    busy.value = false
  }
}

// Turning team mode on: the Admin's own name and password, typed twice, then one confirmation.
const ownName = ref('')
const ownPassword = ref('')
const repeat = ref('')
const askingOn = ref(false)
// The form opens only when the Admin chooses to set team mode up, so solo mode shows no password boxes.
const settingUp = ref(false)
const mismatch = computed(() => repeat.value !== '' && repeat.value !== ownPassword.value)
const readyOn = computed(() => ownName.value.trim() !== '' && ownPassword.value !== '' && repeat.value === ownPassword.value)
const turnOn = () => run(async () => {
  setSession(await api.teamOn(ownName.value.trim(), ownPassword.value))
  ownPassword.value = ''
  repeat.value = ''
  askingOn.value = false
  settingUp.value = false
  await loadAccounts()
})

const askingOff = ref(false)
const turnOff = () => run(async () => {
  setSession(await api.teamOff())
  askingOff.value = false
})

// The accounts.
const accounts = ref<Account[]>([])
async function loadAccounts() {
  accounts.value = await api.accounts()
}
function replace(changed: Account) {
  accounts.value = accounts.value.map(row => (row.id === changed.id ? changed : row))
}
const changeRole = (row: Account, role: Role) => run(async () => {
  replace(await api.changeAccount(row.id, { role }))
})
const toggle = (row: Account) => run(async () => {
  replace(await api.changeAccount(row.id, { disabled: !row.disabled }))
})
const newPasswords = ref<Record<number, string>>({})
const reset = (row: Account) => run(async () => {
  replace(await api.resetPassword(row.id, newPasswords.value[row.id] ?? ''))
  newPasswords.value = { ...newPasswords.value, [row.id]: '' }
  message.value = t('team.resetDone', { name: row.name })
})

const newName = ref('')
const newRole = ref<Role>('reader')
const newPassword = ref('')
const readyNew = computed(() => newName.value.trim() !== '' && newPassword.value !== '')
const create = () => run(async () => {
  const made = await api.createAccount(newName.value.trim(), newRole.value, newPassword.value)
  accounts.value = [...accounts.value, made].sort((a, b) => a.name.localeCompare(b.name))
  newName.value = ''
  newPassword.value = ''
  message.value = t('team.created', { name: made.name, role: t(`session.role.${made.role}`) })
})

const switchEngineer = () => run(async () => {
  await api.switchEngineerRole(!session.value?.engineer_role)
  await loadSession()
})

onMounted(() => run(async () => {
  demo.value = (await api.features()).ai_draft.demo
  if (team.value)
    await loadAccounts()
}))
</script>

<template>
  <section aria-labelledby="team-heading" class="flex max-w-3xl min-w-0 flex-col gap-4" data-testid="team-panel">
    <h2 id="team-heading" class="text-heading-3">{{ t('team.heading') }}</h2>
    <p v-if="errors.length" role="alert" class="text-destructive" data-testid="team-errors">{{ errors.join(' ') }}</p>
    <p role="status" data-testid="team-message">{{ message }}</p>

    <p v-if="demo && !team" data-testid="team-demo">{{ t('team.demo') }}</p>
    <template v-else-if="!team">
      <p>{{ t('team.soloLead') }}</p>
      <div v-if="!settingUp">
        <button type="button" class="obtn" data-testid="team-setup" @click="settingUp = true">
          <IconUsers class="ic" aria-hidden="true" />{{ t('team.setUp') }}
        </button>
      </div>
      <form v-else class="grid gap-4 sm:grid-cols-2" @submit.prevent="askingOn = readyOn">
        <Field v-slot="{ id }" :label="t('team.ownName')" class="sm:col-span-2">
          <Input :id="id" v-model="ownName" autocomplete="username" autocapitalize="none" spellcheck="false" />
        </Field>
        <Field v-slot="{ id }" :label="t('team.ownPassword')">
          <Input :id="id" v-model="ownPassword" type="password" autocomplete="new-password" />
        </Field>
        <Field v-slot="{ id }" :label="t('team.repeat')">
          <Input :id="id" v-model="repeat" type="password" autocomplete="new-password" />
        </Field>
        <p v-if="mismatch" role="alert" class="text-destructive sm:col-span-2" data-testid="team-mismatch">{{ t('team.mismatch') }}</p>
        <div v-if="!askingOn" class="sm:col-span-2">
          <button type="submit" class="obtn" :disabled="!readyOn" data-testid="team-on">
            <IconUsers class="ic" aria-hidden="true" />{{ t('team.turnOn') }}
          </button>
        </div>
      </form>
      <!-- Asked once, naming the account the Admin signs in as. -->
      <div v-if="askingOn" role="group" aria-labelledby="team-on-question" class="ask" data-testid="team-on-confirm">
        <p id="team-on-question" class="mb-2">{{ t('team.confirmOn', { name: ownName.trim() }) }}</p>
        <div class="flex flex-wrap gap-2">
          <button type="button" class="obtn" :disabled="busy" data-testid="team-on-yes" @click="turnOn">{{ t('team.yesOn') }}</button>
          <button type="button" class="obtn" :disabled="busy" @click="askingOn = false">{{ t('team.notNow') }}</button>
        </div>
      </div>
    </template>

    <template v-else>
      <h3 class="text-heading-compact">{{ t('team.accounts') }}</h3>
      <p>{{ t('team.keptNote') }}</p>
      <!-- On a narrow screen the table scrolls inside its own box, so the page itself never scrolls sideways. -->
      <div class="relative overflow-x-auto">
        <table class="w-full text-left" data-testid="account-table">
          <thead>
            <tr>
              <th scope="col">{{ t('team.name') }}</th>
              <th scope="col">{{ t('team.role') }}</th>
              <th scope="col">{{ t('team.status') }}</th>
              <th scope="col">{{ t('team.reset') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in accounts" :key="row.id" :data-account="row.name">
              <td>{{ row.name }}</td>
              <td>
                <select class="pick" :value="row.role" :aria-label="t('team.roleOf', { name: row.name })" :disabled="busy" @change="changeRole(row, ($event.target as HTMLSelectElement).value as Role)">
                  <option v-for="role in roles" :key="role" :value="role">{{ t(`session.role.${role}`) }}</option>
                </select>
              </td>
              <td>
                <div class="flex flex-wrap items-center gap-2">
                  <span>{{ row.disabled ? t('team.disabledWord') : t('team.enabled') }}</span>
                  <button type="button" class="obtn" :disabled="busy" :aria-label="t(row.disabled ? 'team.enableNamed' : 'team.disableNamed', { name: row.name })" @click="toggle(row)">
                    <IconLockOpen v-if="row.disabled" class="ic" aria-hidden="true" /><IconLock v-else class="ic" aria-hidden="true" />{{ row.disabled ? t('team.enable') : t('team.disable') }}
                  </button>
                </div>
              </td>
              <td>
                <div class="flex flex-wrap items-center gap-2">
                  <input v-model="newPasswords[row.id]" class="cell" type="password" autocomplete="new-password" :aria-label="t('team.newPasswordFor', { name: row.name })">
                  <button type="button" class="obtn" :disabled="busy || !newPasswords[row.id]" :aria-label="t('team.resetNamed', { name: row.name })" @click="reset(row)">
                    <IconKey class="ic" aria-hidden="true" />{{ t('team.reset') }}
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <h3 class="text-heading-compact">{{ t('team.newHeading') }}</h3>
      <form class="grid gap-4 sm:grid-cols-3" data-testid="account-new" @submit.prevent="create">
        <Field v-slot="{ id }" :label="t('team.name')">
          <Input :id="id" v-model="newName" autocomplete="off" autocapitalize="none" spellcheck="false" />
        </Field>
        <Field v-slot="{ id }" :label="t('team.role')">
          <select :id="id" v-model="newRole" class="pick">
            <option v-for="role in roles" :key="role" :value="role">{{ t(`session.role.${role}`) }}</option>
          </select>
        </Field>
        <Field v-slot="{ id }" :label="t('team.password')">
          <Input :id="id" v-model="newPassword" type="password" autocomplete="new-password" />
        </Field>
        <div class="sm:col-span-3">
          <button type="submit" class="obtn" :disabled="!readyNew || busy" data-testid="account-create">
            <IconUserPlus class="ic" aria-hidden="true" />{{ t('team.create') }}
          </button>
        </div>
      </form>

      <div v-if="!askingOff">
        <button type="button" class="obtn" data-testid="team-off" @click="askingOff = true">
          <IconUsers class="ic" aria-hidden="true" />{{ t('team.turnOff') }}
        </button>
      </div>
      <div v-else role="group" aria-labelledby="team-off-question" class="ask" data-testid="team-off-confirm">
        <p id="team-off-question" class="mb-2">{{ t('team.confirmOff') }}</p>
        <div class="flex flex-wrap gap-2">
          <button type="button" class="obtn" :disabled="busy" data-testid="team-off-yes" @click="turnOff">{{ t('team.yesOff') }}</button>
          <button type="button" class="obtn" :disabled="busy" @click="askingOff = false">{{ t('team.notNow') }}</button>
        </div>
      </div>
    </template>

    <h3 class="text-heading-compact">{{ t('team.engineerHeading') }}</h3>
    <p>{{ t('team.engineerWhat') }}</p>
    <p role="status" data-testid="engineer-state">{{ session?.engineer_role ? t('team.engineerOn') : t('team.engineerOff') }}</p>
    <div>
      <button type="button" class="obtn" :aria-pressed="session?.engineer_role === true" :disabled="busy" data-testid="engineer-switch" @click="switchEngineer">
        <IconSettings class="ic" aria-hidden="true" />{{ session?.engineer_role ? t('team.switchEngineerOff') : t('team.switchEngineerOn') }}
      </button>
    </div>
  </section>
</template>

<style scoped>
th, td { padding: 8px 12px 8px 0; border-bottom: 1px solid var(--border); vertical-align: middle; }
th { font-weight: 600; color: var(--muted-foreground); }
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
.pick { min-height: 44px; border: 1px solid var(--input); border-radius: var(--radius-md); background: var(--card); color: var(--foreground); padding: 0 12px; max-width: 24rem; }
.cell { min-height: 44px; width: 10rem; border: 1px solid var(--input); border-radius: var(--radius-md); background: var(--card); color: var(--foreground); padding: 0 8px; }
.ask { border: 1px solid var(--border); border-radius: var(--radius-md); padding: 12px; overflow-wrap: anywhere; }
</style>
