import {chrome,home,browserEngine,pinned,requireRuntime,binding,route,platformNames as platforms,
  join,realpath} from "./control.js";
import {fileURLToPath} from "node:url";

export async function environment(){
  const node={version:process.versions.node,file:process.execPath},accounts={},needs=[];
  let file=null,playwright=null;
  if(parseInt(node.version)<20)needs.push("安装 Node.js 20 或更新的 LTS 版");
  try{file=await chrome();}catch(e){needs.push(e.message);}
  try{
    playwright=requireRuntime("playwright-core/package.json").version;
    browserEngine();
  }catch{needs.push("运行 setup 安装锁定的 playwright-core "+pinned());}
  for(const k of platforms){
    const {display,uid}=await binding(k)||{};
    if(typeof display==="string")accounts[k]=uid?{display,uid}:display;
  }
  return {ready:!needs.length,cached:false,profile:join(home,"profile"),node,chrome:file,playwright,accounts,needs};
}
if(process.argv[1]&&await realpath(process.argv[1]).catch(()=>null)===fileURLToPath(import.meta.url)){
  try {
    await route("env",["status"]);
    const value = await environment();
    console.log(JSON.stringify(value));
    if (!value.ready) process.exitCode = 1;
  } catch(e) {console.error(e.message);process.exitCode=1;}
}
