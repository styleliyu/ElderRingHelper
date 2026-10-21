# 合成测试资产

`synthetic_release/` 保留原公开演示中的五个虚构词条，仅供显式注入仓储、接口、引用及隐私测试。历史 manifest 的 profile 字段和数据库文件名保持原样以保留来源；它们不是可选择的产品模式。生产镜像和服务不读取此目录。

`runtime.toml` 是关闭可选功能的 local-full 测试配置，不是独立模式。需要验证启动时，由测试明确提供输入根和临时索引路径。`build_synthetic_release.py` 只读取合成 catalog，不读取真实游戏输入；不要在普通测试中重建已保存的夹具。

`elden-rag audit-public-fixtures` 是离线合成资料边界检查。旧 P3/P5 全阶段审计仍用于历史复现，不能当作当前上线门禁或新的质量成绩。
