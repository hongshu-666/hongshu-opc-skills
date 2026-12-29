import {privateDir,home,root,backgroundTab,check,taskOf,digest,normalizeReceipt,save,read,
  availableSubmission,reserveSubmission,platformAssets,config,actualTitle,bookingTime,
  join,dirname} from "./control.js";
import {verify} from "./account.js";
import {guard} from "./plan.js";
import {assetHash,readAssets} from "./material.js";
import {validateChoices} from "./config.js";
import {receiptDirectory,capture} from "./evidence.js";
import {editorStep,submitControl} from "./page.js";
import {photoRows,submitButton,photoReceipt,saveXhsDraft} from "./photo-receipt.js";

// 兼容四类旧键。
function markerFor(k,t,media,m,at,draft){
  const account=t.account.selfPath||t.account.value,video=m.video?.sha256;
  const key=at?["scheduled",k+"-"+media,account,video||m.signature,at]:
    draft?["photo-draft",k,account,assetHash(m)]:video?[k,account,video]:["photo",k,account,m.signature];
  return join(home,"submissions",digest(key)+".json");
}
export async function execute(row,input,plan,{book,id,context,preview,recover,warn,onQr,onSubmit}){
  const {platform:k,type:media,at,account}=row,{t,assets:all,approval}=taskOf(row,plan);
  const photo=media==="photo",assets=photo?all:platformAssets(all,k);
  const draft=k==="xhs"&&t.action==="draft";
  const job=row.job||input,{receiptDir,testBatch}=job;
  const item=row.job?job.items?.[0]||job:input.items?.[parseInt(row.key)-1]||input;
  const scope=k+"-"+media,dir=join(root,"runs",id,at?scope:""),out=receiptDir??dir;
  const recheck=async refresh=>guard(row,input,plan,book.rows,
    async()=>(await import("./query.js")).backendSlots(await context(),row,refresh),warn);
  async function material(){
    const fresh=await readAssets({...item,type:media,targets:[t],video:item.video??assets.video?.name});
    check(assetHash(fresh)===row.signature,"素材或文案已变化，请核对该项");
    return fresh;
  }
  if(!recover){
    await recheck(false);
    validateChoices(t,photo);
  }
  const m=recover?assets:await material(),marker=markerFor(k,t,media,m,at,draft);
  const previous=await read(marker);
  function identify(record){
    record.platform=k;
    record.media=media;
    if(photo&&k==="douyin"){
      record.includeTitle??=!!t.includeTitle;
      record.captionPrefix??=t.captionPrefix||m.body.trim().slice(0,18);
    }
  }
  let record=previous;
  const persist=async value=>{
    try{await save(marker,value);}finally{await book.refresh(marker);}
  };
  if(recover)check(record?.approval===approval&&record?.session===id,"没有本批提交记录");
  else check(availableSubmission(previous,id),"该素材已有提交记录，先查原回执");
  if(receiptDir!=null)await receiptDirectory(out);
  for(const d of [dir,dirname(marker)])await privateDir(d);
  const ctx=await context();
  const {page}=await verify(ctx,k,t.account,{photo,keep:photo&&!recover});
  const list=await backgroundTab(ctx);
  const special=draft||k==="mp",api=!special&&await import("./collect.js");
  const shot=(p,name)=>capture(p.locator("body"),out,id+"-"+name);
  let edit;
  try{
    if(!recover){
      const noteWarning=msg=>warn(row.key+" "+msg,true);
      if(at)bookingTime(at,k);
      const form=photo?await import("./photo-form.js"):await import("./editor.js");
      const uid=t.account.selfPath?.slice(1);
      const rows=special?[]:await api.works(list,k,uid);
      if(at&&testBatch)check(!rows.some(a=>a.title===t.title||a.caption.includes(t.title)),"后台已有同名稿，请给测试稿使用可区分的名称");
      const old=special?await photoRows(list,t,m,null,noteWarning):rows.map(a=>a.workId);
      edit=await form.entry(photo?page:await backgroundTab(ctx),k);
      const ready=await form.prepare(edit,t,m,dir,preview||!!receiptDir);
      check(photo?ready.count===m.photos.length:ready.proof?.slots?.length,"未能核实成稿");
      if(ready.silent)await noteWarning("未找到合规版本，已按授权不配乐");
      const schedule=at&&await import("./schedule.js");
      const label=at&&config(k).label+(photo?"图文":"视频");
      const scheduledAt=at?await editorStep("设置预约时间",()=>schedule.setSchedule(edit,t),label):undefined;
      const title=photo&&!at?actualTitle(t,m):t.title;
      await verify(ctx,k,t.account,{photo});
      await material();
      if(receiptDir!=null)await receiptDirectory(out);
      await recheck(true);
      if(preview)return {title,scheduledAt,images:photo&&!at?ready:undefined,proof:at?undefined:ready.proof?.file};
      await onSubmit();
      if(photo){
        await form.verifyCopy(edit,t,m,ready);
        await form.checkImages(edit,k,m,"提交前核对",ready.sourceHash);
      }else{
        check(edit.url()===ready.url,"编辑页面已切换");
        await form.verifyText(edit,t);
        if(at&&k==="bilibili")await form.declaration(edit,t,false);
      }
      // 不可逆点击前排他占位。
      const reserve=async(action=t.action)=>{
        const note=draft?ready.skipped?.replace("已按普通笔记发出","已按普通笔记存草稿"):ready.skipped;
        const stamp=new Date().toISOString();
        record={state:"uncertain",session:id,approval,account,title,
          baseline:action===t.action?old:[],started:at?stamp:Date.now(),testBatch,note};
        identify(record);
        if(at)record.scheduleAt=at;
        else if(photo)record.action=action;
        else record.utc=stamp;
        try{await reserveSubmission(marker,id,previous,record);}finally{await book.refresh(marker);}
      };
      if(at||!photo){
        const {btn,pos}=await submitControl(edit,k,at?"schedule":undefined);
        if(at){
          await btn.click({...pos,trial:true,timeout:5000});
          await editorStep("回读预约时间",()=>schedule.verifySchedule(edit,t),label);
        }else if(k==="bilibili")await form.declaration(edit,t,false);
        await reserve();
        await btn.click(pos);
        await edit.waitForTimeout(at?2800:3000);
      }else if(draft)await saveXhsDraft(edit,reserve);
      else{
        const result=await submitButton(edit,t,reserve,onQr);
        if(result.needsQr){
          if(result.cancelled&&record?.session===id&&record.state==="uncertain")await persist({...record,state:"needs_user"});
          throw Object.assign(Error(result.message),{handoff:{...result,status:"needs_user",requiresVisibleLogin:true,pageKept:false}});
        }
        if(result.fallback||result.appmsgid){
          Object.assign(record,{fallback:result.fallback,fallbackAppmsgid:result.appmsgid});
          await persist(record);
        }
        await edit.waitForTimeout(1200);
      }
    }
    if(record.state==="removed"||record.state==="receipt"&&(!at||record.verified))return record;
    if(recover&&!special)identify(record);
    const proof=special?await photoReceipt(list,t,m,record,out,id,!!receiptDir):
      await api.receipt(list,t,record,item.durationSeconds,async key=>{
        record.key=key;
        await persist(record);
      });
    if(!special)await verify(ctx,k,t.account);
    if(!special&&receiptDir)proof.desktop=[await shot(list,scope)];
    record=normalizeReceipt({...record,...proof,state:"receipt"});
    await persist(record);
    return record;
  }catch(error){
    const p=record?.session===id?list:edit;
    if(p&&!p.isClosed())await shot(p,"待核").catch(()=>{});
    throw error;
  }
}
