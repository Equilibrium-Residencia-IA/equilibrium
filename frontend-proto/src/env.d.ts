/// <reference types="vite/client" />
interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  readonly VITE_USE_MOCK?: string
  readonly VITE_LOGIN_LOCAL_EMAIL?: string
  readonly VITE_LOGIN_LOCAL_SENHA?: string
  readonly VITE_FEATURE_FECHAMENTO?: string
  readonly VITE_FEATURE_APOIO_CEP?: string
}
declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const componente: DefineComponent<object, object, unknown>
  export default componente
}
