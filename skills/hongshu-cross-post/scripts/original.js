import {fail} from "./control.js";
import {exactButton,appears,displayText,exactText,visibleText,waitHidden} from "./page.js";

import {biliOriginal,validateChoices} from "./config.js";
export {validateChoices};

export async function biliDeclaration(page,target,apply) {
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
    return {selected:biliOriginal,category};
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
