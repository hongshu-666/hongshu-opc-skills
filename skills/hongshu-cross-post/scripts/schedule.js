import {fail} from "./control.js";
import {bookingTime} from "./platforms.js";
import {visible,exactText,visibleText,waitHidden} from "./page.js";
export {bookingTime};
const exact = value => new RegExp("^\\s*" + value + "(?:\\s*[时分])?\\s*$");
function view(p,k){
  if(k==="douyin"||k==="channels"){
    const dy=k==="douyin";
    const toggle=p.locator(dy?"label":".post-time-wrap label").filter({hasText:dy?/^定时发布\s*$/:/^\s*定时\s*$/});
    const date=p.getByPlaceholder(dy?"日期和时间":"请选择发表时间",{exact:true});
    return {toggle,check:toggle.locator("input"),date};
  }
  const bili=k==="bilibili";
  const row=p.locator(bili?".time-container":".custom-switch-card").filter({has:exactText(p,"定时发布")});
  if(bili)return {toggle:visible(row,".switch-container"),date:p.locator(".date-picker-date"),time:p.locator(".date-picker-timer")};
  return {toggle:row.locator(".d-switch"),check:row.locator("input"),date:p.locator(".date-picker-container .d-datepicker-main")};
}
async function active(v) {
  if(v.check)return await v.check.count()===1 && await v.check.isChecked();
  return await v.toggle.isVisible() && await v.date.isVisible() && await v.time.isVisible();
}
async function dateText(k,v) {
  if(k==="douyin"||k==="channels")return v.date.inputValue();
  if(k==="bilibili")return (await v.date.innerText()).trim()+" "+(await v.time.innerText()).trim();
  return (await v.date.innerText()).trim().replace(/\s+/g," ");
}
export async function verifySchedule(p,t) {
  bookingTime(t.scheduleAt,t.platform);
  const v=view(p,t.platform);
  const shown=await active(v) ? await dateText(t.platform,v) : "";
  if(shown!==t.scheduleAt)fail("未核实定时开关和预约时间。目标 "+t.scheduleAt+"，官网显示 "+(shown||"未启用"));
  return shown;
}
async function one(n,what) {
  await n.first().waitFor({state:"visible",timeout:3500});
  if(await n.count()!==1 || !await n.isEnabled())fail(what+"未在官网找到唯一可选项");
  const disabled=await n.evaluate(e=>!!e.closest('[aria-disabled=true],[disabled],[class*=disabled]'));
  if(disabled)fail(what+"在官网不可选");
  await n.click();
}
const calendars={
  xhs:{header:".d-datepicker-selector",next:".d-datepicker-header [class*=next]",day:".d-datepicker-cell:not(.disabled):not(.--color-text-placeholder)"},
  bilibili:{header:".date-picker-nav-title",next:".date-picker-nav-wrp [class*=next]",day:".date-picker-body-item.date-item,.date-picker-body-item.date-item-selected"},
  channels:{header:".weui-desktop-picker__panel_day .weui-desktop-picker__panel__hd",next:".weui-desktop-picker__panel_day .weui-desktop-btn__icon__right:visible",day:".weui-desktop-picker__table-row td a:not(.weui-desktop-picker__faded):not(.weui-desktop-picker__disabled)"}
};
async function selectDay(p,k,date) {
  const c=calendars[k],heading=visible(p,c.header).first();
  const [y,m,day]=date.split("-").map(Number);
  const inMonth=async()=>new RegExp(y+"年\\s*0?"+m+"月").test((await heading.innerText({timeout:2500})).replace(/\s+/g,""));
  if(!await inMonth()){await one(visible(p,c.next),"下个月");if(!await inMonth())fail("官网日历未显示目标年月");}
  await one(p.locator(c.day).filter({visible:true,hasText:exact(String(day))}),"预约日期");
}
export async function setSchedule(p,t) {
  const k=t.platform;bookingTime(t.scheduleAt,k);
  const offset=await p.evaluate(()=>new Date().getTimezoneOffset());
  if(offset!==-480)fail("请核对官网时区为北京时间后再预约");
  const v=view(p,k);
  if(k==="xhs"&&!await v.toggle.isVisible()){
    const more=visibleText(p,"更多设置");
    if(await more.count()===1)await more.click();
  }
  if(!await active(v))await one(v.toggle,"定时选项");
  const [date,clock]=t.scheduleAt.split(" "),[hour,minute]=clock.split(":");
  await v.date.waitFor();
  if(k==="douyin"){
    await v.date.fill(t.scheduleAt);
    await v.date.press("Enter");await v.date.press("Tab");
    await verifySchedule(p,t);
    // 重开日历核对选中值与输入框。
    await v.date.click();
    const day=p.locator(".semi-datepicker-switch-date:visible"),time=p.locator(".semi-datepicker-switch-time:visible");
    await day.waitFor();
    if((await day.innerText()).trim()!==date || (await time.innerText()).trim()!==clock)
      fail("抖音日历尚未保存所填日期和分钟");
    await v.date.press("Escape");return verifySchedule(p,t);
  }
  const dayAlreadySelected=k==="xhs" && (await dateText(k,v)).split(" ")[0]===date;
  await v.date.click();
  if(!dayAlreadySelected)await selectDay(p,k,date);
  if(k==="xhs"){
    const panel=p.locator(".post-time-date-picker-popover-class:visible");
    const columns=panel.locator(".d-timepicker-timebar:visible");
    // 选分钟可能自动关闭，勿重复点。
    const waitDisplay=pattern=>v.date.filter({hasText:pattern}).waitFor({state:"visible",timeout:4000});
    const closeClock=async()=>{
      if(await panel.isVisible())await p.locator("input[placeholder*=标题]:visible").first().click();
      await waitHidden(panel,3000);
    };
    const pick=async(column,value,expected,label)=>{
      for(let attempt=0;attempt<2;attempt++){
        await closeClock();
        await v.date.click();
        const option=columns.nth(column).locator(".d-timepicker-time").filter({hasText:exact(value),visible:true});
        await one(option,label+value);
        try{await waitDisplay(expected);return;}catch(e){if(attempt)fail(label+value+"未保存，主表单显示 "+await dateText(k,v),{cause:e});}
      }
    };
    await waitDisplay(new RegExp("^"+date+"\\s"));
    if((await dateText(k,v)).slice(11,13)!==hour)
      await pick(0,hour,new RegExp("^"+date+"\\s+"+hour+":"),"预约小时 ");
    if(await dateText(k,v)!==t.scheduleAt)await pick(1,minute,t.scheduleAt,"预约分钟 ");
    await closeClock();
    return verifySchedule(p,t);
  }else if(k==="bilibili"){
    await v.time.click();
    const panels=p.locator(".time-picker-panel-select-wrp:visible");
    if(await panels.count()!==2)fail("官网小时和分钟面板未就绪");
    for(const [i,value] of [hour,minute].entries())
      await one(panels.nth(i).locator(".time-picker-panel-select-item").filter({hasText:exact(value),visible:true}),value);
  }else{
    const column=name=>p.locator(".weui-desktop-picker__time"+name);
    if(!await column("__hour").isVisible()){
      if(!await column("").isVisible())await v.date.click();
      await column(" .weui-desktop-picker__dt").click();
    }
    await one(column("__hour:visible li").filter({hasText:exact(hour)}),"小时");
    await one(column("__minute:visible li").filter({hasText:exact(minute)}),"分钟");
  }
  // 只点标题收起，避免提交。
  const label={xhs:"定时发布",douyin:"发布时间",bilibili:"定时发布",channels:"定时发表"}[k];
  const title=visibleText(p,label).first();
  if(await title.isVisible())await title.click();
  return verifySchedule(p,t);
}
