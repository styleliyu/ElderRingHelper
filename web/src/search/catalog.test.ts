import { describe, expect, it, vi } from "vitest";
import { mountCatalog } from "./catalog";

const response={total:61,offset:0,limit:30,items:[{id:"er:weapon:1",name:"测试武器",type:"weapon",dlc:0}],facets:{types:[{value:"weapon",count:406}],effects:[{value:"bleed",count:61}],regions:[{value:"Caelid",count:24}]}};
describe("catalog",()=>{
  it("loads a complete catalog without a query and links a stable entity",async()=>{
    const root=document.createElement("div");const api={catalog:vi.fn().mockResolvedValue(response)};
    const dispose=mountCatalog(root,{api,query:new URLSearchParams(),navigate:vi.fn()});await Promise.resolve();
    expect(api.catalog.mock.calls[0]![0].query).toBe("");expect(root.textContent).toContain("共 61 个词条");
    expect(root.querySelector(".catalog-results a")?.getAttribute("href")).toContain("er%3Aweapon%3A1");dispose();
  });
  it("restricts a weapon effect selection to weapons and resets pagination",async()=>{
    const root=document.createElement("div");const navigate=vi.fn();
    const dispose=mountCatalog(root,{api:{catalog:vi.fn().mockResolvedValue(response)},query:new URLSearchParams("offset=60"),navigate});await Promise.resolve();
    const label=[...root.querySelectorAll("label")].find(l=>l.textContent?.includes("出血"))!;
    const checkbox=label.querySelector("input")!;checkbox.checked=true;checkbox.dispatchEvent(new Event("change"));
    const hash=navigate.mock.calls[0]![0];expect(hash).toContain("effects=bleed");expect(hash).toContain("types=weapon");expect(hash).not.toContain("offset=");dispose();
  });
  it("does not render a completed response after navigation",async()=>{
    let resolve!:(data:unknown)=>void;const root=document.createElement("div");
    const dispose=mountCatalog(root,{api:{catalog:vi.fn().mockReturnValue(new Promise(r=>resolve=r))},query:new URLSearchParams(),navigate:vi.fn()});
    dispose();resolve(response);await Promise.resolve();expect(root.querySelector(".catalog-results")).toBeNull();
  });
  it("uses reviewed faction labels and preserves multiple selections",async()=>{
    const root=document.createElement("div");const navigate=vi.fn();
    const data={...response,facets:{...response.facets,factions:[{value:"carian",label:"卡利亚王室",count:12},{value:"ranni",label:"菈妮一方",count:5}]}};
    const api={catalog:vi.fn().mockResolvedValue(data)};
    const dispose=mountCatalog(root,{api,query:new URLSearchParams("factions=carian&offset=30"),navigate});await Promise.resolve();
    expect(api.catalog.mock.calls[0]![0].factions).toEqual(["carian"]);
    expect(root.textContent).toContain("卡利亚王室 ×");
    const input=[...root.querySelectorAll("label")].find(label=>label.textContent?.includes("菈妮一方"))!.querySelector("input")!;
    input.checked=true;input.dispatchEvent(new Event("change"));
    const hash=navigate.mock.calls[0]![0];expect(hash).toContain("factions=carian");expect(hash).toContain("factions=ranni");expect(hash).not.toContain("offset=");dispose();
  });
});
