import {config} from "./platforms.js";

export const goto=(page,url,timeout)=>page.goto(url,{waitUntil:"domcontentloaded",timeout});
export const exactText=(root,text)=>root.getByText(text,{exact:true});
export const visibleText=(root,text)=>exactText(root,text).filter({visible:true});
export const exactButton=(root,name)=>root.getByRole("button",{name,exact:true});
export const visibleButton=(root,name)=>exactButton(root,name).filter({visible:true});
export const visible=(root,selector)=>root.locator(selector).filter({visible:true});
export const waitHidden=(node,timeout)=>node.waitFor({state:"hidden",timeout});
export const waitAttached=(node,timeout)=>node.waitFor({state:"attached",timeout});
export const appears=(node,timeout,state)=>node.waitFor({timeout,state}).then(()=>true,()=>false);
// 仅操作目标平台网页。
export function owned(frame, cfg) {
  try {
    const url=frame instanceof URL?frame:new URL(frame.url());
    return url.protocol==="https:" && cfg.hosts.includes(url.hostname);
  } catch {
    return false;
  }
}
export async function find(page,cfg,q) {
  if(!q||typeof q!=="object")throw Error("需要按实际页面指定控件");
  const tabs=cfg.home==="https://channels.weixin.qq.com/"?[page.mainFrame()]:page.frames();
  const frames=tabs.filter(f=>owned(f,cfg));
  const hits=[];
  for(const frame of q.frame===undefined?frames:[frames[q.frame]].filter(Boolean)){
    const loc=q.css?visible(frame,q.css):visibleText(frame,q.text);
    hits.push(...await loc.all());
  }
  const matchCount=hits.length;
  if(matchCount!==1)throw Object.assign(Error("控件匹配数量 "+matchCount+"，请 inspect 后缩小定位"),{matchCount});
  return hits[0];
}
export function displayText(value) {
  return String(value).replace(/[\u200b\ufeff]/g,"").replace(/\s+/gu," ").trim();
}
export async function readText(node) {
  return node.evaluate(e => {
    if (e.matches("input,textarea,select")) return e.value;
    // 排除链接内隐藏的话题后缀。
    const hidden=".tiptap-topic[data-topic] .content-hide";
    if(!e.querySelector(hidden))return e.innerText;
    const copy=e.cloneNode(true);
    for(const suffix of copy.querySelectorAll(hidden)) suffix.remove();
    const blocks=Array.from(copy.children);
    return blocks.length && blocks.every(n=>n.tagName==="P") ? blocks.map(n=>n.textContent).join("\n") : copy.textContent;
  });
}
export async function editorStep(name, action, prefix="抖音图文") {
  try { return await action(); }
  catch (error) { throw new Error(`${prefix} · ${name}：${error.message}`, {cause:error}); }
}
export function editorOrigin(page,k){
  const origin=new URL(config(k).edit).origin;
  if(new URL(page.url()).origin!==origin)throw Error("编辑页站点已变化");
  return origin;
}
export async function enterEditor(page,button,timeout,popup=false){
  const source=popup?page:page.context();
  const pending=source.waitForEvent(popup?"popup":"page",{timeout}).catch(()=>null);
  await button.click();
  const edit=await pending;
  if(edit)await page.close();
  return edit||page;
}
export async function submitControl(page,k,action){
  const booked=action==="schedule";
  let btn;
  if(k==="mp"){
    if(!["draft","broadcast"].includes(action))throw Error("公众号动作未确定");
    const label=action==="draft"?"保存为草稿":"发表";
    btn=visibleButton(page,label);
    if(!await btn.count())btn=visibleText(page,label);
  }else if(k==="xhs")btn=page.locator("xhs-publish-btn:visible");
  else if(k==="bilibili")btn=booked?visibleText(page,/^(立即投稿|定时投稿|提交稿件)$/):page.locator(':text-is("立即投稿"):visible');
  else if(k==="douyin")btn=visibleButton(page,booked?/^(发布|定时发布)$/:"发布");
  else btn=booked?visibleButton(page,/^(发表|定时发表)$/):page.locator('button:text-is("发表"):visible');
  editorOrigin(page,k);
  if(await btn.count()!==1||!await btn.isEnabled())throw Error("提交入口尚未就绪");
  if(k!=="xhs")return {btn};
  const label=booked?"定时发布":"发布";
  if(await btn.getAttribute("submit-text")!==label||await btn.getAttribute("submit-disabled")!=="false")
    throw Error("小红书发布栏尚未就绪："+label);
  const box=await btn.boundingBox();
  if(!box||box.width<415||box.height<47)throw Error("发布栏布局变化");
  return {btn,pos:{position:{x:411,y:45}}};
}

export const compactText=s=>s.replace(/\s+/gu,"");
