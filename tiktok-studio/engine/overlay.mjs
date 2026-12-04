// Rend des calques transparents 1080×1920 (bandeau, sous-titres) en PNG.
//   echo '[{"out":"bandeau.png","html":"<div class=\"tag\">INFO</div>"}]' | node engine/overlay.mjs
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { fontCss } from './fonts.mjs';

const { chromium } = createRequire(import.meta.url)('playwright');
const CSS = `
html,body{margin:0;width:1080px;height:1920px;background:transparent;overflow:hidden}
.anton{font-family:'Anton',sans-serif;text-transform:uppercase;line-height:1}
.tag{position:absolute;left:60px;top:1196px;background:#E1001A;color:#fff;font-size:54px;letter-spacing:3px;padding:12px 28px 14px}
.title{position:absolute;left:60px;top:1282px;background:rgba(255,255,255,.97);color:#0A0F1F;font-size:56px;letter-spacing:1px;padding:13px 28px 15px;white-space:nowrap}
.cap{position:absolute;left:90px;width:900px;bottom:748px;display:flex;justify-content:center}
/* épisodes dialogués : étiquette de série, titre d'accroche, gros sous-titres, carton de fin */
.out{text-shadow:6px 0 0 #0A0F1F,-6px 0 0 #0A0F1F,0 6px 0 #0A0F1F,0 -6px 0 #0A0F1F,4px 4px 0 #0A0F1F,-4px 4px 0 #0A0F1F,4px -4px 0 #0A0F1F,-4px -4px 0 #0A0F1F,0 12px 0 rgba(0,0,0,.45)}
.epi{position:absolute;left:0;width:1080px;top:168px;display:flex;justify-content:center}
.epi span{font-size:42px;letter-spacing:4px;background:#FFD43B;color:#0A0F1F;padding:10px 26px 12px;border-radius:999px}
.hook{position:absolute;left:60px;width:960px;top:250px;text-align:center;font-size:96px;line-height:1.06;color:#fff}
.sub{position:absolute;left:150px;width:780px;top:1236px;text-align:center;font-size:80px;line-height:1.08;text-wrap:balance}
.endt{position:absolute;left:0;width:1080px;top:720px;text-align:center;font-size:170px;color:#FFD43B}
.ends{position:absolute;left:110px;width:860px;top:930px;text-align:center;font-size:74px;line-height:1.08;color:#fff;text-wrap:balance}
.card{position:absolute;left:90px;width:900px;top:800px;text-align:center;font-size:112px;line-height:1.08;color:#fff;text-wrap:balance}
.dim{position:absolute;left:0;top:0;width:1080px;height:1920px;background:rgba(5,8,18,.55)}
/* nom du personnage au-dessus de son sous-titre, avec sa pastille quand il parle hors champ */
.who{position:absolute;left:0;width:1080px;top:1126px;height:92px;display:flex;justify-content:center;align-items:center;gap:16px}
.who span{font-size:40px;letter-spacing:3px;color:#0A0F1F;padding:8px 22px 10px;border-radius:999px;box-shadow:0 5px 0 rgba(0,0,0,.45)}
.who img{width:112px;height:112px;border-radius:50%;object-fit:cover;border:6px solid #fff;box-shadow:0 5px 0 rgba(0,0,0,.45)}
/* ombre d'une main qui approche */
.shade{position:absolute;left:0;top:0;width:1080px;height:1920px;filter:blur(8px);opacity:.45}
.cap span{font-family:'Inter',sans-serif;font-weight:800;font-size:48px;line-height:1.22;color:#fff;text-align:center;
  background:rgba(0,0,0,.62);padding:12px 26px 14px;border-radius:16px}
`;
const jobs = JSON.parse(readFileSync(0, 'utf8'));
const browser = await chromium.launch({ args: ['--font-render-hinting=none'] });
const page = await browser.newPage({ viewport: { width: 1080, height: 1920 } });
for (const job of jobs) {
  await page.setContent(`<!doctype html><meta charset="utf-8"><style>${fontCss()}${CSS}</style><body>${job.html}</body>`);
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(() => Promise.all([...document.images].map((i) => i.decode().catch(() => {}))));
  await page.screenshot({ path: job.out, omitBackground: true });
}
await browser.close();
