// 원본 그림(raw) + 표시 정의(JSON) → 표시를 그린 그림(annotated).
// 빨간 테두리 상자와, 노란 바탕의 굵은 글씨(「1) …」 번호 붙임)를 원본 그림 위에 그린다.
// 앱을 띄우지 않는다. 문구 · 위치만 바꿀 때는 정의 파일을 고치고 이 스크립트만 다시 돌린다.
//
//   node compose.cjs --spec <marks.json> [--raw <원본 폴더>] [--out <결과 폴더>] [--playwright <playwright 폴더>] [그림이름 …]
//
//   --raw  기본: 정의 파일 옆 raw/        --out  기본: 정의 파일 옆 annotated/
//   그림이름을 주면 그 그림만 다시 만든다.
//
// 필요한 것: Node.js 18+, Playwright(Chromium). 설치:
//   npm install playwright && npx playwright install chromium
// 다른 곳에 설치한 Playwright 를 쓰려면 --playwright <node_modules/playwright 경로> 또는 환경 변수 PLAYWRIGHT_PATH.
//
// 정의 파일 형식
//   defaults: { fontSize, boxWidth, boxColor, labelBg, fontFamily }
//   figures.<이름>: { fontSize?, boxWidth?, marks: [mark…] }
//   mark: { n?, text?, box?: {x,y,w,h}, pos?, dx?, dy?, fs?, at?: {x,y}, color?, width? }
//   원본은 <raw>/<이름>.png(화면 캡처) 또는 <raw>/<이름>.jpg(사진). 결과는 같은 형식으로 <out>/ 에 낸다.
//     box  — 빨간 테두리(원본 이미지 픽셀 좌표). 없으면 글씨만 그린다.
//     text — 노란 바탕 굵은 글씨. n 이 있으면 앞에 "n) " 를 붙인다.
//     pos  — 상자 기준 글씨 자리: right | left | above | below | above-right | below-right
//     at   — 상자 없이 글씨만 둘 자리(이미지 좌표). pos 대신 쓴다.
//     dx, dy — 글씨를 더 옮길 픽셀. fs — 이 글씨만 다른 크기.
//     color, width — 이 상자만 다른 색 · 굵기. 그림의 boxWidth — 이 그림의 상자 굵기(사진은 굵게).
const fs = require('fs')
const path = require('path')

const USAGE = 'usage: node compose.cjs --spec <marks.json> [--raw <dir>] [--out <dir>] [--playwright <dir>] [name ...]'

function parseArgs(argv) {
  const a = { names: [] }
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i]
    if (k === '-h' || k === '--help') { a.help = true; continue }
    if (['--spec', '--raw', '--out', '--playwright'].includes(k)) {
      if (i + 1 >= argv.length) throw new Error(`${k} 뒤에 값이 없다\n${USAGE}`)
      a[k.slice(2)] = argv[++i]
      continue
    }
    if (k.startsWith('--')) throw new Error(`모르는 옵션: ${k}\n${USAGE}`)
    a.names.push(k)
  }
  return a
}

function loadPlaywright(explicit) {
  const tries = [explicit, process.env.PLAYWRIGHT_PATH, 'playwright'].filter(Boolean)
  for (const t of tries) {
    try { return require(t) } catch (e) { /* 다음 후보 */ }
  }
  console.error('Playwright 를 찾지 못했다. 설치한 뒤 다시 돌린다:\n' +
    '  npm install playwright\n  npx playwright install chromium\n' +
    '이미 다른 곳에 있으면 --playwright <node_modules/playwright 경로> 또는 PLAYWRIGHT_PATH 로 알려 준다.')
  process.exit(2)
}

function pngSize(buf) {
  return { w: buf.readUInt32BE(16), h: buf.readUInt32BE(20) }
}

async function compose({ spec: specPath, raw, out, playwright, only }) {
  const { chromium } = loadPlaywright(playwright)
  const spec = JSON.parse(fs.readFileSync(specPath, 'utf8'))
  const defaults = {
    fontSize: 30, boxWidth: 6, boxColor: '#ff0000', labelBg: '#fff27a',
    fontFamily: "'Malgun Gothic','맑은 고딕','Apple SD Gothic Neo','Noto Sans KR',sans-serif",
    ...(spec.defaults || {})
  }
  fs.mkdirSync(out, { recursive: true })
  const browser = await chromium.launch()
  const page = await browser.newPage({ deviceScaleFactor: 1 })
  const done = []
  try {
    for (const [name, fig] of Object.entries(spec.figures || {})) {
      if (only && !only.includes(name)) continue
      // 화면 캡처는 <이름>.png, 사진은 <이름>.jpg — 결과도 같은 형식으로 낸다.
      const isJpg = !fs.existsSync(path.join(raw, `${name}.png`)) && fs.existsSync(path.join(raw, `${name}.jpg`))
      const rawPath = path.join(raw, `${name}.${isJpg ? 'jpg' : 'png'}`)
      if (!fs.existsSync(rawPath)) { console.warn(`원본 없음: ${rawPath}`); continue }
      const buf = fs.readFileSync(rawPath)
      const mime = isJpg ? 'image/jpeg' : 'image/png'
      await page.setContent(`<!doctype html><html><body style="margin:0;background:#fff"><img id="raw" src="data:${mime};base64,${buf.toString('base64')}" style="display:block"></body></html>`)
      await page.evaluate(async () => { await document.fonts.ready; await document.getElementById('raw').decode() })
      const { w, h } = isJpg ? await page.evaluate(() => ({ w: document.getElementById('raw').naturalWidth, h: document.getElementById('raw').naturalHeight })) : pngSize(buf)
      await page.setViewportSize({ width: w, height: h })
      await page.evaluate(({ fig, d, w, h }) => {
        const fontSizeOf = (m) => m.fs || fig.fontSize || d.fontSize
        for (const m of fig.marks || []) {
          let b = null
          if (m.box) {
            b = { l: m.box.x, t: m.box.y, w: m.box.w, h: m.box.h }
            const el = document.createElement('div')
            // 상자 굵기 · 색은 그림(boxWidth) · 표시(width, color)마다 바꿀 수 있다.
            el.style.cssText = `position:absolute;left:${b.l}px;top:${b.t}px;width:${b.w}px;height:${b.h}px;border:${m.width || fig.boxWidth || d.boxWidth}px solid ${m.color || d.boxColor};box-sizing:border-box`
            document.body.appendChild(el)
          }
          if (!m.text) continue
          const lb = document.createElement('div')
          lb.style.cssText = `position:absolute;font-family:${d.fontFamily};font-weight:800;font-size:${fontSizeOf(m)}px;line-height:1.3;color:#111;white-space:nowrap;background:${d.labelBg};padding:0 6px`
          lb.textContent = (m.n ? `${m.n}) ` : '') + m.text
          document.body.appendChild(lb)
          const lw = lb.offsetWidth, lh = lb.offsetHeight, g = 12
          let x, y
          if (m.at || !b) {
            x = m.at ? m.at.x : 4; y = m.at ? m.at.y : 4
          } else {
            switch (m.pos || 'right') {
              case 'right': x = b.l + b.w + g; y = b.t + b.h / 2 - lh / 2; break
              case 'left': x = b.l - lw - g; y = b.t + b.h / 2 - lh / 2; break
              case 'above': x = b.l; y = b.t - lh - 6; break
              case 'below': x = b.l; y = b.t + b.h + 6; break
              case 'above-right': x = b.l + b.w - lw; y = b.t - lh - 6; break
              case 'below-right': x = b.l + b.w - lw; y = b.t + b.h + 6; break
              default: x = b.l + b.w + g; y = b.t
            }
          }
          x += m.dx || 0; y += m.dy || 0
          x = Math.max(4, Math.min(w - lw - 4, x)); y = Math.max(4, Math.min(h - lh - 4, y))
          lb.style.left = `${x}px`; lb.style.top = `${y}px`
        }
      }, { fig, d: defaults, w, h })
      await page.screenshot({
        path: path.join(out, `${name}.${isJpg ? 'jpg' : 'png'}`),
        clip: { x: 0, y: 0, width: w, height: h },
        ...(isJpg ? { type: 'jpeg', quality: 88 } : {})
      })
      done.push(name)
    }
  } finally {
    await browser.close()
  }
  return done
}

module.exports = { compose }

if (require.main === module) {
  let a
  try { a = parseArgs(process.argv.slice(2)) } catch (e) { console.error(e.message); process.exit(2) }
  if (a.help || !a.spec) { console.log(USAGE); process.exit(a.help ? 0 : 2) }
  const specDir = path.dirname(path.resolve(a.spec))
  if (!fs.existsSync(a.spec)) { console.error(`정의 파일이 없다: ${a.spec}`); process.exit(2) }
  compose({
    spec: path.resolve(a.spec),
    raw: path.resolve(a.raw || path.join(specDir, 'raw')),
    out: path.resolve(a.out || path.join(specDir, 'annotated')),
    playwright: a.playwright,
    only: a.names.length ? a.names : null
  })
    .then((done) => console.log('annotated:', done.join(', ')))
    .catch((e) => { console.error(e); process.exit(1) })
}
