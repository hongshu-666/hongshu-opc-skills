import { homedir, platform } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import {readFile,writeFile,rename,mkdir,copyFile,access,constants,realpath,stat} from "node:fs/promises";
import { spawnSync } from "node:child_process";
import {randomUUID,createHash} from "node:crypto";

// 区分普通 JSON 与追加快照。
export const loadJson=async file=>JSON.parse(await readFile(file,"utf8"));
export const createFile=(file,data)=>writeFile(file,data,{flag:"wx",mode:0o600});
export async function replaceFile(file,write){
  const tmp=file+"."+randomUUID()+".tmp";
  await write(tmp);
  await rename(tmp,file);
}
export const privateDir=dir=>mkdir(dir,{recursive:true,mode:0o700});
export const absent=e=>{if(e.code!=="ENOENT")throw e;};

export const hashBytes=bytes=>createHash("sha256").update(bytes).digest("hex");
export function outside(dir,target){
  const rel=path.relative(dir,target);
  return path.isAbsolute(rel)||rel===".."||rel.startsWith(".."+path.sep);
}

export const here = path.dirname(fileURLToPath(import.meta.url));
const appData =
  platform() === "darwin"
    ? path.join(homedir(), "Library", "Application Support")
    : platform() === "win32"
      ? process.env.LOCALAPPDATA || path.join(homedir(), "AppData", "Local")
      : process.env.XDG_DATA_HOME || path.join(homedir(), ".local", "share");
export const base = path.resolve(process.env.CROSSPOST_HOME || path.join(appData, "HongshuCrosspost"));
export let home=base, root=path.resolve(process.env.CROSSPOST_DATA||base), slot="default";
export function slotDir(id) {
  if(id==="default")return base;
  if(!/^[a-f0-9]{16}$/.test(id))throw Error("账号组标识无效");
  return path.join(base,"profiles",id);
}
export function activate(id){
  home=slotDir(id);slot=id;
  if(id!=="default")root=process.env.CROSSPOST_DATA?path.resolve(process.env.CROSSPOST_DATA,"profiles",id):home;
}
const runtime = path.join(base, "runtime");
export const requireRuntime = createRequire(path.join(runtime, "package.json"));
export const pinned=()=>createRequire(import.meta.url)("./package.json").dependencies["playwright-core"];

export function browserEngine() {
  if (requireRuntime("playwright-core/package.json").version !== pinned())
    throw Error("发布工具版本需要更新，请运行 setup");
  return requireRuntime("playwright-core").chromium;
}
export async function chrome(){
  const mac="Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
  const paths=platform()==="darwin"?["/"+mac,path.join(homedir(),mac)]:
    platform()==="win32"?[process.env.PROGRAMFILES,process.env["PROGRAMFILES(X86)"],process.env.LOCALAPPDATA]
      .filter(Boolean).map(dir=>path.join(dir,"Google","Chrome","Application","chrome.exe")):
    ["/usr/bin/google-chrome","/opt/google/chrome/chrome"];
  for(const file of paths){
    try{await access(file);return file;}catch{}
  }
  throw Error("请从 https://www.google.cn/chrome/ 安装 Chrome，然后继续");
}
async function npmCli() {
  const bin=path.dirname(process.execPath), cli="node_modules/npm/bin/npm-cli.js";
  const candidates=platform()==="win32"?[path.join(bin,cli)]:[
    path.resolve(bin,"../lib",cli), path.resolve(bin,"../libexec/lib",cli), path.join(bin,"npm"),
    ...(process.env.PATH||"").split(path.delimiter).filter(Boolean).map(dir=>path.resolve(dir,"npm"))
  ];
  for(const candidate of candidates){
    try{
      const target=await realpath(candidate);
      if(path.basename(target)!=="npm-cli.js" || !(await stat(target)).isFile())continue;
      await access(target,constants.R_OK);
      return target;
    }catch{}
  }
  throw Error("此 Node 缺少配套 npm，请选择带 npm 的 Node LTS 安装目录后重试");
}
export async function setup() {
  const browser = await chrome();
  try {
    browserEngine();
  } catch {
    await privateDir(runtime);
    for (const name of ["package.json", "package-lock.json"])
      await copyFile(path.join(here, name), path.join(runtime, name));
    const npm=await npmCli();
    const install=(registry)=>spawnSync(process.execPath,[
      npm,"ci","--ignore-scripts","--no-audit","--no-fund","--fetch-retries=1",
      "--fetch-timeout=20000","--registry="+registry,"--replace-registry-host=always","--cache",path.join(runtime,"cache")
    ],{cwd:runtime,encoding:"utf8",maxBuffer:4*1024*1024});
    let run=install("https://registry.npmjs.org");
    if(run.status!==0 && /EAI_AGAIN|ETIMEDOUT|ENOTFOUND|ECONNRESET|ECONNREFUSED|ERR_SOCKET_TIMEOUT|HTTP 50[234]/i.test(run.stderr||""))
      run=install("https://registry.npmmirror.com");
    if(run.error || run.status!==0) throw Error("依赖安装失败："+(run.error?.code || (run.stderr||"").match(/(?:code|errno) (\w+)/)?.[1] || run.status));
    browserEngine();
  }
  return { browser, playwright: pinned() };
}
export const busyHint="专用浏览器正被占用。请等待任务结束，或保存编辑并关闭手动打开的专用 Chrome 全部标签页后重试。见 references/access.md。";
const quietContexts = new WeakSet();
export async function requestHuman(page, message) {
  if (quietContexts.has(page.context())) {
    const error = Error(message);
    error.handoff = {status:"needs_user", message, requiresVisibleLogin:true, pageKept:false};
    throw error;
  }
  await page.bringToFront();
}
export async function launch({ visible = false } = {}) {
  try{
    const executablePath=await chrome();
    await privateDir(home);
    const context=await browserEngine().launchPersistentContext(path.join(home,"profile"),{
      executablePath,headless:!visible,chromiumSandbox:true,
      viewport:visible?null:{width:1440,height:900},acceptDownloads:false,
      args:["--no-first-run","--no-default-browser-check"]
    });
    if(!visible)quietContexts.add(context);
    context.setDefaultTimeout(8000);
    context.setDefaultNavigationTimeout(30000);
    return context;
  }catch(e){
    const denied=/sandbox initialization failed: (?:Operation not permitted|Permission denied)/i.test(e.message);
    const reason=denied?"宿主沙箱受限":e.message.split("Call log")[0].trim();
    throw Error("专用浏览器启动失败，立即停止，禁重试、禁翻 JS。查阅 references/access.md。"+reason,{cause:e});
  }
}

export async function withBrowser(fn,visible=false){
  const ctx=await launch({visible});
  try{return await fn(ctx);}finally{await ctx.close();}
}

// 同窗开后台标签。
export async function backgroundTab(context) {
  const anchor = context.pages().find(page => !page.isClosed());
  if (!anchor) return context.newPage();
  const connection = await context.newCDPSession(anchor);
  const url = "about:blank#crosspost-" + randomUUID();
  try {
    const [page] = await Promise.all([
      context.waitForEvent("page", { predicate: tab => tab.url() === url }),
      connection.send("Target.createTarget", { url, background: true, newWindow: false }),
    ]);
    return page;
  } finally {
    await connection.detach();
  }
}
