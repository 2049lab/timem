---
description: 将带时间戳的数据流同步到按用户隔离的 SQLite 数据库，重新打开后核验重试、修订和历史查询结果。
---

# 将带时间戳的数据流同步到 SQLite {#sync-a-timestamped-feed-to-sqlite}

如果原始记录由上游系统管理，而且可能重复投递，可以用 `Memory.ingest()` 按页导入。应用负责验证身份、筛选有权读取的记录并保存同步游标。TiMem 将每一页作为一个事务写入本地数据库。

## 重新打开数据库，核对修订结果 {#verify-a-correction-across-restarts}

示例适用于 [timem-core 0.9.0](../start/install.md)。部署报告在 09:02 到达，10:00 上游更正了部署区域。重新打开数据库后，应用又收到了最初的报告。时间均为 UTC。

```python
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from timem import Change, Memory

report = Change(
    "deployments", "run-42", revision=7,
    at="2025-03-01T09:00:00Z", observed_at="2025-03-01T09:02:00Z",
    text="Build B742 deployed to zone A.",
)
correction = replace(
    report, revision=8, observed_at="2025-03-01T10:00:00Z",
    text="Build B742 deployed to zone B.",
)
cutoff = "2025-03-01T09:30:00Z"

with TemporaryDirectory() as directory:
    path = Path(directory) / "journal.db"
    with Memory(path, user="alpha") as journal:
        first, = journal.ingest([report])
        revised, = journal.ingest([correction])

    with Memory(path, user="alpha") as journal:
        retry, = journal.ingest([report])
        assert retry == first
        assert journal.search("B742", as_of=cutoff)[0].ref == first
        assert journal.search("B742")[0].ref == revised
        assert journal.get(first, as_of=cutoff).text == report.text
        assert journal.get(revised).text == correction.text
        print([event.ref.version for event in journal.versions(first)])

    with Memory(path, user="beta") as journal:
        assert not journal.search("B742")
```

脚本输出 `[1, 2]`，这是 TiMem 为上游修订号 7 和 8 分配的本地版本号。重试第 7 版时，返回的是首次导入该版时的引用。查询当前记录仍会看到 B 区，回看 09:30 则会看到 A 区。

示例退出时会删除临时目录。接入应用时，请在受保护的数据目录下使用固定路径，每次打开数据库都将 `user=` 绑定到已验证的用户身份。

## 按页提交 {#commit-one-page-at-a-time}

1. **确定记录标识。** 更正同一条记录时保持 `(user, stream, source)` 不变。下一次部署使用新的 `source`。同一个键只由一个写入方维护，上游修订号逐次递增。
2. **提交完整内容。** 每次都传入需要保留的字段。`at` 是事件发生时间，`observed_at` 是首次得知这一版内容的时间。省略后者会采用导入时间，影响补录数据的历史查询。
3. **等 `ingest()` 成功返回再保存游标。** 导入失败会整页回滚。若提交后、保存游标前进程退出，重发原页即可，包括相同的媒体字节。上游修订号增加但内容未变时，TiMem 可以沿用已有的本地版本。
4. **遇到冲突先核对上游。** 同一修订号对应两份内容时，先确认哪份有效。由数据流管理的记录应统一通过上游修订，避免混用本地 `update()` 或 `delete()`。参见[写入错误](troubleshooting.md#write-errors)。

## 存储与权限 {#storage-boundary}

- **访问控制。** `user=` 按用户划分数据，SQLite 文件本身未加密。打开数据库或解析引用前，应用都要检查权限。需要独立撤权的数据应分库存放。
- **删除与撤权。** 发送修订号更高、带 `deleted=True` 的删除记录，当前查询就会排除该键。某一页缺少这条记录不会触发删除。旧版本仍可读取，该键也不能复用。撤权时先阻止访问旧库，使相关缓存失效，再将[仍获授权的数据重放到新库](../releasing.md#replay-an-older-journal)。
- **并发。** 每个线程使用独立连接。SQLite 串行写入，处理器和识别器在事务内同步运行。耗时的网络请求和有外部副作用的操作应放在事务外。

更多细节见[导入约定](../integrations.md#journal-change-contract)和[部署限制](../architecture.md#deployment-boundary)。
