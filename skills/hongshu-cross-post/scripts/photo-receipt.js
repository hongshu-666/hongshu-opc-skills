import {config,mpHome,digest,fail,requestHuman} from "./control.js";
import {capture} from "./evidence.js";
import {fitPhotoPage} from "./account.js";
import {editorOrigin,submitControl,goto,visibleButton,exactText,visibleText,appears,waitHidden,waitAttached} from "./page.js";

export async function openList(p,t,refresh=false){
 const broadcast=t.action==="broadcast";
 await fitPhotoPage(p,"mp");
 if(refresh){try{await p.reload({waitUntil:"domcontentloaded"});}catch(e){if(!e.message.includes("ERR_ABORTED"))throw e;await p.waitForLoadState("domcontentloaded");}}
 else{
   await goto(p,mpHome);
   const entry=visibleText(p,broadcast?"发表记录":"草稿箱");
   const section=visibleText(p,"内容管理");
   await entry.or(section).first().waitFor();
   if(!await entry.count())await section.first().click();
   await entry.first().click();
 }
 if(broadcast){await p.locator(".publish_record_history").waitFor();await p.locator(".weui-desktop-mass__content").or(p.getByText(/暂无发表记录|暂无数据/)).first().waitFor();return;}
 await p.locator(".weui-desktop-draft__toolbar").or(exactText(p,"暂无素材")).first().waitFor({timeout:15000});
 const tab=p.locator(".header_button:not(.currentTab) button").filter({hasText:/^\s*贴图/}).first();
 if(await tab.count()){await tab.click();await p.locator(".header_button.currentTab").filter({hasText:/^\s*贴图/}).waitFor({timeout:8000});await p.waitForTimeout(600);}
 await p.locator(config("mp").draft).or(exactText(p,"暂无素材")).first().waitFor();
}
export async function rowKey(row,action){
 if(action==="draft"){
   const id=await (await draftCard(row)).getAttribute("data-appid");
   if(!/^\d+$/.test(id||""))fail("草稿卡片缺少可核对的稿件编号");
   return id;
 }
 const link=row.locator("a.weui-desktop-mass-appmsg__title");
 if(await link.count()){
   const href=await link.first().getAttribute("href");
   if(href&&/^https?:\/\//.test(href))return digest([href]);
 }
 return digest([(await row.innerText()).replace(/\s+/g," ").trim()]);
}
const mpQuotaRe=/(?:群发|通知)次数.{0,4}(?:已用完|不足|为\s*0)|已无.{0,6}(?:群发|通知)次数|已达今日.{0,6}上限|无法开启群发通知/;
const mpDialogSel='.weui-desktop-dialog:visible,[role=dialog]:visible';
const cancelButton=d=>visibleButton(d,/^(取消|关闭)$/).or(d.locator(".weui-desktop-dialog__close-btn:visible")).first();

export async function submitButton(p,t,reserve,onQr){
 const k=t.platform;
 const {btn,pos}=await submitControl(p,k,t.action);
 if(k==="douyin"){
   await btn.scrollIntoViewIfNeeded();
   try{await btn.click({...pos,trial:true,timeout:10000});}
   catch(e){const reason=e.message.split("\n").find(l=>/intercepts pointer events|not visible|not enabled|detached/i.test(l));fail("未点击提交，编辑页按钮不可用："+(reason?.trim().slice(0,180)||"请检查遮挡或官网提示"));}
 }
 if(k!=="mp"){await reserve(t.action);await btn.click(pos);return {action:t.action};}
 await waitHidden(visibleText(p,/自动保存中/).first(),12000).catch(()=>{});
 async function saveDraft(button){
   await reserve("draft");
   await button.click();
   await p.waitForFunction(()=>new URL(location.href).searchParams.has("appmsgid"),null,{timeout:8000}).catch(()=>{});
   return {action:"draft",appmsgid:new URL(p.url()).searchParams.get("appmsgid")};
 }
 if(t.action==="draft")return saveDraft(btn);
 const dialog=p.locator(mpDialogSel).filter({hasText:/发表|群发|确认|次数|扫码|二维码/}).first();
 await btn.click();
 if(!await appears(dialog,7000)){
   const err=await visibleText(p,/校验失败|必须插入一张图片/).first().innerText().catch(()=>"");
   fail("未见发表确认框，请核对编辑页 "+err.trim());
 }
 const text=(await dialog.innerText()).trim();
 if(mpQuotaRe.test(text)){
   const cancel=cancelButton(dialog);
   if(await cancel.count())await cancel.click();
   await waitHidden(dialog,5000).catch(()=>{});
   const {btn:draftBtn}=await submitControl(p,k,"draft");
   return {...await saveDraft(draftBtn),fallback:"今日群发额度已用完，已转存草稿"};
 }
 if(!/无需开启群发通知/.test(text)){
   if(/群发对象|发送对象/.test(text)&&!/全部(?:用户|粉丝)|所有(?:用户|粉丝)/.test(text))fail("请核对群发受众，此页保留");
   const toggle=dialog.getByRole("checkbox",{name:/群发通知/});
   if(await toggle.count()===1&&await toggle.isEnabled()&&!await toggle.isChecked())await toggle.check();
 }
 if(await dialog.locator('.mass-send__timer-wrp input[type="checkbox"]:checked').count())fail("弹窗误开了定时发表，已停止提交");
 const okRe=/^(发表|确认发表|群发|确认群发|立即群发)$/;
 let ok=dialog.locator("button.weui-desktop-btn_primary:visible").filter({hasText:okRe});
 if(!await ok.count())ok=visibleButton(dialog,okRe);
 const message="公众号发表需要本人微信扫码确认",handoff={needsQr:true,kind:"action_qr",message};
 const editorUrl=p.url(),confirm=await ok.count()===1&&await ok.isEnabled();
 let qr=dialog;
 if(confirm){
   await reserve("broadcast");await ok.click();
   qr=p.locator(mpDialogSel).filter({hasText:/扫码|二维码/}).first();
   if(!await appears(qr,2500))return {action:"broadcast"};
 }else if(!/扫码|二维码/.test(text))fail("发表确认按钮不可用，请核对官网弹窗");
 try{await requestHuman(p,message);}
 catch(e){
   if(e.handoff?.status!=="needs_user")throw e;
   if(!confirm)return handoff;
   try{
     await cancelButton(qr).click({timeout:5000});
     await waitHidden(qr,5000);
     if(p.url()!==editorUrl||!await p.locator(".share-text__input .ProseMirror").isVisible())fail();
   }catch{fail("已点击发表，未核实二维码取消和原编辑页，仅可续查");}
   return {...handoff,cancelled:true};
 }
 if(!confirm)await reserve("broadcast");
 await onQr?.(message);
 await waitHidden(qr,600000);
 return {action:"broadcast"};
}
async function draftCard(title){
 const card=title.locator('xpath=ancestor::*[@data-appid and contains(@class,"weui-desktop-card")][1]');
 if(await card.count()!==1)fail("尚未识别这条草稿卡片");
 return card;
}

export async function openXhsDrafts(page) {
  await goto(page,config("xhs").edit);
  await visibleText(page,/^草稿箱\s*\(\d+\)$/).click({timeout:15000});
  const photos=visibleText(page,/^图文笔记\s*\(\d+\)$/);
  await photos.click();
  const count=Number((await photos.innerText()).match(/\d+/)[0]);
  const cards=page.locator(".draft-item[data-draft-id]:visible");
  if(count)await cards.first().waitFor();
  return {count,cards};
}

export async function saveXhsDraft(page,reserve) {
  const origin=editorOrigin(page,"xhs");
  const host=page.locator("xhs-publish-btn:visible");
  if(await host.count()!==1)fail("小红书暂存离开组件不唯一或不可见");
  await host.scrollIntoViewIfNeeded();
  const cdp=await page.context().newCDPSession(page);
  try{
    await cdp.send("Accessibility.enable");
    const {nodes}=await cdp.send("Accessibility.getFullAXTree");
    const buttons=nodes.filter(n=>!n.ignored && n.role?.value==="button" && n.name?.value==="暂存离开" && n.backendDOMNodeId);
    if(buttons.length!==1)fail("未定位到唯一的「暂存离开」按钮，停止存稿");
    const {object}=await cdp.send("DOM.resolveNode",{backendNodeId:buttons[0].backendDOMNodeId});
    const invalid="「暂存离开」按钮身份或可用状态未核实";
    if(!object?.objectId)fail(invalid);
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
        arguments:[{value:origin},{value:activate}]
      });
      if(exceptionDetails || result.value!==true)fail(invalid);
    };
    await check(false);
    await reserve();
    await check(true);
  }finally{await cdp.detach();}
}

// 提交前与续查按同一可见标题和原生编号取样，基线之外只认唯一一条。
export async function photoRows(p,t,m,record,warn){
  const xhs=t.platform==="xhs",end=Date.now()+(xhs?12000:40000);
  if(!xhs)await openList(p,t);
  do{
    let cards;
    if(xhs){
      const {count,cards:list}=await openXhsDrafts(p);
      if(!record){
        if(count>=100)fail("小红书图文草稿箱已满（"+count+" 篇），请腾出空间后续跑");
        if(count>=95)await warn("小红书图文草稿箱已存 "+count+" 篇，接近 100 篇上限");
      }
      cards=list.filter({has:p.locator(".draft-title-text").and(exactText(p,m.title))});
    }else{
      if(record)await openList(p,t,true);
      const list=p.locator(config("mp")[t.action]),title=m.title||m.body.split("\n")[0].slice(0,18);
      cards=t.action==="broadcast"?list.filter({has:exactText(p,title)}):visibleText(list,title);
    }
    const rows=[];
    for(const row of await cards.all()){
      if(xhs&&(await row.locator(".draft-title-text").textContent()).trim()!==m.title)continue;
      const key=xhs?await row.getAttribute("data-draft-id"):await rowKey(row,t.action);
      if(key&&!record?.baseline.includes(key))rows.push({row,key});
    }
    if(!record)return rows.map(a=>a.key);
    if(rows.length>1)fail("多条同名新稿，只续查，保留现场核对");
    if(rows.length)return rows[0];
    await p.waitForTimeout(xhs?500:1200);
  }while(Date.now()<end);
  fail("列表未找到本批新稿，只续查回执");
}
export async function photoReceipt(p,t,m,record,out,id,external){
  const k=t.platform,xhs=k==="xhs",action=record.action||t.action,target={...t,action};
  const shot=(node,name)=>capture(node,out,id+"-"+k+"-"+name);
  if(action==="draft"&&t.action==="broadcast"&&!record.fallbackAppmsgid)fail("群发转草稿的编号待核实，仅可续查");
  const {row,key}=await photoRows(p,target,m,record);
  if(record.fallbackAppmsgid&&record.fallbackAppmsgid!==key)fail("保存编号与草稿箱不一致，只可续查");
  if(action==="broadcast"){
    const status=(await row.innerText()).match(/已发表|已群发|群发成功|已发送群发通知/)?.[0];
    if(!status)fail("发表记录尚未核实，只可续查");
    return {key,status,desktop:[await shot(row,"broadcast")]};
  }
  const card=xhs?row:await draftCard(row),proof=external&&await shot(card,"draft");
  await card.hover();
  const button=xhs?visibleText(card,"编辑"):card.locator(".weui-desktop-card__bd .weui-desktop-tooltip__wrp.weui-desktop-link > a.weui-desktop-icon-btn:visible");
  if(await button.count()!==1||key!==await card.getAttribute(xhs?"data-draft-id":"data-appid"))fail("未锁定原草稿编辑入口");
  const pending=!xhs&&p.context().waitForEvent("page",{timeout:5000}).catch(()=>null);
  await button.click();
  const edit=await pending||p;
  try{
    if(xhs)await waitAttached(p.locator('input[placeholder*="填写标题"]'));
    else await edit.locator(".share-text__input .ProseMirror").waitFor({timeout:12000});
    const {verifyCopy,checkImages}=await import("./photo-form.js");
    await verifyCopy(edit,target,m,{skipped:record.note});
    const imageCheck=await checkImages(edit,k,m,"草稿重开核对");
    if(!xhs&&new URL(edit.url()).searchParams.get("appmsgid")!==key)fail("重开草稿编号不符");
    const result={key,verified:true,imageCheck,status:record.fallback?record.fallback+"（已重开核对）":"草稿箱已重开核对"};
    if(xhs)result.location="保存在当前电脑的专用浏览器资料，手机 App 和日常 Chrome 不可见。可说「打开小红书草稿箱」查看、编辑或发布";
    if(external){
      const area=xhs?edit.locator("body"):edit.locator(".image-selector__bottom-list-item").first().locator('xpath=ancestor::*[.//*[contains(@class,"share-text__input")]][1]');
      const rect=!xhs&&await area.boundingBox();
      if(rect&&rect.height<5600){
        await edit.setViewportSize({width:await edit.evaluate(()=>innerWidth),height:Math.ceil(rect.height)+450});
        await area.scrollIntoViewIfNeeded();
      }
      result.desktop=[proof,await shot(area,"reopened")];
    }
    return result;
  }finally{if(edit!==p)await edit.close();else if(!xhs)await openList(p,target);}
}
