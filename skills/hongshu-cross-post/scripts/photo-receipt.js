import path from "node:path";
import {config,receiptDate,normalizedDate,titleCards,immediateStatus} from "./platforms.js";
import {capture} from "./evidence.js";
import {actualTitle,verifyCopy,checkImages} from "./photo-form.js";
import {fitPhotoPage,mpHome} from "./photo-entry.js";
import {digest} from "./material.js";
import {readySubmitButton} from "./page.js";
import {requestHuman} from "./runtime.js";

export async function openList(p,t,refresh=false){
 const k=t.platform,broadcast=k==="mp"&&t.action==="broadcast";
 await fitPhotoPage(p,k);
 if(refresh){try{await p.reload({waitUntil:"domcontentloaded"});}catch(e){if(!e.message.includes("ERR_ABORTED"))throw e;await p.waitForLoadState("domcontentloaded");}}
 else if(k==="mp"){
   await p.goto(mpHome,{waitUntil:"domcontentloaded"});
   const entry=p.getByText(broadcast?"发表记录":"草稿箱",{exact:true}).filter({visible:true});
   const section=p.getByText("内容管理",{exact:true}).filter({visible:true});
   await entry.or(section).first().waitFor();
   if(!await entry.count())await section.first().click();
   await entry.first().click();
 }else await p.goto(config(k).list,{waitUntil:"domcontentloaded"});
 if(broadcast){await p.locator(".publish_record_history").waitFor();await p.locator(".weui-desktop-mass__content").or(p.getByText(/暂无发表记录|暂无数据/)).first().waitFor();return;}
 const ready=k==="mp"?p.locator('.weui-desktop-draft__toolbar').or(p.getByText("暂无素材",{exact:true})):p.locator(config(k).listCard).or(p.getByText(/^(暂无作品|暂无笔记|暂无相关作品|没有找到相关笔记)$/));
 await ready.first().waitFor({timeout:15000});
 if(k==="mp"){
   const tab=p.locator(".header_button:not(.currentTab) button").filter({hasText:/^\s*贴图/}).first();
   if(await tab.count()){await tab.click();await p.locator(".header_button.currentTab").filter({hasText:/^\s*贴图/}).waitFor({timeout:8000});await p.waitForTimeout(600);}
   await p.locator(".weui-desktop-card[data-appid]").or(p.getByText("暂无素材",{exact:true})).first().waitFor();
 }
}
export function matching(p,t,m){
 const label=actualTitle(t,m)||m.body.split("\n")[0].slice(0,18);
 if(t.platform==="mp"&&t.action==="broadcast")return p.locator(".publish_record_history .weui-desktop-mass__content").filter({has:p.getByText(label,{exact:true})});
 if(t.platform!=="mp")return titleCards(p,t.platform,label);
 return p.locator(".weui-desktop-card[data-appid]").getByText(label,{exact:true}).filter({visible:true});
}
export async function rowKey(row,k,action){
 if(k==="mp"&&action==="draft"){
   const id=await (await draftCard(row)).getAttribute("data-appid");
   if(!/^\d+$/.test(id||""))throw Error("草稿卡片缺少可核对的稿件编号");
   return id;
 }
 const text=await row.innerText();
 if(k==="mp"){
   const link=row.locator("a.weui-desktop-mass-appmsg__title");
   if(await link.count()){
     const href=await link.first().getAttribute("href");
     if(href&&/^https?:\/\//.test(href))return digest([href]);
   }
   return digest([text.replace(/\s+/g," ").trim()]);
 }
 // Keep the raw timestamp for existing keys. Normalize only previously unreadable dates.
 const time=(text.match(receiptDate)??normalizedDate(text).match(receiptDate))?.[0];
 if(!time)throw Error("作品行未读到提交时间");
 return digest([time,await row.evaluate(e=>{const img=e.querySelector('img[class^="creator-work-card__image-"],img.content,img');return img?.currentSrc?new URL(img.currentSrc).pathname:"";})]);
}
export async function keys(p,t,m){
 const out=[];for(const row of await matching(p,t,m).all())out.push(await rowKey(row,t.platform,t.action));return out;
}
const mpQuotaRe=/(?:群发|通知)次数.{0,4}(?:已用完|不足|为\s*0)|已无.{0,6}(?:群发|通知)次数|已达今日.{0,6}上限|无法开启群发通知/;
const mpDialogSel='.weui-desktop-dialog:visible,[role=dialog]:visible';
const closeDialog=async d=>{const b=d.getByRole("button",{name:/^(取消|关闭)$/}).filter({visible:true}).or(d.locator(".weui-desktop-dialog__close-btn:visible")).first();if(await b.count())await b.click();await d.waitFor({state:"hidden",timeout:5000}).catch(()=>{});};

export async function submitButton(p,t,reserve,onQr){
 const k=t.platform, origin=k==="mp"?mpHome:config(k).edit;
 const findBtn=async label=>{
   let b=k==="xhs"?p.locator("xhs-publish-btn:visible"):p.getByRole("button",{name:label,exact:true}).filter({visible:true});
   if(!await b.count()&&k==="mp")b=p.getByText(label,{exact:true}).filter({visible:true});
   const pos=await readySubmitButton(p,k,origin,b,"发布");
   return {btn:b,pos};
 };
 const {btn,pos}=await findBtn(k==="mp"?(t.action==="draft"?"保存为草稿":"发表"):"发布");
 if(k==="douyin"){
   await btn.scrollIntoViewIfNeeded();
   try{await btn.click({...pos,trial:true,timeout:10000});}
   catch(e){const reason=e.message.split("\n").find(l=>/intercepts pointer events|not visible|not enabled|detached/i.test(l));throw Error("未点击提交，编辑页按钮不可用："+(reason?.trim().slice(0,180)||"请检查遮挡或官网提示"));}
 }
 if(k!=="mp"){await reserve(t.action);await btn.click(pos);return {action:t.action};}
 const waitIdle=async()=>p.getByText(/自动保存中/).filter({visible:true}).first().waitFor({state:"hidden",timeout:12000}).catch(()=>{});
 if(t.action==="draft"){
   await waitIdle();await reserve("draft");
   for(let i=0;i<2;i++){
     await btn.click();
     if(await p.getByText("保存成功",{exact:true}).filter({visible:true}).first().waitFor({timeout:8000}).then(()=>true,()=>false))break;
     await waitIdle();
   }
   return {action:"draft"};
 }
 await waitIdle();
 const dialogs=p.locator(mpDialogSel).filter({hasText:/发表|群发|确认|次数|扫码|二维码/});
 for(let i=0;i<2;i++){
   await btn.click();
   if(await dialogs.first().waitFor({timeout:7000}).then(()=>true,()=>false))break;
   const err=await p.getByText(/校验失败|必须插入一张图片/).filter({visible:true}).first().innerText().catch(()=>"");
   if(err)throw Error("公众号发表前校验未通过："+err.trim());
   if(i)throw Error("未弹出发表确认框，请核对编辑页");
   await p.waitForTimeout(800);
 }
 const dialog=dialogs.first(), text=(await dialog.innerText()).trim();
 if(mpQuotaRe.test(text)){
   await closeDialog(dialog);
   const {btn:draftBtn}=await findBtn("保存为草稿");
   await reserve("draft");await draftBtn.click();
   await p.waitForFunction(()=>new URLSearchParams(location.search).has("appmsgid"),null,{timeout:6000}).catch(()=>{});
   return {action:"draft",fallback:"今日群发额度已用完，已转存草稿",appmsgid:new URL(p.url()).searchParams.get("appmsgid")||null};
 }
 if(!/无需开启群发通知/.test(text)){
   if(/群发对象|发送对象/.test(text)&&!/全部(?:用户|粉丝)|所有(?:用户|粉丝)/.test(text))throw Error("请核对群发受众，此页保留");
   const toggle=dialog.getByRole("checkbox",{name:/群发通知/});
   if(await toggle.count()===1&&await toggle.isEnabled()&&!await toggle.isChecked())await toggle.check();
 }
 if(await dialog.locator('.mass-send__timer-wrp input[type="checkbox"]:checked').count())throw Error("弹窗误开了定时发表，已停止提交");
 const okRe=/^(发表|确认发表|群发|确认群发|立即群发)$/;
 let ok=dialog.locator("button.weui-desktop-btn_primary:visible").filter({hasText:okRe});
 if(!await ok.count())ok=dialog.getByRole("button",{name:okRe}).filter({visible:true});
 const message="公众号发表需要本人微信扫码确认",handoff={needsQr:true,kind:"action_qr",message};
 if(await ok.count()!==1||!await ok.isEnabled()){
   if(!/扫码|二维码/.test(text))throw Error("发表确认按钮不可用，请核对官网弹窗");
   try{await requestHuman(p,message);}
   catch(e){if(e.handoff?.status==="needs_user")return handoff;throw e;}
   await reserve("broadcast");await onQr?.(message);
   await dialog.waitFor({state:"hidden",timeout:600000});
   return {action:"broadcast"};
 }
 const editorUrl=p.url();
 await reserve("broadcast");await ok.click();
 const qr=p.locator(mpDialogSel).filter({hasText:/扫码|二维码/}).first();
 if(await qr.waitFor({timeout:2500}).then(()=>true,()=>false)){
   try{await requestHuman(p,message);}
   catch(e){
     if(e.handoff?.status!=="needs_user")throw e;
     const cancel=qr.getByRole("button",{name:/^(取消|关闭)$/}).filter({visible:true}).or(qr.locator(".weui-desktop-dialog__close-btn:visible")).first();
     try{
       await cancel.click({timeout:5000});
       await qr.waitFor({state:"hidden",timeout:5000});
       if(p.url()!==editorUrl || !await p.locator(".share-text__input .ProseMirror").isVisible())throw Error();
     }catch{throw Error("已点击发表，未核实二维码取消和原编辑页，仅可续查");}
     return {...handoff,cancelled:true};
   }
   await onQr?.(message);
   await qr.waitFor({state:"hidden",timeout:600000});
 }
 return {action:"broadcast"};
}
export async function newRow(p,t,m,record){
 const end=Date.now()+40000;
 do{
   await openList(p,t,true);
   const diff=[];
   for(const r of await matching(p,t,m).all())if(!record.baseline.includes(await rowKey(r,t.platform,t.action)))diff.push(r);
   if(diff.length>1)throw Error("出现多条同名新稿，保留现场核对");
   if(diff.length===1)return diff[0];
   await p.waitForTimeout(1200);
 }while(Date.now()<end);
 throw Error("列表仍未找到本批新稿，只续查回执");
}
export async function socialReceipt(p,t,row,dir,id){
 const before=await immediateStatus(row,t.platform);
 if(!before.ok)throw Error(before.reason);
 const key=await rowKey(row,t.platform);
 const proof=await capture(p,row,path.join(dir,id+"-"+t.platform+"-receipt.png"));
 const after=await immediateStatus(row,t.platform);
 if(!after.ok || after.status!==before.status || after.time!==before.time || await rowKey(row,t.platform)!==key)
   throw Error(after.reason||"截图后作品或发布状态变化，仅可续查");
 return {key,time:before.time,status:before.status,desktop:[proof]};
}
export async function mpReceipt(p,t,m,row,dir,id){
 const card=await draftCard(row);
 const proof=await capture(p,card,path.join(dir,id+"-mp-draft.png"));
 const pending=p.context().waitForEvent("page",{timeout:5000}).catch(()=>null);
 await card.hover();
 const action=card.locator(".weui-desktop-card__bd .weui-desktop-tooltip__wrp.weui-desktop-link > a.weui-desktop-icon-btn:visible");
 if(await action.count()!==1)throw Error("未找到该草稿唯一编辑入口");
 await action.click();const edit=(await pending)||p;
 try{
   await edit.locator(".share-text__input .ProseMirror").waitFor({timeout:12000});
   await verifyCopy(edit,t,m);const imageCheck=await checkImages(edit,"mp",m,"草稿重开核对");
   const assetId=new URL(edit.url()).searchParams.get("appmsgid");
   if(!assetId||!/^\d+$/.test(assetId)||assetId!==await card.getAttribute("data-appid"))throw Error("重开草稿未读到唯一稿件编号");
   const area=edit.locator(".image-selector__bottom-list-item").first().locator('xpath=ancestor::*[.//*[contains(@class,"share-text__input")]][1]');
   const rect=await area.boundingBox();
   if(rect&&rect.height<5600){const width=await edit.evaluate(()=>innerWidth);await edit.setViewportSize({width,height:Math.ceil(rect.height)+450});await area.scrollIntoViewIfNeeded();}
   const editorProof=await capture(edit,area,path.join(dir,id+"-mp-reopened.png"));
   return {key:assetId,status:"草稿箱已重开核对",imageCheck,desktop:[proof,editorProof]};
 }finally{if(edit!==p)await edit.close();else await openList(p,t);}
}
async function draftCard(title){
 const card=title.locator('xpath=ancestor::*[@data-appid and contains(@class,"weui-desktop-card")][1]');
 if(await card.count()!==1)throw Error("尚未识别这条草稿卡片");
 return card;
}

export async function openXhsDrafts(page) {
  await page.goto(config("xhs").edit,{waitUntil:"domcontentloaded"});
  const drawer=page.getByText(/^草稿箱\s*\(\d+\)$/).filter({visible:true});
  await drawer.click({timeout:15000});
  const photos=page.getByText(/^图文笔记\s*\(\d+\)$/).filter({visible:true});
  await photos.click();
  const count=Number((await photos.innerText()).match(/\d+/)[0]);
  const cards=page.locator(".draft-item[data-draft-id]:visible");
  if(count)await cards.first().waitFor();
  return {count,cards};
}

export async function xhsDraftBaseline(page,m,warn) {
  const {count,cards}=await openXhsDrafts(page);
  if(count>=100)throw Error("小红书图文草稿箱已满（"+count+" 篇），请腾出空间后续跑");
  if(count>=95)await warn?.("小红书图文草稿箱已存 "+count+" 篇，接近 100 篇上限");
  return cards.evaluateAll((elements,title)=>elements
    .filter(card=>card.querySelector(".draft-title-text")?.textContent.trim()===title)
    .map(card=>card.dataset.draftId),m.title);
}

export async function saveXhsDraft(page,reserve) {
  const expected=new URL(config("xhs").edit);
  if(new URL(page.url()).origin!==expected.origin)throw Error("小红书编辑页站点已变化");
  const host=page.locator("xhs-publish-btn:visible");
  if(await host.count()!==1)throw Error("小红书暂存离开组件不唯一或不可见");
  await host.scrollIntoViewIfNeeded();
  const cdp=await page.context().newCDPSession(page);
  try{
    await cdp.send("Accessibility.enable");
    const {nodes}=await cdp.send("Accessibility.getFullAXTree");
    const buttons=nodes.filter(n=>!n.ignored && n.role?.value==="button" && n.name?.value==="暂存离开" && n.backendDOMNodeId);
    if(buttons.length!==1)throw Error("未定位到唯一的「暂存离开」按钮，停止存稿");
    const {object}=await cdp.send("DOM.resolveNode",{backendNodeId:buttons[0].backendDOMNodeId});
    if(!object?.objectId)throw Error("「暂存离开」按钮身份或可用状态未核实");
    const verify=function(origin,activate){
      const root=this.getRootNode(),host=root.host,box=this.getBoundingClientRect();
      if(location.origin!==origin || !this.isConnected || this.tagName!=="BUTTON" ||
        this.innerText.trim()!=="暂存离开" || this.matches(":disabled,[aria-disabled=true]") ||
        host?.tagName!=="XHS-PUBLISH-BTN" || host.getAttribute("is-save-draft")!=="true" ||
        host.getAttribute("save-text")!=="暂存离开" || host.getAttribute("save-disabled")!=="false" ||
        !box.width || !box.height)return false;
      const hit=root.elementFromPoint(box.x+box.width/2,box.y+box.height/2);
      if(!hit || !this.contains(hit))return false;
      if(activate)this.click();
      return true;
    };
    const check=async activate=>{
      const {result,exceptionDetails}=await cdp.send("Runtime.callFunctionOn",{
        objectId:object.objectId,functionDeclaration:verify.toString(),returnByValue:true,
        arguments:[{value:expected.origin},{value:activate}]
      });
      if(exceptionDetails || result.value!==true)throw Error("「暂存离开」按钮身份或可用状态未核实");
    };
    await check(false);
    await reserve();
    await check(true);
  }finally{await cdp.detach();}
}

export async function xhsDraftReceipt(page,t,m,record,dir,id) {
  const end=Date.now()+12000;
  do{
    const {cards}=await openXhsDrafts(page);
    const matches=cards.filter({has:page.locator(".draft-title-text").and(page.getByText(m.title,{exact:true}))});
    const fresh=[];
    for(const card of await matches.all()){
      if((await card.locator(".draft-title-text").textContent()).trim()!==m.title)continue;
      const key=await card.getAttribute("data-draft-id");
      if(key && !record.baseline.includes(key))fresh.push({card,key});
    }
    if(fresh.length>1)throw Error("有多条同名新草稿，只续查，保留草稿箱");
    if(fresh.length===1){
      const {card,key}=fresh[0];
      const proof=await capture(page,card,path.join(dir,id+"-xhs-draft.png"));
      await card.getByText("编辑",{exact:true}).filter({visible:true}).click();
      await page.locator('input[placeholder*="填写标题"]').waitFor({state:"attached"});
      const imageCheck=await checkImages(page,"xhs",m);
      await verifyCopy(page,t,m,{skipped:record.note});
      const editor=await capture(page,page.locator("body"),path.join(dir,id+"-xhs-reopened.png"));
      return {key,status:"草稿箱已重开核对",verified:true,imageCheck,desktop:[proof,editor],
        location:"保存在当前电脑的专用浏览器资料，手机 App 和日常 Chrome 不可见。可说「打开小红书草稿箱」查看、编辑或发布"};
    }
    await page.waitForTimeout(500);
  }while(Date.now()<end);
  throw Error("未核实新增草稿，只续查草稿箱");
}
