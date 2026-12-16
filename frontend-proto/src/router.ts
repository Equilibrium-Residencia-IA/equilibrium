import { createRouter, createWebHistory } from 'vue-router'
import * as auth from '@/api/auth'
import { ApiError } from '@/api/erros'
import { useSessao } from '@/stores/sessao'

declare module 'vue-router' {
  interface RouteMeta {
    /** Abre sem sessão (Apoio abre mesmo com a sessão expirada: CVV/SAMU não dependem de login nem de rede). */
    publica?: boolean
    /** Exige termos aceitos (consentimento sensível, §6). */
    termos?: boolean
  }
}

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/inicio' },
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { publica: true } },
    { path: '/criar-conta', component: () => import('@/views/CriarContaView.vue'), meta: { publica: true } },
    { path: '/esqueci-senha', component: () => import('@/views/EsqueciSenhaView.vue'), meta: { publica: true } },
    { path: '/inicio', name: 'inicio', component: () => import('@/views/InicioView.vue') },
    { path: '/termos', component: () => import('@/views/TermosView.vue') },
    { path: '/termos/completos', component: () => import('@/views/TermosCompletosView.vue'), meta: { publica: true } },
    { path: '/onboarding', component: () => import('@/views/AnamneseView.vue'), meta: { termos: true } },
    { path: '/checkin', name: 'checkin', component: () => import('@/views/CheckinView.vue'), meta: { termos: true } },
    { path: '/checkin/fechamento', component: () => import('@/views/FechamentoView.vue'), meta: { termos: true } },
    { path: '/apoio', name: 'apoio', component: () => import('@/views/ApoioView.vue'), meta: { publica: true } },
    { path: '/relatorio', component: () => import('@/views/RelatorioPeriodoView.vue'), meta: { termos: true } },
    { path: '/relatorio/:id', component: () => import('@/views/RelatorioView.vue'), meta: { termos: true } },
    { path: '/ajustes', component: () => import('@/views/AjustesView.vue'), meta: { termos: true } },
    { path: '/:resto(.*)*', redirect: '/inicio' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  if (to.meta.publica) return true
  if (!auth.autenticado()) return { name: 'login', query: { voltar: to.fullPath } }
  const sessao = useSessao()
  if (!sessao.carregada) {
    try {
      await sessao.carregar()
    } catch (e) {
      // 401 já foi tratado pelo cliente HTTP (login); outros erros seguem para a tela, que mostra o estado de erro.
      if (e instanceof ApiError && e.status === 401) return { name: 'login', query: { voltar: to.fullPath, expirou: '1' } }
    }
  }
  if (to.meta.termos && !sessao.termosAceitos) return { path: '/termos', query: { voltar: to.fullPath } }
  return true
})
