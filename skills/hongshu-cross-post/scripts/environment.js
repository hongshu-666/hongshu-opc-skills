import path from "node:path";
import {realpath} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import {chrome,home,browserEngine,pinned,requireRuntime} from "./runtime.js";
import {binding,route,platforms} from "./control.js";

export async function environment(){
  const result={ready:false,cached:false,profile:path.join(home,"profile"),
    node:{version:process.versions.node,file:process.execPath},chrome:null,playwright:null,accounts:{},needs:[]};
  if(Number(process.versions.node.split(".")[0])<20)result.needs.push("安装 Node.js 20 或更新的 LTS 版");
  try{result.chrome=await chrome();}catch(e){result.needs.push(e.message);}
  try{
    result.playwright=requireRuntime("playwright-core/package.json").version;
    browserEngine();
  }catch{result.needs.push("运行 setup 安装锁定的 playwright-core "+pinned());}
  for (const platform of platforms) {
    const account=await binding(platform);
    if(typeof account?.display==="string")result.accounts[platform]=account.uid?{display:account.display,uid:account.uid}:account.display;
  }
  result.ready=!result.needs.length;
  return result;
}
if (process.argv[1] && await realpath(process.argv[1]).catch(() => null) === fileURLToPath(import.meta.url)) {
  try {
    await route("env",["status"]);
    const value = await environment();
    console.log(JSON.stringify(value));
    if (!value.ready) process.exitCode = 1;
  } catch(e) {console.error(e.message);process.exitCode=1;}
}
