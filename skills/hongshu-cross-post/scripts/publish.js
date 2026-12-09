import {setup} from "./runtime.js";
const [cmd,id]=process.argv.slice(2);
try{
 let value;
 if(["run","batch-worker","query","pref"].includes(cmd))value=await (await import("./batch.js")).command(cmd,process.argv.slice(3));
 else if(cmd==="open")value=await (await import("./open.js")).openTargets(process.argv.slice(3));
 else if(cmd==="open-worker")await (await import("./open.js")).openTargetWorker(id,process.argv.slice(4));
 else if(cmd==="env"&&id==="bind")value=await (await import("./bind.js")).bind(process.argv.slice(4));
 else if(cmd==="setup"){
   value=await setup();
   const {environment}=await import("./environment.js");await environment({cache:true});
 }else throw Error("用法：sh scripts/run.sh run 任务.json | run --preview 任务.json | run --status/--resume 批次号 | query --batch 批次号 | pref show/set/clear | open 目标...（xhs-drafts、mp、douyin、xhs、bilibili、channels）；Windows 使用 scripts/run.ps1");
 if(value)console.log(JSON.stringify(value));
 if(value?.error||Object.values(value||{}).some(x=>x?.error))process.exitCode=1;
}catch(e){console.error(e.message.split("Call log")[0]);process.exitCode=1;}
