// Gravação do vídeo "MedBot: a plataforma" (investidor/parceiro, ~5 min). Skill gravando-video-explicativo.
// Textos em roteiro-plataforma.mjs; cartazes c3/c4 em cartazes.html; motor em gravador.mjs.
// Saída: out/plataforma/ (o vídeo antigo, em out/, não é tocado).
//
//   TTS_FAKE=1 node gravar-plataforma.mjs        → pipeline completa com narração muda
//   SO=04,05 TTS_FAKE=1 node gravar-plataforma.mjs → só essas cenas (iteração rápida)
//   node gravar-plataforma.mjs                   → voz real (SECRET_KEY_OPENAI no ambiente)
//   node gravar-plataforma.mjs montar            → só remonta o MP4 de out/plataforma/timeline.json
//
// Pré-requisitos: backend (8100), admin (4201), portal (4200), Jitsi (8443), Grafana (3000) no ar, banco com o seed.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'
import { CENAS as TODAS, PROIBIDAS, TROCAS } from './roteiro-plataforma.mjs'
import { gravarVideo, montar } from './gravador.mjs'

const DIR = path.dirname(fileURLToPath(import.meta.url))
const OUT = path.join(DIR, 'out', 'plataforma')
const NOME = 'medbot-plataforma'
const API = process.env.API || 'http://127.0.0.1:8100/v1'
const ADMIN = process.env.ADMIN || 'http://localhost:4201'
const PORTAL = process.env.PORTAL || 'http://localhost:4200'
const GRAFANA = process.env.GRAFANA || 'http://localhost:3000'
const GLOBAL = { email: 'admin@medbot.com', senha: 'Admin@123' }
const GESTOR = { email: 'admin@clinica-vida.com', senha: 'Admin@123' }
const RECEPCAO = { email: 'bruno@clinica-vida.com', senha: 'Bruno@123' }
const MEDICO = { email: 'fernando.alves@medbot.com', senha: 'Medico@123' } // médico da 1ª teleconsulta (a do médico gravado)
const MEDICO_B = { email: 'juliana.torres@medbot.com', senha: 'Medico@123' } // médico da 2ª teleconsulta (a do paciente); as duas são da Clínica Vida Saúde (logo no vídeo)
const CLINICA = 'Clínica Vida Saúde'
const SO = (process.env.SO || '').split(',').filter(Boolean)
const CENAS = SO.length ? TODAS.filter((c) => SO.includes(c.id)) : TODAS
const tem = (id) => CENAS.some((c) => c.id === id)

for (const c of TODAS) for (const f of c.falas) for (const l of f.legendas) if (l.length > 110) throw new Error(`legenda com ${l.length} caracteres: ${l}`)

// ---------- apoio fora da tela ----------
async function api(caminho, { token, metodo = 'GET', corpo } = {}) {
  const r = await fetch(API + caminho, {
    method: metodo,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: corpo ? JSON.stringify(corpo) : undefined,
  })
  if (!r.ok) throw new Error(`${metodo} ${caminho}: HTTP ${r.status}`)
  return r
}
const tokenDe = async ({ email, senha }) => (await (await api('/auth/login', { metodo: 'POST', corpo: { email, senha } })).json()).access_token

// cria uma teleconsulta de demonstração (começa em N minutos) com o script do backend
function criarTeleconsulta(email, minutos) {
  const uv = path.join(process.env.LOCALAPPDATA, 'Microsoft/WinGet/Packages/astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe/uv.exe')
  const r = spawnSync(uv, ['run', 'python', 'scripts/demo_teleconsulta.py', email, String(minutos)], {
    cwd: path.join(DIR, '..', '..', 'backend'), encoding: 'utf8', env: { ...process.env, DEBUG: 'false' },
  })
  const id = /atendimento_id=(\d+)/.exec(r.stdout || '')?.[1]
  const token = /^token=(\S+)/m.exec(r.stdout || '')?.[1]
  if (!id || !token) throw new Error(`demo_teleconsulta falhou: ${(r.stderr || r.stdout || '').slice(-400)}`)
  return { id, token }
}

// logo fictício da clínica (PNG transparente) para o Receituário
async function gerarLogo(arquivo, browser) {
  const p = await browser.newPage({ viewport: { width: 520, height: 200 }, deviceScaleFactor: 2 })
  await p.setContent(`<body style="margin:0;background:transparent"><div style="display:flex;align-items:center;gap:14px;padding:30px 24px;font:700 44px Arial,sans-serif;color:#0f766e">
    <svg width="86" height="86" viewBox="0 0 48 48"><circle cx="24" cy="24" r="22" fill="#0f766e"/><path d="M21 11h6v10h10v6H27v10h-6V27H11v-6h10z" fill="#fff"/></svg>
    <div style="line-height:1">Vida<br><span style="font-weight:500;color:#0f172a">Saúde</span></div></div></body>`)
  await p.screenshot({ path: arquivo, omitBackground: true, clip: { x: 0, y: 0, width: 400, height: 170 } })
  await p.close()
}

// primeira página do PDF de exemplo como imagem (pdf.js numa página oculta), para mostrar a prévia na tela gravada
async function prevaDoPdf(pdf, browser) {
  const p = await browser.newPage({ viewport: { width: 900, height: 1200 } })
  try {
    await p.goto('about:blank')
    await p.addScriptTag({ url: 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.min.js' })
    return await p.evaluate(async (b64) => {
      pdfjsLib.GlobalWorkerOptions.workerSrc = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js'
      const doc = await pdfjsLib.getDocument({ data: Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)) }).promise
      const pg = await doc.getPage(1)
      const vp = pg.getViewport({ scale: 1.4 })
      const cv = document.createElement('canvas'); cv.width = vp.width; cv.height = vp.height
      await pg.render({ canvasContext: cv.getContext('2d'), viewport: vp }).promise
      return cv.toDataURL('image/jpeg', 0.9)
    }, Buffer.from(pdf).toString('base64'))
  } catch (e) { console.log('AVISO: prévia do PDF indisponível:', e.message.split('\n')[0]); return null }
  finally { await p.close() }
}

// ---------- o percurso (uma seção por cena) ----------
let ctxGravacao = null
async function roteiro(h) {
  const { page, t, falar, durFala, marcarCena, aos, sobre, clicar, realce, cartaz, conferirTela, pausa, sleep } = h
  const ctx = ctxGravacao
  const fr = (i0, id, f, k = 0) => aos(i0, f * durFala(id, k)) // alinha ação a uma fração da fala

  const assentar = async (ms = 900) => { await page.waitForLoadState('networkidle', { timeout: 6000 }).catch(() => {}); await sleep(ms) }
  const menu = async (rota) => { await clicar(`a.sidebar__nav-item[href="/${rota}"]`, 600); await assentar() }
  const digitar = async (sel, texto, atraso = 30) => { await clicar(sel, 500); await page.keyboard.type(texto, { delay: atraso }) }
  const destacar = async (sel, ms) => { await realce(sel); await sleep(ms); await realce(sel, false) }
  const rolar = async (sel, bloco = 'start', ms = 900) => {
    await page.locator(sel).first().evaluate((e, b) => e.scrollIntoView({ behavior: 'smooth', block: b }), bloco)
    await sleep(ms)
  }
  // troca o usuário do painel sem passar pela tela de login: o token entra no localStorage antes da página subir
  const sessao = async (usuario, superadmin = false) => {
    const tok = await tokenDe(usuario)
    await ctx.addInitScript(([origem, tk, sa]) => {
      if (location.origin !== origem) return
      localStorage.setItem('admin_token', tk)
      if (sa) sessionStorage.setItem('admin_superadmin_mode', '1'); else sessionStorage.removeItem('admin_superadmin_mode')
      sessionStorage.removeItem('admin_filtro_est_id')
    }, [new URL(ADMIN).origin, tok, superadmin])
    return tok
  }
  const clicarV = async (sel, ms) => { await page.locator(sel).first().scrollIntoViewIfNeeded(); await sleep(250); await clicar(sel, ms) }
  const respostasDoBot = (n) => page.waitForFunction(
    (n) => document.querySelectorAll('.message.assistant:not(.typing)').length >= n, n, { timeout: 120000 })
  const enviarNoChat = async (texto, respostas) => {
    await digitar('.chat-input input', texto, 22)
    await page.keyboard.press('Enter')
    await respostasDoBot(respostas)
    await sleep(600)
  }
  // abas extras (PDF, sala em nova aba) não fazem parte da gravação
  page.on('response', (r) => { if (r.status() >= 400 && /8100/.test(r.url())) console.log('HTTP', r.status(), r.url().replace(/^https?:\/\/[^/]+/, '')) })
  ctx.on('page', (p) => { if (p !== page) p.close().catch(() => {}) })

  // 01 — abertura (cartaz)
  if (tem('01')) {
    await cartaz('c3')
    marcarCena('01')
    await falar('01')
    await pausa()
  }

  // 02 — plataforma: login global, visão geral, estabelecimentos, licenças e custo da IA
  if (tem('02')) {
    await page.goto(`${ADMIN}/login`)
    await page.waitForSelector('input[formControlName="email"]')
    await assentar(500)
    marcarCena('02')
    const i0 = t()
    const voz = falar('02')
    await digitar('input[formControlName="email"]', GLOBAL.email, 24)
    await digitar('input[formControlName="senha"]', GLOBAL.senha, 24)
    await clicar('button[type="submit"]', 400)
    await page.waitForURL(/selecionar-estabelecimento|dashboard/, { timeout: 15000 })
    await assentar(700)
    if (page.url().includes('selecionar-estabelecimento')) {
      await clicar('.superadmin-bar button', 700)
      await page.waitForURL(/dashboard/, { timeout: 15000 })
      await assentar(600)
    }
    await menu('platform-dashboard')
    await fr(i0, '02', 0.22)
    await menu('estabelecimentos')
    await destacar('table', 1200)
    await fr(i0, '02', 0.5)
    await menu('licencas')
    await realce('table')
    await fr(i0, '02', 0.72)
    await realce('table', false)
    await menu('billing')
    await voz
    await conferirTela('02')
    await pausa()
  }

  // 03 — configuração da clínica (entra como clínica pelo painel da plataforma)
  if (tem('03')) {
    if (!tem('02')) {
      await sessao(GLOBAL, true)
      await page.goto(`${ADMIN}/platform-dashboard`); await assentar(600)
    }
    marcarCena('03')
    const i0 = t()
    const voz = falar('03')
    await clicar('.sidebar button', 600) // "Entrar como clínica"
    await page.waitForURL(/selecionar-estabelecimento/, { timeout: 15000 })
    await assentar(500)
    const cartao = page.locator('.est-card', { hasText: CLINICA }).locator('.btn-acessar')
    const b = await cartao.boundingBox()
    await h.mover(b.x + b.width / 2, b.y + b.height / 2, 700)
    await sleep(250)
    await cartao.click()
    await page.waitForURL(/dashboard/, { timeout: 15000 })
    await assentar(500)
    await fr(i0, '03', 0.14)
    await menu('profissionais')
    await fr(i0, '03', 0.27)
    await menu('especialidades')
    await fr(i0, '03', 0.4)
    await menu('convenios')
    await rolar('mat-expansion-panel', 'start', 500)
    await clicar('mat-expansion-panel-header:has-text("Unimed")', 700).catch(() => {})
    await fr(i0, '03', 0.56)
    await menu('catalogo')
    await fr(i0, '03', 0.72)
    await menu('vocabulario')
    await realce('form')
    await voz
    await realce('form', false)
    await conferirTela('03')
    await pausa()
  }

  // 04 — identidade nos documentos: logo, marca d'água, rodapé, prévia do PDF
  if (tem('04')) {
    const tokGestor = await sessao(GESTOR)
    await page.goto(`${ADMIN}/receituario`)
    await page.waitForSelector('.cartao')
    await assentar(500)
    marcarCena('04')
    const i0 = t()
    const voz = falar('04', 0)
    await sobre('button:has-text("logo")', 700)
    await page.locator('input[type=file]').setInputFiles(path.join(OUT, 'logo-clinica.png'))
    await page.waitForSelector('.logo img', { timeout: 10000 })
    await destacar('.logo', 900)
    const alternador = page.locator('mat-slide-toggle')
    if ((await alternador.locator('[role=switch]').getAttribute('aria-checked')) !== 'true') await clicar('mat-slide-toggle', 600)
    await page.locator('input[matInput]').fill('')
    await digitar('input[matInput]', 'Atendimento de segunda a sexta, das 8h às 18h', 12)
    await sleep(300)
    await clicar('button:has-text("Salvar opções")', 500)
    await sleep(900)
    // prévia: o PDF de exemplo que o próprio sistema gera, desenhado sobre a tela
    const pdf = await (await fetch(`${API}/estabelecimentos/meu/papel-timbrado/exemplo.pdf`, { headers: { Authorization: `Bearer ${tokGestor}` } })).arrayBuffer()
    const prova = await prevaDoPdf(pdf, h.navegadorOculto)
    await voz
    const voz1 = falar('04', 1)
    if (prova) {
      await page.evaluate((src) => {
        const d = document.createElement('div'); d.id = 'vid-previa'
        d.style.cssText = 'position:fixed;right:40px;top:30px;bottom:110px;padding:10px;background:#fff;border-radius:10px;box-shadow:0 10px 40px rgba(0,0,0,.45);z-index:2147483000'
        const i = document.createElement('img'); i.src = src; i.style.cssText = 'height:100%;display:block'
        d.append(i); document.body.append(d)
      }, prova)
    }
    await voz1
    await sleep(2500)
    await page.evaluate(() => document.getElementById('vid-previa')?.remove())
    await conferirTela('04')
    await pausa()
  }

  // 05 — paciente agenda pelo chat (IA de verdade) | 06 — emergência
  if (tem('05')) {
    await page.goto(`${PORTAL}/chat`)
    await page.waitForSelector('.status.online', { timeout: 20000 })
    await assentar(600)
    const legendaAoLado = () => h.legendaPos({ left: 224, bottom: 330, maxWidth: 390 })
    await legendaAoLado()
    marcarCena('05')
    const voz0 = falar('05', 0)
    await enviarNoChat('Olá, quero marcar uma consulta', 1)
    await enviarNoChat('Pedro Henrique Oliveira', 2)
    await sleep(400)
    await clicar('.chip-convenio:has-text("Unimed")', 700)
    await respostasDoBot(3)
    await sleep(600)
    await clicar('.chip-reply', 700)
    await respostasDoBot(4)
    await voz0
    const voz1 = falar('05', 1, { segurar: true })
    const sintomas = [
      'Estou com dor no joelho ao subir escadas, faz duas semanas',
      'É uma dor nova, sem queda nem pancada. Incha um pouco no fim do dia.',
      'Não tenho febre nem outros sintomas. Qual especialista devo procurar?',
      'Pode indicar a especialidade e os horários, por favor.',
    ]
    const temHorarios = async () => (await page.locator('.slot-card').count()) > 0
    for (const fala of sintomas) {
      const n = await page.locator('.message.assistant:not(.typing)').count()
      await enviarNoChat(fala, n + 1)
      if (await temHorarios()) break
    }
    if (!(await temHorarios())) throw new Error('cena 05: a IA não chegou a mostrar horários')
    await page.locator('.slot-card').last().scrollIntoViewIfNeeded()
    await sleep(500)
    await realce('.slots-sugeridos')
    await sobre('.slot-card', 1000)
    await voz1
    await realce('.slots-sugeridos', false)

    const voz2 = falar('05', 2, { segurar: true })
    const n = await page.locator('.message.assistant:not(.typing)').count()
    await clicar('.slot-card', 400)
    await respostasDoBot(n + 1)
    await sleep(700)
    await enviarNoChat('529.982.247-25', n + 2) // CPF de exemplo (dígitos verificadores válidos)
    await enviarNoChat('01234567890123', n + 3)
    await enviarNoChat('(11) 98765-4321', n + 4)
    await enviarNoChat('pedro.oliveira@exemplo.com.br', n + 5)
    await sleep(1000)
    await enviarNoChat('Sim', n + 6)
    await voz2
    await sleep(1500)
    await conferirTela('05')
    await h.legendaPos(null)
    await pausa()
  }
  if (tem('06')) {
    await page.goto(`${PORTAL}/chat`)
    await page.waitForSelector('.status.online', { timeout: 20000 })
    await h.legendaPos({ left: 224, bottom: 330, maxWidth: 390 })
    await assentar(400)
    marcarCena('06')
    const voz = falar('06')
    await digitar('.chat-input input', 'Estou com uma dor muito forte no peito e falta de ar', 28)
    await page.keyboard.press('Enter')
    await page.waitForSelector('.banner-emergencia', { timeout: 30000 })
    await voz
    await sleep(800)
    await conferirTela('06')
    await h.legendaPos(null)
    await pausa()
  }

  // 07 — recepção: fila do dia, chegada, fila de espera
  if (tem('07')) {
    await sessao(RECEPCAO)
    await page.goto(`${ADMIN}/recepcao`)
    await page.waitForSelector('.cartoes')
    await assentar(600)
    marcarCena('07')
    const voz0 = falar('07', 0, { segurar: true })
    await destacar('.cartoes', 1400)
    const chegada = page.locator('.item button:has-text("Registrar chegada")').first()
    if (await chegada.count()) { await clicar('.item button:has-text("Registrar chegada")', 800); await sleep(1200) }
    await voz0
    const voz1 = falar('07', 1, { segurar: true })
    await menu('fila-espera')
    await page.waitForSelector('.bloco')
    await sleep(800)
    await destacar('.bloco >> nth=-1', 2200)
    await voz1
    await conferirTela('07')
    await pausa()
  }

  // 08 — médico: Meu dia com triagem, teleconsulta com vídeo, prontuário, receita
  let tA = null
  if (tem('08')) {
    tA = h.teleA
    await sessao(MEDICO)
    await page.goto(`${ADMIN}/meu-dia`)
    await page.waitForSelector('.cartoes')
    await assentar(600)
    marcarCena('08')
    if (h.teleB) h.iniciarMedicoOculto().catch((e) => console.log('AVISO: médico de bastidor:', e.message))
    const voz0 = falar('08', 0, { segurar: true })
    const itemA = `.item:has(a[href="/atender/${h.teleA.id}"])`
    // resumo da triagem do 1º atendimento da lista (no topo da tela)
    const resumo = page.locator('details.triagem summary').first()
    if (await resumo.count()) {
      await clicar('details.triagem summary >> nth=0', 800)
      await realce('details.triagem[open]')
    }
    await voz0
    await realce('details.triagem[open]', false)
    await rolar(itemA, 'center', 900)
    await sobre(itemA, 700)
    await clicar(`${itemA} a`, 700)
    await page.waitForSelector('.topo', { timeout: 8000 }).catch(async (e) => { await page.screenshot({ path: 'out/plataforma/dbg.png' }); console.log('URL', page.url()); throw e })
    await assentar(600)
    const voz1 = falar('08', 1, { segurar: true })
    await clicar('button:has-text("Entrar na sala")', 700)
    const quadro = await (await page.locator('iframe.video__quadro').elementHandle()).contentFrame()
    await quadro.waitForFunction(() => { try { return globalThis.APP.conference.isJoined() } catch { return false } }, null, { timeout: 60000 })
    await sleep(3500)
    await voz1
    const voz2 = falar('08', 2)
    // se o atendimento ainda está só agendado, a primeira ação do topo é registrar a chegada; depois vem "Iniciar atendimento"
    for (let k = 0; k < 3 && !(await page.locator('.topo button:has-text("Iniciar atendimento")').count()); k++) {
      await clicar('.topo button[mat-flat-button]', 700); await sleep(1200)
    }
    await clicar('.topo button:has-text("Iniciar atendimento")', 700)
    await page.waitForSelector('button:has-text("Concluir")', { timeout: 10000 })
    await sleep(500)
    await rolar('#t-registro', 'start', 700).catch(() => {})
    await clicarV('textarea >> nth=0', 500); await page.keyboard.type('Tosse seca há cinco dias', { delay: 22 })
    await clicarV('textarea >> nth=1', 400); await page.keyboard.type('Sem febre. Piora à noite.', { delay: 22 })
    await clicarV('textarea >> nth=2', 400); await page.keyboard.type('Hidratação e retorno em sete dias.', { delay: 22 })
    await clicarV('button:has-text("Nova receita")', 600)
    await clicarV('.item input >> nth=0', 400); await page.keyboard.type('Xarope de guaco', { delay: 24 })
    await clicarV('.item input >> nth=1', 400); await page.keyboard.type('10 ml a cada 8 horas por 5 dias', { delay: 20 })
    await clicarV('button:has-text("Emitir receita")', 600)
    await page.waitForSelector('.documentos li', { timeout: 10000 }).catch(async (e) => { await page.screenshot({ path: 'out/plataforma/dbg.png' }); throw e })
    await rolar('.documentos', 'center', 700).catch(() => {})
    await voz2
    await sleep(1200)
    await conferirTela('08')
    await pausa()
  }

  // 09 — paciente na teleconsulta (link, termo, sala de espera, entrada, saída)
  if (tem('09')) {
    const { token } = h.teleB
    await page.goto(`${PORTAL}/teleconsulta/${token}`)
    await page.waitForSelector('.resumo')
    await assentar(500)
    marcarCena('09')
    const voz0 = falar('09', 0, { segurar: true })
    await sleep(1500)
    if (await page.locator('.termo').count()) {
      await realce('.termo'); await sleep(1500); await realce('.termo', false)
      await clicar('.aceite input', 600)
      await clicar('.botao', 600)
    }
    await page.waitForSelector('.pulso', { timeout: 10000 })
    await voz0
    const voz1 = falar('09', 1, { segurar: true })
    const medico = await h.iniciarMedicoOculto()
    await sleep(1500)
    for (let k = 0; k < 3 && !(await medico.locator('.topo button:has-text("Iniciar atendimento")').count()); k++) {
      await medico.locator('.topo button[mat-flat-button]').click(); await sleep(1200)
    }
    await medico.locator('.topo button:has-text("Iniciar atendimento")').click()
    await page.waitForSelector('iframe.video', { timeout: 20000 })
    const quadro = await (await page.locator('iframe.video').elementHandle()).contentFrame()
    await quadro.waitForFunction(() => { try { return globalThis.APP.conference.isJoined() } catch { return false } }, null, { timeout: 60000 })
    await sleep(3500)
    await voz1
    const voz2 = falar('09', 2)
    await sleep(800)
    await quadro.evaluate(() => globalThis.APP.conference.hangup()).catch(() => {})
    await sleep(3500)
    await voz2
    await sleep(1500)
    await conferirTela('09')
    await pausa()
  }

  // 10 — gestão: dashboard, relatórios, NPS
  if (tem('10')) {
    await sessao(GESTOR)
    await page.goto(`${ADMIN}/dashboard`)
    await page.waitForSelector('.kpi-grid')
    await assentar(700)
    marcarCena('10')
    const i0 = t()
    const voz = falar('10')
    await destacar('.kpi-grid', 1800)
    await fr(i0, '10', 0.3)
    await menu('relatorios')
    await page.waitForSelector('.indicadores')
    await destacar('.indicadores', 1400)
    await fr(i0, '10', 0.6)
    await rolar('#t-ocupacao', 'start', 900).catch(() => {})
    await fr(i0, '10', 0.8)
    await rolar('.nps__placar', 'center', 900).catch(() => {})
    await realce('.nps__placar')
    await voz
    await realce('.nps__placar', false)
    await conferirTela('10')
    await pausa()
  }

  // 11 — confiança: Grafana e CPF mascarado
  if (tem('11')) {
    await page.goto(`${GRAFANA}/d/medbot-visao-geral?orgId=1&from=now-1h&to=now&kiosk`)
    await page.waitForSelector('.panel-content, [data-testid="data-testid panel content"]', { timeout: 30000 }).catch(() => {})
    await sleep(2500)
    marcarCena('11')
    await h.legendaPos({ left: 760, bottom: 735, maxWidth: 1300 }) // no topo: o rodapé cobriria os números dos painéis
    const i0 = t()
    const voz = falar('11')
    await fr(i0, '11', 0.3)
    await page.mouse.wheel(0, 380); await sleep(1500)
    await fr(i0, '11', 0.52)
    await page.mouse.wheel(0, 380); await sleep(1500)
    await fr(i0, '11', 0.68)
    await h.legendaPos(null)
    await sessao(GESTOR)
    await page.goto(`${ADMIN}/clientes`)
    await page.waitForSelector('.mat-column-cpf')
    await assentar(500)
    await realce('.mat-column-cpf')
    await voz
    await realce('.mat-column-cpf', false)
    await h.legendaPos(null)
    await conferirTela('11')
    await pausa()
  }

  // 12 — encerramento (cartaz)
  if (tem('12')) {
    await cartaz('c4')
    marcarCena('12')
    await falar('12', 0, { segurar: true })
  }
}

// ---------- principal ----------
fs.mkdirSync(OUT, { recursive: true })
if ((process.argv[2] || 'tudo') === 'montar') {
  montar(JSON.parse(fs.readFileSync(path.join(OUT, 'timeline.json'), 'utf8')), { out: OUT, nome: NOME })
} else {
  const oculto = await chromium.launch({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] })
  let medicoOculto = null
  try {
    // 1) logo fictício; 2) teleconsultas de demonstração (A: do médico gravado; B: do paciente gravado)
    if (tem('04')) await gerarLogo(path.join(OUT, 'logo-clinica.png'), oculto)
    const teleA = tem('08') ? criarTeleconsulta(MEDICO.email, 10) : null
    const teleB = tem('09') ? criarTeleconsulta(MEDICO_B.email, 10) : null
    // a recepção registra a chegada dos dois pacientes (sem isso o médico não vê "Iniciar atendimento").
    // O administrador da plataforma entra na unidade que contém o atendimento (as do demo são de outra unidade que a do Bruno).
    const tokGlobal = await tokenDe(GLOBAL)
    const ests = await (await api('/estabelecimentos/', { token: tokGlobal })).json()
    for (const x of [teleA, teleB].filter(Boolean)) {
      let ok = false
      for (const e of Array.isArray(ests) ? ests : ests.items ?? []) {
        const { access_token } = await (await api('/admin/selecionar-estabelecimento', { token: tokGlobal, metodo: 'POST', corpo: { estabelecimento_id: e.id } })).json()
        const r = await fetch(`${API}/recepcao/atendimentos/${x.id}/status`, { method: 'PATCH', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${access_token}` }, body: JSON.stringify({ status_novo: 'PRESENTE' }) })
        if (r.ok) { ok = true; break }
      }
      if (!ok) throw new Error(`não consegui registrar a chegada do atendimento ${x.id}`)
    }
    if (teleA) console.log('teleconsulta A (médico gravado): atendimento', teleA.id)
    if (teleB) console.log('teleconsulta B (paciente gravado): atendimento', teleB.id)

    // médico "de bastidor" da teleconsulta B: entra na sala; quem clica em "Iniciar atendimento" é a cena 09
    const iniciarMedicoOculto = () => {
      medicoOculto ??= (async () => {
        const c = await oculto.newContext({ viewport: { width: 1440, height: 900 }, permissions: ['camera', 'microphone'], ignoreHTTPSErrors: true })
        const p = await c.newPage()
        await p.goto(`${ADMIN}/login`)
        await p.fill('input[formControlName="email"]', MEDICO_B.email)
        await p.fill('input[formControlName="senha"]', MEDICO_B.senha)
        await p.click('button[type="submit"]')
        await p.waitForURL(/meu-dia/, { timeout: 15000 })
        await p.goto(`${ADMIN}/atender/${teleB.id}`)
        await p.waitForSelector('.topo')
        await p.getByRole('button', { name: 'Entrar na sala' }).click()
        await p.waitForSelector('iframe.video__quadro')
        return p
      })()
      return medicoOculto
    }

    // Grafana: cookie de sessão obtido fora da tela (a senha vem do .env, nunca é impressa)
    let cookiesGrafana = []
    if (tem('11')) {
      const env = fs.readFileSync(path.join(DIR, '..', '..', 'infra', 'observabilidade', '.env'), 'utf8')
      const senha = /^GRAFANA_SENHA_ADMIN=(.*)$/m.exec(env)[1].trim()
      const c = await oculto.newContext()
      const r = await c.request.post(`${GRAFANA}/login`, { data: { user: 'admin', password: senha } })
      if (!r.ok()) throw new Error(`login do Grafana: HTTP ${r.status()}`)
      cookiesGrafana = (await c.storageState()).cookies
      await c.close()
    }

    const tl = await gravarVideo({
      CENAS,
      roteiro: (h) => roteiro({ ...h, teleA, teleB, iniciarMedicoOculto, navegadorOculto: oculto }),
      out: OUT,
      cartazes: path.join(DIR, 'cartazes.html'),
      preparar: async ({ ctx }) => { ctxGravacao = ctx; if (cookiesGrafana.length) await ctx.addCookies(cookiesGrafana) },
      trocas: TROCAS, proibidas: PROIBIDAS,
      timezoneId: 'America/Sao_Paulo',
      chromiumArgs: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'],
      contextOpts: { permissions: ['camera', 'microphone'], ignoreHTTPSErrors: true },
    })
    // encerra a teleconsulta B (bastidor), para não deixar atendimento em andamento
    if (medicoOculto) {
      const p = await medicoOculto.catch(() => null)
      if (p) await p.getByRole('button', { name: 'Concluir' }).click().catch(() => {})
      await new Promise((r) => setTimeout(r, 1000))
    }
    montar(tl, { out: OUT, nome: NOME })
  } finally {
    await oculto.close().catch(() => {})
  }
}
