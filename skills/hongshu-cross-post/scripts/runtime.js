import {homedir} from "node:os";
import {relative,isAbsolute,sep,dirname,join,resolve,delimiter,basename} from "node:path";
import {fileURLToPath} from "node:url";
import {createRequire} from "node:module";
import {readFile,writeFile,rename,mkdir,copyFile,access,constants,realpath,stat} from "node:fs/promises";
import {spawnSync} from "node:child_process";
import {randomUUID,createHash} from "node:crypto";

// 本地持久化和临时文件共用系统路径、权限与原子写入约定。
export {join,dirname,basename,isAbsolute,resolve,randomUUID,readFile,realpath,stat};
export {parse} from "node:path";
export {readdir,lstat} from "node:fs/promises";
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
  const rel=relative(dir,target);
  return isAbsolute(rel)||rel===".."||rel.startsWith(".."+sep);
}

const {env,platform}=process,win=platform==="win32",mac=platform==="darwin";
export const here=dirname(fileURLToPath(import.meta.url));
const appData=mac?join(homedir(),"Library","Application Support"):
  win?env.LOCALAPPDATA||join(homedir(),"AppData","Local"):env.XDG_DATA_HOME||join(homedir(),".local","share");
export const base=resolve(env.CROSSPOST_HOME||join(appData,"HongshuCrosspost"));
const data=resolve(env.CROSSPOST_DATA||base);
export let home=base,root=data,slot="default";
export function slotDir(id,dir=base){
  if(id==="default")return dir;
  if(!/^[a-f0-9]{16}$/.test(id))throw Error("账号组标识无效");
  return join(dir,"profiles",id);
}
export function activate(id){
  home=slotDir(id);
  root=slotDir(id,data);
  slot=id;
}
const runtime = join(base, "runtime");
export const requireRuntime = createRequire(join(runtime, "package.json"));
export const pinned=()=>createRequire(import.meta.url)("./package.json").dependencies["playwright-core"];

export function browserEngine() {
  if (requireRuntime("playwright-core/package.json").version !== pinned())
    throw Error("发布工具版本需要更新，请运行 setup");
  return requireRuntime("playwright-core").chromium;
}
export async function chrome(){
  const app="Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
  const paths=mac?["/"+app,join(homedir(),app)]:
    win?[env.PROGRAMFILES,env["PROGRAMFILES(X86)"],env.LOCALAPPDATA]
      .filter(Boolean).map(dir=>join(dir,"Google","Chrome","Application","chrome.exe")):
    ["/usr/bin/google-chrome","/opt/google/chrome/chrome"];
  for(const file of paths){
    try{await access(file);return file;}catch{}
  }
  throw Error("请从 https://www.google.cn/chrome/ 安装 Chrome，然后继续");
}
async function npmCli() {
  const bin=dirname(process.execPath), cli="node_modules/npm/bin/npm-cli.js";
  const candidates=win?[join(bin,cli)]:[
    resolve(bin,"../lib",cli), resolve(bin,"../libexec/lib",cli), join(bin,"npm"),
    ...(env.PATH||"").split(delimiter).filter(Boolean).map(dir=>resolve(dir,"npm"))
  ];
  for(const candidate of candidates){
    try{
      const target=await realpath(candidate);
      if(basename(target)!=="npm-cli.js" || !(await stat(target)).isFile())continue;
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
      await copyFile(join(here, name), join(runtime, name));
    const npm=await npmCli();
    const install=(registry)=>spawnSync(process.execPath,[
      npm,"ci","--ignore-scripts","--no-audit","--no-fund","--fetch-retries=1",
      "--fetch-timeout=20000","--registry="+registry,"--replace-registry-host=always","--cache",join(runtime,"cache")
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
  if(!quietContexts.has(page.context()))return page.bringToFront();
  throw Object.assign(Error(message),{handoff:{status:"needs_user",message,requiresVisibleLogin:true,pageKept:false}});
}
export async function launch({ visible = false } = {}) {
  try{
    const executablePath=await chrome();
    await privateDir(home);
    const context=await browserEngine().launchPersistentContext(join(home,"profile"),{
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
export async function backgroundTab(ctx){
  const anchor=ctx.pages().find(p=>!p.isClosed());
  if(!anchor)return ctx.newPage();
  const cdp=await ctx.newCDPSession(anchor),url="about:blank#crosspost-"+randomUUID();
  try{
    const [page]=await Promise.all([
      ctx.waitForEvent("page",{predicate:p=>p.url()===url}),
      cdp.send("Target.createTarget",{url,background:true,newWindow:false})
    ]);
    return page;
  }finally{await cdp.detach();}
}
