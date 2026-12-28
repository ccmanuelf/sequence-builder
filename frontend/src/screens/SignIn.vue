<script setup lang="ts">
import { IconLogin } from '@tabler/icons-vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Field from '@/components/shared/Field.vue'
import { Input } from '@/components/ui/input'
import { api, ApiError } from '@/lib/api'
import { setSession } from '@/lib/session'

// The sign-in screen of team mode (backend/app/accounts.py): an account's name and password. The password goes to the
// backend once and is never kept on the page; the session lives in an HttpOnly cookie the page can't read. A wrong
// name or password (a disabled account answers the same) and the wait after a few wrong tries are the backend's own
// words.
const { t } = useI18n()

const name = ref('')
const password = ref('')
const busy = ref(false)
const errors = ref<string[]>([])
const ready = computed(() => name.value.trim() !== '' && password.value !== '' && !busy.value)

async function submit() {
  if (!ready.value)
    return
  busy.value = true
  errors.value = []
  try {
    setSession(await api.signIn(name.value.trim(), password.value))
  }
  catch (error) {
    errors.value = error instanceof ApiError ? error.messages : [t('products.unreachable')]
  }
  finally {
    password.value = ''
    busy.value = false
  }
}

</script>

<template>
  <div class="shell-wrap py-8">
    <section aria-labelledby="sign-in-heading" class="flex max-w-md flex-col gap-4" data-testid="sign-in">
      <div>
        <h2 id="sign-in-heading" class="mb-1 text-heading-3">{{ t('session.signIn.heading') }}</h2>
        <p class="text-subtle-foreground">{{ t('session.signIn.lead') }}</p>
      </div>
      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <Field v-slot="{ id }" :label="t('session.signIn.name')">
          <Input :id="id" v-model="name" autofocus autocomplete="username" autocapitalize="none" spellcheck="false" />
        </Field>
        <Field v-slot="{ id }" :label="t('session.signIn.password')">
          <Input :id="id" v-model="password" type="password" autocomplete="current-password" />
        </Field>
        <p v-if="errors.length" role="alert" class="text-destructive" data-testid="sign-in-errors">{{ errors.join(' ') }}</p>
        <div>
          <button type="submit" class="obtn" :disabled="!ready" data-testid="sign-in-submit">
            <IconLogin class="ic" aria-hidden="true" />{{ t('session.signIn.submit') }}
          </button>
        </div>
      </form>
    </section>
  </div>
</template>

<style scoped>
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
</style>
