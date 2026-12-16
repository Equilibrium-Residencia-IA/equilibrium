// Baixa o OpenAPI da API local e regenera os tipos. Uso: npm run sync:api
import { writeFileSync } from 'node:fs'
import { execSync } from 'node:child_process'

const base = process.env.VITE_API_PROXY || 'http://localhost:8000'
const r = await fetch(`${base}/openapi.json`)
if (!r.ok) throw new Error(`OpenAPI indisponível em ${base} (HTTP ${r.status}). A API local está de pé?`)
writeFileSync('openapi.json', JSON.stringify(await r.json(), null, 2))
execSync('npm run gen:api', { stdio: 'inherit' })
