"""Display categories supported by an item's own usage text.

This projection never changes source identity or claims that an item is obtainable.
Rules deliberately require usage evidence rather than a name substring alone.
"""
from __future__ import annotations

import re
from typing import Any


ITEM_CATEGORY_LABELS = {
    "consumables": "消耗道具", "consumables.healing": "恢复用品", "consumables.buffs": "增益食品与药剂",
    "consumables.cures": "解除异常用品", "consumables.throwing": "投掷道具与投掷壶", "consumables.grease": "武器油脂",
    "consumables.perfume": "香药与喷雾", "reusable": "可重复使用道具", "reusable.flasks": "圣杯瓶与灵药圣杯瓶",
    "reusable.observation": "照明与观察工具", "reusable.special": "特殊使用道具", "reusable.transformation": "变身道具",
    "runes": "卢恩道具", "crafting": "制作材料", "crafting.plants": "植物／蘑菇", "crafting.animals": "动物素材",
    "crafting.minerals": "矿石／结晶", "reinforcement": "强化材料", "reinforcement.smithing": "锻造石",
    "reinforcement.somber": "失色锻造石", "reinforcement.glovewort": "墓地铃兰／灵依墓地铃兰",
    "growth": "成长与功能解锁用品", "growth.flasks": "黄金种子／圣杯露滴", "growth.shadow": "幽影树碎片／灵灰",
    "growth.slots": "记忆石／护符皮袋", "growth.rebirth": "能力调整用品", "tools": "工具与制作容器",
    "tools.crafting": "工具皮袋", "tools.whetblades": "砥石刀", "tools.tailoring": "裁缝工具与缝衣针",
    "tools.pots": "空壶", "tools.perfume": "空调香瓶", "tears": "露滴", "cookbooks": "制作笔记",
    "spellbooks": "祷告书／魔法卷轴", "maps": "地图碎片", "documents": "情报与文书",
    "documents.letters": "信件／留言", "documents.intelligence": "情报文件", "documents.clues": "地图线索",
    "documents.paintings": "绘画", "documents.instructions": "操作与系统说明", "documents.classes": "职业指南",
    "keys": "重要道具", "remembrances": "追忆", "great_runes": "大卢恩", "bell_bearings": "铃珠",
    "gestures": "动作", "multiplayer": "联机道具", "mounts": "坐骑相关", "mounts.whistles": "哨笛",
    "mounts.variants": "坐骑与皮肤／装饰", "mounts.food": "喂食用品", "spell_runes": "法术解锁卢恩",
    "relics": "遗物", "unresolved": "用途待核对",
}


def item_category(entity: dict[str, Any]) -> str | None:
    if entity.get("entity_type") not in {"item", "material", "consumable"}:
        return None
    # This category is assigned only by a direct GestureParam.itemId binding.
    if entity.get('subcategory') == 'items.gestures':
        return 'items.gestures'
    name = str(entity.get("name_zh") or "")
    body = str(entity.get("description") or "")
    if not body.strip():
        return "items.unresolved"
    text = re.sub(r"\s+", "", body)
    def has(pattern: str) -> bool:
        return bool(re.search(pattern, text))
    category = None
    # More specific uses take precedence over inherited parameter categories.
    if has(r"按下<\?keyicon@|操作说明|操作方法|系统说明") and "说明" in name:
        category = "documents.instructions"
    elif has(r"(?:学会|学得|学习|解锁).{0,20}(?:魔法|祷告)") and "卢恩" in name:
        category = "spell_runes"
    elif has(r"遗物精炼|精炼.{0,12}遗物"):
        category = "relics"
    elif has(r"(?:召唤|唤出).{0,12}(?:灵马|坐骑)"):
        category = "mounts.whistles"
    elif has(r"(?:坐骑|灵马).{0,25}(?:外观|装饰|皮肤|速度|能力)|(?:皮肤|装饰).{0,15}坐骑"):
        category = "mounts.variants"
    elif has(r"(?:灵马|坐骑).{0,20}(?:恢复|喂食)|(?:喂给|喂食).{0,12}(?:灵马|坐骑)"):
        category = "mounts.food"
    elif has(r"(?:能|能够|可以|可)增加圣杯瓶的使用次数|(?:提高|提升)圣杯瓶的恢复量"):
        category = "growth.flasks"
    elif has(r"(?:幽影树|灵灰).{0,2}庇佑|提升幽影树的庇佑|提升灵灰的庇佑"):
        category = "growth.shadow"
    elif has(r"(?:增加|扩充).{0,8}(?:记忆空格|记忆格|护符.{0,4}装备|护符.{0,4}数量)"):
        category = "growth.slots"
    elif has(r"(?:重新诞生|重新分配能力)") and ("幼体" in name or has(r"重新诞生.{0,15}(?:材料|需要|使用)")):
        category = "growth.rebirth"
    elif has(r"(?:调配|调剂|混合).{0,20}灵药|灵药.{0,20}(?:调配|调剂|混合)") and "露滴" in name:
        category = "tears"
    elif has(r"(?:能将|用于|可以).{0,15}武器.{0,8}强化"):
        category = "reinforcement.somber" if "失色" in name else "reinforcement.smithing"
    elif has(r"(?:能将|强化).{0,20}(?:骨灰|灵魂)|(?:骨灰|灵魂).{0,20}强化") and "铃兰" in name:
        category = "reinforcement.glovewort"
    elif has(r"(?:增加|扩充|记载|记述).{0,25}(?:制作道具|道具制作|制作方法)|能制作下列道具|能增加可制作的道具种类") and ("笔记" in name or "制作" in name):
        category = "cookbooks"
    elif has(r"(?:祷告书|魔法卷轴)") and has(r"(?:交给|交予|学会|学习)"):
        category = "spellbooks"
    elif has(r"(?:地图碎片|区域地图|地图.{0,5}碎片)"):
        category = "maps"
    elif has(r"(?:献给|交给|交予).{0,30}(?:孪生老妪|双生老妪)|(?:孪生老妪|双生老妪).{0,35}(?:购买|商品|交易)") and "铃珠" in name:
        category = "bell_bearings"
    elif "追忆" in name and has(r"(?:解指|恩雅|力量|兑换)"):
        category = "remembrances"
    elif "大卢恩" in name and has(r"(?:大卢恩|恩惠|恩典)"):
        category = "great_runes"
    elif has(r"(?:使用后|使用能|使用可以|获得|获取).{0,10}[\d０-９一二三四五六七八九十百千万大量少许]+.{0,3}卢恩"):
        category = "runes"
    elif has(r"联机游玩|多人联机|其他玩家|其他世界的玩家"):
        category = "multiplayer"
    elif has(r"(?:能够|能|可以|可).{0,8}(?:制作道具|制作物品)") and "工具皮袋" in name:
        category = "tools.crafting"
    elif has(r"(?:赋予|改变).{0,15}(?:属性|质变|战灰)") and "砥石" in name:
        category = "tools.whetblades"
    elif has(r"(?:修改|调整|缝制|裁缝).{0,20}(?:服装|防具|衣服)") and has(r"工具|缝衣针"):
        category = "tools.tailoring"
    elif has(r"(?:制作|调制).{0,15}(?:投掷壶|壶道具)|(?:容器|空壶).{0,20}壶") and has(r"(?:容器|空壶|恢复原状)"):
        category = "tools.pots"
    elif has(r"(?:制作|调制).{0,20}香药") and has(r"(?:容器|空瓶|空调香瓶)"):
        category = "tools.perfume"
    elif has(r"制作道具的.{0,5}材料|用于制作.{0,10}(?:道具|物品)|道具制作.{0,6}素材"):
        if has(r"(?:动物|野兽|鸟|昆虫|蝴蝶|蜻蜓).{0,12}(?:羽|肉|骨|卵|肝|牙|角|翅)|(?:骨|肉|羽|卵|肝|牙|角).{0,12}(?:动物|野兽|鸟)"):
            category = "crafting.animals"
        elif has(r"(?:植物|蘑菇|花朵|草本|苔藓|果实)"):
            category = "crafting.plants"
        elif has(r"矿石|矿物|结晶|石块|岩石"):
            category = "crafting.minerals"
        else:
            category = "crafting"
    elif has(r"(?:圣杯|灵药圣杯)瓶") and has(r"赐福休息|补充|调配"):
        category = "reusable.flasks"
    elif has(r"变身|拟态|变形为|以人身化为|变成.{0,10}(?:模样|外观)") and has(r"使用|道具"):
        category = "reusable.transformation"
    elif has(r"照亮周围|照亮四周|观察远方|看见远方的景色|望远镜"):
        category = "reusable.observation"
    elif has(r"(?:涂抹|涂在|覆盖).{0,15}武器|武器.{0,15}(?:涂抹|油脂)"):
        category = "consumables.grease"
    elif has(r"(?:投掷|丢掷|丢向).{0,30}(?:伤害|敌人|爆炸)"):
        category = "consumables.throwing"
    elif has(r"(?:解除|减轻|消除).{0,15}(?:中毒|腐败|出血|冻伤|睡眠|发狂|累积)"):
        category = "consumables.cures"
    elif "香药" in name and has(r"调香|喷|香药"):
        category = "consumables.perfume"
    elif has(r"(?:使用|食用|服用|喝下|能|能够|缓慢).{0,15}(?:恢复血量|恢复专注值)"):
        category = "consumables.healing"
    elif has(r"(?:暂时|一定时间).{0,20}(?:提升|提高|增加|强化|减轻)|(?:直接食用|服用|药丸|肉块).{0,35}(?:提升|提高|增加)(?:生命力|集中力|攻击力|智力|信仰)"):
        category = "consumables.buffs"
    elif has(r"(?:打开|开启|解开).{0,20}(?:封印|门|宝箱)|钥匙|符节|修复卢恩|受.{0,15}委托.{0,15}交给|所需的供品|能成为所有战灰的复制品|用于赎罪|能用于燃烧封印之树"):
        category = "keys"
    elif "绘画" in name and has(r"画家|绘画|画作"):
        category = "documents.paintings"
    elif has(r"信件|写给.{0,25}(?:信|同伴)|留下的信|留给.{0,12}的信|写着.{0,20}的信|留下的留言|日记书页"):
        category = "documents.letters"
    elif has(r"职业指南|职业说明|初始职业"):
        category = "documents.classes"
    elif has(r"操作说明|操作方法|系统说明"):
        category = "documents.instructions"
    elif has(r"地图.{0,25}(?:标记|标示|线索)|(?:标记|标示|线索).{0,25}地图"):
        category = "documents.clues"
    elif has(r"(?:记载|记录|写有|写着).{0,35}(?:情报|秘密)|情报文件|内容写着操作时须注意"):
        category = "documents.intelligence"
    elif has(r"(?:获得|学会|执行).{0,10}(?:动作|肢体动作)"):
        category = "gestures"
    elif has(r"可以重复使用|能重复使用|可重复使用|能传送到最后停留的赐福|诅咒器具|能拨开黑剑的力量|能将曾被囚禁的.{0,12}暂时压制|仿造人头.{0,25}能发出"):
        category = "reusable.special"
    return "items." + (category or "unresolved")
