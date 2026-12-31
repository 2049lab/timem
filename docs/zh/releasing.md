# Python 包发布 {#python-releases}

请在全新的虚拟环境中安装 `timem-core` 发行包，导入时使用 `timem`。另一个无关的[性能分析工具](https://pypi.org/project/timem/)使用相同的导入路径，同时安装两个包可能导致文件被覆盖。

```sh
python -m pip install timem-core
python -c 'from timem import Memory; print(Memory.__name__)'
```

已发布的包可在 [PyPI](https://pypi.org/project/timem-core/) 找到。离线安装时，从对应的 [GitHub 发布页](https://github.com/2049lab/timem/releases)下载 wheel 和 `SHA256SUMS`，对照清单核验 wheel 的摘要。将 wheel 的路径传给 `python -m pip install --no-index` 即可安装。讲解视频需要单独下载。

## 回放旧版日志 {#replay-an-older-journal}

TiMem 0.9.0 可以直接读写 0.8.0 的日志。升级前请备份 SQLite 文件。

只有当 TiMem 因文件格式过旧而抛出 `ValueError` 时，才需要回放数据。SDK 不支持原地转换。`rebuild=True` 可以在格式兼容的数据库中重新处理已保存的某位用户的输入，无法转换旧格式文件。

1. 停止所有写入，创建一致性备份。验证新日志期间，保留可用的原应用环境。
2. 从上游数据源或通过原有读取器恢复已获授权的来源。对每个用户，保留数据流、稳定的来源标识、修订顺序、事件起止时间、观测时间、原始内容、随附标注和删除记录。保留有权使用的媒体原始字节或长期有效的引用。
3. 按计划采用的数据流和模型策略打开**另一个文件**。按观测顺序回放完整的[变更记录](integrations.md)，确保每个来源的修订号递增。只提供最新状态会丢失较早的 `as_of` 查询需要的证据。
4. 检查当前结果，以及更正、迟到输入和删除前后各个截止时点的历史结果。逐一核对原件和时间戳。由于本地引用、分段和分组都可能变化，请从新日志重建已保存的链接和缓存的答案。读写两端一起切换。

需要分别撤销授权的材料应存放在不同的数据库里。逻辑删除会保留历史记录。授权变化时，先阻止对原有范围的访问，再只回放仍有权限使用的材料。

## 从源码构建 {#build-from-a-checkout}

使用干净的源码工作区和专用环境。默认构建过程先生成源码发行包，再用该归档构建 wheel。

```sh
python -m pip install build pytest twine
python -m pytest -q
python -m build
python -m twine check --strict dist/*
```

## 测试已安装的 wheel {#test-the-installed-wheel}

构建完成后，确认 `dist/` 中恰好有一个 wheel，再在源码工作区之外创建全新环境进行测试。以下步骤与 [CI 示例检查](https://github.com/2049lab/timem/blob/main/.github/workflows/ci.yml)一致，可以发现发行包中缺失的文件。

```sh
(
  set -eu
  checkout="$PWD"
  smoke="$(mktemp -d)"
  trap 'rm -rf "$smoke"' EXIT
  python -m venv "$smoke/venv"
  py="$smoke/venv/bin/python"
  "$py" -m pip install --no-index dist/*.whl
  cd "$smoke"
  for example in "$checkout"/examples/*.py; do
    "$py" -I "$example"
  done
)
```

每个示例都必须成功退出。`-I` 会忽略 `PYTHONPATH` 和用户级包目录，确保导入的是已安装的包。

## 发布到 GitHub {#publish-to-github}

在 `pyproject.toml` 中设置发布版本号。CI 通过后，在已测试的提交上打上对应的 `v<version>` 标签并推送。[发布工作流](https://github.com/2049lab/timem/actions/workflows/release.yml)会检查标签、测试包，并在源码工作区外用已安装的 wheel 运行示例。另一个独立任务负责比对校验和并创建发布版本。

## 将已验证的版本发布到 PyPI {#promote-a-verified-release-to-pypi}

[PyPI 工作流](https://github.com/2049lab/timem/actions/workflows/pypi.yml)复用已经发布的 wheel 和源码归档。核对两者的哈希值后，写入 `.github/pypi.sha256` 并提交。推送到 main 分支的更改如果涉及这份清单或工作流，就会触发对下载文件的校验。常规发布标签不会触发 PyPI 上传。

为 `timem-core` 配置[可信发布（Trusted Publishing）](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)，指定仓库 `2049lab/timem`、工作流 `pypi.yml` 和环境 `pypi`。发布时，在 main 分支上手动运行工作流，或在已审核的提交上打上专用的 `pypi-v<version>` 标签并推送。只有上传任务会获得身份令牌。随后，工作流会在全新环境中向已安装的包写入并读回一条记忆，验证安装结果。
