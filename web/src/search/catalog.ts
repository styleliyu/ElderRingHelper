import type { ApiClient } from "../api/client";
import { entryHash } from "../router";
import { ENTITY_TYPES } from "./state";

interface Option { value: string; count: number; label?:string }
const positions = new Map<string, { top: number; entity: string }>();
interface CatalogResponse {
  total: number; offset: number; limit: number;
  items: { id: string; name: string; type: string; types?:string[]; dlc: number | null }[];
  facets: Record<string, Option[]>;
}
const WEAPONS: Record<string, string> = {
  1:"短剑",3:"直剑",5:"大剑",7:"特大剑",9:"曲剑",11:"大曲剑",13:"刀",14:"双头剑",15:"刺剑",16:"重刺剑",
  17:"斧",19:"大斧",21:"锤",23:"大锤",24:"连枷",25:"矛",28:"大矛",29:"戟",31:"镰刀",35:"拳头",37:"钩爪",
  39:"软鞭",41:"特大武器",50:"小弓",51:"长弓",53:"大弓",55:"弩",56:"弩炮",57:"手杖",61:"圣印记",87:"火把",
  88:"格斗术",89:"调香瓶",91:"投掷剑",92:"反手剑",93:"轻大剑",94:"大刀",95:"兽爪",
};
const LABELS: Record<string,string> = {
  ...Object.fromEntries(ENTITY_TYPES), ammo:"箭与弩箭", skill:"战技", bleed:"出血", frost:"冻伤", poison:"中毒", scarlet_rot:"猩红腐败",
  sleep:"睡眠", madness:"发狂", death_blight:"死亡", boss_reward:"首领奖励", chest:"宝箱", crafting:"制作", enemy_drop:"敌人掉落",
  merchant:"购买", pickup:"拾取", quest_reward:"支线奖励", remembrance_exchange:"追忆兑换", unknown:"其他获取方式",
  Liurnia:"湖之利耶尼亚",Caelid:"盖利德",Limgrave:"宁姆格福",Altus:"亚坛高原",Weeping:"啜泣半岛",
  "Scadu Altus":"幽影亚坛","Roundtable Hold":"圆桌厅堂","Mt. Gelmir":"格密尔火山",Leyndell:"王城罗德尔",
  Gravesite:"墓地平原",Stormveil:"史东薇尔城",Dragonbarrow:"龙墓",Mountaintops:"巨人山顶",
  "Consecrated Snowfield":"化圣雪原","Crumbling Farum Azula":"逐渐崩毁的法姆·亚兹拉",
  Abyssal:"谷底森林","Ainsel River":"安瑟尔河","Ancient Ruins":"劳弗古遗迹","Ashen Capital":"灰城罗德尔",
  Belurat:"塔之镇贝瑞特","Capital Outskirts":"王城外围",Cerulean:"青蓝海岸","Charo's Hidden Grave":"隐匿之地",
  "Deeproot Depths":"深根底层","Enir Ilim":"艾尼尔·伊利姆",Ensis:"恩希斯城","Farum Azula":"逐渐崩毁的法姆·亚兹拉",
  "Flame Peak":"火焰大锅","Forbidden Lands":"禁域","Greyoll's Dragonbarrow":"桂奥尔龙墓",Haligtree:"米凯拉的圣树",
  "Jagged Peak":"尖刺山",Mohgwyn:"蒙格温王朝","Mountaintops of the Giants":"巨人山顶","Rauh Base":"劳弗下方",
  "Raya Lucaria Academy":"魔法学院雷亚卢卡利亚","Shadow Keep":"幽影城","Siofra River":"希芙拉河",
  "Specimen Storehouse":"物种保藏库",Stormhill:"风暴山丘",
};
function node<K extends keyof HTMLElementTagNameMap>(tag:K, text?:string):HTMLElementTagNameMap[K] {
  const n=document.createElement(tag); if(text!==undefined)n.textContent=text; return n;
}
export function mountCatalog(container:HTMLElement, options:{api:Pick<ApiClient,"catalog">;query:URLSearchParams;navigate:(hash:string)=>void}):()=>void {
  const controller=new AbortController();
  const query=new URLSearchParams(options.query);
  let disposed=false;
  container.replaceChildren(node("p","正在读取词条清单…"));
  const body:Record<string,unknown>={query:query.get("q")??"",scope:query.get("scope")??"all",offset:Number(query.get("offset")??0),limit:30,effect_match:query.get("effect_match")??"any"};
  for(const key of ["types","weapon_types","effects","regions","acquisition_types","factions"])body[key]=query.getAll(key);
  const go=(updates:Record<string,string|string[]>)=>{
    query.delete("offset");
    for(const [key,value] of Object.entries(updates)){query.delete(key);for(const v of Array.isArray(value)?value:[value])if(v)query.append(key,v);}
    query.set("view","catalog"); options.navigate("#/search?"+query.toString());
  };
  void options.api.catalog<CatalogResponse>(body,controller.signal).then(data=>{
    if(disposed)return;
    const layout=node("div");layout.className="catalog-layout";
    const filters=node("details");filters.className="catalog-filters";filters.open=window.innerWidth>700;filters.append(node("summary","筛选词条"));
    const scope=node("select");scope.setAttribute("aria-label","内容范围");
    for(const [value,label] of [["all","本体＋DLC"],["base","本体"],["dlc","DLC"]]){const opt=node("option",label);opt.value=value!;opt.selected=value===body.scope;scope.append(opt);}
    scope.onchange=()=>go({scope:scope.value});filters.append(scope);
    for(const [key,title] of [["types","词条分类"],["factions","人物阵营"],["weapon_types","武器类型"],["effects","武器固有效果"],["regions","获得区域"],["acquisition_types","获取方式"]]){
      if(!(data.facets[key!]??[]).length)continue;
      if((key==="weapon_types"||key==="effects")&&query.getAll("types").length&&!query.getAll("types").includes("weapon"))continue;
      if(key==="factions"&&query.getAll("types").length&&!query.getAll("types").some(type=>["character","boss","creature"].includes(type)))continue;
      const group=node("details");group.open=key==="types"||query.has(key!);group.append(node("summary",title));
      const choices=node("div");choices.className="catalog-options";
      const available=[...(data.facets[key!]??[])];
      if(key==="types"){
        const order=["weapon","ammo","shield","armor","talisman","ash_of_war","skill","sorcery","incantation","character","boss","creature","location","material","consumable","item","spirit_ash"];
        available.sort((a,b)=>order.indexOf(a.value)-order.indexOf(b.value));
      } else if(key==="weapon_types")available.sort((a,b)=>Number(a.value)-Number(b.value));
      for(const option of available){
        const label=node("label");const check=node("input");check.type="checkbox";check.checked=query.getAll(key!).includes(option.value);
        check.onchange=()=>{const set=new Set(query.getAll(key!));check.checked?set.add(option.value):set.delete(option.value);const update:Record<string,string[]>={[key!]:[...set]};if((key==="weapon_types"||key==="effects")&&!query.has("types"))update.types=["weapon"];go(update);};
        label.append(check,node("span",`${option.label??(key==="weapon_types"?WEAPONS[option.value]:LABELS[option.value])??option.value} (${option.count})`));choices.append(label);
      }
      group.append(choices);
      filters.append(group);
    }
    if(query.getAll("effects").length>1){const label=node("label","同时具备所有已选效果");const all=node("input");all.type="checkbox";all.checked=body.effect_match==="all";all.onchange=()=>go({effect_match:all.checked?"all":"any"});label.prepend(all);filters.append(label);}
    const clear=node("button","清除筛选");clear.className="button button--quiet";clear.onclick=()=>options.navigate("#/search?view=catalog");filters.append(clear);
    const main=node("div");const form=node("form");form.className="catalog-query";const input=node("input");input.type="search";input.value=String(body.query);input.placeholder="按名称筛选（可留空）";input.setAttribute("aria-label","词条名称");const submit=node("button","查找");submit.className="button button--primary";form.append(input,submit);form.onsubmit=e=>{e.preventDefault();go({q:input.value});};main.append(form);
    const selected=node("div");selected.className="catalog-selected";
    for(const key of ["types","weapon_types","effects","regions","acquisition_types","factions"]){for(const value of query.getAll(key)){const title=data.facets[key]?.find(option=>option.value===value)?.label??(key==="weapon_types"?WEAPONS[value]:LABELS[value])??value;const b=node("button",`${title} ×`);b.className="button button--quiet";b.setAttribute("aria-label",`移除 ${title}`);b.onclick=()=>go({[key]:query.getAll(key).filter(v=>v!==value)});selected.append(b);}}
    main.append(selected,node("h2",`共 ${data.total} 个词条`));
    const list=node("ul");list.className="catalog-results";
    for(const item of data.items){const li=node("li");const link=node("a",item.name);link.href=entryHash(item.id);link.dataset.entityId=item.id;
      link.addEventListener("click",()=>{if(positions.size>=20)positions.delete(positions.keys().next().value!);positions.set(options.query.toString(),{top:window.scrollY,entity:item.id});});
      li.append(link,node("span",(item.types??[item.type]).map(type=>LABELS[type]??type).join("／")));list.append(li);}
    main.append(list);if(!data.items.length)main.append(node("p","没有符合条件的词条。"));
    const nav=node("nav");nav.className="catalog-pagination";nav.setAttribute("aria-label","词条分页");
    for(const [label,offset,disabled] of [["上一页",data.offset-data.limit,data.offset===0],["下一页",data.offset+data.limit,data.offset+data.limit>=data.total]] as const){const b=node("button",label);b.className="button button--quiet";b.disabled=disabled;b.onclick=()=>go({offset:String(offset)});nav.append(b);}
    main.append(nav);layout.append(filters,main);container.replaceChildren(layout);
    const position=positions.get(options.query.toString());
    if(position)requestAnimationFrame(()=>{if(disposed)return;const link=[...list.querySelectorAll("a")].find(a=>a.dataset.entityId===position.entity);link?.focus({preventScroll:true});window.scrollTo({top:position.top,behavior:"instant"});});
  }).catch(error=>{if(!disposed){container.replaceChildren(node("p",error instanceof Error?error.message:"词条清单暂不可用。"));}});
  return()=>{disposed=true;controller.abort();};
}
