import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp } from 'vue'
import App from './App.vue'
import { definirAoExpirarSessao } from './api/http'
import { queryClient } from './lib/query'
import { router } from './router'
import './styles/base.css'
import './styles/componentes.css'

const app = createApp(App)
app.use(createPinia())
app.use(VueQueryPlugin, { queryClient })
app.use(router)

// 401 sem recuperação: volta ao login preservando a rota (e o rascunho, que mora na memória do Pinia).
definirAoExpirarSessao(() => {
  const atual = router.currentRoute.value
  if (atual.name !== 'login') void router.push({ name: 'login', query: { voltar: atual.fullPath, expirou: '1' } })
})

app.mount('#app')
