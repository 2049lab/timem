# 参与贡献 {#contributing}

先确认要验证哪种行为。安装好依赖后，基础 SDK 和文档中的入门示例都能离线运行。测试和问题报告请使用虚构资料与临时数据库。

## 修改 Python 库 {#work-on-the-library}

在 macOS 或 Linux 上，使用 Python 3.9 或更高版本，从仓库根目录执行下列命令。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install pytest ruff 'Pillow>=10.4'
python -m pytest -q
ruff check src examples tests benchmarks tools/film
ruff format --check src examples tests benchmarks tools/film
PYTHONPATH=src python examples/evolution.py
```

修复问题时，先写一个能复现故障的测试。改动分组或检索算法时，请附上[相关评测](evaluation/index.md)的数据版本、命令和改动前后的结果。召回率提高时，也要看误连是否变多。

## 修改文档 {#work-on-the-docs}

本站使用 Astro Starlight + Starlight Black 和 Node.js 24。在仓库根目录运行以下命令。

```sh
npm ci --prefix docs
npm run dev --prefix docs
```

打开终端显示的 `/timem/` 地址。正文使用 Markdown，页面之间用相对路径链接。新增任何页面时，在 `docs/zh/` 下添加对应的中文页，并更新[导航目录](https://github.com/2049lab/timem/blob/main/docs/navigation.mjs)。两种语言的页面路径、目录顺序、标题层级、示例和插图须一一对应。保留相同的章节锚点，确保切换语言后仍能定位到该节。评测数据请注明源码和数据版本。

页头、浏览器图标和离线时间线共用一套 [TiMem 标志](https://github.com/2049lab/timem/blob/main/tools/film/README.md#timem-logo)。修改时，用绘制 README 头图和演示片的同一份源码重新生成。

提交前先构建并检查链接，再用独立的 Python 3.11 环境验证发行包示例。

```sh
npm run build --prefix docs
python3.11 -m venv .venv/docs
.venv/docs/bin/python -m pip install timem-core==0.9.0
.venv/docs/bin/python -I docs/check_examples.py
```

[文档工作流](https://github.com/2049lab/timem/actions/workflows/docs.yml)会检查拉取请求，合入 `main` 后自动部署。[Python 包发布](releasing.md)单独进行。
