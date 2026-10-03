# P4-T1 随机词条探索交付

- 日期：2026-09-30
- 状态：已完成；对应 FB-006、REQ-014、REQ-008、DEC-014、IF-013。
- 授权：明确“完成P4-T1”及“继续工作”；依赖P3-T5已完成。本单独立验收，P3-T1/T3的数据覆盖阻塞及P3退出门禁继续保留，P4其他任务未实施。

## 结果与边界

页面增加“随机词条”，从当前详情服务绑定构建的完整可访问实体目录选取，进入既有详情路由。详情页排除当前实体，其他页面排除本次页面会话的上一随机实体；连续点击只发一个在途请求，切页或销毁后旧响应不能导航。空集合显示“暂无其他可探索的词条”，失败可重试。返回搜索继续使用既有查询、结果、焦点和滚动缓存。

`GET /v1/entities/random` 接受可选 `type`（P0实体类型）、`scope=all|base|dlc`、`exclude_entity_id`。响应为 `status=found|empty`、`entity_id`（空集为null）、`build_id`。只读取去重ID集合，标准库等概率选取一次，再复核一次存在性；只有当前实体且被排除时返回200/empty。参数非法422、构建/数据库不可用或复核冲突503、关闭404；所有响应禁止缓存。随机路由先于旧实体参数路由注册，避免被当成实体ID。

候选与详情读取使用同一repository及public过滤规则；双库服务返回详情build，而非检索build。私有制作弹药候选沿原详情规则排除；不加载本地文件作public回退。独立API没有知识写入、模型调用、新依赖或schema迁移。

代码入口：`application/random_entry_service.py`、`application/facade.py`、`storage/repository.py`、`interfaces/api.py`、`config.py`（均在`src/elden_rag/`）；Web为`web/src/components/random-entry.ts`、`app.ts`、`api/client.ts`及加法能力/夹具与样式。

## 验证

| 验证 | 结果与证据 |
|---|---|
| Python全量 `uv run pytest -q --junitxml=artifacts/rag/p10/random-entry-pytest.xml` | 706 passed、1 skipped、0 failures/errors，757.53秒；XML保留。跳过为既有Windows符号链接权限。 |
| 最终增量聚焦：随机服务、UI hosting、config及检索/详情双build绑定 | 38 passed、1已有Starlette/AnyIO弃用warning，68.00秒；`artifacts/rag/p10/p4-random/final-focused.xml`。覆盖最终增加的关闭能力、构建变化、SQLite失效、单候选排除、public API及已配置详情库失效不回退检索库；全量之后的改动以此回归。 |
| `npm --prefix web run verify` | 20文件132测试、typecheck、build、静态发布审计通过；没有新增生产依赖。 |
| Edge实际浏览器，1440px与360px | 两视口均完成键盘启动、连续随机、当前ID排除、快速双击、返回搜索（新增搜索请求0）、空/503夹具提示；无横向溢出和JS异常。最终代码重跑；报告/截图见`artifacts/rag/p10/p4-random/browser.json`和`random-*.png`。空/失败为明确拦截夹具，正常跳转使用真实本地API。 |
| 目录完整性、权限与成本 | 本地4553、public4514候选与相应完整可读目录一致，绑定`p5-3ac01c0fff6a8f4d`；100次请求中位耗时2.42/21.77ms，最大3.80/24.55ms。合成10万ID查询47.44ms，未截断；`cost.json`。为本机测量，不作线上延迟承诺。 |

最终聚焦命令：

```powershell
uv run pytest tests/rag/application/test_random_entry.py tests/rag/interfaces/test_ui_shell.py tests/rag/test_config.py tests/rag/interfaces/test_entry_detail_interfaces.py::test_local_full_app_binds_search_v1_and_detail_v2_without_mixing_builds -q --junitxml=artifacts/rag/p10/p4-random/final-focused.xml
```

全量目录ID查询仍为O(N)，每次仅载入ID，不载入正文，也不把全库发给客户端。10万项检查未显示需新增索引或迁移的必要性；未来数据量显著增长时再评估。

## 关闭、回滚与文档状态

配置已有`[ui]`段下的`random_entry_enabled = false`并重启服务，即关闭随机API；diagnostics的`capabilities.random_entry=false`使Web隐藏入口。默认true，详情关闭时随机也关闭。集成测试可用`create_app(random_enabled=False)`；回滚至旧代码/Web时撤去旧配置解析器不认识的新键。没有新的持久数据需要恢复，正式数据指针未切换，也未部署。

六阶段、21任务及P1-T1全文保持；设计细化绑定最新契约指纹。通用台账检查器把所有后续任务硬绑定前序阶段全部完成，不能表达本轮所有者指定的P4-T1单项例外；其原始审计结果和仅该例外的核验记录保存在`artifacts/rag/p10/p4-random/document-checks.json`。不通过把P3标完成来消除该差异。其余结构、依赖、指纹、文档链接及P1-T1保留检查独立核验。
