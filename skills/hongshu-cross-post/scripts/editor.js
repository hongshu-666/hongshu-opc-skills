import {fail,config,join} from "./control.js";
import {capture} from "./evidence.js";
import {biliOriginal,validateChoices} from "./config.js";
import {find,readText,displayText,visibleText,exactButton,appears,exactText,waitHidden,enterEditor,compactText,goto,waitAttached} from "./page.js";

import {topicParts,topicNames} from "./material.js";

export async function typeRichText(page,ed,body,names=[],xhs=false){
  const parts=names.length?topicParts(body):[{s:body}];
  for(const {s,name} of parts){
    if(name&&names.includes(name)){
      await ed.pressSequentially("#");
      await page.keyboard.insertText(name);
      await pickTopic(ed,s);
      if(xhs&&(await ed.innerText()).endsWith("\u00a0"))await ed.press("Backspace");
    }else if(s)for(const [i,line] of s.split("\n").entries()){
      if(i)await ed.press("Enter");
      if(line)await page.keyboard.insertText(line);
    }
  }
}

// 同一编辑器内核对弹窗和精确选项。
async function pickTopic(ed,part){
  await ed.evaluate(async (editor,label)=>{
    const visible=e=>e.getClientRects().length && e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});
    const owner=editor.closest('[data-topic-editor],.editor-comp,.editor-comp-wrapper,.editor-container,.tiptap-wrapper,[class^="editor-container-"]');
    const xhs=editor.matches(".tiptap");
    const lists=xhs?".items,[role=listbox]":"[data-topic-list],.topic-list,.mention-list,.hashtag-list,[role=listbox]";
    const rows=xhs?".item .name":'[role=option],[data-topic-id],.topic-item,.mention-item,.hashtag-item';
    const stop=Date.now()+2500;
    do{
      if(!editor.isConnected || document.activeElement!==editor || !editor.matches(".editor-comp-publish,.tiptap"))
        throw Error("当前话题编辑器已变化");
      const references=e=>[e.getAttribute("aria-controls"),e.getAttribute("aria-owns")].join(" ").trim();
      const ids=references(editor);
      let menus=[];
      if(ids){
        for(const id of new Set(ids.split(/\s+/))){
          const nodes=document.querySelectorAll("#"+CSS.escape(id));
          if(nodes.length>1)throw Error("话题联想区归属不唯一");
          if(nodes[0]?.matches(lists))menus.push(nodes[0]);
        }
      }else if(owner && owner.querySelectorAll('[contenteditable=true]').length===1){
        menus=[...owner.querySelectorAll(lists)].filter(m=>!m.matches('[role=listbox]:not([data-topic-list]):not([aria-label*="话题"])'));
      }
      menus=menus.filter(m=>visible(m)&&!editor.contains(m)&&!m.contains(editor));
      if(menus.length>1)throw Error("当前编辑器的话题联想区不唯一");
      if(menus.length){
        const menu=menus[0];
        if(menu.id && [...document.querySelectorAll('[aria-controls],[aria-owns]')].some(e=>e!==editor && references(e).split(/\s+/).includes(menu.id)))
          throw Error("话题联想区归属不唯一");
        const matches=[...menu.querySelectorAll(rows)].filter(e=>{
          if(!visible(e)||e.closest(lists)!==menu)return false;
          const text=e.innerText.trim();
          return text===label || !xhs && text===label.slice(1) && (e.hasAttribute("data-topic-id") || menu.matches('[data-topic-list],.topic-list,.hashtag-list,[aria-label*="话题"]'));
        });
        if(matches.length>1)throw Error("话题联想项不唯一");
        if(matches.length){
          const option=matches[0];
          const forbidden='button,input,a[href],[role=button],[aria-disabled=true],[disabled],xhs-publish-btn,[class*=submit i],[class*=publish-btn i],[class*=publish-button i]';
          if(option.closest(forbidden)||option.querySelector(forbidden)||getComputedStyle(option).pointerEvents==="none")
            throw Error("话题候选不是可用的联想项");
          option.click();
          return;
        }
      }
      await new Promise(resolve=>setTimeout(resolve,100));
    }while(Date.now()<stop);
    throw Error("无法确认当前编辑器的话题联想区与对应候选，已停止");
  },part);
}

const channelBody='.input-editor[contenteditable]';
async function bindChannelTopics(page,t,apply){
  const ed=page.locator(channelBody),tags=ed.locator('span.hl.topic[data-type="topic"]');
  if(apply){
    await ed.fill(t.title);
    await ed.press("End");
    if(t.topics.length)await ed.press("Enter");
    for(const name of t.topics){
      await ed.pressSequentially("#");
      await ed.pressSequentially(name,{delay:65});
      await page.waitForTimeout(1050); // 等联想框稳定
      await ed.press("End");
      await ed.press("Space");
    }
  }
  if(t.topics.length)await tags.nth(t.topics.length-1).waitFor();
  const bound=await tags.allTextContents();
  if(JSON.stringify(bound)!==JSON.stringify(t.topics.map(name=>"#"+name))||displayText(await ed.innerText())!==displayText(t.body))
    fail("视频号描述或已绑定的话题与清单不同");
}
export const xhsBody='.tiptap[contenteditable=true]';
export const douyinBody='.editor-comp-publish[contenteditable=true]';

export async function declaration(page,t,apply=false) {
  if(t.platform==="douyin" && t.declaration==null) return {mode:"平台默认，未操作"};
  if(t.platform==="xhs" || t.platform==="channels") return originalSwitch(page,t,apply);
  if(t.platform==="bilibili") return biliDeclaration(page,t,apply);
  fail("该平台声明项未接入，请核对平台控件");
}
export async function topics(page,t,verifyOnly=false) {
  const cfg=config(t.platform),names=topicNames(t,true);
  if(t.platform==="channels") return bindChannelTopics(page,t,!verifyOnly);
  if(!names.length) return;
  const xhs=t.platform==="xhs";
  if(xhs||t.platform==="douyin"){
    const ed=xhs?page.locator(xhsBody):await find(page,cfg,{css:douyinBody});
    if(!verifyOnly){
      if(xhs)await ed.fill("");
      else{
        await ed.focus();
        await ed.press("ControlOrMeta+a");
        await ed.press("Backspace");
        if(displayText(await ed.innerText())||await ed.locator("[contenteditable=false]").count())fail("抖音正文未清空");
      }
      await typeRichText(page,ed,t.body,names,xhs);
      if(!xhs)await ed.locator("[contenteditable=false]:visible").nth(names.length-1).waitFor();
    }
    if(xhs){
      const bound=await ed.locator("a.tiptap-topic[data-topic]").evaluateAll(nodes=>nodes.map(e=>{
        const {id,name}=JSON.parse(e.dataset.topic);
        return id&&name;
      }));
      if(names.some(n=>!bound.includes(n))||displayText(await readText(ed))!==displayText(t.body))
        fail("话题链接或正文未回读一致，保留编辑页核对");
      return;
    }
    const labels=await ed.evaluate(editor=>[...editor.querySelectorAll("[contenteditable=false]")].filter(e=>
      e.closest("[contenteditable=true]")===editor && e.getClientRects().length &&
      e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}) &&
      !e.closest('[role=listbox],[role=option],[class*=suggest i],[class*=recommend i]')).map(e=>e.innerText));
    const bound=labels.map(displayText).filter(s=>s.startsWith("#"));
    if(bound.length!==names.length || names.some(n=>!bound.includes("#"+n)))
      fail("未核实抖音正文中唯一且完整的已绑定话题");
    return;
  }
  if(t.platform!=="bilibili"||names.length!==t.topics.length)fail("请逐项列明独立标签，不能重复");
  if(!verifyOnly)for(const text of names){
    if(await find(page,cfg,{text}).catch(()=>null))continue;
    const input=await find(page,cfg,{css:'input[placeholder*="回车键Enter创建标签"]'});
    await input.fill(text);await input.press("Enter");
  }
  for(const name of names){
    await visibleText(page,name).first().waitFor();
    const node=await find(page,cfg,{text:name});
    const label=(await node.innerText()).trim().replace(/^#/,"").trim();
    const structured=await node.evaluate(e=>!e.closest('.ql-editor,[contenteditable=true]') && !e.matches('[contenteditable=true],textarea,input') &&
      !!e.closest('a,[contenteditable=false],[data-topic-id],[data-entity-type],[class*=tag i],[class*=chip i],[class*=mention i],[class*=topic i]') &&
      !e.closest('[role=listbox],[role=option],[class*=suggest i],[class*=recommend i]'));
    if(label!==name || !structured)fail("未核实绑定后的话题或标签："+name);
  }
}

async function biliDeclaration(page,target,apply) {
  validateChoices(target,false);
  const menu=page.getByPlaceholder("请选择符合您视频内容的创作声明");
  const category=target.declaration.category;
  if(apply && await menu.inputValue()!==category){
    await menu.click();
    const list=page.locator(".bcc-select-option-list:visible").filter({has:page.locator(".auth-content")});
    await exactText(list,category).click();
    await waitHidden(list);
  }
  if(await menu.inputValue()!==category)fail("B站必填创作声明回读与清单不同");
  const option=page.locator(".auth-content .option-text").filter({hasText:biliOriginal});
  if (!await option.isVisible()) await menu.click();
  try {
    if (displayText(await option.innerText())!==biliOriginal) fail("B站自制授权文字有变化");
    const marked=()=>option.evaluate(e=>e.classList.contains("option-text-selected") && !!e.parentElement.querySelector(".icon-sprite-duihao"));
    if (apply && !await marked()) await option.click();
    if (!await marked()) fail("B站自制选项和勾号未核实");
  } finally {
    if (await option.isVisible()) {
      await page.getByPlaceholder("请输入稿件标题").click();
      await waitHidden(option);
    }
  }
}

export async function originalSwitch(page,target,apply,photo=false) {
  const xhs=target.platform==="xhs";
  if(apply && photo && typeof target.original!=="boolean")fail("未授权开启原创");
  const row=xhs ? page.locator(".custom-switch-card").filter({has:exactText(page,"原创声明")}) : page.locator(".declare-original-checkbox");
  const box=row.locator(xhs ? '.custom-switch-switch input[type=checkbox]' : 'input[type=checkbox]');
  const dialog=page.locator(xhs?".d-modal:visible":".weui-desktop-dialog:visible").filter({hasText:"原创声明须知"});
  const toggle=row.locator(xhs?".custom-switch-switch .d-switch":"label.ant-checkbox-wrapper");
  if(xhs && !await toggle.isVisible()){
    if(!await page.locator(".custom-switch-card:visible").count()){
      const more=visibleText(page,"更多设置");
      if(await more.count()===1)await more.click();
    }
    if(!await appears(box,1500,"attached")){
      if(photo&&target.original===false)return;
      if(target.originalFromPref)return {skipped:"平台当前未开放原创声明，已按普通笔记发出"};
      fail("当前页面未开放原创声明开关（可能已达单日上限或账号暂未开放），请取消原创声明（图文设 original: false）后重试");
    }
  }
  if(photo&&target.original===false){
    if(apply&&await box.isChecked())await toggle.click();
    if(await box.isChecked()||await dialog.isVisible())fail("未能确认已关闭原创");
    return;
  }
  if (!(await box.isChecked()) && apply && !await dialog.isVisible()) {
    if (await box.isDisabled()) {
      await row.locator(".custom-switch-switch").hover();
      const reason=await visibleText(page,/视频时长小于.*暂不支持原创声明/).allTextContents();
      fail(reason[0] || "官网已禁用原创开关，请查看资格提示");
    }
    await toggle.click();
    await Promise.race([dialog.waitFor({timeout:1800}),box.evaluate(e=>e.checked).then(()=>page.waitForTimeout(400))]).catch(()=>{});
  }
  if (await dialog.isVisible()) {
    if (!apply || (photo?target.acceptOriginalTerms:target.declaration?.acceptOriginalTerms)!==true)
      fail("原创确认框仍打开，请本人确认本次须知和条款，再核对原创");
    const terms=await dialog.innerText();
    if (!terms.includes("原创声明须知") || (!xhs && !terms.includes("使用条款"))) fail("原创须知发生变化，请本人查看");
    if (!await dialog.locator('input[type=checkbox]').isChecked())
      await dialog.locator(xhs?".d-checkbox-simulator":"label.ant-checkbox-wrapper").click();
    await exactButton(dialog,"声明原创").click();
    await waitHidden(dialog);
  }
  if (!await box.isChecked()) fail("原创开关尚未选中");
  return {selected:xhs?"原创声明":"声明原创"};
}
const layouts={
  douyin:['input[placeholder*="填写作品标题"]',douyinBody,'重新上传'],
  xhs:['input[placeholder*="填写标题"]',xhsBody,'重新上传'],
  bilibili:['input[placeholder="请输入稿件标题"]','.ql-editor[contenteditable="true"][data-placeholder*="相关信息"]','上传完成'],
  channels:[".post-short-title-wrap input",channelBody,'封面预览']
};
export async function verifyText(page,t){
  const [title,body]=layouts[t.platform];
  if((await page.locator(title).inputValue())!==(t.shortTitle&&t.platform==="channels"?t.shortTitle:t.title))fail("标题变化");
  const core=s=>compactText(displayText(s));
  if(core(await readText(page.locator(body)))!==core(t.body))fail("成稿正文与清单不同");
  await topics(page,t,true);
}
export async function entry(p,k) {
  if(k!=="channels"){await goto(p,config(k).edit);return p;}
  await goto(p,config(k).home);
  const button=visibleText(p,"发表视频");
  await button.first().waitFor();
  if(await button.count()!==1)fail("视频号首页投稿入口不唯一");
  const editor=await enterEditor(p,button,2500,true);
  await waitAttached(editor.locator('input[type=file][accept*="video"]').first());
  return editor;
}
async function uploadVideo(page,k,assets,dir){
  const ready=layouts[k][2];
  const video=page.locator(k==="bilibili"?'.bcc-upload-wrapper input[type=file][accept*=".mp4"]':'input[type=file][accept*="mp4" i],input[type=file][accept*="video" i]').first();
  await video.setInputFiles(assets.video.file,{timeout:45000});
  try { await visibleText(page,ready).first().waitFor({timeout:assets.video.bytes<15000000?45000:300000}); }
  catch { const hints=await visibleText(page,/上传失败|重新上传|上传中|上传完成|继续编辑|上次|重新选择|重试/).allTextContents();
    const modal=visibleText(page,"继续编辑");
    let dialog="";
    if(await modal.count()===1)dialog=await modal.evaluate(n=>n.parentElement.parentElement.innerText.slice(0,320));
    await page.screenshot({path:join(dir,"上传未完成.png")}).catch(()=>{});
    fail("等待上传完成超时："+hints.map(v=>v.slice(0,90)).slice(-5).join(" ")+" "+dialog); }
}
export async function prepare(page,t,assets,dir,document){
  const k=t.platform,[title,body]=layouts[k],input=page.locator(title);
  const {fillCovers,verifyFinalCovers}=await import("./covers.js");
  await uploadVideo(page,k,assets,dir);
  if(k==="channels")await fillCovers(page,k,assets);
  await input.fill(k==="channels"?t.shortTitle:t.title);
  if(k==="channels"){
    await input.press("Tab");
    if(await input.inputValue()!==t.shortTitle)fail("视频号短标题与清单不同");
    const error=(await page.locator(".post-short-title-wrap").innerText()).trim();
    if(error)fail("视频号短标题："+error);
  }
  if(k==="bilibili"||!t.topics.length)await page.locator(body).fill(t.body);
  await topics(page,t);
  await declaration(page,t,true);
  if(k!=="channels")await fillCovers(page,k,assets);
  const checks=await verifyFinalCovers(page,k,assets,document?dir:null);
  const proof=document?await capture(checks[0].tile,dir,k+"-covers",checks[1]?.tile):{};
  proof.slots=checks.map(({tile,...scores})=>scores);
  await verifyText(page,t);
  return {proof,url:page.url()};
}
