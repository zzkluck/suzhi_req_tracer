import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path'; import os from 'node:os'; import { fileURLToPath, pathToFileURL } from 'node:url';
const require=createRequire(import.meta.url); const {chromium}=require('../studio/node_modules/playwright-core');
const HERE=path.dirname(fileURLToPath(import.meta.url)); const URL=pathToFileURL(path.join(HERE,'..','delivery-report.html')).href;
fs.mkdirSync(path.join(HERE,'qa-shots'),{recursive:true});
const b=await chromium.launch({executablePath:process.env.CHROME_BIN||path.join(os.homedir(),'Library/Caches/ms-playwright/chromium_headless_shell-1208/chrome-headless-shell-mac-arm64/chrome-headless-shell'),headless:true});
async function run(vp,prefix,selectors){const ctx=await b.newContext({viewport:vp,deviceScaleFactor:1,locale:'zh-CN'});const p=await ctx.newPage();await p.goto(URL,{waitUntil:'load'});await p.waitForTimeout(300);
await p.evaluate(()=>{document.documentElement.style.scrollBehavior='auto';});
for(const [name,sel,offset] of selectors){await p.evaluate(({sel,offset})=>{const e=document.querySelector(sel);const y=e.getBoundingClientRect().top+window.scrollY-(offset??70);window.scrollTo(0,Math.max(0,y));},{sel,offset});await p.waitForTimeout(220);await p.screenshot({path:path.join(HERE,'qa-shots',`review-${prefix}-${name}.png`)});}
await ctx.close();}
await run({width:1440,height:1000},'1440',[['summary','#summary',62],['summary-b','.boundary-block',100],['register','#register',62],['register-b','#register tbody tr:nth-child(6)',100],['paths','#paths',62],['paths-b','.design-note',95],['paths-c','.shots .shot:nth-child(2)',90],['paths-d','.shots-duo',100],['paths-e','.qa-panel',110],['paths-f','.vsix',100],['arch','#architecture',62],['arch-b','.arch-figure',100],['arch-c','.decisions',110],['arch-d','.semantic-layers',220],['ev','#evidence',62],['ev-b','.freeze-card',100],['ev-c','.model-snapshot',95],['ev-d','.timeline',110],['ev-e','.incidents',110],['ev-f','.dox-grid',110],['ev-g','.gtest-card',100],['index','#index',62],['roadmap','#roadmap',62],['roadmap-b','.roadmap',100],['roadmap-c','.go-gate',160],['appendix','#appendix',62],['appendix-b','.fingerprints',110],['appendix-c','.colophon',260]]);
await run({width:390,height:844},'390',[['top','.cover',0],['summary','#summary',56],['register','#register',56],['register-b','#register tbody tr:nth-child(6)',70],['paths','#paths',56],['paths-b','.shots',70],['arch','#architecture',56],['arch-b','.arch-figure',70],['ev','#evidence',56],['ev-b','.freeze-card',70],['ev-c','.timeline',70],['ev-d','.incidents',70],['ev-e','.gtest-card',70],['index','#index',56],['roadmap','#roadmap',56],['roadmap-b','.rtable.risks',70],['appendix','#appendix',56],['appendix-b','.fingerprints',70]]);
await b.close();
