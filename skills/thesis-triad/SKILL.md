---
name: thesis-triad
description: "Use when: 三手册论文任务需要串联范文更新、章节写改、隔离盲审、意见修订或文档导出中的多个动作，或用户明确调用本主控。Do NOT use when: 未明确调用且只需一个子技能即可完成，用户明确指定其他独立工作流，或任务是非论文写作、单纯文献检索或实证计算。"
metadata:
  version: "1.1.0"
---

# 三手册任务编排

## 现行约束与共享入口

- 研究问题、假设、数据、结果、文献证据等实质内容 100% 以用户提供的原始素材为准，绝不编造、估算或篡改；手册只负责推导、组织、表达与呈现方法。
- 正文与同级 `补充声明.txt` 严格物理隔离；正文不出现、提及或暗示该文件、编辑说明或素材缺口。
- 先读[交付与裁决契约](../../resources/thesis-triad/references/delivery-contract.md)，再分别读取[版本登记](../../resources/thesis-triad/provenance/manual-versions.json)所列三册的相关内容。三册不合并、不复制到本技能目录。
- 最新明确用户要求优先于旧技能的默认流程和个人偏好；原始素材与方法准确性 > 《写作理论手册》的任务边界与《写作逻辑与技巧手册》的六条法则 > 《写作对标手册》的句式习惯与体量。

## 编排

1. 按用户原始请求拆出实际需要的动作与依赖，不固定章节顺序、不额外加入审稿或修改循环。单一动作直接读相应子技能，不要求经过本主控。
2. 更新范文用 [triad-benchmark](../triad-benchmark/SKILL.md)；一般写改用 [triad-write](../triad-write/SKILL.md)；盲审用 [triad-blind-review](../triad-blind-review/SKILL.md)；依据已采纳意见修订用 [triad-revise](../triad-revise/SKILL.md)。只读取当前步骤所需入口。
3. 用户同时要求更新对标和写作时先更新并登记版本，再让写作读取新版本。单独请求盲审时不改稿；单独请求修订时不再次作一轮未经要求的盲审。
4. 联动已有能力时读[协同接口](../../resources/thesis-triad/references/integration-contract.md)。Word/PDF、表格、文献及语言检查按接口复用，不从旧技能引入额外素材、固定流水线或正文说明。
5. 在项目 `work/thesis-triad/<task-id>/` 保存原始任务引用、材料清单、手册版本、执行步骤、实际产物、检查及下一步。每个任务只维护一组有效输出路径，不把项目研究事实存入全局手册。
6. 复合流程各步骤交接真实文件、证据定位和版本；审阅者不接收写作历史、解释或自评。按[隔离协议](../../resources/thesis-triad/references/isolation-contract.md)启动干净审查。
7. 需要文件时将纯净正文与补充声明分别交付；导出完成后运行机械交付检查，再检查主张、对象、单位和证据对应关系。只有实际完成和验证的步骤才报告完成。
